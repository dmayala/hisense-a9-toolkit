/* SPDX-License-Identifier: Apache-2.0 */
#ifndef A9_ATS_H
#define A9_ATS_H
#include <stdint.h>

/* Qualcomm ATS files contain one little-endian uint64 offset in milliseconds.
 * PM6125's raw RTC is a running counter, not Unix wall time. */
static inline uint64_t ats_decode(const unsigned char b[8])
{
    uint64_t v = 0;
    for (unsigned i = 0; i < 8; ++i) v |= (uint64_t)b[i] << (8 * i);
    return v;
}
static inline void ats_encode(uint64_t v, unsigned char b[8])
{
    for (unsigned i = 0; i < 8; ++i) b[i] = (unsigned char)(v >> (8 * i));
}
static inline int ats_wall(uint64_t offset, uint64_t rtc_ms, uint64_t *wall)
{
    if (offset > UINT64_MAX - rtc_ms) return -1;
    *wall = offset + rtc_ms;
    /* Reject corrupt offsets rather than setting an unusable date. */
    return *wall >= UINT64_C(946684800000) &&
           *wall < UINT64_C(4102444800000) ? 0 : -1;
}
#endif
