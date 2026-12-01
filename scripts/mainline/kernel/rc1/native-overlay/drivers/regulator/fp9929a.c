// SPDX-License-Identifier: GPL-2.0-only
/*
 * FITI FP9929A E Ink power management IC (Hisense A9 / HLTE556N).
 *
 * The FP9929A generates the E Ink source/gate rails (VPOS/VNEG/VGH/VGL) and
 * VCOM. On the A9 the host controls it with two GPIOs and two I2C registers;
 * this driver reproduces the vendor kernel's sequence (4.19 fp9929a_active_mode
 * / fp9929a_sleep_mode, extracted in docs/mainline-plan.md section 2.2 of the
 * A9 work repo) and exposes it as ONE switchable regulator ("vpanel") for the
 * E Ink panel driver, plus a hwmon temperature input.
 *
 *   power-up:   PWRUP=1, 5 ms, I2C reg 0x02 = VCOM code, I2C read reg 0x00
 *               (temperature, deg C), 20 ms, VCOM-EN=1, then wait for PG
 *               (not in the vendor driver, see below)
 *   power-down: 1 ms, VCOM-EN=0, 50 ms, PWRUP=0
 *   VCOM code = 0x74 + trunc((mV - 2500) / 22), mV in [605, 5002), else 2650
 *
 * The vendor driver also toggles a GPIO field it never parses from the DT
 * (it ends up as global GPIO 0); that is a vendor bug and is deliberately left
 * out.
 *
 * SAFETY: a wrong sequence or VCOM may damage the panel (inferred, not
 * measured). Therefore:
 *  - power-up is REFUSED (-EPERM) unless fp9929a.allow_power_on=1 is given on
 *    the kernel command line or written to
 *    /sys/module/fp9929a/parameters/allow_power_on;
 *  - probe never talks I2C; it only takes the GPIOs and, if the bootloader left
 *    the rails up, runs the power-DOWN sequence above;
 *  - shutdown/remove always power down;
 *  - VCOM check: after the VCOM write, register 1 bit 0 (VCOM from the I2C DAC,
 *    reset default, never written) and the register 2 readback must match,
 *    else the power-up is refused (-EIO) with the ordered power-down;
 *  - minimum off time: fp9929a.min_off_ms (500..10000, default 1000) from the
 *    last completed power-down to the next energize (datasheet VGL discharge
 *    VLD >= 500 ms); an earlier power-up waits, checking the gate;
 *  - TMST (register 0) is a signed byte; range policy belongs to the consumer;
 *  - hard on-time limit: fp9929a.max_on_ms (1..600000, default 20000), counted
 *    from the moment PWRUP is first raised (so it also covers a power-up
 *    that stalls, e.g. in I2C). If the rails are still energized that long
 *    afterwards, the work below runs the stock power-down and records a
 *    recoverable fault: every power-up returns -EIO until the consumer completes a
 *    recovery, or 1 is written to
 *    /sys/module/fp9929a/parameters/clear_fault. If a power-up is still
 *    running (holding the lock), the work drops the pins itself under the
 *    gate lock and that power-up fails instead of raising VCOM-EN;
 *  - gate interlock: allow_power_on is re-checked under a module-wide gate
 *    lock immediately before PWRUP and again immediately before VCOM-EN are
 *    raised, and each pin is raised while that lock is held. A power-up that
 *    finds the gate closed runs the power-down and fails with -EPERM.
 *    Writing 0 to allow_power_on closes the gate under the same lock and then
 *    waits (up to 2 s) until no power-up is in flight; the write fails with
 *    -EBUSY (gate still closed) if one is. So once "echo 0 >
 *    allow_power_on" has returned success, no power-up is in flight and none
 *    can raise either pin afterwards. Rails that were already fully on stay
 *    on: closing the gate is not a power-down;
 *  - panic: the notifier drives VCOM-EN low, waits 50 ms and drives PWRUP low
 *    unconditionally, also in the middle of a power-up.
 *  - emergency off: fp9929a_emergency_off() (exported; any context, also
 *    hardirq/hrtimer: no lock, no sleep) records an
 *    emergency fault, drives VCOM-EN low at once and queues a highpri work
 *    that 50 ms later, under the gate lock but without fp->lock (the caller
 *    may be the one stuck holding it), drops VCOM-EN again and PWRUP. While
 *    latched every power-up fails with -EIO, at entry and at every gate
 *    check; off-only consumer recovery or clear_fault clears it (-EBUSY while the drop
 *    is still pending). For the a9_eink frame-progress interlock.
 *  - power-good: sampled for logging only, as stock active_mode does.
 *    Low, absent or unreadable PG never affects power-up, refresh or retry.
 *    Explicit gate/emergency checks still bracket the control sequence.
 *
 * Modelled on drivers/regulator/fp9931.c (Andreas Kemnade), which drives the
 * related FP9931 with a different register map.
 */

#include <linux/atomic.h>
#include <linux/bits.h>
#include <linux/delay.h>
#include <linux/devm-helpers.h>
#include <linux/gpio/consumer.h>
#include <linux/hwmon.h>
#include <linux/i2c.h>
#include <linux/ktime.h>
#include <linux/minmax.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/notifier.h>
#include <linux/of.h>
#include <linux/panic_notifier.h>
#include <linux/regulator/driver.h>
#include <linux/regulator/fp9929a.h>
#include <linux/regulator/of_regulator.h>
#include <linux/string.h>
#include <linux/wait_bit.h>
#include <linux/workqueue.h>

#define FP9929A_REG_TMST	0x00	/* temperature, SIGNED deg C (datasheet: 0xf6 = -10) */
#define FP9929A_REG_FUNC	0x01	/* FUNC_ADJUST; bit 0 = 1: VCOM from the I2C DAC (reset 1) */
#define FP9929A_FUNC_VCOM_I2C	BIT(0)
#define FP9929A_REG_VCOM	0x02	/* VCOM code */

#define FP9929A_VCOM_DEFAULT_MV	2650
#define FP9929A_VCOM_MIN_MV	605
#define FP9929A_VCOM_MAX_MV	5002	/* exclusive, as in the vendor driver */
#define FP9929A_I2C_TRIES	5

/*
 * Gate interlock (see the SAFETY notes above). fp9929a_gate_lock is taken
 * inside fp->lock, never the other way round, and nothing sleeps for long
 * while holding it (a GPIO write, or the max_on work's 50 ms power-down).
 */
static DEFINE_MUTEX(fp9929a_gate_lock);
static bool allow_power_on;
/* power-ups between entry and return; allow_power_on=0 waits for 0 */
static atomic_t fp9929a_inflight = ATOMIC_INIT(0);

#define FP9929A_QUIESCE_MS	2000

static int fp9929a_allow_set(const char *val, const struct kernel_param *kp)
{
	bool allow;
	long left;
	int ret;

	/* a bare "fp9929a.allow_power_on" on the command line means 1 */
	ret = kstrtobool(val ? val : "1", &allow);
	if (ret)
		return ret;

	mutex_lock(&fp9929a_gate_lock);
	WRITE_ONCE(allow_power_on, allow);
	mutex_unlock(&fp9929a_gate_lock);
	if (allow)
		return 0;

	/*
	 * Gate closed: from here no power-up can raise a pin. Wait until the
	 * ones already running have powered down and returned.
	 */
	left = wait_var_event_timeout(&fp9929a_inflight,
				      !atomic_read(&fp9929a_inflight),
				      msecs_to_jiffies(FP9929A_QUIESCE_MS));
	if (!left) {
		pr_err("fp9929a: allow_power_on=0: gate closed, but a power-up is still in flight after %d ms\n",
		       FP9929A_QUIESCE_MS);
		return -EBUSY;
	}
	return 0;
}

static const struct kernel_param_ops fp9929a_allow_ops = {
	.flags = KERNEL_PARAM_OPS_FL_NOARG,
	.set = fp9929a_allow_set,
	.get = param_get_bool,
};
module_param_cb(allow_power_on, &fp9929a_allow_ops, &allow_power_on, 0644);
MODULE_PARM_DESC(allow_power_on,
		 "Allow the E Ink high-voltage rails to be switched on (default: no). Writing 0 returns once no power-up is in flight (-EBUSY after 2 s)");


/*
 * max_on_ms: the per-power-up HV inactivity limit, armed before PWRUP.
 * Physical output may renew it via fp9929a_watchdog_kick(); without kicks
 * the original per-power-up deadline applies.
 * 1..FP9929A_MAX_ON_CEIL ms; 0 (no limit) and larger values are refused, and
 * so is any change while the rails are energized: a new value only ever
 * applies to the NEXT power-up. The accepted ceiling is ten minutes; the
 * default remains twenty seconds. Setter below (needs struct fp9929a).
 */
#define FP9929A_MAX_ON_CEIL	600000
static unsigned int max_on_ms = 20000;

/* bumped by every write of 1 to clear_fault; a latch older than it is void */
static atomic_t fp9929a_clear_gen = ATOMIC_INIT(0);

/*
 * Emergency latch (fp9929a_emergency_off): set from any context, cleared only
 * by clear_fault. fp9929a_emerg_busy: the delayed PWRUP drop is not done yet;
 * clear_fault refuses meanwhile, so the latch can never be cleared while a
 * power-up could still race the work that completes the drop.
 */
static atomic_t fp9929a_emerg = ATOMIC_INIT(0);
static atomic_t fp9929a_emerg_busy = ATOMIC_INIT(0);

static int fp9929a_clear_fault_set(const char *val, const struct kernel_param *kp)
{
	bool clear;
	int ret;

	ret = kstrtobool(val, &clear);
	if (ret)
		return ret;
	if (!clear)
		return 0;
	if (atomic_read(&fp9929a_emerg_busy)) {
		pr_err("fp9929a: clear_fault: emergency power-down still in progress\n");
		return -EBUSY;
	}
	atomic_inc(&fp9929a_clear_gen);
	if (atomic_xchg(&fp9929a_emerg, 0))
		pr_info("fp9929a: emergency fault cleared (clear_fault)\n");
	return 0;
}

static const struct kernel_param_ops fp9929a_clear_fault_ops = {
	.set = fp9929a_clear_fault_set,
};
module_param_cb(clear_fault, &fp9929a_clear_fault_ops, NULL, 0200);
MODULE_PARM_DESC(clear_fault,
		 "Write 1 to clear a latched max_on_ms or emergency-off fault (write-only)");

struct fp9929a {
	struct device *dev;
	struct i2c_client *client;
	struct gpio_desc *pwrup;
	struct gpio_desc *vcom_en;
	struct gpio_desc *pg;		/* optional, input */
	struct mutex lock;
	unsigned int vcom_mv;
	u8 vcom_code;
	const char *vcom_src;	/* "cmdline", "dt" or "default" */
	bool on;		/* power-up sequence completed */
	bool energized;		/* PWRUP may be high: set before it is raised */
	bool expired;		/* max_on work dropped the pins mid power-up */
	unsigned long deadline;	/* jiffies: max_on_ms limit of this power-up */
	bool forced_off;	/* max_on_ms fault latched */
	int forced_gen;		/* fp9929a_clear_gen when it latched */
	unsigned int max_on_ms;	/* limit armed by the current power-up */
	bool off_valid;		/* off_at holds a power-down done by this driver */
	ktime_t off_at;		/* when PWRUP last went low (power-down completed) */
	struct delayed_work max_on_work;
	struct delayed_work emerg_work;	/* fp9929a_emergency_off: PWRUP 50 ms later */
	ktime_t emerg_at;	/* when fp9929a_emergency_off last dropped VCOM-EN */
	ktime_t vcom_on_at;	/* when VCOM-EN was last raised (under the gate lock) */
	struct notifier_block panic_nb;
	bool have_temp;
	int temp_c;
	struct fp9929a_pd_trace pdtrace;	/* protected by lock; normal shutdown only */
};

/* the one FP9929A of the A9: lets the max_on_ms setter see "energized" */
static struct fp9929a *fp9929a_inst;

static void fp9929a_forget_inst(void *data)
{
	mutex_lock(&fp9929a_gate_lock);
	if (READ_ONCE(fp9929a_inst) == data)
		WRITE_ONCE(fp9929a_inst, NULL);
	mutex_unlock(&fp9929a_gate_lock);
}

static int fp9929a_max_on_set(const char *val, const struct kernel_param *kp)
{
	struct fp9929a *fp;
	unsigned int v;
	int ret;

	ret = kstrtouint(val, 0, &v);
	if (ret)
		return ret;
	if (!v || v > FP9929A_MAX_ON_CEIL)
		return -EINVAL;
	/* energize sets "energized" and reads max_on_ms under the gate lock */
	mutex_lock(&fp9929a_gate_lock);
	fp = READ_ONCE(fp9929a_inst);
	if (fp && READ_ONCE(fp->energized))
		ret = -EBUSY;
	else
		WRITE_ONCE(max_on_ms, v);
	mutex_unlock(&fp9929a_gate_lock);
	return ret;
}

static const struct kernel_param_ops fp9929a_max_on_ops = {
	.set = fp9929a_max_on_set,
	.get = param_get_uint,
};
module_param_cb(max_on_ms, &fp9929a_max_on_ops, &max_on_ms, 0644);
MODULE_PARM_DESC(max_on_ms,
		 "Force the E Ink rails down and latch a fault this long after a power-up starts (ms, 1..600000, default 20000; read at each power-up, refused while energized)");

/*
 * min_off_ms: minimum time from the last completed power-down to the next
 * energize. Datasheet fig. 5: VGL needs VLD >= 500 ms to discharge to -7.4 V
 * after power-off; a power-up inside that window waits (checking the gate
 * every 20 ms) instead of re-energizing rails that may not have discharged.
 * 500..10000 ms, default 1000; 0 is refused, there is no "off".
 */
#define FP9929A_MIN_OFF_MIN	500
#define FP9929A_MIN_OFF_MAX	10000
static unsigned int min_off_ms = 1000;

static int fp9929a_min_off_set(const char *val, const struct kernel_param *kp)
{
	unsigned int v;
	int ret = kstrtouint(val, 0, &v);

	if (ret)
		return ret;
	if (v < FP9929A_MIN_OFF_MIN || v > FP9929A_MIN_OFF_MAX)
		return -EINVAL;
	WRITE_ONCE(min_off_ms, v);
	return 0;
}

static const struct kernel_param_ops fp9929a_min_off_ops = {
	.set = fp9929a_min_off_set,
	.get = param_get_uint,
};
module_param_cb(min_off_ms, &fp9929a_min_off_ops, &min_off_ms, 0644);
MODULE_PARM_DESC(min_off_ms,
		 "Minimum time from a completed power-down to the next power-up (ms, 500..10000, default 1000; datasheet VGL discharge >= 500 ms)");

static u8 fp9929a_vcom_code(unsigned int mv)
{
	if (mv < FP9929A_VCOM_MIN_MV || mv >= FP9929A_VCOM_MAX_MV)
		mv = FP9929A_VCOM_DEFAULT_MV;
	/* C division truncates toward zero, as the vendor's code does */
	return 0x74 + ((int)mv - 2500) / 22;
}

/*
 * The A9 bootloader passes the panel's factory VCOM as
 * androidboot.eink_vcom=NNNN (mV, from the diag partition). Prefer it over the
 * DT value, exactly like the vendor kernel.
 */
static unsigned int fp9929a_vcom_from_cmdline(void)
{
	const char *bootargs, *p;
	unsigned int mv = 0;

	if (!of_chosen ||
	    of_property_read_string(of_chosen, "bootargs", &bootargs))
		return 0;
	p = strstr(bootargs, "androidboot.eink_vcom=");
	if (!p)
		return 0;
	p += strlen("androidboot.eink_vcom=");
	while (*p >= '0' && *p <= '9' && mv < 100000)
		mv = mv * 10 + (*p++ - '0');
	return mv;
}

/* called with lock held */
/* PWRUP has just gone low: the discharge interval (min_off_ms) starts now */
static void fp9929a_mark_off(struct fp9929a *fp)
{
	WRITE_ONCE(fp->off_at, ktime_get());
	WRITE_ONCE(fp->off_valid, true);
}

/* No I2C, logging, new locks or sleeping GPIO reads in the shutdown trace. */
static void fp9929a_pg_point(struct fp9929a *fp, struct fp9929a_pg_point *point)
{
	point->pg_raw = !fp->pg ? -ENOENT : gpiod_cansleep(fp->pg) ?
		-EOPNOTSUPP : gpiod_get_value(fp->pg);
	point->at_us = ktime_to_us(ktime_get());
}

/* Sampling consumes the existing dwell, rather than starting another one.
 * Round the residual UP so timestamp precision never shortens the minimum.
 */
static void fp9929a_wait_until(ktime_t deadline)
{
	s64 left_ns = ktime_to_ns(ktime_sub(deadline, ktime_get()));
	unsigned long us;

	if (left_ns <= 0)
		return;
	us = (left_ns + NSEC_PER_USEC - 1) / NSEC_PER_USEC;
	usleep_range(us, us + 100);
}

static void fp9929a_power_down(struct fp9929a *fp)
{
	ktime_t start = ktime_get();

	fp->pdtrace.seq++;
	fp9929a_pg_point(fp, &fp->pdtrace.entry);
	fp9929a_wait_until(ktime_add_ms(start, 1));
	gpiod_set_value_cansleep(fp->vcom_en, 0);
	start = ktime_get();	/* after the actual VCOM-EN write completes */
	fp9929a_pg_point(fp, &fp->pdtrace.vcom_low);
	fp9929a_wait_until(ktime_add_ms(start, 50));
	gpiod_set_value_cansleep(fp->pwrup, 0);
	fp9929a_mark_off(fp);
	fp->on = false;
	WRITE_ONCE(fp->energized, false);
	fp9929a_pg_point(fp, &fp->pdtrace.pwrup_low);
}

/*
 * called with lock held: a power-up that will not complete. The max_on work
 * may already be waiting for the lock; it finds nothing energized then, so a
 * plain (non-sync) cancel is enough and must not wait for it.
 */
static void fp9929a_abort_power_up(struct fp9929a *fp)
{
	fp9929a_power_down(fp);
	cancel_delayed_work(&fp->max_on_work);
}


static bool fp9929a_fault_latched(struct fp9929a *fp)
{
	if (fp->forced_off && fp->forced_gen != atomic_read(&fp9929a_clear_gen)) {
		fp->forced_off = false;
		dev_info(fp->dev, "max_on_ms fault cleared (clear_fault)\n");
	}
	return fp->forced_off;
}

/*
 * max_on_ms expired. Takes the lock itself, so it must never be cancelled
 * synchronously with the lock held.
 */
static bool fp9929a_expired(struct fp9929a *fp)
{
	return READ_ONCE(fp->energized) &&
	       time_after_eq(jiffies, READ_ONCE(fp->deadline));
}

/* Process context, no I2C or GPIO. The existing PMIC device-node interface
 * avoids exposing regulator internals. gate_lock pins the singleton until
 * forget_inst and serializes renewal with both watchdog expiry decisions.
 * Never take fp->lock here: renewal must not wait behind stalled I2C.
 */
int fp9929a_watchdog_kick(struct device_node *np)
{
	struct fp9929a *fp;
	unsigned long delay;
	int ret = 0;

	mutex_lock(&fp9929a_gate_lock);
	fp = READ_ONCE(fp9929a_inst);
	if (!fp || fp->client->dev.of_node != np) {
		ret = -ENODEV;
		goto out;
	}
	if (!READ_ONCE(fp->energized))
		goto out;	/* off is a no-op, including an already latched fault */
	if (READ_ONCE(fp->expired) || READ_ONCE(fp->forced_off) ||
	    fp9929a_expired(fp)) {
		ret = -ETIMEDOUT;
		goto out;	/* a late output cannot revive a due watchdog */
	}
	if (!READ_ONCE(allow_power_on) || atomic_read(&fp9929a_emerg) ||
	    atomic_read(&fp9929a_emerg_busy)) {
		ret = -EPERM;
		goto out;
	}
	/* Use the interval captured by this power-up, never a new global value. */
	delay = msecs_to_jiffies(fp->max_on_ms);
	WRITE_ONCE(fp->deadline, jiffies + delay);
	mod_delayed_work(system_highpri_wq, &fp->max_on_work, delay);
out:
	mutex_unlock(&fp9929a_gate_lock);
	return ret;
}
EXPORT_SYMBOL_GPL(fp9929a_watchdog_kick);

static void fp9929a_max_on_work(struct work_struct *work)
{
	struct fp9929a *fp = container_of(to_delayed_work(work), struct fp9929a,
					  max_on_work);

	if (!mutex_trylock(&fp->lock)) {
		/*
		 * A power-up (or a status read) holds the lock; a power-up may
		 * be stalled in I2C. Drop the pins now, in the stock order, and
		 * mark it expired under the gate lock: the power-up re-checks
		 * that flag under the same lock before raising VCOM-EN.
		 */
		mutex_lock(&fp9929a_gate_lock);
		if (fp9929a_expired(fp)) {
			WRITE_ONCE(fp->expired, true);
			gpiod_set_value_cansleep(fp->vcom_en, 0);
			msleep(50);
			gpiod_set_value_cansleep(fp->pwrup, 0);
			fp9929a_mark_off(fp);
			dev_crit(fp->dev, "max_on_ms %u expired with the lock held: E Ink pins dropped\n",
				 fp->max_on_ms);
		}
		mutex_unlock(&fp9929a_gate_lock);
		mutex_lock(&fp->lock);
	}
	/* A stale run after a kick must observe the renewed deadline atomically. */
	mutex_lock(&fp9929a_gate_lock);
	if ((fp->on || fp->energized) && fp9929a_expired(fp)) {
		fp9929a_power_down(fp);
		fp->forced_off = true;
		fp->forced_gen = atomic_read(&fp9929a_clear_gen);
		dev_crit(fp->dev, "max_on_ms %u expired: E Ink rails forced down\n",
			 fp->max_on_ms);
	}
	if (!fp->energized)
		WRITE_ONCE(fp->expired, false);
	mutex_unlock(&fp9929a_gate_lock);
	mutex_unlock(&fp->lock);
}

/*
 * Called with fp->lock held (nothing energized): if the last power-down
 * completed less than min_off_ms ago, wait the rest, ending early (-EPERM)
 * if the gate closes meanwhile. The waiting power-up counts as in flight,
 * so allow_power_on=0 still waits for it (up to its 2 s quiescence limit).
 */
static int fp9929a_min_off_wait(struct fp9929a *fp)
{
	unsigned int min = READ_ONCE(min_off_ms);
	s64 left;

	if (!READ_ONCE(fp->off_valid))
		return 0;
	left = (s64)min - ktime_ms_delta(ktime_get(), READ_ONCE(fp->off_at));
	if (left <= 0)
		return 0;
	dev_info(fp->dev, "power-up waits %lld ms: min_off_ms %u since the last power-down\n",
		 left, min);
	while (left > 0) {
		if (!READ_ONCE(allow_power_on)) {
			dev_warn(fp->dev, "power-up refused during the min_off wait: allow_power_on closed\n");
			return -EPERM;
		}
		msleep(min_t(s64, left, 20));
		left = (s64)min - ktime_ms_delta(ktime_get(), READ_ONCE(fp->off_at));
	}
	return 0;
}

static int fp9929a_read_reg(struct fp9929a *fp, u8 reg)
{
	int i, ret = -EIO;

	for (i = 0; i < FP9929A_I2C_TRIES; i++) {
		ret = i2c_smbus_read_byte_data(fp->client, reg);
		if (ret >= 0)
			return ret;
		usleep_range(1000, 1100);
	}
	return ret;
}

/*
 * After the VCOM write, with PWRUP up: register 1 bit 0 must already select
 * the I2C DAC (reset default; never written here) and register 2 must read
 * back the code just written. A write the bus acknowledged is not yet
 * evidence of the setting; any mismatch or read error refuses the power-up.
 */
static int fp9929a_check_vcom(struct fp9929a *fp)
{
	int func = fp9929a_read_reg(fp, FP9929A_REG_FUNC);
	int vcom;

	if (func < 0 || !(func & FP9929A_FUNC_VCOM_I2C)) {
		dev_err(fp->dev, "register 1 = %d: VCOM not selected from I2C (bit 0), powering down\n", func);
		return -EIO;
	}
	vcom = fp9929a_read_reg(fp, FP9929A_REG_VCOM);
	if (vcom != fp->vcom_code) {
		dev_err(fp->dev, "VCOM readback %d != code 0x%02x, powering down\n", vcom, fp->vcom_code);
		return -EIO;
	}
	return 0;
}

static int fp9929a_write_vcom(struct fp9929a *fp)
{
	int i, ret = -EIO;

	for (i = 0; i < FP9929A_I2C_TRIES; i++) {
		ret = i2c_smbus_write_byte_data(fp->client, FP9929A_REG_VCOM,
						fp->vcom_code);
		if (!ret)
			return 0;
		usleep_range(1000, 1100);
	}
	return ret;
}

/*
 * Called with fp->lock held, immediately before raising a pin: whether the
 * gate is still open. On success the gate lock is HELD and the caller raises
 * the pin and then unlocks it.
 */
static bool fp9929a_gate_open(struct fp9929a *fp)
{
	mutex_lock(&fp9929a_gate_lock);
	if (READ_ONCE(allow_power_on) && !READ_ONCE(fp->expired) &&
	    !atomic_read(&fp9929a_emerg))
		return true;
	mutex_unlock(&fp9929a_gate_lock);
	return false;
}

/* called with fp->lock held, gate lock NOT held: the gate closed mid power-up */
static int fp9929a_gate_closed(struct fp9929a *fp, const char *before)
{
	bool expired = READ_ONCE(fp->expired);

	fp9929a_abort_power_up(fp);
	if (expired) {
		fp->forced_off = true;
		fp->forced_gen = atomic_read(&fp9929a_clear_gen);
		WRITE_ONCE(fp->expired, false);
		dev_crit(fp->dev, "power-up aborted before %s: max_on_ms %u expired, rails down\n",
			 before, fp->max_on_ms);
		return -EIO;
	}
	if (atomic_read(&fp9929a_emerg)) {
		dev_crit(fp->dev, "power-up aborted before %s: emergency off latched, rails down\n",
			 before);
		return -EIO;
	}
	dev_warn(fp->dev, "power-up aborted before %s: allow_power_on closed, rails down\n",
		 before);
	return -EPERM;
}

static unsigned int pg_dip_policy = 1;
module_param(pg_dip_policy, uint, 0444);
MODULE_PARM_DESC(pg_dip_policy, "Stock PG telemetry policy: 1");

static int __fp9929a_enable(struct fp9929a *fp)
{
	unsigned int settle_us = 0;
	int ret, pg_last = -1;
	ktime_t vcom_on;

	if (atomic_read(&fp9929a_emerg)) {
		dev_err_ratelimited(fp->dev,
				    "power-up refused: emergency off latched (write 1 to clear_fault)\n");
		return -EIO;
	}
	if (!READ_ONCE(allow_power_on)) {
		dev_warn(fp->dev,
			 "power-up refused: boot with fp9929a.allow_power_on=1 to allow it\n");
		return -EPERM;
	}
	/*
	 * The panel's VCOM is per-device (diag partition, passed by the ABL as
	 * androidboot.eink_vcom; 2730 mV on the A9 this was written for). Never
	 * drive the panel on the driver's built-in guess.
	 */
	if (!strcmp(fp->vcom_src, "default")) {
		dev_err(fp->dev, "power-up refused: no VCOM from cmdline or DT\n");
		return -EINVAL;
	}

	mutex_lock(&fp->lock);
	if (fp->on) {
		mutex_unlock(&fp->lock);
		return 0;
	}
	if (fp9929a_fault_latched(fp)) {
		mutex_unlock(&fp->lock);
		dev_err_ratelimited(fp->dev,
				    "power-up refused: max_on_ms fault latched (disable, or write 1 to clear_fault)\n");
		return -EIO;
	}
	ret = fp9929a_min_off_wait(fp);
	if (ret) {
		mutex_unlock(&fp->lock);
		return ret;
	}

	fp->have_temp = false;	/* only this power-up's sample counts */
	WRITE_ONCE(fp->expired, false);	/* nothing is energized here */
	if (!fp9929a_gate_open(fp)) {
		mutex_unlock(&fp->lock);
		if (atomic_read(&fp9929a_emerg)) {
			dev_err(fp->dev, "power-up refused: emergency off latched\n");
			return -EIO;
		}
		dev_warn(fp->dev, "power-up refused: allow_power_on closed\n");
		return -EPERM;
	}
	/* energized, and the on-time limit running, before PWRUP rises */
	fp->max_on_ms = READ_ONCE(max_on_ms);
	WRITE_ONCE(fp->deadline, jiffies + (fp->max_on_ms ?
			msecs_to_jiffies(fp->max_on_ms) : MAX_JIFFY_OFFSET));
	WRITE_ONCE(fp->energized, true);
	/* highpri: a kworker at nice -20, not behind ordinary work */
	if (fp->max_on_ms)
		mod_delayed_work(system_highpri_wq, &fp->max_on_work,
				 msecs_to_jiffies(fp->max_on_ms));
	gpiod_set_value_cansleep(fp->pwrup, 1);
	mutex_unlock(&fp9929a_gate_lock);
	usleep_range(5000, 5100);

	ret = fp9929a_write_vcom(fp);
	if (ret) {
		/* never leave the rails up with an unknown VCOM */
		dev_err(fp->dev, "VCOM write failed (%d), powering down\n", ret);
		fp9929a_abort_power_up(fp);
		mutex_unlock(&fp->lock);
		return ret;
	}
	ret = fp9929a_check_vcom(fp);
	if (ret) {
		fp9929a_abort_power_up(fp);
		mutex_unlock(&fp->lock);
		return ret;
	}

	ret = i2c_smbus_read_byte_data(fp->client, FP9929A_REG_TMST);
	if (ret >= 0) {
		/* signed byte (datasheet: 0xff = -1 C); policy is the consumer's */
		fp->temp_c = (s8)ret;
		fp->have_temp = true;
	}
	usleep_range(20000, 20100);

	if (!fp9929a_gate_open(fp)) {
		ret = fp9929a_gate_closed(fp, "VCOM-EN");
		mutex_unlock(&fp->lock);
		return ret;
	}
	/* Timestamp the control edge for the passive PG log. */
	vcom_on = ktime_get();
	gpiod_set_value_cansleep(fp->vcom_en, 1);
	/* after the write: the emergency work compares it with emerg_at */
	WRITE_ONCE(fp->vcom_on_at, ktime_get());
	mutex_unlock(&fp9929a_gate_lock);

	/* Stock active_mode logs PG, without polling or testing its level. */
	pg_last = fp->pg ? gpiod_get_value_cansleep(fp->pg) : -ENOENT;
	settle_us = ktime_us_delta(ktime_get(), vcom_on);
	/* Re-check the explicit gate after the diagnostic sample. */
	if (!fp9929a_gate_open(fp)) {
		ret = fp9929a_gate_closed(fp, "marking the rails on");
		mutex_unlock(&fp->lock);
		return ret;
	}
	fp->on = true;
	mutex_unlock(&fp9929a_gate_lock);
	dev_info(fp->dev, "on: VCOM %u mV (code 0x%02x), temp %d C, PG %d sampled after %u us (stock telemetry only)\n",
		 fp->vcom_mv, fp->vcom_code, fp->have_temp ? fp->temp_c : -1,
		 pg_last, settle_us);
	mutex_unlock(&fp->lock);
	return 0;
}

static int fp9929a_enable(struct regulator_dev *rdev)
{
	struct fp9929a *fp = rdev_get_drvdata(rdev);
	int ret;

	atomic_inc(&fp9929a_inflight);
	ret = __fp9929a_enable(fp);
	if (atomic_dec_and_test(&fp9929a_inflight))
		wake_up_var(&fp9929a_inflight);
	return ret;
}

static int fp9929a_disable(struct regulator_dev *rdev)
{
	struct fp9929a *fp = rdev_get_drvdata(rdev);

	/* outside the lock: the work takes it */
	cancel_delayed_work_sync(&fp->max_on_work);
	mutex_lock(&fp->lock);
	if (fp->on || fp->energized)
		fp9929a_power_down(fp);
	WRITE_ONCE(fp->expired, false);
	/* A normal shutdown cannot acknowledge an electrical/max-on fault.
	 * Only the explicit manual clear generation may clear it. */
	mutex_unlock(&fp->lock);
	return 0;
}

static int fp9929a_is_enabled(struct regulator_dev *rdev)
{
	struct fp9929a *fp = rdev_get_drvdata(rdev);

	return fp->on;
}

static const struct regulator_ops fp9929a_ops = {
	.enable = fp9929a_enable,
	.disable = fp9929a_disable,
	.is_enabled = fp9929a_is_enabled,
};

static const struct regulator_desc fp9929a_desc = {
	.name = "vpanel",
	.type = REGULATOR_VOLTAGE,
	.owner = THIS_MODULE,
	.ops = &fp9929a_ops,
	/* VPOS/VNEG are set by the chip; nothing to select */
	.n_voltages = 0,
};

/*
 * Temperature: only the value sampled during the last power-up. Unlike the
 * vendor sysfs attribute, reading it never powers the chip.
 */
static int fp9929a_hwmon_read(struct device *dev, enum hwmon_sensor_types type,
			      u32 attr, int channel, long *val)
{
	struct fp9929a *fp = dev_get_drvdata(dev);

	if (!fp->have_temp)
		return -ENODATA;
	*val = fp->temp_c * 1000;
	return 0;
}

static umode_t fp9929a_hwmon_visible(const void *data,
				     enum hwmon_sensor_types type, u32 attr,
				     int channel)
{
	return 0444;
}

static const struct hwmon_channel_info *const fp9929a_hwmon_info[] = {
	HWMON_CHANNEL_INFO(temp, HWMON_T_INPUT),
	NULL
};

static const struct hwmon_ops fp9929a_hwmon_ops = {
	.is_visible = fp9929a_hwmon_visible,
	.read = fp9929a_hwmon_read,
};

static const struct hwmon_chip_info fp9929a_chip_info = {
	.ops = &fp9929a_hwmon_ops,
	.info = fp9929a_hwmon_info,
};

/*
 * Panic (G9): a dying kernel stops the TCON mid-update and the panel would
 * sit under drive voltage. Drop VCOM-EN, wait as the stock power-down does,
 * then PWRUP - UNCONDITIONALLY: a panic in the middle of a power-up (PWRUP
 * up, VCOM-EN not yet, fp->on still false) must drop the rails too, and the
 * pins are ours whatever the state says. Panic context: no locks, no
 * sleeping (TLMM GPIOs do not sleep; mdelay is fine here).
 */
static int fp9929a_panic(struct notifier_block *nb, unsigned long ev, void *p)
{
	struct fp9929a *fp = container_of(nb, struct fp9929a, panic_nb);
	bool was = READ_ONCE(fp->on) || READ_ONCE(fp->energized);

	WRITE_ONCE(allow_power_on, false);
	gpiod_set_value(fp->vcom_en, 0);
	mdelay(50);
	gpiod_set_value(fp->pwrup, 0);
	WRITE_ONCE(fp->on, false);
	WRITE_ONCE(fp->energized, false);
	if (was)
		pr_emerg("fp9929a: panic: E Ink rails powered down\n");
	return NOTIFY_DONE;
}

/*
 * Second half of fp9929a_emergency_off(), 50 ms after it dropped VCOM-EN.
 * Under the gate lock (no power-up can raise a pin meanwhile, and none passes
 * a gate check while the latch is set) but WITHOUT fp->lock: the stuck party
 * may hold it. VCOM-EN is dropped again because a power-up that had already
 * passed its gate check may have raised it after the first drop; if it was
 * raised since then (vcom_on_at), the stock 50 ms passes again before PWRUP.
 */
static void fp9929a_emerg_work(struct work_struct *work)
{
	struct fp9929a *fp = container_of(to_delayed_work(work), struct fp9929a,
					  emerg_work);

	/*
	 * Review 8: no timestamp comparison (a repeated emergency_off() could
	 * overwrite it). Under the gate lock no power-up can raise VCOM-EN
	 * (it raises pins only while holding it), so this write is the last
	 * VCOM-EN edge until PWRUP falls; the stock 50 ms always follows it.
	 */
	mutex_lock(&fp9929a_gate_lock);
	gpiod_set_value_cansleep(fp->vcom_en, 0);
	msleep(50);
	gpiod_set_value_cansleep(fp->pwrup, 0);
	fp9929a_mark_off(fp);
	WRITE_ONCE(fp->on, false);
	WRITE_ONCE(fp->energized, false);
	mutex_unlock(&fp9929a_gate_lock);
	atomic_dec(&fp9929a_emerg_busy);
	dev_crit(fp->dev, "emergency off: PWRUP dropped; ready for consumer recovery\n");
}

/**
 * fp9929a_emergency_off - drop the E Ink rails now, from any context
 * @why: reason, logged
 *
 * Callable from hardirq/hrtimer context: takes no lock and does not sleep
 * (TLMM GPIOs do not sleep, as for the panic notifier). Records an
 * emergency (power-ups fail with -EIO until off-only consumer recovery), drives VCOM-EN low immediately and queues the PWRUP drop
 * 50 ms later on system_highpri_wq. Repeated calls do not postpone it.
 */
static void fp9929a_do_emergency_off(const char *why, bool starvation)
{
	struct fp9929a *fp = READ_ONCE(fp9929a_inst);

	/* Hard emergency (1) dominates starvation (2), including racing calls. */
	if (starvation)
		atomic_cmpxchg(&fp9929a_emerg, 0, 2);
	else
		atomic_set(&fp9929a_emerg, 1);
	/* Emergency state already prevents every pin raise. Preserve the user's
	 * permission: an explicit allow_power_on=0 must never be auto-reopened. */
	if (!fp) {
		pr_crit("fp9929a: emergency off (%s): no device bound, gate closed\n", why);
		return;
	}
	WRITE_ONCE(fp->emerg_at, ktime_get());
	gpiod_set_value(fp->vcom_en, 0);
	/*
	 * One busy count per queued run (the work drops it when done). Queue,
	 * not mod: repeated calls never postpone a pending drop.
	 */
	atomic_inc(&fp9929a_emerg_busy);
	if (!queue_delayed_work(system_highpri_wq, &fp->emerg_work, msecs_to_jiffies(50)))
		atomic_dec(&fp9929a_emerg_busy);
	pr_crit_ratelimited("fp9929a: emergency off (%s): VCOM-EN dropped, PWRUP in 50 ms\n",
			    why);
}
void fp9929a_emergency_off(const char *why)
{
	fp9929a_do_emergency_off(why, false);
}
EXPORT_SYMBOL_GPL(fp9929a_emergency_off);

void fp9929a_starvation_off(const char *why)
{
	fp9929a_do_emergency_off(why, true);
}
EXPORT_SYMBOL_GPL(fp9929a_starvation_off);

/* Process context, rails and all gates already down. Never advances the
 * manual clear generation: max_on and other hard latches stay in force. */
int fp9929a_recover_starvation(struct device_node *np)
{
	struct i2c_client *client = of_find_i2c_device_by_node(np);
	struct fp9929a *fp;
	int ret = -EPERM;

	if (!client)
		return -ENODEV;
	fp = READ_ONCE(client->dev.driver) ? i2c_get_clientdata(client) : NULL;
	if (!fp)
		goto put;
	mutex_lock(&fp->lock);
	mutex_lock(&fp9929a_gate_lock);
	if (!READ_ONCE(allow_power_on) && !fp->on && !fp->energized &&
	    !fp9929a_fault_latched(fp) && !atomic_read(&fp9929a_emerg_busy) &&
	    gpiod_get_value_cansleep(fp->vcom_en) == 0 &&
	    gpiod_get_value_cansleep(fp->pwrup) == 0 &&
	    atomic_cmpxchg(&fp9929a_emerg, 2, 0) == 2)
		ret = 0;
	mutex_unlock(&fp9929a_gate_lock);
	mutex_unlock(&fp->lock);
put:
	put_device(&client->dev);
	return ret;
}
EXPORT_SYMBOL_GPL(fp9929a_recover_starvation);

/* General consumer recovery, after its renderer and DRM pipeline stopped.
 * No power-up, GPIO writes, gate changes or discharge timestamp changes.
 * Device lock pins devm state; lock order remains device -> fp -> gate.
 * A failed shutdown keeps returning busy; the consumer retries with backoff.
 */
int fp9929a_recover(struct device_node *np)
{
	struct i2c_client *client = of_find_i2c_device_by_node(np);
	struct fp9929a *fp;
	int ret = -ENODEV;

	if (!client)
		return ret;
	device_lock(&client->dev);
	if (!client->dev.driver || strcmp(client->dev.driver->name, "fp9929a"))
		goto put;
	fp = i2c_get_clientdata(client);
	if (!fp)
		goto put;
	mutex_lock(&fp->lock);
	mutex_lock(&fp9929a_gate_lock);
	if (READ_ONCE(fp9929a_inst) != fp || client->dev.of_node != np)
		goto unlock;
	ret = -EBUSY;
	if (fp->on || fp->energized || atomic_read(&fp9929a_inflight) ||
	    atomic_read(&fp9929a_emerg_busy) ||
	    gpiod_get_value_cansleep(fp->vcom_en) != 0 ||
	    gpiod_get_value_cansleep(fp->pwrup) != 0)
		goto unlock;
	fp->forced_off = false;
	WRITE_ONCE(fp->expired, false);
	atomic_set(&fp9929a_emerg, 0);
	ret = 0;
unlock:
	mutex_unlock(&fp9929a_gate_lock);
	mutex_unlock(&fp->lock);
put:
	device_unlock(&client->dev);
	put_device(&client->dev);
	return ret;
}
EXPORT_SYMBOL_GPL(fp9929a_recover);

/* Explicit consumer acknowledgement of a completed watchdog shutdown only.
 * Unlike clear_fault this never clears an emergency, advances the manual
 * clear generation, changes a gate, or drives a pin. The consumer must first
 * stop its transport and enforce its own repeated-dropout limit.
 */
int fp9929a_watchdog_recover(struct device_node *np)
{
	struct i2c_client *client = of_find_i2c_device_by_node(np);
	struct fp9929a *fp;
	int ret = -ENODEV;

	if (!client)
		return ret;
	/* A device reference alone does not pin devm state against unbind. */
	device_lock(&client->dev);
	if (!client->dev.driver || strcmp(client->dev.driver->name, "fp9929a"))
		goto put;
	fp = i2c_get_clientdata(client);
	if (!fp)
		goto put;
	mutex_lock(&fp->lock);
	mutex_lock(&fp9929a_gate_lock);
	if (READ_ONCE(fp9929a_inst) != fp || client->dev.of_node != np)
		goto unlock;
	if (fp->on || fp->energized) {
		ret = -EBUSY;
		goto unlock;
	}
	if (atomic_read(&fp9929a_emerg) || atomic_read(&fp9929a_emerg_busy) ||
	    gpiod_get_value_cansleep(fp->vcom_en) != 0 ||
	    gpiod_get_value_cansleep(fp->pwrup) != 0) {
		ret = -EPERM;
		goto unlock;
	}
	ret = -EAGAIN;
	if (fp->forced_off) {
		fp->forced_off = false;
		WRITE_ONCE(fp->expired, false);
		ret = 0;
	}
unlock:
	mutex_unlock(&fp9929a_gate_lock);
	mutex_unlock(&fp->lock);
put:
	device_unlock(&client->dev);
	put_device(&client->dev);
	return ret;
}
EXPORT_SYMBOL_GPL(fp9929a_watchdog_recover);

static void fp9929a_unregister_panic(void *data)
{
	struct fp9929a *fp = data;

	atomic_notifier_chain_unregister(&panic_notifier_list, &fp->panic_nb);
}

static int fp9929a_probe(struct i2c_client *client)
{
	struct device *dev = &client->dev;
	struct regulator_config config = { };
	struct regulator_dev *rdev;
	struct fp9929a *fp;
	unsigned int mv = 0;
	int up, com, ret;

	fp = devm_kzalloc(dev, sizeof(*fp), GFP_KERNEL);
	if (!fp)
		return -ENOMEM;
	fp->dev = dev;
	fp->client = client;
	mutex_init(&fp->lock);
	/*
	 * Before the regulator is registered, so that devm cancels the work
	 * only after the regulator (the only thing that arms it) is gone.
	 */
	ret = devm_delayed_work_autocancel(dev, &fp->max_on_work,
					   fp9929a_max_on_work);
	if (ret)
		return ret;
	ret = devm_delayed_work_autocancel(dev, &fp->emerg_work,
					   fp9929a_emerg_work);
	if (ret)
		return ret;

	/* ASIS: look at what the bootloader left before changing anything */
	fp->pwrup = devm_gpiod_get(dev, "pwrup", GPIOD_ASIS);
	if (IS_ERR(fp->pwrup))
		return dev_err_probe(dev, PTR_ERR(fp->pwrup), "pwrup gpio\n");
	fp->vcom_en = devm_gpiod_get(dev, "vcom-en", GPIOD_ASIS);
	if (IS_ERR(fp->vcom_en))
		return dev_err_probe(dev, PTR_ERR(fp->vcom_en), "vcom-en gpio\n");
	fp->pg = devm_gpiod_get_optional(dev, "pg", GPIOD_IN);
	if (IS_ERR(fp->pg))
		return dev_err_probe(dev, PTR_ERR(fp->pg), "pg gpio\n");

	up = gpiod_get_value_cansleep(fp->pwrup);
	com = gpiod_get_value_cansleep(fp->vcom_en);
	dev_info(dev, "at probe: PWRUP=%d VCOM_EN=%d PG=%d\n", up, com,
		 fp->pg ? gpiod_get_value_cansleep(fp->pg) : -1);

	/*
	 * Own both lines, driven low, with the vendor power-down order and
	 * delays. If the rails were up this is the stock sleep sequence; if
	 * they were down it changes nothing on the panel.
	 */
	usleep_range(1000, 1100);
	gpiod_direction_output(fp->vcom_en, 0);
	if (up > 0 || com > 0) {
		dev_info(dev, "bootloader left the E Ink rails up: powering down\n");
		usleep_range(50000, 50100);
	}
	gpiod_direction_output(fp->pwrup, 0);
	if (up > 0 || com > 0)
		fp9929a_mark_off(fp);	/* the discharge interval applies here too */
	fp->on = false;
	fp->energized = false;

	fp->vcom_src = "cmdline";
	mv = fp9929a_vcom_from_cmdline();
	if (mv && (mv < FP9929A_VCOM_MIN_MV || mv >= FP9929A_VCOM_MAX_MV)) {
		dev_warn(dev, "androidboot.eink_vcom=%u out of range, ignored\n", mv);
		mv = 0;
	}
	if (!mv) {
		fp->vcom_src = "dt";
		if (of_property_read_u32(dev->of_node, "fitipower,vcom-millivolt", &mv) ||
		    mv < FP9929A_VCOM_MIN_MV || mv >= FP9929A_VCOM_MAX_MV) {
			fp->vcom_src = "default";
			mv = FP9929A_VCOM_DEFAULT_MV;
		}
	}
	fp->vcom_mv = mv;
	fp->vcom_code = fp9929a_vcom_code(mv);
	dev_info(dev, "VCOM %u mV (from %s) -> code 0x%02x; power-up %s; max_on_ms %u\n",
		 mv, fp->vcom_src, fp->vcom_code,
		 allow_power_on ? "ALLOWED" : "refused (safe default)",
		 READ_ONCE(max_on_ms));

	i2c_set_clientdata(client, fp);

	config.dev = dev;
	config.driver_data = fp;
	config.of_node = dev->of_node;
	config.init_data = of_get_regulator_init_data(dev, dev->of_node,
						      &fp9929a_desc);
	rdev = devm_regulator_register(dev, &fp9929a_desc, &config);
	if (IS_ERR(rdev))
		return dev_err_probe(dev, PTR_ERR(rdev), "register regulator\n");

	if (IS_REACHABLE(CONFIG_HWMON)) {
		struct device *hw;

		hw = devm_hwmon_device_register_with_info(dev, "fp9929a", fp,
							  &fp9929a_chip_info,
							  NULL);
		if (IS_ERR(hw))
			dev_notice(dev, "no hwmon\n");
	}
	fp->panic_nb.notifier_call = fp9929a_panic;
	fp->panic_nb.priority = INT_MAX;	/* before anything that may hang */
	atomic_notifier_chain_register(&panic_notifier_list, &fp->panic_nb);
	ret = devm_add_action_or_reset(dev, fp9929a_unregister_panic, fp);
	if (ret)
		return ret;
	WRITE_ONCE(fp9929a_inst, fp);
	ret = devm_add_action_or_reset(dev, fp9929a_forget_inst, fp);
	if (ret)
		return ret;

	return 0;
}

/*
 * For the E Ink display driver: whether the rails are up, PG, and the
 * temperature sampled during the last power-up. Never touches the chip over
 * I2C and never powers it (the vendor sysfs "temperature" did both).
 */
int fp9929a_get_status(struct device_node *np, struct fp9929a_status *st)
{
	struct i2c_client *client = of_find_i2c_device_by_node(np);
	struct fp9929a *fp;

	if (!client)
		return -EPROBE_DEFER;
	fp = READ_ONCE(client->dev.driver) ? i2c_get_clientdata(client) : NULL;
	if (!fp) {
		put_device(&client->dev);
		return -EPROBE_DEFER;
	}
	if (st) {
		mutex_lock(&fp->lock);
		st->on = fp->on;
		st->forced_off = fp9929a_fault_latched(fp);
		st->emergency = atomic_read(&fp9929a_emerg);
		st->temp_valid = fp->have_temp;
		st->temp_c = fp->temp_c;
		st->energized = READ_ONCE(fp->energized);
		st->pg_valid = !!fp->pg;
		/* one read: pg_good is derived from exactly the value reported */
		st->pg_raw = fp->pg ? gpiod_get_value_cansleep(fp->pg) : -ENOENT;
		st->pg_at_us = ktime_to_us(ktime_get());
		st->pg_good = st->pg_raw == 1;
		st->pdtrace = fp->pdtrace;
		mutex_unlock(&fp->lock);
	}
	put_device(&client->dev);
	return 0;
}
EXPORT_SYMBOL_GPL(fp9929a_get_status);

/*
 * Review 89d F6 (log-only diagnostic for a9_eink): did the chip keep its
 * programmed VCOM code across a PG dip? One plain SMBus read of VCOM_SETTING
 * under fp->lock (the lock every power sequence holds), only while the rails
 * are on. No write, no gate lock, no retry (fp9929a_read_reg() retries with
 * sleeps; one attempt is enough for a diagnostic).
 */
int fp9929a_read_vcom(struct device_node *np, u8 *now, u8 *programmed)
{
	struct i2c_client *client = of_find_i2c_device_by_node(np);
	struct fp9929a *fp;
	int ret;

	if (!client)
		return -EPROBE_DEFER;
	fp = READ_ONCE(client->dev.driver) ? i2c_get_clientdata(client) : NULL;
	if (!fp) {
		put_device(&client->dev);
		return -EPROBE_DEFER;
	}
	mutex_lock(&fp->lock);
	if (!fp->on) {
		ret = -EAGAIN;
	} else {
		ret = i2c_smbus_read_byte_data(fp->client, FP9929A_REG_VCOM);	/* one read, no retry */
		if (ret >= 0) {
			*now = ret;
			*programmed = fp->vcom_code;
			ret = 0;
		}
	}
	mutex_unlock(&fp->lock);
	put_device(&client->dev);
	return ret;
}
EXPORT_SYMBOL_GPL(fp9929a_read_vcom);

static void fp9929a_shutdown(struct i2c_client *client)
{
	struct fp9929a *fp = i2c_get_clientdata(client);

	if (!fp)
		return;
	cancel_delayed_work_sync(&fp->max_on_work);	/* outside the lock */
	mutex_lock(&fp->lock);
	if (fp->on || fp->energized)
		fp9929a_power_down(fp);
	mutex_unlock(&fp->lock);
}

static void fp9929a_remove(struct i2c_client *client)
{
	fp9929a_shutdown(client);
}

static const struct of_device_id fp9929a_of_match[] = {
	{ .compatible = "fitipower,fp9929a" },
	{ }
};
MODULE_DEVICE_TABLE(of, fp9929a_of_match);

static struct i2c_driver fp9929a_driver = {
	.driver = {
		.name = "fp9929a",
		.of_match_table = fp9929a_of_match,
	},
	.probe = fp9929a_probe,
	.remove = fp9929a_remove,
	.shutdown = fp9929a_shutdown,
};
module_i2c_driver(fp9929a_driver);

MODULE_DESCRIPTION("FITI FP9929A E Ink PMIC (Hisense A9)");
MODULE_LICENSE("GPL");
