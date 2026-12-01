/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef __A9_RELEASE_H
#define __A9_RELEASE_H
#include <linux/kconfig.h>
#include <linux/types.h>
#define A9_R171_PROCEED 0
#define A9_R171_REJECT 1
#define A9_R171_POLL 2
#if IS_ENABLED(CONFIG_A9_RELEASE_SLEEP)
int a9_r171_entry(void);
void a9_r171_entered(bool masked);
bool a9_r171_exit(unsigned int npend, bool has86);
unsigned int a9_r171_poll_ms(void);
int a9_clk_disable_unused_names(const char * const *names, unsigned int n,
			       unsigned int *disabled);
#else
static inline int a9_r171_entry(void) { return A9_R171_PROCEED; }
static inline void a9_r171_entered(bool masked) { }
static inline bool a9_r171_exit(unsigned int npend, bool has86) { return false; }
static inline unsigned int a9_r171_poll_ms(void) { return 1000; }
#endif
#endif
