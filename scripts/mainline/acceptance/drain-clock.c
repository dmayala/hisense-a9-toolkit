// SPDX-License-Identifier: GPL-2.0-only
/* Read-only clock pair: BOOTTIME includes suspend, MONOTONIC excludes it. */
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/timerfd.h>
#include <time.h>
#include <unistd.h>
static int64_t ns(struct timespec t) { return (int64_t)t.tv_sec * 1000000000 + t.tv_nsec; }
int main(int argc, char **argv)
{
    if (argc > 1) {
        struct itimerspec alarm = {0};
        uint64_t fired;
        int check = argc == 2 && !strcmp(argv[1], "--alarm-check");
        if (!check && (argc != 3 || strcmp(argv[1], "--wait-until"))) return 2;
        if (!check) {
            char *end;
            long seconds = strtol(argv[2], &end, 10);
            if (!*argv[2] || *end || seconds <= 0 || seconds > 21600) return 2;
            alarm.it_value.tv_sec = seconds;
        }
        /* A normal sleep cannot wake a suspended phone to take a sample.
         * No fallback to an awake-only clock if alarm permission is missing. */
        int fd = timerfd_create(CLOCK_BOOTTIME_ALARM, TFD_CLOEXEC);
        if (fd < 0) return 1;
        int rc = timerfd_settime(fd, TFD_TIMER_ABSTIME, &alarm, NULL);
        if (!rc && !check && read(fd, &fired, sizeof(fired)) != sizeof(fired)) rc = -1;
        close(fd);
        return rc ? 1 : 0;
    }
    struct timespec a, b, c;
    if (clock_gettime(CLOCK_MONOTONIC, &a) || clock_gettime(CLOCK_BOOTTIME, &b) ||
        clock_gettime(CLOCK_MONOTONIC, &c)) return 1;
    printf("DRAIN_CLOCK %" PRId64 " %" PRId64 " %" PRId64 "\n",
           ns(b), ns(a) + (ns(c)-ns(a))/2, ns(c)-ns(a));
    return 0;
}
