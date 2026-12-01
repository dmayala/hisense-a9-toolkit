/* Fixed-path durable initializer journal. No key, block-device or RPMB I/O. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#ifndef A9_METADATA
#define A9_METADATA "/metadata"
#endif
static const char protocol[] = "physical-vold-encryptFstab-once-v1\n";

static int write_marker(int dir, const char *name) {
    int fd = openat(dir, name, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (fd < 0) return -1;
    int ok = write(fd, protocol, sizeof(protocol)-1) == (ssize_t)sizeof(protocol)-1 &&
             fsync(fd) == 0;
    if (close(fd)) ok = 0;
    return ok ? 0 : -1;
}

int main(int argc, char **argv) {
    if (argc != 2 || (strcmp(argv[1], "start") && strcmp(argv[1], "complete"))) return 2;
    int parent = open(A9_METADATA, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (parent < 0) goto fail;
    if (!strcmp(argv[1], "start") && mkdirat(parent, "a9-los24-initialize", 0700)) goto fail;
    int dir = openat(parent, "a9-los24-initialize", O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (dir < 0) goto fail;
    if (!strcmp(argv[1], "complete")) {
        int fd = openat(dir, "started", O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
        char buf[sizeof(protocol)];
        struct stat st;
        if (fd < 0 || fstat(fd, &st) || !S_ISREG(st.st_mode) || st.st_nlink != 1 ||
            st.st_size != (off_t)sizeof(protocol)-1 ||
            read(fd, buf, sizeof(buf)) != (ssize_t)sizeof(protocol)-1 ||
            memcmp(buf, protocol, sizeof(protocol)-1)) goto fail;
        if (close(fd)) goto fail;
    }
    if (write_marker(dir, !strcmp(argv[1], "start") ? "started" : "complete") ||
        fsync(dir) || fsync(parent)) goto fail;
    if (close(dir) || close(parent)) goto fail;
    return 0;
fail:
    /* Never unlink a partial claim: its existence requires owner reconciliation. */
    fputs("a9-initialize-marker: refused or journal I/O failed\n", stderr);
    return 1;
}
