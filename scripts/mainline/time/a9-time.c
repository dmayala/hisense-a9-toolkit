/* SPDX-License-Identifier: Apache-2.0
 * PM6125 wall time: compatible ATS user/TOD offsets, no RTC or persist writes.
 * Android remains the network/manual time authority. This service restores
 * its last RTC-relative offset at boot and saves subsequent wall-clock steps.
 */
#define _GNU_SOURCE
#include "ats.h"
#include "time-log.h"
#include <errno.h>
#include <fcntl.h>
#include <linux/rtc.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/timerfd.h>
#include <time.h>
#include <unistd.h>

#ifndef ATS_DIRECTORY
#define ATS_DIRECTORY "/data/vendor/time"
#endif
#ifndef RTC_DEVICE
#define RTC_DEVICE "/dev/rtc0"
#endif
#ifndef SYSTEM_ROOT
#define SYSTEM_ROOT "/system"
#endif

static int rtc_ms(uint64_t *value)
{
    struct rtc_time rtc;
    struct tm tm = {0};
    int fd = open(RTC_DEVICE, O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) return -1;
    int rc = ioctl(fd, RTC_RD_TIME, &rtc);
    close(fd);
    if (rc) return -1;
    tm.tm_sec = rtc.tm_sec; tm.tm_min = rtc.tm_min; tm.tm_hour = rtc.tm_hour;
    tm.tm_mday = rtc.tm_mday; tm.tm_mon = rtc.tm_mon; tm.tm_year = rtc.tm_year;
    time_t seconds = timegm(&tm);
    if (seconds < 0) return -1;
    *value = (uint64_t)seconds * 1000;
    return 0;
}

static int offset_read(int dir, const char *name, uint64_t *value)
{
    unsigned char data[9];
    int fd = openat(dir, name, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) return -1;
    struct stat st;
    int rc = fstat(fd, &st);
    ssize_t n = rc || !S_ISREG(st.st_mode) ? -1 : read(fd, data, sizeof(data));
    close(fd);
    if (n != 8) return -1;
    *value = ats_decode(data);
    return 0;
}

static int offset_write(int dir, const char *name, uint64_t value)
{
    unsigned char data[8];
    ats_encode(value, data);
    int fd = openat(dir, "ats.new", O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (fd < 0) return -1;
    int rc = write(fd, data, sizeof(data)) == sizeof(data) && fsync(fd) == 0 ? 0 : -1;
    if (close(fd)) rc = -1;
    if (!rc) rc = renameat(dir, "ats.new", dir, name);
    if (rc) unlinkat(dir, "ats.new", 0);
    return rc;
}

static int restore(int dir)
{
    uint64_t rtc, offset, wall;
    a9_time_log("restore started");
    if (rtc_ms(&rtc)) return -1;
    /* ATS_USER is also consumed by TWRP QCOM_RTC_FIX. ATS_TOD follows it
     * on stock and is a fallback for a store without a user offset. */
    const char *names[] = {"ats_2", "ats_1"};
    for (unsigned i = 0; i < 2; ++i) {
        if (offset_read(dir, names[i], &offset) || ats_wall(offset, rtc, &wall)) continue;
        struct timespec ts = {.tv_sec = (time_t)(wall / 1000), .tv_nsec = (long)(wall % 1000) * 1000000};
        if (clock_settime(CLOCK_REALTIME, &ts)) return -1;
        a9_time_log("restored offset file=%s", names[i]);
        return 0;
    }
    /* Fresh data: Android's automatic/manual time service must establish time.
     * Never persist the build-date floor as if it were a trusted correction. */
    a9_time_log("no valid offset; waiting for Android time update");
    return 0;
}

static int save(int dir, const char *reason, uint64_t floor)
{
    struct timespec ts;
    uint64_t rtc, wall, checked;
    if (rtc_ms(&rtc) || clock_gettime(CLOCK_REALTIME, &ts) || ts.tv_sec < 0) return -1;
    wall = (uint64_t)ts.tv_sec * 1000 + (uint64_t)ts.tv_nsec / 1000000;
    /* Recheck the value actually being saved if another set raced the sample. */
    if (floor) {
        struct timespec boot;
        if (clock_gettime(CLOCK_BOOTTIME, &boot)) return -1;
        uint64_t elapsed = (uint64_t)boot.tv_sec * 1000 + (uint64_t)boot.tv_nsec / 1000000;
        if (wall >= floor && (int64_t)wall - (int64_t)elapsed <= (int64_t)floor) {
            a9_time_log("ignored build-floor clock change"); return 0;
        }
    }
    if (wall < rtc || ats_wall(wall - rtc, rtc, &checked)) { errno = EINVAL; return -1; }
    const char *names[] = {"ats_2", "ats_1", "ats_16"};
    for (unsigned i = 0; i < 3; ++i) {
        if (offset_write(dir, names[i], wall - rtc)) {
            a9_time_log("save failed file=%s errno=%d", names[i], errno);
            return -1;
        }
    }
    if (fsync(dir)) { a9_time_log("save directory fsync failed errno=%d", errno); return -1; }
    a9_time_log("saved offsets files=ats_1,ats_2,ats_16 reason=%s", reason);
    return 0;
}

struct sample { uint64_t wall, boot; int64_t bias; };

static int sample_clock(struct sample *s)
{
    struct timespec wall, boot;
    if (clock_gettime(CLOCK_REALTIME, &wall) || clock_gettime(CLOCK_BOOTTIME, &boot) ||
        wall.tv_sec < 0 || boot.tv_sec < 0) return -1;
    s->wall = (uint64_t)wall.tv_sec * 1000 + (uint64_t)wall.tv_nsec / 1000000;
    s->boot = (uint64_t)boot.tv_sec * 1000 + (uint64_t)boot.tv_nsec / 1000000;
    s->bias = (int64_t)s->wall - (int64_t)s->boot;
    return 0;
}

static uint64_t build_floor(const char *property)
{
    /* Framework uses both Build.TIME and /system's mtime. The latter changed
     * when the daily GSI was patched and is newer than ro.build.date.utc. */
    uint64_t seconds = 946684800;
    struct stat st;
    if (stat(SYSTEM_ROOT, &st)) {
        a9_time_log("system floor stat failed errno=%d", errno);
        return UINT64_MAX;
    }
    if (st.st_mtime > (time_t)seconds)
        seconds = (uint64_t)st.st_mtime;
    if (property) {
        char *end;
        unsigned long long value = strtoull(property, &end, 10);
        if (*property && !*end && value < UINT64_C(4102444800) && value > seconds)
            seconds = value;
    }
    return seconds * 1000;
}

static int arm_timer(int timer, const struct sample *s)
{
    struct itimerspec arm = {.it_value = {.tv_sec = (time_t)(s->wall / 1000 + 86400)}};
    int rc = timerfd_settime(timer, TFD_TIMER_ABSTIME | TFD_TIMER_CANCEL_ON_SET, &arm, NULL);
    /* Linux may report another cancellation while still arming the timer.
     * Periodic bias sampling also covers that rearm race. */
    return rc && errno != ECANCELED ? -1 : 0;
}

static int eligible(const struct sample *s, uint64_t floor)
{
    uint64_t checked;
    /* Android's fallback sets wall to the build floor after boot. Its later
     * ticking stays in [floor, floor + boottime]. Do not mistake that for a
     * user correction. Earlier valid manual dates must remain eligible. */
    return !ats_wall(0, s->wall, &checked) &&
           !(s->wall >= floor && s->bias <= (int64_t)floor);
}

static int saved_clock_matches(int dir, const struct sample *s)
{
    uint64_t rtc, offset, expected;
    if (rtc_ms(&rtc)) return 0;
    const char *names[] = {"ats_2", "ats_1"};
    for (unsigned i = 0; i < 2; ++i) {
        if (offset_read(dir, names[i], &offset) || ats_wall(offset, rtc, &expected)) continue;
        return llabs((int64_t)expected - (int64_t)s->wall) <= 2000;
    }
    return 0;
}

static int watch(int dir, uint64_t floor)
{
    if (floor >= UINT64_C(4102444800000)) {
        a9_time_log("watch cannot establish build floor; stopped"); return 1;
    }
    /* Init completes --restore before starting us. A matching saved offset
     * can be refreshed periodically; raw RTC and the build fallback cannot. */
    struct sample previous;
    if (sample_clock(&previous)) { a9_time_log("watch initial sample failed errno=%d", errno); return 1; }
    int trusted = eligible(&previous, floor) &&
        (saved_clock_matches(dir, &previous) || previous.bias > (int64_t)floor);
    uint64_t last_save = previous.boot;
    unlinkat(dir, "ats.new", 0);
    int timer = timerfd_create(CLOCK_REALTIME, TFD_CLOEXEC | TFD_NONBLOCK);
    if (timer < 0) a9_time_log("timerfd create failed errno=%d; using bias sampling", errno);
    if (timer >= 0 && arm_timer(timer, &previous)) {
        a9_time_log("timerfd arm failed errno=%d; using bias sampling", errno);
        close(timer); timer = -1;
    }
    a9_time_log("watch ready timerfd=%d floor_seconds=%llu", timer >= 0,
                (unsigned long long)(floor / 1000));
    for (;;) {
        struct pollfd fd = {.fd = timer, .events = POLLIN};
        int rc = poll(&fd, timer >= 0 ? 1 : 0, 1000);
        if (rc < 0 && errno == EINTR) continue;
        if (rc < 0) { a9_time_log("watch poll failed errno=%d", errno); return 1; }
        int event = 0, rearm = 0;
        if (timer >= 0 && (fd.revents & (POLLIN | POLLERR))) {
            uint64_t expirations;
            ssize_t n = read(timer, &expirations, sizeof(expirations));
            event = n < 0 && errno == ECANCELED;
            rearm = event || n >= 0;
            if (n < 0 && !event && errno != EAGAIN && errno != EINTR) {
                a9_time_log("timerfd read failed errno=%d; using bias sampling", errno);
                close(timer); timer = -1;
            }
        }
        if (timer >= 0 && (fd.revents & (POLLNVAL | POLLHUP))) {
            a9_time_log("timerfd poll error; using bias sampling"); close(timer); timer = -1;
        }
        struct sample now;
        if (sample_clock(&now)) { a9_time_log("watch sample failed errno=%d", errno); continue; }
        int stepped = llabs(now.bias - previous.bias) >= 250;
        if (event || stepped) {
            trusted = eligible(&now, floor);
            if (!trusted) a9_time_log("ignored build-floor clock change");
            else if (save(dir, event ? "clock_set" : "bias_step", floor))
                a9_time_log("save failed errno=%d", errno);
            last_save = now.boot;
        } else if (trusted && now.boot - last_save >= 60000) {
            if (save(dir, "periodic", floor)) a9_time_log("save failed errno=%d", errno);
            last_save = now.boot;
        }
        previous = now;
        if (timer >= 0 && rearm && arm_timer(timer, &now)) {
            a9_time_log("timerfd rearm failed errno=%d; using bias sampling", errno);
            close(timer); timer = -1;
        }
    }
}

int main(int argc, char **argv)
{
    if (argc < 2 || argc > 3 || (strcmp(argv[1], "--restore") &&
        strcmp(argv[1], "--watch") && strcmp(argv[1], "--save"))) return 2;
    int dir = open(ATS_DIRECTORY, O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
    if (dir < 0) { a9_time_log("open ATS directory failed errno=%d", errno); return 1; }
    int rc;
    if (!strcmp(argv[1], "--restore")) {
        rc = restore(dir);
        if (rc) a9_time_log("restore failed errno=%d", errno);
    } else {
        uint64_t floor = build_floor(argc == 3 ? argv[2] : NULL);
        if (!strcmp(argv[1], "--save")) {
            struct sample now;
            rc = sample_clock(&now);
            unlinkat(dir, "ats.new", 0);
            if (!rc && floor < UINT64_C(4102444800000) && eligible(&now, floor))
                rc = save(dir, "shutdown", floor);
            else if (!rc) a9_time_log("shutdown clock is raw RTC/build fallback; skipped");
        } else rc = watch(dir, floor);
    }
    close(dir);
    return rc ? 1 : 0;
}
