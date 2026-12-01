// SPDX-License-Identifier: Apache-2.0
// Translate mainline UDC sysfs notifications to Android's legacy state ABI.
// This process never opens configfs for writing or changes USB functions.
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/system_properties.h>
#include <unistd.h>

enum state { UNKNOWN, DISCONNECTED, CONNECTED, CONFIGURED, SUSPENDED };
struct observer {
    enum state sent;
    uint64_t generation;
    bool have_generation;
    bool pending_reset;
};
typedef int (*emit_fn)(const char *, void *);

static int emit(struct observer *o, enum state next, const char *message,
                emit_fn writer, void *context) {
    if (writer(message, context) < 0) return -1;
    o->sent = next;
    return 0;
}

static int observe(struct observer *o, enum state current, bool notified,
                   uint64_t generation, emit_fn writer, void *context) {
    if (current == UNKNOWN) return 0;  // Failed/unknown reads are not disconnects.
    if (current == CONFIGURED) {
        // A reset and reconfiguration may complete before userspace reads state.
        // An actual notification still marks a new configuration, even when
        // the latest sysfs text is unchanged. Publish the CONNECTED boundary
        // first so UsbDeviceManager broadcasts configured=false then true.
        // Include suspended: a resume and reset may coalesce into the same
        // notification. A running MtpService treats the new start as a no-op.
        if (notified && (o->sent == CONFIGURED || o->sent == SUSPENDED))
            o->pending_reset = true;
        if (o->pending_reset || o->sent == UNKNOWN || o->sent == DISCONNECTED) {
            if (emit(o, CONNECTED, "CONNECTED", writer, context) < 0) return -1;
            o->pending_reset = false;
        }
        bool refresh = !o->have_generation || o->generation != generation;
        if (o->sent != CONFIGURED || refresh) {
            if (emit(o, CONFIGURED, refresh ? "CONFIGURED_REFRESH" : "CONFIGURED",
                     writer, context) < 0) return -1;
            o->generation = generation;
            o->have_generation = true;
        }
        return 0;
    }
    o->pending_reset = false;
    if (current == o->sent) return 0;
    const char *message = current == DISCONNECTED ? "DISCONNECTED" :
                          current == SUSPENDED ? "SUSPENDED" : "CONNECTED";
    return emit(o, current, message, writer, context);
}

#ifndef UDC_STATE_TEST
static int read_text(int fd, char *text, size_t size) {
    ssize_t count;
    if (lseek(fd, 0, SEEK_SET) < 0) return -1;
    do { count = read(fd, text, size - 1); } while (count < 0 && errno == EINTR);
    if (count < 0) return -1;
    text[count] = 0;
    text[strcspn(text, "\r\n")] = 0;
    return 0;
}

static enum state parse(const char *text) {
    if (!strcmp(text, "configured")) return CONFIGURED;
    if (!strcmp(text, "not attached")) return DISCONNECTED;
    if (!strcmp(text, "suspended")) return SUSPENDED;
    if (!strcmp(text, "attached") || !strcmp(text, "powered") ||
        !strcmp(text, "default") || !strcmp(text, "addressed")) return CONNECTED;
    return UNKNOWN;
}

static uint64_t hash(uint64_t value, const char *text) {
    do { value = (value ^ (unsigned char)*text) * UINT64_C(1099511628211); } while (*text++);
    return value;
}

static uint64_t generation(void) {
    static const char *props[] = {"sys.usb.config", "sys.usb.ffs.ready"};
    static const char *files[] = {"/config/usb_gadget/g1/UDC",
        "/config/usb_gadget/g1/configs/b.1/strings/0x409/configuration"};
    char text[256];
    uint64_t value = UINT64_C(14695981039346656037);
    for (size_t i = 0; i < sizeof(props)/sizeof(*props); ++i) {
        __system_property_get(props[i], text);
        value = hash(value, text);
    }
    for (size_t i = 0; i < sizeof(files)/sizeof(*files); ++i) {
        text[0] = 0;
        int fd = open(files[i], O_RDONLY | O_CLOEXEC);
        if (fd >= 0) { (void)read_text(fd, text, sizeof(text)); close(fd); }
        value = hash(value, text);
    }
    return value;
}

static int write_state(const char *message, void *unused) {
    (void)unused;
    int fd = open("/sys/class/android_usb/android0/state", O_WRONLY | O_CLOEXEC);
    if (fd < 0) return -1;  // The compatibility module can load after this service.
    ssize_t result;
    size_t count = strlen(message);
    do { result = write(fd, message, count); } while (result < 0 && errno == EINTR);
    close(fd);
    return result == (ssize_t)count ? 0 : -1;
}

int main(int argc, char **argv) {
    if (argc != 2 || !argv[1][0] || strchr(argv[1], '/') || strlen(argv[1]) > 100) return 2;
    char path[160];
    snprintf(path, sizeof(path), "/sys/class/udc/%s/state", argv[1]);
    struct observer observer = {0};
    for (;;) {
        int fd = open(path, O_RDONLY | O_CLOEXEC);
        if (fd < 0) { sleep(2); continue; }
        bool notified = false;
        for (;;) {
            char text[80];
            if (read_text(fd, text, sizeof(text)) < 0) break;
            (void)observe(&observer, parse(text), notified, generation(), write_state, NULL);
            // UDC core calls sysfs_notify(state) when gadget state changes.
            // Periodic timeouts preserve generation refresh and startup retry;
            // only POLLPRI/POLLERR can identify a same-state reconfiguration.
            struct pollfd pfd = {.fd = fd, .events = POLLPRI | POLLERR};
            int result;
            do { result = poll(&pfd, 1, 30000); } while (result < 0 && errno == EINTR);
            if (result < 0 || (pfd.revents & (POLLHUP | POLLNVAL))) break;
            notified = result > 0 && (pfd.revents & (POLLPRI | POLLERR));
        }
        close(fd);
        sleep(2);
    }
}
#endif
