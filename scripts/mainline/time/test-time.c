/* SPDX-License-Identifier: Apache-2.0
 * Production helper and atomic filesystem path. All clock/RTC/timerfd/poll
 * and logger operations are stubbed; no host time or device is changed.
 */
#define _GNU_SOURCE
#include <assert.h>
#include <stdlib.h>
#include <stdarg.h>
#include <poll.h>
#include <sys/ioctl.h>
int test_poll(struct pollfd *, nfds_t, int);
int test_ioctl(int, unsigned long, ...);
static char test_directory[256], test_rtc[256], test_system[256];
#define ATS_DIRECTORY test_directory
#define RTC_DEVICE test_rtc
#define SYSTEM_ROOT test_system
#define clock_settime test_settime
#define clock_gettime test_gettime
#define ioctl test_ioctl
#define timerfd_create test_timerfd_create
#define timerfd_settime test_timerfd_settime
#define poll test_poll
#define read test_read
#define main a9_time_main
#include "a9-time.c"
#undef main
#undef read
extern ssize_t read(int, void *, size_t);

static uint64_t raw_seconds = 1150000, wall_ms, boot_ms;
static const uint64_t floor_ms = UINT64_C(1792252895000);
static const uint64_t network_ms = UINT64_C(1792252895000) + 11 * UINT64_C(86400000);
static uint64_t stale_offset;
static int clock_sets, saved_logs, ignored_logs, ready_logs, error_logs;
static int phase, scenario, timer_arms, fixture_dir;

void a9_time_log(const char *format, ...)
{
    int old = errno;
    char text[256]; va_list ap; va_start(ap, format);
    vsnprintf(text, sizeof(text), format, ap); va_end(ap);
    if (strstr(text, "saved offsets")) saved_logs++;
    if (strstr(text, "ignored build-floor")) ignored_logs++;
    if (strstr(text, "watch ready")) ready_logs++;
    if (strstr(text, "failed")) error_logs++;
    errno = old;
}
int test_timerfd_create(int clock, int flags)
{
    assert(clock == CLOCK_REALTIME && flags == (TFD_CLOEXEC | TFD_NONBLOCK));
    if (scenario == 1) { errno = ENOSYS; return -1; }
    return 9000;
}
int test_timerfd_settime(int fd, int flags, const struct itimerspec *arm, struct itimerspec *old)
{
    assert(fd == 9000 && flags == (TFD_TIMER_ABSTIME | TFD_TIMER_CANCEL_ON_SET));
    assert((uint64_t)arm->it_value.tv_sec == wall_ms / 1000 + 86400 && !old);
    timer_arms++;
    if (scenario == 2 && timer_arms == 2) { errno = ECANCELED; return -1; }
    return 0;
}
ssize_t test_read(int fd, void *buf, size_t count)
{
    if (fd != 9000) return read(fd, buf, count);
    errno = ECANCELED; return -1;
}
static void expect_offsets(uint64_t offset)
{
    const char *names[] = {"ats_1", "ats_2", "ats_16"};
    for (unsigned i = 0; i < 3; ++i) {
        uint64_t actual; struct stat st;
        assert(!offset_read(fixture_dir, names[i], &actual) && actual == offset);
        assert(!fstatat(fixture_dir, names[i], &st, 0) && st.st_size == 8);
        assert((st.st_mode & 0777) == 0600 && st.st_uid == getuid());
    }
}
int test_poll(struct pollfd *fd, nfds_t count, int timeout)
{
    assert(timeout == 1000 && count == (scenario == 1 ? 0U : 1U));
    assert(count == 0 || (fd->fd == 9000 && fd->events == POLLIN));
    fd->revents = 0;
    if (scenario == 5) {
        if (phase++ == 0) {
            wall_ms += 60000; boot_ms += 60000; raw_seconds += 60; return 0;
        }
        assert(saved_logs == 1); expect_offsets(wall_ms - raw_seconds * 1000);
        errno = EIO; return -1;
    }
    if (scenario == 4) {
        switch (phase++) {
        case 0: /* A genuine backwards manual correction predating the build. */
            wall_ms = floor_ms - 86400000; boot_ms += 1000;
            fd->revents = POLLIN; return 1;
        case 1:
            assert(saved_logs == 1); expect_offsets(wall_ms - raw_seconds * 1000);
            wall_ms += 60000; boot_ms += 60000; raw_seconds += 60; return 0;
        case 2: /* Periodic flush after suspend/elapsed time. */
            assert(saved_logs == 2); expect_offsets(wall_ms - raw_seconds * 1000);
            errno = EIO; return -1;
        default: abort();
        }
    }
    switch (phase++) {
    case 0: /* Stale restored time ticks: no startup/restore save. */
        expect_offsets(stale_offset); assert(saved_logs == 0);
        wall_ms += 1000; boot_ms += 1000; return 0;
    case 1: /* Framework sets its build/filesystem floor. */
        expect_offsets(stale_offset); assert(saved_logs == 0);
        wall_ms = floor_ms; boot_ms += 1000;
        if (count && scenario != 3) { fd->revents = POLLIN; return 1; }
        return 0;
    case 2: /* Time ticking or suspend after the floor is not a correction. */
        expect_offsets(stale_offset); assert(saved_logs == 0 && ignored_logs == 1);
        wall_ms += 3600000; boot_ms += 3600000; return 0;
    case 3: /* Later network/manual set must replace stale offsets. */
        expect_offsets(stale_offset); assert(saved_logs == 0);
        wall_ms = network_ms; boot_ms += 1000;
        if (count && scenario != 3) { fd->revents = POLLIN; return 1; }
        return 0;
    case 4:
        expect_offsets(network_ms - raw_seconds * 1000);
        assert(saved_logs == 1 && ready_logs == 1);
        errno = EIO; return -1; /* End the production watch loop in this test. */
    default: abort();
    }
}
int test_settime(clockid_t clock, const struct timespec *ts)
{
    assert(clock == CLOCK_REALTIME); clock_sets++;
    wall_ms = (uint64_t)ts->tv_sec * 1000 + (uint64_t)ts->tv_nsec / 1000000;
    return 0;
}
int test_gettime(clockid_t clock, struct timespec *ts)
{
    assert(clock == CLOCK_REALTIME || clock == CLOCK_BOOTTIME);
    uint64_t value = clock == CLOCK_REALTIME ? wall_ms : boot_ms;
    ts->tv_sec = (time_t)(value / 1000); ts->tv_nsec = (long)(value % 1000) * 1000000;
    return 0;
}
int test_ioctl(int fd, unsigned long request, ...)
{
    assert(fd >= 0 && request == RTC_RD_TIME); /* Reject all RTC writes. */
    va_list ap; va_start(ap, request); struct rtc_time *rtc = va_arg(ap, struct rtc_time *); va_end(ap);
    time_t sec = (time_t)raw_seconds; struct tm tm; assert(gmtime_r(&sec, &tm));
    *rtc = (struct rtc_time){.tm_sec = tm.tm_sec, .tm_min = tm.tm_min, .tm_hour = tm.tm_hour,
        .tm_mday = tm.tm_mday, .tm_mon = tm.tm_mon, .tm_year = tm.tm_year};
    return 0;
}
int main(int argc, char **argv)
{
    assert(argc == 2);
    unsigned char vector[8], expected[8] = {8,7,6,5,4,3,2,1};
    ats_encode(UINT64_C(0x0102030405060708), vector);
    assert(!memcmp(vector, expected, sizeof(vector)));
    assert(ats_decode(expected) == UINT64_C(0x0102030405060708));
    assert(snprintf(test_directory, sizeof(test_directory), "%s/time", argv[1]) > 0);
    assert(snprintf(test_rtc, sizeof(test_rtc), "%s/rtc", argv[1]) > 0);
    assert(snprintf(test_system, sizeof(test_system), "%s/system", argv[1]) > 0);
    assert(!mkdir(test_directory, 0700) && !mkdir(test_system, 0755));
    struct timespec times[2] = {{.tv_sec = (time_t)(floor_ms / 1000)}, {.tv_sec = (time_t)(floor_ms / 1000)}};
    assert(!utimensat(AT_FDCWD, test_system, times, 0));
    assert(build_floor("1780460141") == floor_ms); /* /system newer than Build.TIME. */
    assert(build_floor("1794000000") == UINT64_C(1794000000000));
    int rtc = open(test_rtc, O_WRONLY | O_CREAT | O_EXCL, 0600); assert(rtc >= 0); close(rtc);
    fixture_dir = open(test_directory, O_RDONLY | O_DIRECTORY); assert(fixture_dir >= 0);
    uint64_t offset = floor_ms - raw_seconds * 1000;
    assert(!offset_write(fixture_dir, "ats_2", offset)); assert(!restore(fixture_dir));
    assert(clock_sets == 1 && wall_ms == floor_ms);
    assert(!offset_write(fixture_dir, "ats_1", offset + 123));
    int fd = openat(fixture_dir, "ats_2", O_WRONLY | O_APPEND); assert(fd >= 0);
    assert(write(fd, "x", 1) == 1); close(fd);
    assert(!restore(fixture_dir) && wall_ms == floor_ms + 123);
    assert(!unlinkat(fixture_dir, "ats_2", 0) && !unlinkat(fixture_dir, "ats_1", 0));
    int sets = clock_sets;
    assert(!restore(fixture_dir) && clock_sets == sets);
    assert(!offset_write(fixture_dir, "ats_2", UINT64_MAX));
    assert(!restore(fixture_dir) && clock_sets == sets);
    wall_ms = network_ms; assert(!save(fixture_dir, "test", 0));
    expect_offsets(network_ms - raw_seconds * 1000);
    assert(!symlinkat("ats_2", fixture_dir, "ats.new"));
    assert(save(fixture_dir, "test", 0) == -1);
    expect_offsets(network_ms - raw_seconds * 1000);
    assert(!unlinkat(fixture_dir, "ats.new", 0));
    puts("PASS format, corrupt/fresh fallback, atomic save failure preserves offsets");
    for (scenario = 0; scenario < 4; ++scenario) {
        stale_offset = floor_ms - 54 * UINT64_C(86400000) - raw_seconds * 1000;
        const char *names[] = {"ats_1", "ats_2", "ats_16"};
        for (unsigned i = 0; i < 3; ++i) assert(!offset_write(fixture_dir, names[i], stale_offset));
        wall_ms = 0; assert(!restore(fixture_dir));
        assert(wall_ms == raw_seconds * 1000 + stale_offset);
        phase = timer_arms = saved_logs = ignored_logs = ready_logs = error_logs = 0;
        boot_ms = 20000;
        char *args[] = {"test", "--watch", "1780460141", NULL};
        assert(a9_time_main(3, args) == 1 && phase == 5);
        assert(ignored_logs == 1 && saved_logs == 1);
        assert(scenario != 1 || error_logs >= 1);
        raw_seconds += 3600;
        assert(!restore(fixture_dir) && wall_ms == network_ms + 3600000);
        struct stat st; assert(!stat(test_rtc, &st) && st.st_size == 0);
        printf("PASS stale -> restore -> floor/suspend ignored -> network saves three ATS -> offline restore, scenario=%d\n", scenario);
    }
    scenario = 4; phase = timer_arms = saved_logs = ignored_logs = ready_logs = error_logs = 0;
    wall_ms = floor_ms; boot_ms = 20000;
    assert(watch(fixture_dir, floor_ms) == 1 && phase == 3 && saved_logs == 2);
    /* Shutdown flush catches a correction immediately before reboot, without
     * waiting for the observer's next sample. Stale staging file is removed. */
    wall_ms += 12345;
    fd = openat(fixture_dir, "ats.new", O_WRONLY | O_CREAT | O_EXCL, 0600);
    assert(fd >= 0); close(fd);
    char *save_args[] = {"test", "--save", "1780460141", NULL};
    assert(!a9_time_main(3, save_args));
    expect_offsets(wall_ms - raw_seconds * 1000);
    raw_seconds += 120;
    uint64_t before = wall_ms;
    assert(!restore(fixture_dir) && wall_ms == before + 120000);
    puts("PASS backwards manual correction, periodic flush, shutdown flush with stale staging, offline reboot elapsed RTC");
    /* No manual/network suggestion: neither raw RTC nor build fallback may
     * replace the last trusted ATS, even at shutdown. */
    uint64_t retained; assert(!offset_read(fixture_dir, "ats_2", &retained));
    wall_ms = raw_seconds * 1000;
    assert(!a9_time_main(3, save_args)); expect_offsets(retained);
    wall_ms = floor_ms + boot_ms - 1000;
    assert(!a9_time_main(3, save_args)); expect_offsets(retained);
    puts("PASS shutdown skips raw RTC and ticking build fallback");
    scenario = 5; phase = timer_arms = saved_logs = ignored_logs = ready_logs = error_logs = 0;
    assert(!unlinkat(fixture_dir, "ats_2", 0)); /* ATS_TOD restore fallback. */
    wall_ms = 0; assert(!restore(fixture_dir));
    assert(watch(fixture_dir, floor_ms) == 1 && phase == 2 && saved_logs == 1);
    puts("PASS matching ATS_TOD restored at watcher startup gets periodic refresh");
    close(fixture_dir);
    return 0;
}
