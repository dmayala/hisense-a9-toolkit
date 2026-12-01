/* SPDX-License-Identifier: GPL-2.0-only */
/* FITI FP9929A E Ink PMIC: state for the E Ink display driver (Hisense A9). */
#ifndef __LINUX_REGULATOR_FP9929A_H
#define __LINUX_REGULATOR_FP9929A_H

#include <linux/types.h>

struct device_node;

/* Passive shutdown samples, monotonic completion time and logical PG/-errno. */
struct fp9929a_pg_point {
	s64 at_us;
	int pg_raw;
};

/* Normal ordered power-down only; emergency/bypass paths do not advance seq. */
struct fp9929a_pd_trace {
	u64 seq;
	struct fp9929a_pg_point entry;
	struct fp9929a_pg_point vcom_low;
	struct fp9929a_pg_point pwrup_low;
};

struct fp9929a_status {
	bool on;		/* rails up (power-up sequence completed) */
	bool forced_off;	/* max_on_ms fault latched: power-up returns -EIO */
	bool emergency;		/* fp9929a_emergency_off() latched: power-up -EIO
				 * until 1 is written to fp9929a.clear_fault */
	bool pg_valid;		/* a PG line is wired */
	bool pg_good;		/* PG logical 1 (DT active-high): rails settled good;
				 * docs/mainline-fp9929a-pg.md */
	int pg_raw;		/* the one gpiod read pg_good came from: 1, 0 or
				 * -errno; -ENOENT when no PG line is wired */
	s64 pg_at_us;		/* monotonic completion time of that same read */
	struct fp9929a_pd_trace pdtrace;
	bool energized;		/* PWRUP may be high (set before it is raised) */
	bool temp_valid;	/* a TMST sample exists */
	int temp_c;		/* TMST byte from the last power-up, unsigned deg C */
};

#if IS_REACHABLE(CONFIG_REGULATOR_FP9929A)
/* 0, or -EPROBE_DEFER while the chip's driver is not bound. Never does I2C. */
int fp9929a_get_status(struct device_node *np, struct fp9929a_status *st);
/*
 * Drop the rails now (VCOM-EN at once, PWRUP 50 ms later) and latch a fault.
 * Any context, including hardirq/hrtimer: no lock, no sleep.
 */
void fp9929a_emergency_off(const char *why);
/* Same emergency shutdown; a hard latch always dominates this reason. */
void fp9929a_starvation_off(const char *why);
/* Clears ONLY reason=starvation, never max_on/hard emergency; no power-up. */
int fp9929a_recover_starvation(struct device_node *np);
/* Process context: renew the active max_on_ms interval after physical output.
 * Off: 0/no-op; due/expired: -ETIMEDOUT; gate/emergency: -EPERM;
 * unbound or wrong node: -ENODEV. Never powers up or clears a fault.
 */
int fp9929a_watchdog_kick(struct device_node *np);
/* Clear ONLY a completed watchdog latch after orderly consumer shutdown.
 * 0 only if cleared; -EAGAIN if none; -EBUSY if on/energized;
 * -EPERM if emergency/busy/pins not confirmed low; -ENODEV if unbound.
 * No gate, generation, emergency, pin or discharge-interval changes.
 */
int fp9929a_watchdog_recover(struct device_node *np);
/* Consumer joined renderer, DPMS-off completed: clear all transient faults
 * only with rails/pins off and no power-up/emergency work in flight.
 * Never changes permission gates or min_off_ms; 0 success, -EBUSY retry.
 */
int fp9929a_recover(struct device_node *np);
/*
 * Read-only: VCOM_SETTING (reg 0x02) now, and the code this driver programs.
 * -EAGAIN when the rails are off, -EPROBE_DEFER while unbound. Never writes;
 * one I2C read, no retry; serialised with power-up/down by the chip's lock.
 */
int fp9929a_read_vcom(struct device_node *np, u8 *now, u8 *programmed);
#else
static inline int fp9929a_get_status(struct device_node *np, struct fp9929a_status *st)
{
	return -ENODEV;
}

static inline void fp9929a_emergency_off(const char *why)
{
}

static inline void fp9929a_starvation_off(const char *why) {}
static inline int fp9929a_recover_starvation(struct device_node *np) { return -ENODEV; }

static inline int fp9929a_watchdog_kick(struct device_node *np) { return -ENODEV; }
static inline int fp9929a_watchdog_recover(struct device_node *np) { return -ENODEV; }
static inline int fp9929a_recover(struct device_node *np) { return -ENODEV; }

static inline int fp9929a_read_vcom(struct device_node *np, u8 *now, u8 *programmed)
{
	return -ENODEV;
}
#endif

#endif
