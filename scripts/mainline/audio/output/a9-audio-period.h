// SPDX-License-Identifier: GPL-2.0-only
#ifndef A9_AUDIO_PERIOD_H
#define A9_AUDIO_PERIOD_H
/* tinyalsav2's arm64 pcm_config ABI (verified against this donor's pcm_open).
 * Keep this private view separate from the opaque public declaration.
 */
struct a9_pcm_config {
    unsigned channels, rate, period_size, period_count;
    int format;
    unsigned padding;
    unsigned long start_threshold, stop_threshold, silence_threshold, silence_size, avail_min;
};
_Static_assert(sizeof(struct a9_pcm_config) == 64, "donor pcm_config ABI");
static int a9_fast_pcm_config(int playback, const void *original, struct a9_pcm_config *fast) {
    if (!playback || !original) return 0;
    memcpy(fast, original, sizeof(*fast));
    /* The FAST HAL's 480-frame FMQ gives libalsautils 120 x 4 by default.
     * Q6ASM rounds each period to 480. Request 480 x 2 explicitly, retaining
     * the negotiated-config tinyalsa fix and all existing routing behavior.
     * Leave larger ordinary streams, capture and other formats untouched.
     */
    if (fast->channels != 2 || fast->rate != 48000 || fast->format != 0 ||
        fast->period_size != 120 || fast->period_count != 4) return 0;
    fast->period_size = 480;
    fast->period_count = 2;
    fast->start_threshold = fast->stop_threshold = 0;
    fast->silence_threshold = fast->silence_size = fast->avail_min = 0;
    return 1;
}
/* Pinned libalsautilsv2 alsa_device_profile ABI: direction +0x08,
 * default_config +0x98, min/max period +0xd8/+0xdc. No device I/O here. */
static int a9_fast_alsa_profile(void *profile, unsigned frames) {
    unsigned char *p = profile;
    unsigned direction;
    struct a9_pcm_config fast;
    if (!p || frames != 480) return 0;
    memcpy(&direction, p+8, 4);
    if (!a9_fast_pcm_config(direction == 0, p+0x98, &fast)) return 0;
    memcpy(p+0x98, &fast, sizeof(fast));
    memcpy(p+0xd8, &fast.period_size, 4);
    memcpy(p+0xdc, &fast.period_size, 4);
    return 1;
}
#endif
