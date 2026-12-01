#define _POSIX_C_SOURCE 200809L
/* Synthetic host RAM timing only; neither WC mappings nor phone CPU timing. */
#include "a9_eink_engine.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define SAMPLES 31
static double now_ms(void)
{
	struct timespec ts;
	assert(!clock_gettime(CLOCK_MONOTONIC, &ts));
	return ts.tv_sec * 1000.0 + ts.tv_nsec / 1000000.0;
}

static int order(const void *a, const void *b)
{
	double x = *(const double *)a, y = *(const double *)b;
	return (x > y) - (x < y);
}

static void result(const char *pattern, const char *stage, unsigned int mode,
		   size_t bytes, double *times)
{
	qsort(times, SAMPLES, sizeof(*times), order);
	printf("%s,%s,%u,%zu,%.6f,%.6f,%.6f\n", pattern, stage, mode, bytes,
	       times[0], times[SAMPLES / 2], times[29]);
}

int main(void)
{
	const size_t pitch = 832 * 4;
	uint8_t *src = malloc(pitch * A9E_FB_H), *scratch = malloc(a9e_fb_scratch_bytes());
	uint8_t *shadow = malloc(A9T_N);
	struct a9e_engine e = { .flag_6c7 = 1 };
	const uint32_t modes[] = { 0x201, 0x203, 0x206 };
	const int rects[][4] = { {0, 0, 824, 1648}, {0, 0, 824, 100}, {300, 700, 364, 764} };
	const char *names[] = { "full_bounce", "status_bounce", "tile64_bounce" };
	double times[SAMPLES];

	assert(src && scratch && shadow);
	e.grey = malloc(A9T_N); e.old = malloc(A9T_N); e.nlv = malloc(A9T_N);
	e.pairs = malloc(2 * A9T_N); e.work = malloc(sizeof(*e.work));
	e.cache = malloc(A9T_FRAME_BYTES);
	for (int k = 0; k < 5; k++) { e.arr[k] = malloc(2 * A9T_N); assert(e.arr[k]); }
	assert(e.grey && e.old && e.nlv && e.pairs && e.work && e.cache);
	a9e_setup(&e); /* No waveform frames: tables are not needed for prepare. */
	puts("pattern,stage,mode,source_bytes,min_ms,median_ms,p95_ms");
	for (int pattern = 0; pattern < 2; pattern++) {
		const char *label = pattern ? "gradient" : "ui";

		memset(src, 0xa5, pitch * A9E_FB_H);
		for (int y = 0; y < A9E_FB_H; y++)
			for (int x = 0; x < A9E_FB_W; x++) {
				uint8_t value = pattern ? (uint8_t)(x * 19 + y * 7) :
					(x % 31 < 3 && y % 37 < 17 ? 0 : 255);
				memset(src + y * pitch + x * 4, value, 3);
				src[y * pitch + x * 4 + 3] = 255;
			}
		for (int shape = 0; shape < 3; shape++) {
			const int *r = rects[shape];
			for (int n = -3; n < SAMPLES; n++) {
				struct a9e_rect changed = { 0 };
				/* Worst changed-shadow writes, reset outside the timed interval. */
				memset(shadow, 127, A9T_N);
				double begin = now_ms();
				a9e_fb_to_grey_bounce(shadow, src, pitch, A9E_FMT_RGBX,
						      r[0], r[1], r[2], r[3], &changed, scratch);
				if (n >= 0) times[n] = now_ms() - begin;
			}
			result(label, names[shape], 0, (size_t)(r[2]-r[0])*(r[3]-r[1])*4, times);
		}
		/* Full read once, then the actual full conditioning/diff/pack path.
		 * Includes the worker's existing shadow->engine copy in each sample. */
		a9e_fb_to_grey_bounce(shadow, src, pitch, A9E_FMT_RGBX,
				      0, 0, A9E_FB_W, A9E_FB_H, NULL, scratch);
		for (size_t mode = 0; mode < sizeof(modes)/sizeof(modes[0]); mode++) {
			for (int n = -3; n < SAMPLES; n++) {
				struct a9e_rect full = a9e_rect_full();
				memset(e.old, 15, A9T_N);
				e.have_pre = 1; e.pre_mode = modes[mode]; e.inc_enable = 0;
				double begin = now_ms();
				memcpy(e.grey, shadow, A9T_N);
				assert(!a9e_prepare(&e, modes[mode], 0, &full, 0));
				if (n >= 0) times[n] = now_ms() - begin;
				assert(!e.last_inc && !e.mask);
			}
			result(label, "full_prepare_plus_shadow_copy", modes[mode], A9T_N, times);
		}
	}
	free(src); free(scratch); free(shadow);
	free(e.grey); free(e.old); free(e.nlv); free(e.pairs); free(e.work); free(e.cache);
	for (int k = 0; k < 5; k++) free(e.arr[k]);
	return 0;
}
