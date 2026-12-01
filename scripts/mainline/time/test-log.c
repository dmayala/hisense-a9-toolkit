/* Host-only packet test: all socket operations and clock reads are stubbed. */
#define _GNU_SOURCE
#include <assert.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>
int test_socket(int, int, int);
ssize_t test_sendmsg(int, const struct msghdr *, int);
int test_close(int);
int test_gettime(clockid_t, struct timespec *);
#define socket test_socket
#define sendmsg test_sendmsg
#define close test_close
#define clock_gettime test_gettime
#include "time-log.c"

static int sends, closes, fail;
int test_socket(int domain, int type, int protocol)
{
    assert(domain == AF_UNIX && type == (SOCK_DGRAM | SOCK_NONBLOCK | SOCK_CLOEXEC) && !protocol);
    return 9001;
}
int test_gettime(clockid_t clock, struct timespec *ts)
{
    assert(clock == CLOCK_REALTIME); *ts = (struct timespec){.tv_sec = 1700000000, .tv_nsec = 1234};
    return 0;
}
ssize_t test_sendmsg(int fd, const struct msghdr *msg, int flags)
{
    assert(fd == 9001 && flags == (MSG_DONTWAIT | MSG_NOSIGNAL));
    const struct sockaddr_un *address = msg->msg_name;
    assert(address->sun_family == AF_UNIX && !strcmp(address->sun_path, "/dev/socket/logdw"));
    assert(msg->msg_iovlen == 4 && msg->msg_iov[0].iov_len == 11);
    assert(*(uint8_t *)msg->msg_iov[0].iov_base == 0); /* main buffer */
    assert(*(uint8_t *)msg->msg_iov[1].iov_base == 4); /* INFO */
    assert(!strcmp(msg->msg_iov[2].iov_base, "a9-time"));
    assert(!strcmp(msg->msg_iov[3].iov_base, "saved offsets files=ats_1,ats_2,ats_16 reason=clock_set"));
    ssize_t total = 0;
    for (unsigned i = 0; i < 4; ++i) total += (ssize_t)msg->msg_iov[i].iov_len;
    sends++; errno = ENOENT;
    return fail ? -1 : total;
}
int test_close(int fd) { assert(fd == 9001); closes++; return 0; }
int main(void)
{
    for (fail = 0; fail < 2; ++fail) {
        errno = EACCES;
        a9_time_log("saved offsets files=ats_1,ats_2,ats_16 reason=%s", "clock_set");
        assert(errno == EACCES);
    }
    assert(sends == 2 && closes == 2);
    puts("PASS Android logdw main-buffer packet, a9-time tag, single write record, nonblocking failure/errno preservation");
    return 0;
}
