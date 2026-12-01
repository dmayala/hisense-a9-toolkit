// SPDX-License-Identifier: GPL-2.0-only
/* A9 PMI632 POC: sampled coulomb counter and stock-profile primary charging.
 * Register evidence and limits are in README.md and drain-stock.md.
 * Optional drain uses volatile QG master hold; no SDAM/calibration writes.
 */
#include <linux/extcon-provider.h>
#include <linux/alarmtimer.h>
#include <linux/iio/consumer.h>
#include <linux/interrupt.h>
#include <linux/ktime.h>
#include <linux/math64.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/platform_device.h>
#include <linux/pm_wakeup.h>
#include <linux/power_supply.h>
#include <linux/property.h>
#include <linux/regmap.h>
#include <linux/unaligned.h>
#include <linux/workqueue.h>
#include <soc/qcom/qcom-spmi-pmic.h>
#include "pmi632-policy.h"
#include "policy.h"
#include "input-policy.h"
#include "status.h"
#include "drain-qg.h"

/* Optional known stock percentage, set once by coordinator before this boot. */
static int initial_soc = -1;
module_param(initial_soc, int, 0400);
MODULE_PARM_DESC(initial_soc, "Optional measured starting percentage 0..100; otherwise stock S7 OCV profile seed");
static bool event_debug;
module_param(event_debug, bool, 0644);
MODULE_PARM_DESC(event_debug, "Log extra USB online and battery status transitions (cable presence is always logged)");

/* Raw voltage/current/counter noise is available through get_property().
 * Uevents describe changes Android needs, not the 1 Hz sampling clock. */
struct battery_notice {
	int status, health, present, capacity, temp_dc, error;
	unsigned int fv_raw, fcc_raw;
};

struct usb_notice {
	int present, online, type, input_ua, error;
	unsigned int icl_raw, options, override, suspended;
};

struct battery {
	struct device *dev;
	struct regmap *map;
	struct iio_channel *therm, *vbus, *die;
	struct power_supply *bat, *usb;
	struct extcon_dev *extcon;
	bool usb_sample_valid;
	struct mutex lock;
	struct delayed_work work;
	struct alarm drain_alarm;
	struct alarm policy_alarm;
	struct work_struct drain_work;
	struct a9_qg_config drain_cfg;
	s64 drain_raw_ms, drain_last_ms, drain_started_ms;
	u64 drain_sample_ms;
	unsigned int drain_wakeups;
	int drain_start_soc, drain_error;
	bool drain_active, drain_user_suspend, drain_held, drain_restore_pending;
	struct a9_sample s;
	struct battery_notice bat_notice;
	struct usb_notice usb_notice;
	bool bat_notified, usb_notified;
	s64 charge_uams, last_ms;
	int fcc_uah, last_ua, scale, error, health, status, usb_type;
	int usb_ua, dcp_ua, float_ua, input_ua, applied_ua, applied_mode;
	int logged_ua, logged_mode;
	unsigned int logged_source;
	bool input_logged, usbin_ov;
	unsigned int icl_options, icl_override;
	bool seeded, counter_gap, charge_unknown, stopped, fault, full_anchor, usb_voted;
	bool removing, sleep_qg, sleep_unknown;
	bool sleep_usb, sleep_s3_valid;
	unsigned int sleep_s3_raw;
	s64 sleep_started_ms, rest_since_ms, rest_last_ms;
	int rest_uv, rest_temp;
	int wake_irqs[13];
	unsigned int nr_wake_irqs;
};

static int update(struct battery *b, unsigned int reg, unsigned int mask, unsigned int value)
{
	unsigned int val;
	int ret = regmap_update_bits(b->map, reg, mask, value);

	if (!ret)
		ret = regmap_read(b->map, reg, &val);
	if (!ret && (val & mask) != value)
		ret = -EIO;
	return ret;
}

/* Preserve USB input/data: stopping battery charging does not suspend USBIN. */
static int stop(struct battery *b)
{
	return update(b, 0x1042, BIT(0), 0);
}

static int sample(struct battery *b, struct a9_sample *s)
{
	const unsigned int regs[] = {0x1310, 0x1210, 0x4808, 0x1006, 0x1007,
		0x100b, 0x100d, 0x1607, 0x1609, 0x1140, 0x1307, 0x1308, 0x4843,
		0x1042, 0x1340, 0x110b, 0x1070, 0x1061, 0x1370};
	unsigned int *vals[] = {&s->usb, &s->batif, &s->qg, &s->status1,
		&s->status2, &s->status5, &s->status7, &s->die, &s->conn, &s->otg, &s->apsd,
		&s->source, &s->qgmode, &s->enabled, &s->suspend, &s->powerpath,
		&s->fv_raw, &s->fcc_raw, &s->icl_raw};
	int i, ret, therm_uv, die_mc;
	u8 raw[4], again[4];

	for (i = 0; i < ARRAY_SIZE(regs); i++) {
		ret = regmap_read(b->map, regs[i], vals[i]);
		if (ret)
			return ret;
	}
	for (i = 0; i < 3; i++) {
		ret = regmap_bulk_read(b->map, 0x48c0, raw, sizeof(raw));
		if (ret)
			return ret;
		ret = regmap_bulk_read(b->map, 0x48c0, again, sizeof(again));
		if (ret)
			return ret;
		if (!memcmp(raw, again, sizeof(raw)))
			break;
	}
	if (i == 3)
		return -EAGAIN;
	s->uv = div_u64((u64)get_unaligned_le16(raw) * 194637, 1000);
	/* Native QG is negative on charge. Public current_now is positive into
	 * the cell, negative on net discharge; this is not USB input current.
	 * In particular CHARGING with a weak SDP can still be net discharge.
	 * Never flip/abs this value from APSD type or charger STATUS: SOC and
	 * CHARGE_COUNTER integrate this same signed cell current.
	 */
	s->ua = -div_s64((s64)(s16)get_unaligned_le16(raw + 2) * b->scale, 1000);
	ret = iio_read_channel_processed(b->therm, &therm_uv);
	if (ret < 0)
		return ret;
	if (a9_temp_dc(therm_uv, &s->temp_dc))
		return -ERANGE;
	ret = iio_read_channel_processed(b->vbus, &s->vbus_uv);
	if (ret < 0)
		return ret;
	ret = iio_read_channel_processed(b->die, &die_mc);
	if (ret < 0)
		return ret;
	/* Stock enables die mitigation at 80 C. */
	if (die_mc >= 80000)
		s->die |= BIT(7);
	if (s->uv < 2500000 || s->uv > 4500000 || abs(s->ua) > 5000000)
		return -ERANGE;
	s->temp_valid = 1;
	return 0;
}

static int seed_counter(struct battery *b)
{
	u8 raw[2];
	int ret, uv, soc;

	b->fcc_uah = profile_at_temp(profile_fcc, b->s.temp_dc);
	if (initial_soc >= 0) {
		soc = initial_soc * 100;
	} else {
		/* DTBO explicitly selects qg-use-s7-ocv. Read, do not reinitialize QG. */
		ret = regmap_bulk_read(b->map, 0x4870, raw, sizeof(raw));
		if (ret)
			return ret;
		uv = div_u64((u64)get_unaligned_le16(raw) * 194637, 1000);
		if (uv < 2500000 || uv > 4500000)
			return -ENODATA;
		soc = profile_seed(uv, b->s.temp_dc);
	}
	b->charge_uams = div_s64((s64)b->fcc_uah * 3600000 * soc, 10000);
	b->seeded = true;
	dev_info(b->dev, "sampled coulomb counter seeded (%s); profile FCC=%duAh\n",
		 initial_soc >= 0 ? "initial_soc" : "S7 OCV estimate", b->fcc_uah);
	return 0;
}

/* Only a maintained integral or a qualified OCV estimate is public SOC.
 * In particular the old cached pre-sleep percentage is not a valid fallback. */
static bool soc_valid(const struct battery *b)
{
	return b->seeded && !b->counter_gap && !b->charge_unknown;
}

static void reseed_ocv_locked(struct battery *b, int uv, const char *source)
{
	int soc = profile_seed(uv, b->s.temp_dc);

	b->charge_uams = div_s64((s64)b->fcc_uah * 3600000 * soc, 10000);
	b->counter_gap = false;
	b->charge_unknown = false;
	b->last_ms = 0;
	b->rest_since_ms = 0;
	b->rest_last_ms = 0;
	dev_info(b->dev, "A9_SOC reconcile=%s ocv_uv=%d soc=%d\n", source, uv, soc / 100);
}

/* A cached S7 value is not a fresh post-gap OCV. For fallback use a minute
 * of low-current, stable-temperature, stable-voltage unplugged observations.
 * No observed sample may be >10 s old; missing time restarts qualification.
 * This is a rest-voltage estimate, not calibrated SOC/FCC learning. */
static void reconcile_rest_locked(struct battery *b, s64 now)
{
	if (soc_valid(b) || !b->seeded || b->fault || (b->s.usb & BIT(4)) ||
	    (b->s.batif & 0x30) || !(b->s.qg & 1) || abs(b->s.ua) > 20000 ||
	    b->s.temp_dc < 0 || b->s.temp_dc > 450) {
		b->rest_since_ms = b->rest_last_ms = 0;
		return;
	}
	if (!b->rest_since_ms || now - b->rest_last_ms > 10000 ||
	    now < b->rest_last_ms || abs(b->s.uv - b->rest_uv) > 10000 ||
	    abs(b->s.temp_dc - b->rest_temp) > 10) {
		b->rest_since_ms = now;
		b->rest_uv = b->s.uv;
		b->rest_temp = b->s.temp_dc;
	}
	b->rest_last_ms = now;
	if (now - b->rest_since_ms >= 60000)
		reseed_ocv_locked(b, b->s.uv, "rest60s");
}

/* QG STATUS2 bit1 qualifies S3_GOOD_OCV at 0x4874 (stock resume path).
 * Require a changed coherent value since this sleep began: a latched good
 * flag with unchanged bytes cannot establish freshness after a missed batch.
 * Identical-but-new OCV is conservatively left for rest qualification. */
static void reconcile_s3_locked(struct battery *b)
{
	u8 raw[2], again[2];
	unsigned int status;
	int uv;

	if (soc_valid(b) || !b->seeded || b->fault || b->sleep_usb ||
	    (b->s.usb & BIT(4)) || !b->sleep_s3_valid ||
	    (b->s.batif & 0x30) || !(b->s.qg & 1) ||
	    b->s.temp_dc < 0 || b->s.temp_dc > 450 ||
	    ktime_to_ms(ktime_get_boottime()) - b->sleep_started_ms < 1000)
		return;
	if (regmap_bulk_read(b->map, 0x4874, raw, sizeof(raw)) ||
	    regmap_bulk_read(b->map, 0x4874, again, sizeof(again)) ||
	    memcmp(raw, again, sizeof(raw)) ||
	    regmap_read(b->map, 0x4809, &status) || !(status & BIT(1)) ||
	    get_unaligned_le16(raw) == b->sleep_s3_raw)
		return;
	uv = div_u64((u64)get_unaligned_le16(raw) * 194637, 1000);
	if (uv >= 2500000 && uv <= 4500000)
		reseed_ocv_locked(b, uv, "s3-good");
}

static void count_charge(struct battery *b, s64 now)
{
	s64 elapsed = now - b->last_ms;
	s64 full = (s64)b->fcc_uah * 3600000;

	/* Do not invent integrated charge across missing samples or suspend. */
	if (b->last_ms && elapsed > 5000) {
		b->counter_gap = true;
		b->charge_unknown = true;
	}
	if (b->last_ms && elapsed > 0 && elapsed <= 5000)
		b->charge_uams += sampled_charge_delta(b->last_ua, b->s.ua, elapsed);
	b->charge_uams = clamp_t(s64, b->charge_uams, 0, full);
	/* Anchor on entry to termination, once per charge cycle. */
	if ((b->s.status1 & 7) != 5 || !(b->s.usb & BIT(4)))
		b->full_anchor = false;
	if (!b->full_anchor && (b->s.status1 & 7) == 5 && (b->s.usb & BIT(4)) &&
	    b->s.uv >= 4400000 && b->s.temp_dc >= 0 && b->s.temp_dc <= 450) {
		b->charge_uams = full;
		b->counter_gap = false;
		b->charge_unknown = false;
		b->full_anchor = true;
	}
	b->last_ms = now;
	b->last_ua = b->s.ua;
}

static int classify(const struct a9_sample *s)
{
	if (!(s->usb & BIT(4)) || !(s->apsd & BIT(0)))
		return POWER_SUPPLY_USB_TYPE_UNKNOWN;
	switch (stock_apsd_source(s->source, s->apsd)) {
	case BIT(0): return POWER_SUPPLY_USB_TYPE_SDP;
	case BIT(2): return POWER_SUPPLY_USB_TYPE_CDP;
	case 0x02: /* OCP */
	case 0x08: /* DCP */
	case 0x28: /* HVDCP2; expose as DCP without QC negotiation. */
	case 0x48: /* HVDCP3 */
		return POWER_SUPPLY_USB_TYPE_DCP;
	default: return POWER_SUPPLY_USB_TYPE_UNKNOWN;
	}
}

/* Stock permits data only on SDP/CDP/FLOAT after APSD, never OCP/DCP.
 * A FLOAT source must be allowed to enumerate to identify a real host.
 */
static bool usb_data_present(const struct a9_sample *s)
{
	unsigned int source = stock_apsd_source(s->source, s->apsd);

	return (s->usb & BIT(4)) && (s->apsd & BIT(0)) &&
		(source == 1 || source == 4 || source == 0x10);
}

/* Only the freezable awake worker calls this. The selected legacy glue writes
 * QSCRATCH in its notifier without a PM get; never notify from battery PM
 * callbacks, which can run while the consumer's clocks are off. That glue
 * initially forces VBUS even when both extcon cables are false. Re-publish on
 * the existing 1Hz worker to cover deferred probe/rebind with no new timer,
 * and immediately after resume once all devices and workqueues have thawed.
 */
static void publish_usb_data_locked(struct battery *b)
{
	int ret;

	if (!b->extcon || !b->usb_sample_valid)
		return;
	ret = extcon_set_state_sync(b->extcon, EXTCON_USB, usb_data_present(&b->s));
	if (ret)
		dev_warn_ratelimited(b->dev, "USB extcon sync: %d\n", ret);
}

/* Stock three-state override, not the older public SMB5 boolean helper.
 * 0 = APSD auto, 1 = USB51, 2 = software high-current selector.
 */
static int input_mode(struct battery *b, int mode)
{
	int ret = update(b, 0x1366, BIT(0), mode == 1 ? 0 : BIT(0));

	if (!ret)
		ret = update(b, 0x1342, BIT(0), mode == 1 ? BIT(0) : 0);
	if (!ret)
		ret = update(b, 0x1365, BIT(4), mode == 2 ? BIT(4) : 0);
	return ret;
}

static void log_input_change(struct battery *b, int ua, int mode)
{
	unsigned int source = b->s.source & 0x7f;

	if (!b->input_logged || source != b->logged_source ||
	    ua != b->logged_ua || mode != b->logged_mode) {
		dev_info(b->dev, "USB source=0x%02x input=%duA mode=%d\n",
			 source, ua, mode);
		b->input_logged = true;
		b->logged_source = source;
		b->logged_ua = ua;
		b->logged_mode = mode;
	}
}

static int input_policy(struct battery *b)
{
	struct a9_sample *s = &b->s;
	int ua, mode, ret;
	unsigned int source = stock_apsd_source(s->source, s->apsd);
	bool sdp = source == 1;
	bool floating = source == 0x10;

	if (b->drain_user_suspend) {
		b->input_ua = 0;
		b->applied_ua = -1;
		return update(b, 0x1340, BIT(0), BIT(0));
	}
	if (!(s->usb & BIT(4))) {
		/* Stock starts SDP at 500 mA; USB vbus_draw supplies later votes. */
		b->usb_ua = 500000;
		b->usb_voted = false;
		b->input_ua = 0;
		b->applied_ua = -1;
		return 0;
	}
	if ((s->otg & 1) || (s->usb & 0x0f)) {
		b->input_ua = 0;
		b->applied_ua = -1;
		return 0;
	}
	/* A FLOAT source that the USB stack can enumerate is really an SDP. */
	if (floating && b->usb_voted) {
		sdp = true;
		b->usb_type = POWER_SUPPLY_USB_TYPE_SDP;
	}
	ua = stock_input_current(sdp ? 1 : source, s->apsd,
				 b->usb_ua, b->dcp_ua, b->float_ua);
	mode = ua > 900000 || (floating && !sdp) ? 2 :
		sdp ? 0 : 1;
	if (ua == b->applied_ua && mode == b->applied_mode) {
		log_input_change(b, ua, mode);
		return 0;
	}
	/* Program the ceiling before selecting HC. Keep AICL and BC1.2 enabled. */
	ret = update(b, 0x1370, 0xff, ua / 50000);
	if (!ret)
		ret = update(b, 0x1363, 0x07, floating && sdp ? BIT(0) : 0);
	if (!ret && mode != 2)
		ret = update(b, 0x1366, 0x06, stock_usb51_options(ua));
	/* Stock set_sdp_current selects USB51 before set_icl_current restores auto. */
	if (!ret && mode == 0)
		ret = input_mode(b, 1);
	if (!ret)
		ret = input_mode(b, mode);
	/* Like stock, <=25 mA means USB suspend. Configure before resuming. */
	if (!ret)
		ret = update(b, 0x1340, BIT(0), ua ? 0 : BIT(0));
	if (!ret && ua && mode != 2) {
		ret = regmap_read(b->map, 0x110b, &s->powerpath);
		if (!ret && !(s->powerpath & BIT(6)))
			/* Stock smblib_run_aicl(0): self-clearing rerun, not a new limit. */
			ret = regmap_update_bits(b->map, 0x1644, BIT(0), BIT(0));
	}
	if (!ret) {
		b->input_ua = ua;
		b->applied_ua = ua;
		b->applied_mode = mode;
		log_input_change(b, ua, mode);
	}
	return ret;
}

static int charge_policy(struct battery *b)
{
	struct a9_sample *s = &b->s;
	int ret, fcc, fv;

	stock_jeita(s->temp_dc, &fcc, &fv);
	b->health = POWER_SUPPLY_HEALTH_GOOD;
	if (b->fault)
		b->health = POWER_SUPPLY_HEALTH_UNSPEC_FAILURE;
	else if (s->temp_dc < 0 || (s->status7 & (BIT(2) | BIT(0))))
		b->health = POWER_SUPPLY_HEALTH_COLD;
	else if (s->temp_dc > 530 || (s->status7 & (BIT(3) | BIT(1))) || s->die || s->conn)
		b->health = POWER_SUPPLY_HEALTH_OVERHEAT;
	else if (a9_battery_overvoltage(s))
		b->health = POWER_SUPPLY_HEALTH_OVERVOLTAGE;
	if (!(s->usb & BIT(4)) || b->drain_user_suspend || b->fault || b->health != POWER_SUPPLY_HEALTH_GOOD || !fcc ||
	    (s->batif & 0x30) || !(s->qg & BIT(0)) || (s->otg & 1) ||
	    (s->usb & 0x0f))
		return stop(b);
	/* Lower current before changing FV across bands.
	 * Secondary remains disabled: primary FCC is the total permitted FCC.
	 */
	ret = update(b, 0x1061, 0xff, min((int)s->fcc_raw, fcc / 50000));
	if (!ret)
		ret = update(b, 0x1070, 0xff, (fv - 3600000) / 10000);
	if (!ret)
		ret = update(b, 0x1061, 0xff, fcc / 50000);
	if (!ret && (s->usb & BIT(4)))
		ret = regmap_write(b->map, 0x1643, BIT(0)); /* self-clearing pet */
	/* Stock uses 98% recharge. This fallback owns that decision in software,
	 * since the inherited QG monotonic byte is not a live hardware SOC.
	 */
	if (!ret && fv == 4450000 && (s->status1 & 7) == 5 && b->seeded && !b->counter_gap &&
	    b->charge_uams <= div_s64((s64)b->fcc_uah * 3600000 * 98, 100))
		ret = update(b, 0x1042, BIT(0), 0);
	if (!ret)
		ret = update(b, 0x1042, BIT(0), BIT(0));
	return ret;
}

#include "pmi632-drain.h"

/* Called under lock. Compare against the last published snapshot so that a
 * small temperature drift eventually notifies without one event per ADC step.
 * Do not compare raw voltage/current: those change on essentially every poll. */
static unsigned int changed_supplies(struct battery *b)
{
	struct battery_notice bat = {
		.status = b->status, .health = b->health,
		.present = !(b->s.batif & 0x30) && (b->s.qg & 1),
		.capacity = soc_valid(b) ? div64_s64(b->charge_uams * 100 +
			(s64)b->fcc_uah * 1800000, (s64)b->fcc_uah * 3600000) : -ENODATA,
		.temp_dc = b->s.temp_dc, .error = b->error,
		.fv_raw = b->s.fv_raw, .fcc_raw = b->s.fcc_raw,
	};
	struct usb_notice usb = {
		.present = !!(b->s.usb & BIT(4)),
		.online = a9_observed_online(&b->s), .type = b->usb_type,
		.input_ua = b->input_ua, .error = b->error,
		.icl_raw = b->s.icl_raw, .options = b->icl_options,
		.override = b->icl_override, .suspended = b->s.suspend & 1,
	};
	struct battery_notice *old = &b->bat_notice;
	struct usb_notice *ou = &b->usb_notice;
	unsigned int changed = 0;
	/* Preserve cable-edge evidence even with event_debug and dynamic debug off. */
	if (b->usb_notified && (usb.present != ou->present ||
	    (event_debug && usb.online != ou->online)))
		dev_info(b->dev, "A9_USB_POWER present=%d->%d online=%d->%d suspend=0x%x powerpath=0x%x input=%d\n",
			 ou->present, usb.present, ou->online, usb.online,
			 b->s.suspend, b->s.powerpath, b->input_ua);

	if (event_debug && b->bat_notified && bat.status != old->status)
		dev_info(b->dev, "A9_BAT_STATUS status=%d->%d state=%u status5=0x%x status7=0x%x enabled=%u online=%d current_ua=%d fault=%d\n",
			 old->status, bat.status, b->s.status1 & 7, b->s.status5, b->s.status7,
			 b->s.enabled & 1, a9_observed_online(&b->s), b->s.ua, b->fault);

	if (!b->bat_notified || bat.status != old->status ||
	    bat.health != old->health || bat.present != old->present ||
	    bat.capacity != old->capacity || abs(bat.temp_dc - old->temp_dc) >= 10 ||
	    bat.error != old->error || bat.fv_raw != old->fv_raw || bat.fcc_raw != old->fcc_raw) {
		b->bat_notice = bat;
		b->bat_notified = true;
		changed |= BIT(0);
	}
	if (!b->usb_notified || usb.present != ou->present || usb.online != ou->online ||
	    usb.type != ou->type || usb.input_ua != ou->input_ua || usb.error != ou->error ||
	    usb.icl_raw != ou->icl_raw || usb.options != ou->options ||
	    usb.override != ou->override || usb.suspended != ou->suspended) {
		b->usb_notice = usb;
		b->usb_notified = true;
		changed |= BIT(1);
	}
	return changed;
}

/* Called with the lock held, including the final pre-sleep and first resumed
 * sample. The charger retains these hardware selectors while the CPU sleeps. */
static int refresh_locked(struct battery *b)
{
	struct a9_sample s = {};
	s64 now = ktime_to_ms(ktime_get_boottime());
	int ret;

	ret = sample(b, &s);
	b->usb_sample_valid = !ret;
	if (!ret) {
		b->s = s;
		b->usb_type = classify(&s);
		if (!b->seeded) {
			int seed_ret = seed_counter(b);

			if (seed_ret)
				dev_warn_ratelimited(b->dev, "SOC seed unavailable: %d\n", seed_ret);
		}
		if (b->seeded) {
			count_charge(b, now);
			reconcile_rest_locked(b, now);
		}
		if (!b->fault)
			ret = input_policy(b);
		if (!ret)
			ret = charge_policy(b);
		/* Report the post-policy selectors and enable state, not old samples. */
		if (!ret)
			ret = regmap_read(b->map, 0x1370, &b->s.icl_raw);
		if (!ret)
			ret = regmap_read(b->map, 0x1366, &b->icl_options);
		if (!ret)
			ret = regmap_read(b->map, 0x1365, &b->icl_override);
		if (!ret)
			ret = regmap_read(b->map, 0x1042, &b->s.enabled);
		if (!ret)
			ret = regmap_read(b->map, 0x1340, &b->s.suspend);
		if (!ret)
			ret = regmap_read(b->map, 0x110b, &b->s.powerpath);
		if (ret)
			b->fault = true;
	}
	if (ret) {
		b->fault = true;
		b->counter_gap = true;
		b->charge_unknown = true;
		b->health = POWER_SUPPLY_HEALTH_UNSPEC_FAILURE;
		stop(b);
		if (b->drain_active) {
			b->drain_error = ret;
			drain_restore_locked(b);
		}
		dev_err_ratelimited(b->dev, "battery sample/policy: %d\n", ret);
	}
	b->error = ret;
	b->status = a9_reported_status(&b->s, b->fault);
	return ret;
}

static void notify_supplies(struct battery *b, unsigned int changed)
{
	if (changed & BIT(0))
		power_supply_changed(b->bat);
	if (changed & BIT(1))
		power_supply_changed(b->usb);
}

static void poll(struct work_struct *work)
{
	struct battery *b = container_of(to_delayed_work(work), struct battery, work);
	unsigned int changed;

	mutex_lock(&b->lock);
	if (READ_ONCE(b->stopped)) {
		mutex_unlock(&b->lock);
		return;
	}
	refresh_locked(b);
	publish_usb_data_locked(b);
	changed = changed_supplies(b);
	mutex_unlock(&b->lock);
	notify_supplies(b, changed);
	if (!READ_ONCE(b->stopped))
		queue_delayed_work(system_freezable_wq, &b->work, HZ);
}

static enum power_supply_property bat_props[] = {
	POWER_SUPPLY_PROP_STATUS, POWER_SUPPLY_PROP_HEALTH, POWER_SUPPLY_PROP_PRESENT,
	POWER_SUPPLY_PROP_TECHNOLOGY, POWER_SUPPLY_PROP_VOLTAGE_NOW,
	POWER_SUPPLY_PROP_CURRENT_NOW, POWER_SUPPLY_PROP_TEMP, POWER_SUPPLY_PROP_CAPACITY,
	POWER_SUPPLY_PROP_CHARGE_COUNTER, POWER_SUPPLY_PROP_CHARGE_FULL_DESIGN,
	POWER_SUPPLY_PROP_CHARGE_FULL, POWER_SUPPLY_PROP_MODEL_NAME,
	POWER_SUPPLY_PROP_CONSTANT_CHARGE_VOLTAGE_MAX,
	POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT_MAX,
};

static int bat_get(struct power_supply *psy, enum power_supply_property prop,
		   union power_supply_propval *v)
{
	struct battery *b = power_supply_get_drvdata(psy);
	int ret = 0;

	mutex_lock(&b->lock);
	switch (prop) {
	case POWER_SUPPLY_PROP_MODEL_NAME: v->strval = "A9-PMI632-sampled-CC-POC"; break;
	case POWER_SUPPLY_PROP_STATUS: v->intval = b->status; break;
	case POWER_SUPPLY_PROP_HEALTH: v->intval = b->health; break;
	case POWER_SUPPLY_PROP_PRESENT: v->intval = !(b->s.batif & 0x30) && (b->s.qg & 1); break;
	case POWER_SUPPLY_PROP_TECHNOLOGY: v->intval = POWER_SUPPLY_TECHNOLOGY_LION; break;
	case POWER_SUPPLY_PROP_VOLTAGE_NOW: v->intval = b->s.uv; break;
	case POWER_SUPPLY_PROP_CURRENT_NOW: v->intval = b->s.ua; break;
	case POWER_SUPPLY_PROP_TEMP: v->intval = b->s.temp_dc; break;
	/* Unknown coverage is neither empty nor a fresh cached percentage. */
	case POWER_SUPPLY_PROP_CAPACITY:
		if (!soc_valid(b))
			ret = -ENODATA;
		else
			v->intval = div64_s64(b->charge_uams * 100 +
				(s64)b->fcc_uah * 1800000, (s64)b->fcc_uah * 3600000);
		break;
	case POWER_SUPPLY_PROP_CHARGE_COUNTER:
		if (!soc_valid(b))
			ret = -ENODATA;
		else
			v->intval = div_s64(b->charge_uams, 3600000);
		break;
	case POWER_SUPPLY_PROP_CHARGE_FULL:
	case POWER_SUPPLY_PROP_CHARGE_FULL_DESIGN: v->intval = b->fcc_uah; break;
	case POWER_SUPPLY_PROP_CONSTANT_CHARGE_VOLTAGE_MAX: v->intval = 3600000 + b->s.fv_raw * 10000; break;
	case POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT_MAX: v->intval = b->s.fcc_raw * 50000; break;
	default: ret = -EINVAL;
	}
	if (b->error && prop != POWER_SUPPLY_PROP_MODEL_NAME &&
	    prop != POWER_SUPPLY_PROP_HEALTH && prop != POWER_SUPPLY_PROP_CAPACITY)
		ret = -ENODATA;
	mutex_unlock(&b->lock);
	return ret;
}

static enum power_supply_property usb_props[] = {POWER_SUPPLY_PROP_PRESENT,
	POWER_SUPPLY_PROP_ONLINE, POWER_SUPPLY_PROP_USB_TYPE, POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,
	POWER_SUPPLY_PROP_CURRENT_MAX, POWER_SUPPLY_PROP_VOLTAGE_NOW,
	POWER_SUPPLY_PROP_VOLTAGE_MAX};

static int usb_get(struct power_supply *psy, enum power_supply_property prop,
		   union power_supply_propval *v)
{
	struct battery *b = power_supply_get_drvdata(psy);
	int ret = 0;

	mutex_lock(&b->lock);
	switch (prop) {
	case POWER_SUPPLY_PROP_PRESENT: v->intval = !!(b->s.usb & BIT(4)); break;
	case POWER_SUPPLY_PROP_ONLINE: v->intval = a9_observed_online(&b->s); break;
	case POWER_SUPPLY_PROP_USB_TYPE: v->intval = b->usb_type; break;
	case POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT:
		if (!(b->s.usb & BIT(4)) || (b->s.suspend & 1))
			v->intval = 0;
		else if (b->icl_override & BIT(4))
			v->intval = b->s.icl_raw * 50000;
		else
			v->intval = b->icl_options & BIT(1) ?
				(b->icl_options & BIT(2) ? 900000 : 500000) :
				(b->icl_options & BIT(2) ? 150000 : 100000);
		break;
	case POWER_SUPPLY_PROP_CURRENT_MAX: v->intval = b->input_ua; break;
	case POWER_SUPPLY_PROP_VOLTAGE_NOW: v->intval = b->s.vbus_uv; break;
	case POWER_SUPPLY_PROP_VOLTAGE_MAX: v->intval = 5000000; break;
	default: ret = -EINVAL;
	}
	if (b->error)
		ret = -ENODATA;
	mutex_unlock(&b->lock);
	return ret;
}

/* DWC3's existing vbus_draw work calls this after reset/config/suspend. */
static int usb_set(struct power_supply *psy, enum power_supply_property prop,
		   const union power_supply_propval *v)
{
	struct battery *b = power_supply_get_drvdata(psy);
	bool changed;
	int ua;

	if (prop != POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT || v->intval < 0)
		return -EINVAL;
	mutex_lock(&b->lock);
	ua = stock_usb_current(v->intval);
	changed = b->usb_ua != ua || (v->intval > 25000 && !b->usb_voted);
	b->usb_ua = ua;
	if (v->intval > 25000)
		b->usb_voted = true;
	mutex_unlock(&b->lock);
	if (changed && !READ_ONCE(b->stopped))
		mod_delayed_work(system_freezable_wq, &b->work, 0);
	return 0;
}

static int usb_writeable(struct power_supply *psy, enum power_supply_property prop)
{
	return prop == POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT;
}

static const struct power_supply_desc bat_desc = {
	.name = "battery", .type = POWER_SUPPLY_TYPE_BATTERY,
	.properties = bat_props, .num_properties = ARRAY_SIZE(bat_props), .get_property = bat_get,
};
static const struct power_supply_desc usb_desc = {
	.name = "a9-usb", .type = POWER_SUPPLY_TYPE_USB,
	.properties = usb_props, .num_properties = ARRAY_SIZE(usb_props), .get_property = usb_get,
	.set_property = usb_set, .property_is_writeable = usb_writeable,
	.usb_types = BIT(POWER_SUPPLY_USB_TYPE_UNKNOWN) | BIT(POWER_SUPPLY_USB_TYPE_SDP) |
		BIT(POWER_SUPPLY_USB_TYPE_CDP) | BIT(POWER_SUPPLY_USB_TYPE_DCP),
};

static void cleanup(void *data)
{
	struct battery *b = data;

	WRITE_ONCE(b->removing, true);
	WRITE_ONCE(b->stopped, true);
	alarm_cancel(&b->policy_alarm);
	while (b->nr_wake_irqs) {
		int irq = b->wake_irqs[--b->nr_wake_irqs];

		disable_irq(irq);
		disable_irq_wake(irq);
	}
	cancel_delayed_work_sync(&b->work);
	mutex_lock(&b->lock);
	drain_restore_locked(b);
	stop(b);
	alarm_cancel(&b->drain_alarm);
	mutex_unlock(&b->lock);
	cancel_work_sync(&b->drain_work);
	pm_relax(b->dev);
}

/* Unlike telemetry uevents, these are physical cable/fault/comparator events.
 * A bounded event covers queued work; system resume itself runs policy before
 * returning. Never touch the SPMI bus from an alarm or a suspended IRQ path. */
static void policy_alarm(struct alarm *alarm, ktime_t now)
{
	struct battery *b = container_of(alarm, struct battery, policy_alarm);

	pm_wakeup_event(b->dev, 2000);
}

static const char * const wake_irq_names[] = {
	"usbin-plugin", "usbin-src-change", "usbin-ov", "usbin-uv",
	"chg-state-change", "chgr-error", "bat-temp", "bat-ov",
	"bat-therm-or-id-missing", "bat-terminal-missing",
	"temp-change", "wdog-bark", "wdog-snarl",
};

static irqreturn_t charger_irq(int irq, void *data)
{
	struct battery *b = data;
	unsigned int stat;
	int ret;

	if (READ_ONCE(b->removing))
		return IRQ_HANDLED;
	/* Stock PMI632 has no SW_THERM_REGULATION_WA. Snarl is not a
	 * charger-source change or watchdog pet request (bark is). Its stock
	 * status-change reporting is covered by our normal sample/notice path.
	 * Keep its hardware wake IRQ, with the stock 8s selector, but no extra
	 * wake vote, input reprogramming or immediate policy work per snarl.
	 */
	if (irq == b->wake_irqs[12])
		return IRQ_HANDLED;
	mutex_lock(&b->lock);
	if (irq == b->wake_irqs[2]) {
		/* Stock handles both edges and distinguishes transient USBOV from
		 * a real asserted comparator at USBIN INT_RT_STS bit 3. A falling
		 * or stale IRQ alone is not evidence of a new input-source policy.
		 * Retain hardware OV protection and run normal policy on real edges
		 * (or a read failure); never invalidate ICL just for this IRQ.
		 */
		ret = regmap_read(b->map, 0x1310, &stat);
		if (!ret && b->usbin_ov == !!(stat & BIT(3))) {
			mutex_unlock(&b->lock);
			return IRQ_HANDLED;
		}
		if (!ret)
			b->usbin_ov = !!(stat & BIT(3));
	} else {
		b->applied_ua = -1;
	}
	/* Both cable edges invalidate the previous host's enumeration vote. */
	if (irq == b->wake_irqs[0]) {
		b->usb_voted = false;
		b->usb_ua = 500000;
	}
	mutex_unlock(&b->lock);
	pm_wakeup_event(b->dev, 2000);
	if (!READ_ONCE(b->stopped))
		mod_delayed_work(system_freezable_wq, &b->work, 0);
	return IRQ_HANDLED;
}

static int request_wake_irqs(struct platform_device *pdev, struct battery *b)
{
	unsigned int i;
	int irq, ret;

	for (i = 0; i < ARRAY_SIZE(wake_irq_names); i++) {
		irq = platform_get_irq_byname(pdev, wake_irq_names[i]);
		if (irq < 0)
			return irq;
		b->wake_irqs[i] = irq;
		ret = devm_request_threaded_irq(b->dev, irq, NULL, charger_irq,
				IRQF_ONESHOT, wake_irq_names[i], b);
		if (ret)
			return ret;
		ret = enable_irq_wake(irq);
		if (ret)
			return ret;
		b->nr_wake_irqs++;
	}
	return 0;
}

static int probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	const struct qcom_spmi_pmic *pmic = qcom_pmic_get(dev);
	/* Telemetry publication must not create a wake vote. Physical PMIC IRQs
	 * and the attached-only policy alarm below own the actual wake events. */
	struct power_supply_config cfg = { .no_wakeup_source = true };
	struct battery *b;
	unsigned int type, subtype;
	/* Stock hard thresholds HOT then COLD (BE16); secondary override OFF;
	 * watchdog charge-disable on bite, no AFP; stock 768-minute safety timer.
	 * Hardware termination configuration is preserved, not guessed from QG iterm.
	 */
	static const unsigned int cables[] = { EXTCON_USB, EXTCON_USB_HOST, EXTCON_NONE };
	static const u8 hard[] = {0x0c, 0xa0, 0x36, 0xb9};
	static const u8 soft[] = {0x0f, 0xdc, 0x2a, 0xac};
	u8 check[4];
	int ret;

	if (IS_ERR(pmic))
		return PTR_ERR(pmic);
	if (pmic->subtype != PMI632_SUBTYPE || initial_soc < -1 || initial_soc > 100)
		return -EINVAL;
	b = devm_kzalloc(dev, sizeof(*b), GFP_KERNEL);
	if (!b)
		return -ENOMEM;
	b->dev = dev;
	b->stopped = true; /* IRQs cannot queue work until probe has completed. */
	b->usb_ua = 500000;
	b->applied_ua = -1;
	b->dcp_ua = 2000000;
	b->float_ua = 900000;
	device_property_read_u32(dev, "qcom,usb-icl-ua", &b->dcp_ua);
	device_property_read_u32(dev, "qcom,float-icl-ua", &b->float_ua);
	if (b->dcp_ua < 100000 || b->dcp_ua > 2200000 || b->dcp_ua % 50000 ||
	    b->float_ua < 100000 || b->float_ua > 2200000 || b->float_ua % 50000)
		return -EINVAL;
	b->map = dev_get_regmap(dev->parent, NULL);
	if (!b->map)
		return -ENODEV;
	ret = regmap_read(b->map, 0x4804, &type);
	if (ret)
		return ret;
	ret = regmap_read(b->map, 0x4805, &subtype);
	if (ret)
		return ret;
	if (type != 0x0d || (subtype != 3 && subtype != 4))
		return -ENODEV;
	b->scale = subtype == 3 ? 152588 : 305176;
	b->therm = devm_iio_channel_get(dev, "batt-therm-voltage");
	if (IS_ERR(b->therm))
		return dev_err_probe(dev, PTR_ERR(b->therm), "battery NTC\n");
	b->vbus = devm_iio_channel_get(dev, "usb-voltage");
	if (IS_ERR(b->vbus))
		return dev_err_probe(dev, PTR_ERR(b->vbus), "USB voltage\n");
	b->die = devm_iio_channel_get(dev, "die-temp");
	if (IS_ERR(b->die))
		return dev_err_probe(dev, PTR_ERR(b->die), "die temperature\n");
	mutex_init(&b->lock);
	INIT_DELAYED_WORK(&b->work, poll);
	INIT_WORK(&b->drain_work, drain_work);
	alarm_init(&b->drain_alarm, ALARM_BOOTTIME, drain_alarm);
	alarm_init(&b->policy_alarm, ALARM_BOOTTIME, policy_alarm);
	ret = devm_device_init_wakeup(dev);
	if (ret)
		return ret;
	platform_set_drvdata(pdev, b);
	ret = stop(b);
	if (ret)
		return ret;
	ret = regmap_bulk_write(b->map, 0x1098, hard, sizeof(hard));
	if (!ret)
		ret = regmap_bulk_read(b->map, 0x1098, check, sizeof(check));
	if (!ret && memcmp(hard, check, sizeof(hard)))
		ret = -EIO;
	if (!ret)
		ret = regmap_bulk_write(b->map, 0x1094, soft, sizeof(soft));
	if (!ret)
		ret = regmap_bulk_read(b->map, 0x1094, check, sizeof(check));
	if (!ret && memcmp(soft, check, sizeof(soft)))
		ret = -EIO;
	if (!ret)
		ret = update(b, 0x1648, 0x1f, BIT(3));
	if (!ret)
		/* Stock default snarl selector 7 = 8s, not inherited 0 = 62.5ms.
		 * Retain the existing 16s bark, 8s bite and charge-disable on bite.
		 */
		ret = update(b, 0x1653, 0xff, BIT(7) | 0x70 | 0x03);
	if (!ret)
		ret = update(b, 0x1651, BIT(7) | BIT(6) | BIT(1), BIT(6) | BIT(1));
	if (!ret)
		ret = update(b, 0x10a2, 0x03, 0x02);
	/* No autonomous SOC comparison against a stale firmware QG_SOC byte. */
	if (!ret)
		ret = update(b, 0x1051, 0x06, 0);
	if (ret)
		return ret;
	cfg.drv_data = b;
	cfg.fwnode = dev_fwnode(dev);
	b->error = -ENODATA;
	b->health = POWER_SUPPLY_HEALTH_UNKNOWN;
	cfg.attr_grp = drain_bat_groups;
	b->bat = devm_power_supply_register(dev, &bat_desc, &cfg);
	if (IS_ERR(b->bat))
		return PTR_ERR(b->bat);
	cfg.attr_grp = drain_usb_groups;
	b->usb = devm_power_supply_register(dev, &usb_desc, &cfg);
	if (IS_ERR(b->usb))
		return PTR_ERR(b->usb);
	/* The legacy consumer also registers USB_HOST. Publish it permanently
	 * false: this driver implements gadget VBUS notification, not OTG power.
	 */
	b->extcon = devm_extcon_dev_allocate(dev, cables);
	if (IS_ERR(b->extcon))
		return PTR_ERR(b->extcon);
	ret = devm_extcon_dev_register(dev, b->extcon);
	if (ret)
		return ret;
	ret = request_wake_irqs(pdev, b);
	if (ret) {
		cleanup(b); /* Before devres frees any successfully requested IRQ. */
		return dev_err_probe(dev, ret, "charger wake IRQs (R125 DT required)\n");
	}
	ret = devm_add_action_or_reset(dev, cleanup, b);
	if (ret)
		return ret;
	WRITE_ONCE(b->stopped, false);
	queue_delayed_work(system_freezable_wq, &b->work, 0);
	return 0;
}

static int suspend(struct device *dev)
{
	struct battery *b = dev_get_drvdata(dev);
	unsigned int changed, wake_ms = 5000;
	u8 raw[2];
	int ret;

	WRITE_ONCE(b->stopped, true);
	cancel_delayed_work_sync(&b->work);
	mutex_lock(&b->lock);
	/* Recheck all software limits immediately before freezing their worker.
	 * Do not disable charge-enable or USBIN on an attached, healthy charger.
	 * Hard hot/cold comparators, FCC/FV/ICL, termination, watchdog bite and
	 * safety timer remain enabled in hardware. Soft bands, die/connector/OV
	 * qualification use physical wake IRQs plus a five-second RTC fallback.
	 * 0x1653=0xf3 selects 8s snarl, 16s bark then 8s bite; 0x1651 enables bark
	 * and plugin timing, with charge-disable on bite and AFP disabled.
	 * Healthy refresh pets before sleep and on every resume. Five seconds
	 * is below even the 8s bite stage, leaving a 3s RTC deadline after 2s
	 * of other PM work (alarmtimer refuses less than 2s). Longer PM delay
	 * may still abort suspend safely; do not bypass its wakeup checks.
	 */
	ret = refresh_locked(b);
	/* Both attached safety policy and unplugged QG coverage need RTC wake. */
	if (!ret && !alarmtimer_get_rtcdev())
		ret = -ENODEV;
	if (!ret && !(b->s.usb & BIT(4)))
		ret = stop(b); /* Unplugged charge-enable policy is unchanged. */
	b->sleep_unknown = b->charge_unknown || b->counter_gap;
	b->sleep_qg = false;
	b->sleep_usb = !!(b->s.usb & BIT(4));
	b->sleep_started_ms = ktime_to_ms(ktime_get_boottime());
	b->sleep_s3_valid = !regmap_bulk_read(b->map, 0x4874, raw, sizeof(raw));
	b->sleep_s3_raw = b->sleep_s3_valid ? get_unaligned_le16(raw) : 0;
	/* Reuse the volatile batch reader only when no diagnostic collector owns
	 * QG. Its inactive result fields are otherwise not publicly readable.
	 */
	if (!ret && b->seeded &&
	    !b->drain_active && !b->drain_held && !b->drain_restore_pending) {
		b->drain_raw_ms = 0;
		b->drain_sample_ms = 0;
		b->sleep_qg = !drain_capture_locked(b, true);
		if (b->sleep_qg)
			wake_ms = min(wake_ms, b->drain_cfg.wake_ms);
		if (b->drain_held) {
			b->fault = true;
			stop(b);
			ret = -EIO;
			drain_arm_locked(b);
		}
	}
	/* Defer transient in-flight SOC invalidation notifications to resume. */
	changed = changed_supplies(b);
	b->counter_gap = true;
	b->charge_unknown = true;
	/* Keep telemetry and internal baseline; CAPACITY is unavailable until
	 * covered QG data or qualified OCV reconciles the missing interval. */
	b->last_ms = 0;
	/* Wake before FIFO/S3 coverage expires; never fill an overflow by time. */
	if (!ret)
		alarm_start_timer(&b->policy_alarm, ms_to_ktime(wake_ms), true);
	mutex_unlock(&b->lock);
	notify_supplies(b, changed);
	if (ret) {
		WRITE_ONCE(b->stopped, false);
		queue_delayed_work(system_freezable_wq, &b->work, 0);
	}
	return ret;
}

static int resume(struct device *dev)
{
	struct battery *b = dev_get_drvdata(dev);
	unsigned int changed;

	alarm_cancel(&b->policy_alarm);
	mutex_lock(&b->lock);
	if (b->sleep_qg) {
		if (!drain_capture_locked(b, false)) {
			s64 full = (s64)b->fcc_uah * 3600000;

			b->charge_uams = clamp_t(s64, b->charge_uams -
				div_s64(b->drain_raw_ms * b->scale, 1000), 0, full);
			b->charge_unknown = b->sleep_unknown;
		} else {
			dev_warn_ratelimited(b->dev, "A9_SOC sleep coverage missing; OCV required\n");
		}
		if (b->drain_held) {
			b->fault = true;
			stop(b);
			drain_arm_locked(b);
		}
		b->sleep_qg = false;
	}
	b->counter_gap = false;
	b->last_ms = 0; /* First new sample rebaselines; never integrate sleep. */
	/* Force a fresh APSD/R121 decision even when the final source equals the
	 * pre-sleep source. Keep lower USB votes; cap inherited SDP votes to the
	 * stock initial 500mA until the USB stack votes again after resume. */
	b->applied_ua = -1;
	b->usb_ua = min(b->usb_ua, 500000);
	if (!refresh_locked(b))
		reconcile_s3_locked(b);
	changed = changed_supplies(b);
	mutex_unlock(&b->lock);
	notify_supplies(b, changed);
	WRITE_ONCE(b->stopped, false);
	queue_delayed_work(system_freezable_wq, &b->work, 0);
	return 0;
}

static DEFINE_SIMPLE_DEV_PM_OPS(pm_ops, suspend, resume);
static const struct of_device_id matches[] = {
	{ .compatible = "hisense,hlte556n-pmi632-battery" }, {}
};
MODULE_DEVICE_TABLE(of, matches);
static void shutdown(struct platform_device *pdev) { cleanup(platform_get_drvdata(pdev)); }
static struct platform_driver a9_battery_driver = {
	.probe = probe, .shutdown = shutdown,
	.driver = { .name = "pmi632-battery", .of_match_table = matches, .pm = pm_sleep_ptr(&pm_ops) },
};
module_platform_driver(a9_battery_driver);
MODULE_LICENSE("GPL");
MODULE_VERSION("r132-r9");
MODULE_DESCRIPTION("A9 PMI632 sampled coulomb counter and stock-profile charging POC");
