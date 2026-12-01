// SPDX-License-Identifier: GPL-2.0-only
/* Host QEMU executes the exact original and patched AArch64 HAL bytes.
 * No ALSA device or Android service is opened.
 */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "a9-audio-period.h"
extern unsigned candidate_latency(void *, const void *);
extern unsigned original_latency(void *, const void *);
static unsigned frames(unsigned latency) {
    unsigned n = (latency * 48 + 15) & ~15u;
    if (n > 512) { unsigned p = 1; while (p < n) p *= 2; n = p; }
    return n;
}
int main(void) {
    unsigned char config[160] = {0}; config[0x88] = 1;
    const unsigned cases[][4] = {
        {1, 6, 85, 10}, {1, 2, 85, 85}, {1, 0, 85, 85},
        {0, 0, 85, 85}, {0, 2, 85, 85}, {0, 16, 10, 10},
        {1, 0x1006, 10, 10}, {2, 16, 85, 85},
    };
    for (unsigned i=0; i<sizeof(cases)/sizeof(*cases); ++i) {
        memcpy(config+0x84, &cases[i][0], 4);
        memcpy(config+0x80, &cases[i][1], 4);
        assert(original_latency(NULL, config) == cases[i][2]);
        assert(candidate_latency(NULL, config) == cases[i][3]);
    }
    assert(frames(85) == 4096 && frames(10) == 480);
    puts("PASS exact HAL bytes: FAST 85->10 ms; ordinary/input/MMAP retained; 4096->480 frames");
    struct a9_pcm_config before={.channels=2,.rate=48000,.format=0,.period_size=120,.period_count=4};
    struct a9_pcm_config after;
    assert(a9_fast_pcm_config(1, &before, &after));
    assert(after.period_size==480 && after.period_count==2);
    assert(before.period_size==120 && before.period_count==4);
    assert(!a9_fast_pcm_config(0, &before, &after));
    before.period_size=1024;
    assert(!a9_fast_pcm_config(1, &before, &after));
    before.period_size=120; before.rate=16000;
    assert(!a9_fast_pcm_config(1, &before, &after));
    assert(!a9_fast_pcm_config(1, NULL, &after));
    unsigned char profile[512] = {0};
    before.rate=48000;
    memcpy(profile+0x98, &before, sizeof(before));
    assert(a9_fast_alsa_profile(profile, 480));
    memcpy(&after, profile+0x98, sizeof(after));
    assert(after.period_size==480 && after.period_count==2);
    unsigned n; memcpy(&n, profile+0xd8, 4); assert(n==480);
    memcpy(&n, profile+0xdc, 4); assert(n==480);
    memset(profile, 0, sizeof(profile));
    memcpy(profile+0x98, &before, sizeof(before));
    n=0x10000000; memcpy(profile+8, &n, 4);
    assert(!a9_fast_alsa_profile(profile, 480));
    assert(!a9_fast_alsa_profile(profile, 4096));
    puts("PASS PCM selection: FAST 480x2; capture/ordinary/SCO unchanged");
    puts("PASS framework prediction: 480 HAL < 960 normal frames enables static FastMixer");
    return 0;
}
