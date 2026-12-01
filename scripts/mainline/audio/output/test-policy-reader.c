// SPDX-License-Identifier: GPL-2.0-only
/* Invoke the pinned shipped HAL's XML reader, converter, and latency method.
 * The driver clears DF_1_PIE in a host-only copy so dlopen can load it.
 * main() is never called: no Binder registration or ALSA device access.
 * ABI offsets are pinned to the exact ELF and derived from its disassembly.
 */
#define _GNU_SOURCE
#include <assert.h>
#include <dlfcn.h>
#include <link.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static uintptr_t base;
static int found(struct dl_phdr_info *p, size_t n, void *arg) {
    (void)n; (void)arg;
    if (strstr(p->dlpi_name, "loadable-hal.so")) base=p->dlpi_addr;
    return 0;
}
/* AArch64 indirect-result convention for the reader's optional result. */
extern void call_sret(void *, void *, const char *);
extern void call_buffer(void *, void *, void *, unsigned, unsigned, unsigned *);
struct conversion_result { uint32_t padding, mask, direction, error_tag; };
int main(int argc, char **argv) {
    assert(argc==4);
    unsigned expected=(unsigned)atoi(argv[3]);
    assert(expected==0 || expected==6);
    void *lib=dlopen(argv[1], RTLD_NOW|RTLD_LOCAL);
    if (!lib) { puts(dlerror()); return 1; }
    dl_iterate_phdr(found, NULL); assert(base);
    unsigned char output[256] __attribute__((aligned(16)))={0};
    call_sret((void *)(base+0xeab70), output, argv[2]);
    assert(output[0x68]); /* optional root object is engaged */
    uintptr_t *wrappers=*(uintptr_t **)(output+0x18); assert(wrappers);
    uintptr_t *module=(uintptr_t *)wrappers[0]; assert(module);
    uintptr_t *mixes=*(uintptr_t **)((char *)module+0x38); assert(mixes);
    void *port=(void *)mixes[0]; assert(port);
    uintptr_t *flags=((void *(*)(void *))(base+0xf2550))(port);
    int *begin=(int *)flags[0], *end=(int *)flags[1];
    assert(end-begin==(expected?2:1));
    if (expected) assert(begin[0]==1 && begin[1]==2);
    else assert(begin[0]==-1);
    int role; memcpy(&role,(char *)port+0x48,4); assert(role==1);
    struct conversion_result converted=
        ((struct conversion_result (*)(const void *, int, int))(base+0xac340))(flags, role, 1);
    assert(converted.mask==expected && converted.direction==1 && !converted.error_tag);
    unsigned char config[160]={0}; config[0x88]=1;
    memcpy(config+0x80, &converted.mask, 4);
    memcpy(config+0x84, &converted.direction, 4);
    unsigned latency=((unsigned (*)(void *,const void *))(base+0x958e0))(NULL,config);
    assert(latency==(expected?10u:85u));
    unsigned char format[64]={1}; /* AudioFormatType::PCM */
    unsigned frames=0; void *status=NULL;
    call_buffer((void *)(base+0x5fdc0), &status, format, latency, 48000, &frames);
    int (*is_ok)(void *)=dlsym(lib,"AStatus_isOk");
    void (*destroy)(void *)=dlsym(lib,"AStatus_delete");
    assert(status && is_ok && destroy && is_ok(status)); destroy(status);
    assert(frames==(expected?480u:4096u));
    printf("PASS actual HAL XML+XInclude -> enum count %ld -> flags %#x -> latency %u ms -> %u frames\n",
           (long)(end-begin), converted.mask, latency, frames);
    return 0;
}
