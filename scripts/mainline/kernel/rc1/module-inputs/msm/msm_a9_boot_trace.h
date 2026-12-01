/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef MSM_A9_BOOT_TRACE_H
#define MSM_A9_BOOT_TRACE_H

#include <linux/of.h>
#include <linux/printk.h>

/* Fixed boot/probe phases only: no per-frame/IRQ tracing or hardware access.
 * printk timestamps delimit synchronous init/probe stalls on this board.
 * Keep this independent of global initcall_debug and dynamic debug. */
static inline void a9_msm_trace(const char *phase, long rc)
{
	if (of_machine_is_compatible("hisense,hlte556n"))
		pr_notice("A9_MSM_TRACE phase=%s rc=%ld\n", phase, rc);
}

#endif
