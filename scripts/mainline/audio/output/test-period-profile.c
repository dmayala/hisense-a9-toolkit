// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "a9-audio-period.h"
extern int profile_fill_builtin_device_info(void *, const void *, unsigned);
extern unsigned proxy_get_latency(const void *);
int main(int argc, char **argv) {
    assert(argc==2);
    int patched=atoi(argv[1]);
    uint64_t profile[64]={0}, proxy[32]={0};
    struct a9_pcm_config request={.channels=2,.rate=48000,.format=0}, got;
    assert(profile_fill_builtin_device_info(profile, &request, 480));
    memcpy(&got, (char *)profile+0x98, sizeof(got));
    assert(got.period_size==(patched?480u:120u) && got.period_count==(patched?2u:4u));
    proxy[0]=(uintptr_t)profile;
    memcpy((char *)proxy+8, &got, sizeof(got));
    assert(proxy_get_latency(proxy)==(patched?20u:10u));
    /* Capture uses the unmodified donor geometry, even at the same burst. */
    unsigned direction=0x10000000u;
    memcpy((char *)profile+8, &direction, 4);
    assert(profile_fill_builtin_device_info(profile, &request, 480));
    memcpy(&got, (char *)profile+0x98, sizeof(got));
    assert(got.period_size==120 && got.period_count==4);
    printf("PASS real libalsautils + %s: playback geometry, cached latency and capture passthrough\n",
           patched?"production interposer":"negative control");
    return 0;
}
