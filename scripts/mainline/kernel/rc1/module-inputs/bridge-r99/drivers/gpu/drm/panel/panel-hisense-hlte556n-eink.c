// SPDX-License-Identifier: GPL-2.0-only
/*
 * Hisense A9 (HLTE556N) E Ink panel, as seen behind its TC358767 DSI->DPI
 * bridge. SKELETON, never run on hardware (2026-10-14).
 *
 * What this "panel" is: the 824x1648 E Ink glass has no timing controller of
 * its own. A software TCON in userspace turns each grey image into a series of
 * waveform "drive frames" and scans them out through the DSI->DPI bridge to the
 * panel's source drivers. The DRM side therefore sees a fixed transport mode:
 *
 *   448x829 @ 85 Hz, XRGB8888, pixel clock 40.078 MHz
 *   (h 448 + fp 80 + sync 4 + bp 30, v 829 + fp 4 + sync 2 + bp 4)
 *
 * USERSPACE INTERFACE (what the TCON must do; nothing here depends on it):
 *  - open the KMS device of the MDSS, use the one connector/mode this panel
 *    exposes, scan out 448x829 XRGB8888 frames, one per vblank;
 *  - the drive data rides in byte 0 of every 32-bit pixel: rows 0..4 blank,
 *    rows 5..828 words 0..411 = 4 E Ink pixels as 2-bit codes
 *    (p0<<6 | p1<<4 | p2<<2 | p3), words 412..447 zero; bytes 1..3 are NOT
 *    zero: they carry the panel's control signals (gate clocks and source
 *    strobes on G, 0x00 on R, 0xff on X), a fixed template stock builds once
 *    and never overwrites; with zeros there the panel is never clocked
 *    (boot 12; drivers/gpu/drm/a9_eink, hisense/a9-ctrl-template.bin;
 *    scripts/mainline/a9tcon.py, docs/mainline-plan.md section 4);
 *  - the E Ink high voltage is up exactly while the CRTC is active. Like the
 *    stock composer (2-3 s idle timer, MEASURED), the TCON keeps the CRTC on
 *    across a burst of updates, ENDS EVERY UPDATE WITH AN IDLE FRAME (byte 0
 *    zero everywhere = the template: no drive) and disables the CRTC (DPMS
 *    off, FP9929A down) once idle. Never leave a frame with a non-zero byte 0
 *    on screen with the CRTC active. In-kernel user:
 *    the a9_eink driver (scripts/mainline/eink in the A9 repo).
 *
 * Panel control lines (vendor qcom,mdss_dsi_epd_eink_fhdhs_video): xon,
 * epd-power-on, xoe, mode and the unexplained i2c-mux-sel. The vendor kernel
 * raises them, waits 10 ms, then powers the FP9929A before the bridge init
 * (dsi_panel_power_on / dsi_panel_enable). This driver keeps that order:
 * pre-start = reset low, lines up, 10 ms, reset high BEFORE DSI host;
 * prepare = FP9929A on AFTER DSI host;
 * unprepare = reset low, FP9929A off, mux low.
 * The 1.8 V lines stay up after unprepare, as on stock (they are only dropped
 * on an explicit request there, and the A6L port warns against it).
 *
 * SAFETY: prepare is refused unless panel_hisense_hlte556n_eink.enable=1 (and
 * the FP9929A has its own fp9929a.allow_power_on gate). Probe drives nothing.
 */

#include <linux/delay.h>
#include <linux/gpio/consumer.h>
#include <linux/media-bus-format.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_graph.h>
#include <linux/of_platform.h>
#include <linux/platform_device.h>
#include <linux/regulator/consumer.h>
#include <linux/regulator/fp9929a.h>

#include <drm/drm_connector.h>
#include <drm/drm_modes.h>
#include <drm/drm_panel.h>

static bool enable;
module_param(enable, bool, 0644);
MODULE_PARM_DESC(enable, "Allow the E Ink panel to be powered and driven (default: no)");

static bool stock_reset = true;
module_param(stock_reset, bool, 0644);
MODULE_PARM_DESC(stock_reset, "Reset bridge around each panel power session as stock does (default Y)");

struct a9_eink {
	struct drm_panel panel;
	struct device *dev;
	struct regulator *vpanel;	/* FP9929A */
	struct gpio_desc *xon, *power, *xoe, *mode, *mux, *reset;
	bool reset_active, start_staged;
	s64 reset_released_us;
	s64 last_unprepare_us;
	bool unprepare_seen;
	bool powered;
};

static inline struct a9_eink *to_a9(struct drm_panel *p)
{
	return container_of(p, struct a9_eink, panel);
}

static const struct drm_display_mode a9_eink_mode = {
	/* stock DSI: 85 * 24 * 562 * 839 = 961,896,720 b/s -> pclk 40,079,030 Hz;
	 * 40079 kHz keeps the DSI byte clock within 1 ppm of stock (the
	 * TC358767 pixel PLL runs from the DSI clock, IN_SEL=2) */
	.clock = 40079,
	.hdisplay = 448,
	.hsync_start = 448 + 80,
	.hsync_end = 448 + 80 + 4,
	.htotal = 448 + 80 + 4 + 30,
	.vdisplay = 829,
	.vsync_start = 829 + 4,
	.vsync_end = 829 + 4 + 2,
	.vtotal = 829 + 4 + 2 + 4,
	/* vendor bridge POCTRL = 0x86: VS_POL | HS_POL set (active low) */
	.flags = DRM_MODE_FLAG_NHSYNC | DRM_MODE_FLAG_NVSYNC,
	.width_mm = 76,
	.height_mm = 152,
};

static void a9_lines(struct a9_eink *a9, int v)
{
	/* vendor order: power-on, xoe, mode, xon (then vddc/mux) */
	gpiod_direction_output(a9->power, v);
	gpiod_direction_output(a9->xoe, v);
	gpiod_direction_output(a9->mode, v);
	gpiod_direction_output(a9->xon, v);
}

/* Called before DSI host startup, not from the late DRM panel prepare.
 * session=false preserves the original TC probe reset, without enabling HV.
 * session=true stages the stock power-on prefix; PMIC remains in prepare.
 */
static int a9_eink_pre_start(struct a9_eink *a9, bool session)
{
	int ret;

	if (a9->powered)
		return -EBUSY;
	a9->start_staged = false;
	if (!session) {
		ret = gpiod_direction_output(a9->reset, 0);
		if (ret)
			return ret;
		gpiod_set_value_cansleep(a9->reset, 1);
		a9->reset_released_us = ktime_to_us(ktime_get());
		dev_info(a9->dev, "a9-r96: reset_release_us %lld probe 1\n",
			 a9->reset_released_us);
		usleep_range(5000, 10000);
		return 0;
	}
	if (!READ_ONCE(enable))
		return -EPERM;
	a9->reset_active = READ_ONCE(stock_reset);
	if (a9->reset_active) {
		ret = gpiod_direction_output(a9->reset, 0);
		if (ret)
			return ret;
		a9_lines(a9, 1);
		if (a9->mux)
			gpiod_direction_output(a9->mux, 1);
		usleep_range(10000, 10010);
		ret = gpiod_direction_output(a9->reset, 1);
		if (ret) {
			if (a9->mux)
				gpiod_set_value_cansleep(a9->mux, 0);
			return ret;
		}
	} else {
		/* Release a previous Y session before host start, without a pulse. */
		ret = gpiod_direction_output(a9->reset, 1);
		if (ret)
			return ret;
	}
	a9->reset_released_us = ktime_to_us(ktime_get());
	dev_info(a9->dev, "a9-r96: reset_release_us %lld probe 0 stock_reset %d\n",
		 a9->reset_released_us, a9->reset_active);
	a9->start_staged = true;
	dev_info(a9->dev, "pre-start: stock_reset %d staged before DSI host; no HV\n",
		 a9->reset_active);
	return 0;
}

static int a9_eink_prepare(struct drm_panel *panel)
{
	struct a9_eink *a9 = to_a9(panel);
	int ret;

	if (!READ_ONCE(enable))
		return -EPERM;
	/* A missing pre-host stage must never be repaired by resetting live DSI. */
	if (!a9->start_staged) {
		dev_err(a9->dev, "prepare refused: missing pre-host reset stage\n");
		return -EPIPE;
	}
	a9->start_staged = false;
	if (!a9->reset_active) {
		/* N: original daily lines/settle after host start, no session reset. */
		a9_lines(a9, 1);
		if (a9->mux)
			gpiod_direction_output(a9->mux, 1);
		usleep_range(10000, 10010);
	}
	dev_info(a9->dev, "prepare: stock_reset %d pre-staged; FP9929A next\n",
		 a9->reset_active);
	ret = regulator_enable(a9->vpanel);
	if (ret) {
		dev_err(a9->dev, "FP9929A power-up failed: %d\n", ret);
		if (a9->reset_active)
			gpiod_set_value_cansleep(a9->reset, 0);
		if (a9->mux)
			gpiod_set_value_cansleep(a9->mux, 0);
		return ret;
	}
	a9->powered = true;
	return 0;
}

static int a9_eink_unprepare(struct drm_panel *panel)
{
	struct a9_eink *a9 = to_a9(panel);

	a9->start_staged = false;
	if (a9->powered) {
		/* Stock post_unprepare asserts bridge reset before FP sleep. */
		if (a9->reset_active)
			gpiod_set_value_cansleep(a9->reset, 0);
		dev_info(a9->dev, "unprepare: stock_reset %d; FP9929A off, then mux low\n",
			 a9->reset_active);
		regulator_disable(a9->vpanel);
		a9->powered = false;
	}
	if (a9->mux)
		gpiod_set_value_cansleep(a9->mux, 0);
	/* Record completion after reset/PMIC/mux teardown; no sequencing change. */
	a9->last_unprepare_us = ktime_to_us(ktime_get());
	a9->unprepare_seen = true;
	return 0;
}

static int a9_eink_get_modes(struct drm_panel *panel,
			     struct drm_connector *connector)
{
	static const u32 bus_format = MEDIA_BUS_FMT_RGB888_1X24;
	struct drm_display_mode *mode;

	mode = drm_mode_duplicate(connector->dev, &a9_eink_mode);
	if (!mode)
		return -ENOMEM;
	drm_mode_set_name(mode);
	mode->type = DRM_MODE_TYPE_DRIVER | DRM_MODE_TYPE_PREFERRED;
	drm_mode_probed_add(connector, mode);

	connector->display_info.bpc = 8;
	connector->display_info.width_mm = a9_eink_mode.width_mm;
	connector->display_info.height_mm = a9_eink_mode.height_mm;
	drm_display_info_set_bus_formats(&connector->display_info, &bus_format, 1);
	return 1;
}

static const struct drm_panel_funcs a9_eink_funcs = {
	.prepare = a9_eink_prepare,
	.unprepare = a9_eink_unprepare,
	.get_modes = a9_eink_get_modes,
};

static int a9_eink_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct a9_eink *a9;
	struct device_node *bridge;

	a9 = devm_drm_panel_alloc(dev, struct a9_eink, panel, &a9_eink_funcs,
				  DRM_MODE_CONNECTOR_DPI);
	if (IS_ERR(a9))
		return PTR_ERR(a9);
	a9->dev = dev;
	/*
	 * Stock order (dsi_display_prepare/enable): DSI host on, panel lines,
	 * FP9929A, bridge init. Prepare after the DSI host and the bridge
	 * pre-enable; the bridge replays its init table in atomic_enable.
	 */
	a9->panel.prepare_prev_first = true;

	a9->vpanel = devm_regulator_get(dev, "vpanel");
	if (IS_ERR(a9->vpanel))
		return dev_err_probe(dev, PTR_ERR(a9->vpanel), "vpanel supply\n");

	/* ASIS: probe must not drive anything */
	a9->xon = devm_gpiod_get(dev, "xon", GPIOD_ASIS);
	if (IS_ERR(a9->xon))
		return dev_err_probe(dev, PTR_ERR(a9->xon), "xon gpio\n");
	a9->power = devm_gpiod_get(dev, "power", GPIOD_ASIS);
	if (IS_ERR(a9->power))
		return dev_err_probe(dev, PTR_ERR(a9->power), "power gpio\n");
	a9->xoe = devm_gpiod_get(dev, "xoe", GPIOD_ASIS);
	if (IS_ERR(a9->xoe))
		return dev_err_probe(dev, PTR_ERR(a9->xoe), "xoe gpio\n");
	a9->mode = devm_gpiod_get(dev, "mode", GPIOD_ASIS);
	if (IS_ERR(a9->mode))
		return dev_err_probe(dev, PTR_ERR(a9->mode), "mode gpio\n");
	a9->mux = devm_gpiod_get_optional(dev, "mux", GPIOD_ASIS);
	if (IS_ERR(a9->mux))
		return dev_err_probe(dev, PTR_ERR(a9->mux), "mux gpio\n");

	/* Existing bridge reset-gpios, no DT/boot update. TC leaves it to us. */
	bridge = of_graph_get_remote_node(dev->of_node, 0, 0);
	if (!bridge)
		return -ENODEV;
	a9->reset = devm_fwnode_gpiod_get_index(dev, of_fwnode_handle(bridge),
					       "reset", 0, GPIOD_ASIS, "a9-bridge-reset");
	of_node_put(bridge);
	if (IS_ERR(a9->reset))
		return dev_err_probe(dev, PTR_ERR(a9->reset), "bridge reset gpio\n");

	platform_set_drvdata(pdev, a9);
	drm_panel_add(&a9->panel);
	dev_info(dev, "E Ink transport panel 448x829@85; driving %s\n",
		 enable ? "ALLOWED" : "refused (safe default)");
	return 0;
}

static void a9_eink_remove(struct platform_device *pdev)
{
	struct a9_eink *a9 = platform_get_drvdata(pdev);

	drm_panel_remove(&a9->panel);
	a9_eink_unprepare(&a9->panel);
}

static void a9_eink_shutdown(struct platform_device *pdev)
{
	struct a9_eink *a9 = platform_get_drvdata(pdev);

	a9_eink_unprepare(&a9->panel);
}

static const struct of_device_id a9_eink_of_match[] = {
	{ .compatible = "hisense,hlte556n-eink" },
	{ }
};
MODULE_DEVICE_TABLE(of, a9_eink_of_match);

static struct platform_driver a9_eink_driver = {
	.probe = a9_eink_probe,
	.remove = a9_eink_remove,
	.shutdown = a9_eink_shutdown,
	.driver = {
		.name = "panel-hisense-hlte556n-eink",
		.of_match_table = a9_eink_of_match,
	},
};
/* Paired transport/bridge API. No global device pointer or probe-side HV. */
int a9_eink_panel_pre_start(struct device_node *np, bool session);
int a9_eink_panel_pre_start(struct device_node *np, bool session)
{
	struct platform_device *pdev = of_find_device_by_node(np);
	int ret = -ENODEV;

	if (!pdev)
		return ret;
	device_lock(&pdev->dev);
	if (pdev->dev.driver == &a9_eink_driver.driver)
		ret = a9_eink_pre_start(platform_get_drvdata(pdev), session);
	device_unlock(&pdev->dev);
	put_device(&pdev->dev);
	return ret;
}
EXPORT_SYMBOL_GPL(a9_eink_panel_pre_start);

/* Stock active_mode spends at least 5 + 20 ms after reset release before
 * dsi2dpi_init. Use the later reset/VDDC timestamp and credit elapsed host/PMIC
 * setup; do not insert an unconditional extra delay after FP9929A is on.
 */
static int a9_eink_wait_ready(struct a9_eink *a9, s64 vddc_us)
{
	s64 since = max(a9->reset_released_us, vddc_us);
	s64 left, now;

	if (!a9->reset_released_us)
		return -EPIPE;
	do {
		now = ktime_to_us(ktime_get());
		left = 25000 - (now - since);
		if (left > 0)
			usleep_range(left, left + 100);
	} while (left > 0);
	return 0;
}

int a9_eink_panel_wait_ready(struct device_node *np, s64 vddc_us);
int a9_eink_panel_wait_ready(struct device_node *np, s64 vddc_us)
{
	struct platform_device *pdev = of_find_device_by_node(np);
	int ret = -ENODEV;

	if (!pdev)
		return ret;
	device_lock(&pdev->dev);
	if (pdev->dev.driver == &a9_eink_driver.driver)
		ret = a9_eink_wait_ready(platform_get_drvdata(pdev), vddc_us);
	device_unlock(&pdev->dev);
	put_device(&pdev->dev);
	return ret;
}
EXPORT_SYMBOL_GPL(a9_eink_panel_wait_ready);

/* Passive GPIO/PG sample after a bridge write failed; process context only.
 * A successful status read is GPIO/cached state, never a PMIC I2C transfer.
 * Keep unknown state explicit instead of reporting zeroes as an off proof.
 */
static void a9_eink_start_diag(struct a9_eink *a9)
{
	struct device_node *np;
	struct fp9929a_status st = { };
	s64 now, since_unprepare;
	int ret;

	np = of_parse_phandle(a9->dev->of_node, "vpanel-supply", 0);
	ret = np ? fp9929a_get_status(np, &st) : -ENOENT;
	of_node_put(np);
	now = ktime_to_us(ktime_get());
	since_unprepare = a9->unprepare_seen ? now - a9->last_unprepare_us : -1;
	dev_warn(a9->dev,
		 "a9-r93: panel_sample_us %lld powered %d staged %d stock_reset %d active %d enable %d reset %d mux %d power %d xoe %d mode %d xon %d unprepare_seen %d last_unprepare_us %lld since_unprepare_us %lld\n",
		 now, a9->powered, a9->start_staged,
		 READ_ONCE(stock_reset), a9->reset_active, READ_ONCE(enable),
		 gpiod_get_value_cansleep(a9->reset),
		 a9->mux ? gpiod_get_value_cansleep(a9->mux) : -ENOENT,
		 gpiod_get_value_cansleep(a9->power),
		 gpiod_get_value_cansleep(a9->xoe),
		 gpiod_get_value_cansleep(a9->mode),
		 gpiod_get_value_cansleep(a9->xon),
		 a9->unprepare_seen,
		 a9->unprepare_seen ? a9->last_unprepare_us : -1LL, since_unprepare);
	dev_warn(a9->dev,
		 "a9-r93: pmic_status_ret %d on %d energized %d forced %d emergency %d pg_valid %d pg_raw %d pg_sample_us %lld\n",
		 ret, ret ? -1 : st.on, ret ? -1 : st.energized,
		 ret ? -1 : st.forced_off, ret ? -1 : st.emergency,
		 ret ? -1 : st.pg_valid, ret ? -ENODATA : st.pg_raw,
		 ret ? -1LL : st.pg_at_us);
}

void a9_eink_panel_start_diag(struct device_node *np);
void a9_eink_panel_start_diag(struct device_node *np)
{
	struct platform_device *pdev = of_find_device_by_node(np);

	if (!pdev)
		return;
	device_lock(&pdev->dev);
	if (pdev->dev.driver == &a9_eink_driver.driver)
		a9_eink_start_diag(platform_get_drvdata(pdev));
	device_unlock(&pdev->dev);
	put_device(&pdev->dev);
}
EXPORT_SYMBOL_GPL(a9_eink_panel_start_diag);

module_platform_driver(a9_eink_driver);

MODULE_DESCRIPTION("Hisense A9 E Ink transport panel (skeleton)");
MODULE_LICENSE("GPL");
