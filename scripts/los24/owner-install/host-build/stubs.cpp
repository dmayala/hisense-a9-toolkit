// SPDX-License-Identifier: Apache-2.0
// Host/cross builds of a9-owner-lp without a full AOSP build: the few Android runtime symbols liblp
// and libbase reach for. Warnings and errors from liblp go to stderr; no property service exists.
#include <cstdio>
#include <cstdlib>
#include <cstdint>
#include <string>
#include <android-base/properties.h>
#include <android/log.h>
#include <sys/ioctl.h>
#include <linux/fs.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
namespace android { namespace base {
std::string GetProperty(const std::string&, const std::string& d) { return d; }
bool GetBoolProperty(const std::string&, bool d) { return d; }
}}
static void emit(const struct __android_log_message* m) {
    if (m && m->message && m->priority >= ANDROID_LOG_WARN) fprintf(stderr, "[liblp] %s\n", m->message);
}
extern "C" {
void __android_log_logd_logger(const struct __android_log_message* m) { emit(m); }
void __android_log_set_default_tag(const char*) {}
void __android_log_set_logger(__android_logger_function) {}
void __android_log_set_aborter(__android_aborter_function) {}
void __android_log_write_log_message(struct __android_log_message* m) { emit(m); }
int32_t __android_log_get_minimum_priority() { return ANDROID_LOG_WARN; }
int __android_log_is_loggable(int p, const char*, int m) { return p >= m; }
void __android_log_call_aborter(const char* s) { fprintf(stderr, "[liblp] abort: %s\n", s ? s : ""); abort(); }
int32_t __android_log_set_minimum_priority(int32_t p) { return p; }
uint64_t get_block_device_size(int fd) {   // ext4_utils
    struct stat st; if (fstat(fd, &st)) return 0;
    if (S_ISREG(st.st_mode)) return st.st_size;
    uint64_t s = 0; ioctl(fd, BLKGETSIZE64, &s); return s;
}
}
