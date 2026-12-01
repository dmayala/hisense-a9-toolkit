/* SPDX-License-Identifier: Apache-2.0
 * Android main-buffer logdw datagrams, matching the existing diagnostics
 * transport. No liblog dependency, blocking retries, or device-log reads.
 */
#define _GNU_SOURCE
#include "time-log.h"
#include <errno.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

void a9_time_log(const char *format, ...)
{
    int saved_errno = errno;
    char text[256];
    va_list args; va_start(args, format);
    vsnprintf(text, sizeof(text), format, args); va_end(args);
    struct timespec now;
    struct sockaddr_un address = {.sun_family = AF_UNIX, .sun_path = "/dev/socket/logdw"};
    int fd = socket(AF_UNIX, SOCK_DGRAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
    if (fd >= 0 && !clock_gettime(CLOCK_REALTIME, &now)) {
        struct __attribute__((packed)) { uint8_t id; uint16_t tid; uint32_t sec, nsec; }
            header = {0, (uint16_t)gettid(), (uint32_t)now.tv_sec, (uint32_t)now.tv_nsec};
        _Static_assert(sizeof(header) == 11, "Android logdw header");
        const uint8_t priority = 4;
        const char tag[] = "a9-time";
        struct iovec iov[] = {{&header, sizeof(header)}, {(void *)&priority, 1},
                             {(void *)tag, sizeof(tag)}, {text, strlen(text) + 1}};
        struct msghdr message = {.msg_name = &address, .msg_namelen = sizeof(address),
                                .msg_iov = iov, .msg_iovlen = 4};
        (void)sendmsg(fd, &message, MSG_DONTWAIT | MSG_NOSIGNAL);
    }
    if (fd >= 0) close(fd);
    errno = saved_errno;
}
