#include <linux/a9_boot_deadline.h>
// SPDX-License-Identifier: GPL-2.0
// Copyright (c) 2017-18 Linaro Limited

#include <linux/delay.h>
#include <linux/errno.h>
#include <linux/moduleparam.h>
#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_platform.h>
#include <linux/platform_device.h>
#include <linux/reboot.h>
#include <linux/reboot-mode.h>
#include <linux/regmap.h>

#define PON_SOFT_RB_SPARE		0x8f

#define GEN1_REASON_SHIFT		2
#define GEN2_REASON_SHIFT		1

#define NO_REASON_SHIFT			0

struct qcom_pon {
	struct device *dev;
	struct regmap *regmap;
	u32 baseaddr;
	struct reboot_mode_driver reboot_mode;
	long reason_shift;
};

static int qcom_pon_reboot_mode_write(struct reboot_mode_driver *reboot,
				    unsigned int magic)
{
	struct qcom_pon *pon = container_of
			(reboot, struct qcom_pon, reboot_mode);
	int ret;

	ret = regmap_update_bits(pon->regmap,
				 pon->baseaddr + PON_SOFT_RB_SPARE,
				 GENMASK(7, pon->reason_shift),
				 magic << pon->reason_shift);
	if (ret < 0)
		dev_err(pon->dev, "update reboot mode bits failed\n");

	return ret;
}

/*
 * Bring-up beacon (Hisense A9). The reason field of PON SOFT_RB_SPARE
 * survives a PS_HOLD reset, and the bootloader acts on it at the next boot
 * (on the A9: 1 = recovery, 2 = fastboot; measured in its ABL). Writing it
 * early lets the kernel decide where ANY later reset lands - a panic, a
 * watchdog bite, or a reboot(2) without a mode, none of which write a reason
 * themselves:
 *   qcom_pon.beacon=<n>    written at probe (-1, the default: off)
 *   /sys/module/qcom_pon/parameters/beacon
 *                          write: set the reason now; read: the reason field
 *                          as the PMIC holds it (read back over SPMI)
 * The value the register held before the probe write is logged, which shows
 * whether the boot chain cleared the previous reason.
 */
static struct qcom_pon *beacon_pon;
static int beacon = -1;

static int qcom_pon_beacon_write(struct qcom_pon *pon, int val)
{
	if (val < 0 || val > (int)(GENMASK(7, pon->reason_shift) >> pon->reason_shift))
		return -ERANGE;
	return qcom_pon_reboot_mode_write(&pon->reboot_mode, val);
}

static int qcom_pon_beacon_read(struct qcom_pon *pon, unsigned int *val)
{
	unsigned int reg;
	int ret;

	ret = regmap_read(pon->regmap, pon->baseaddr + PON_SOFT_RB_SPARE, &reg);
	if (ret)
		return ret;
	*val = (reg & GENMASK(7, pon->reason_shift)) >> pon->reason_shift;
	return 0;
}

static int beacon_set(const char *val, const struct kernel_param *kp)
{
	int v, ret;

	ret = kstrtoint(val, 0, &v);
	if (ret)
		return ret;
	if (v < -1)
		return -EINVAL;
	if (beacon_pon && v >= 0) {
		ret = qcom_pon_beacon_write(beacon_pon, v);
		if (ret)
			return ret;
		dev_info(beacon_pon->dev, "beacon: reboot reason %d set\n", v);
	}
	beacon = v;
	return 0;
}

static int beacon_get(char *buf, const struct kernel_param *kp)
{
	unsigned int cur;

	if (!beacon_pon)
		return scnprintf(buf, PAGE_SIZE, "%d (pon not probed)\n", beacon);
	if (qcom_pon_beacon_read(beacon_pon, &cur))
		return -EIO;
	return scnprintf(buf, PAGE_SIZE, "%u\n", cur);
}

static const struct kernel_param_ops beacon_ops = {
	.set = beacon_set,
	.get = beacon_get,
};
module_param_cb(beacon, &beacon_ops, NULL, 0644);
MODULE_PARM_DESC(beacon, "PON reboot reason to arm at probe and on write (-1 = off)");

/* Read-only reset evidence, before either boot-deadline or beacon writes. */
static bool log_latches;
module_param(log_latches, bool, 0400);
MODULE_PARM_DESC(log_latches, "Log raw PON reset latches at probe (default off)");

static void qcom_pon_log_one_latch(struct qcom_pon *pon, unsigned int offset)
{
	unsigned int value;
	int ret;

	ret = regmap_read(pon->regmap, pon->baseaddr + offset, &value);
	if (ret)
		dev_info(pon->dev, "A9_PON_LATCH phase=pre-beacon reg=0x%02x read_error=%d\n",
			 offset, ret);
	else
		dev_info(pon->dev, "A9_PON_LATCH phase=pre-beacon reg=0x%02x value=0x%02x\n",
			 offset, value);
}

static void qcom_pon_log_reset_latches(struct qcom_pon *pon)
{
	static const unsigned int gen1[] = { 0x08, 0x0a, 0x0b, 0x0c, 0x0d };
	static const unsigned int gen2[] = { 0xc0, 0xc2, 0xc7, 0xc5, 0xc8, 0xc9, 0xca };
	const unsigned int *registers;
	unsigned int subtype, count, i;
	int ret;

	if (!log_latches)
		return;

	qcom_pon_log_one_latch(pon, 0x04); /* Peripheral type. */
	ret = regmap_read(pon->regmap, pon->baseaddr + 0x05, &subtype);
	if (ret) {
		dev_info(pon->dev, "A9_PON_LATCH phase=pre-beacon subtype_read_error=%d\n", ret);
		return;
	}
	dev_info(pon->dev, "A9_PON_LATCH phase=pre-beacon subtype=0x%02x\n", subtype);
	qcom_pon_log_one_latch(pon, 0x8f); /* Software spare, not hardware cause. */

	/* Same subtype split as the phone's stock qpnp_pon_probe. */
	if (subtype >= 1 && subtype <= 3) {
		registers = gen1;
		count = ARRAY_SIZE(gen1);
	} else if (subtype == 4 || subtype == 5) {
		registers = gen2;
		count = ARRAY_SIZE(gen2);
	} else {
		dev_info(pon->dev, "A9_PON_LATCH phase=pre-beacon unsupported_subtype\n");
		return;
	}
	for (i = 0; i < count; i++)
		qcom_pon_log_one_latch(pon, registers[i]);
}


static int qcom_pon_probe(struct platform_device *pdev)
{
	struct qcom_pon *pon;
	long reason_shift;
	int error;

	pon = devm_kzalloc(&pdev->dev, sizeof(*pon), GFP_KERNEL);
	if (!pon)
		return -ENOMEM;

	pon->dev = &pdev->dev;

	pon->regmap = dev_get_regmap(pdev->dev.parent, NULL);
	if (!pon->regmap) {
		dev_err(&pdev->dev, "failed to locate regmap\n");
		return -ENODEV;
	}

	error = of_property_read_u32(pdev->dev.of_node, "reg",
				     &pon->baseaddr);
	if (error)
		return error;

	qcom_pon_log_reset_latches(pon);

	reason_shift = (long)of_device_get_match_data(&pdev->dev);

	if (reason_shift != NO_REASON_SHIFT) {
		pon->reboot_mode.dev = &pdev->dev;
		pon->reason_shift = reason_shift;
		error = a9_boot_wdt_pon(pon->regmap, pon->baseaddr, reason_shift);
		if (error)
			return error;
		pon->reboot_mode.write = qcom_pon_reboot_mode_write;
		error = devm_reboot_mode_register(&pdev->dev, &pon->reboot_mode);
		if (error) {
			dev_err(&pdev->dev, "can't register reboot mode\n");
			return error;
		}
	}

	platform_set_drvdata(pdev, pon);

	/* first, so that a reset anywhere after this point is covered */
	if (pon->reason_shift != NO_REASON_SHIFT) {
		unsigned int old = 0, now = 0;
		int ret = qcom_pon_beacon_read(pon, &old);

		if (beacon >= 0 && !ret) {
			ret = qcom_pon_beacon_write(pon, beacon);
			if (!ret)
				ret = qcom_pon_beacon_read(pon, &now);
			if (ret)
				dev_err(&pdev->dev, "beacon: arming reason %d failed: %d\n", beacon, ret);
			else
				dev_info(&pdev->dev, "beacon: reboot reason was %u, now %u\n", old, now);
		} else if (!ret) {
			dev_info(&pdev->dev, "beacon: reboot reason is %u (not armed)\n", old);
		}
	}

	error = devm_of_platform_populate(&pdev->dev);
	if (error)
		return error;

	if (pon->reason_shift != NO_REASON_SHIFT)
		beacon_pon = pon;

	return 0;
}

static const struct of_device_id qcom_pon_id_table[] = {
	{ .compatible = "qcom,pm8916-pon", .data = (void *)GEN1_REASON_SHIFT },
	{ .compatible = "qcom,pm8941-pon", .data = (void *)NO_REASON_SHIFT },
	{ .compatible = "qcom,pms405-pon", .data = (void *)GEN1_REASON_SHIFT },
	{ .compatible = "qcom,pm8998-pon", .data = (void *)GEN2_REASON_SHIFT },
	{ .compatible = "qcom,pmk8350-pon", .data = (void *)GEN2_REASON_SHIFT },
	{ }
};
MODULE_DEVICE_TABLE(of, qcom_pon_id_table);

static struct platform_driver qcom_pon_driver = {
	.probe = qcom_pon_probe,
	.driver = {
		.name = "qcom-pon",
		.of_match_table = qcom_pon_id_table,
	},
};
module_platform_driver(qcom_pon_driver);

MODULE_DESCRIPTION("Qualcomm Power On driver");
MODULE_LICENSE("GPL v2");
