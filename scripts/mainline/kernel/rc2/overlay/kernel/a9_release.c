// SPDX-License-Identifier: GPL-2.0-only
/* R171: R170's measured sleep policy, independent of diagnostic selection/BC. */
#include <linux/atomic.h>
#include <linux/clk.h>
#include <linux/clk-provider.h>
#include <linux/delay.h>
#include <linux/init.h>
#include <linux/io.h>
#include <linux/moduleparam.h>
#include <linux/of.h>
#include <linux/suspend.h>
#include <linux/workqueue.h>
#include <linux/soc/qcom/a9-release.h>
#include <linux/soc/qcom/a9-sleep-diag.h>
#include <linux/soc/qcom/smd-rpm.h>
#include <linux/soc/qcom/a9-sleep.h>
#include <dt-bindings/clock/qcom,gcc-sm6115.h>
#include <dt-bindings/clock/qcom,sm6115-gpucc.h>
#include <dt-bindings/clock/qcom,sm6115-dispcc.h>

#define POLL BIT(0)
#define BUS0 BIT(1)
#define RET BIT(2)
#define CLKWALK BIT(3)
/* Read-only boot mask:15 full,7 poll-bus,1 storm-poll,0 deep-disabled fallback.
 * Individual bits are independent kill switches. No live RPM-vote rollback. */
static unsigned int flags = POLL | BUS0 | RET | CLKWALK;
core_param(a9_sleep_flags, flags, uint, 0444);
static unsigned int poll_ms = 1000;
core_param(a9_poll_ms, poll_ms, uint, 0444);
static bool enabled, ready, walk_done, storm;
static atomic_t deep, masked, deadline_wakes, p86, last86, armed;
static unsigned long selected_at;
static int walk_ret;
static unsigned int walk_disabled;

unsigned int a9_r171_poll_ms(void) { return clamp(READ_ONCE(poll_ms), 200u, 5000u); }

/* Same K=2, per-cycle600 cap and pin86-only streak as R169 storm-poll. */
int a9_r171_entry(void)
{
	if (!READ_ONCE(enabled)) return A9_R171_PROCEED;
	if (!(READ_ONCE(flags) & POLL) || !smp_load_acquire(&ready))
		return A9_R171_REJECT;
	if (atomic_xchg(&last86, 0)) atomic_inc(&p86);
	if (atomic_read(&deep) >= 600) return A9_R171_REJECT;
	if (READ_ONCE(storm)) return A9_R171_POLL;
	if (atomic_read(&p86) >= 2) {
		WRITE_ONCE(storm, true);
		return A9_R171_POLL;
	}
	return A9_R171_PROCEED;
}
void a9_r171_entered(bool is_masked)
{
	if (!READ_ONCE(enabled)) return;
	atomic_inc(&deep);
	if (is_masked) { atomic_inc(&masked); atomic_set(&armed, 1); }
}
bool a9_r171_exit(unsigned int npend, bool has86)
{
	if (!READ_ONCE(enabled)) return false;
	atomic_set(&last86, npend == 1 && has86);
	if (atomic_xchg(&armed, 0) && !npend) {
		atomic_inc(&deadline_wakes);
		return true;
	}
	return false;
}

/* Exact R170 GPU+misc lists. Display clocks, genpd and regulators excluded. */
static const char * const gpu[] = { "gpu_cc_cxo_clk", "gcc_gpu_iref_clk" };
static const char * const misc[] = {
	"gcc_usb3_prim_phy_pipe_clk", "gcc_usb3_prim_phy_com_aux_clk", "gcc_sdcc2_ahb_clk",
	"gcc_sdcc2_apps_clk", "gcc_sdcc1_ice_core_clk", "gcc_qupv3_wrap0_core_clk",
	"gcc_qupv3_wrap0_core_2x_clk", "gcc_qupv3_wrap0_s4_clk", "gpll3", "gpll4",
};
/* R165 gate-guard prerequisite: identical six CBCR checks/CCF dance, only in
 * PM prepare, and only behind the matching GCC AHB clock's ON indication. */
static const struct { const char *compat; u32 idx, reg; } gates[] = {
	{ "qcom,gcc-sm6115", GCC_BOOT_ROM_AHB_CLK, 0x23004 },
	{ "qcom,gcc-sm6115", GCC_GPU_MEMNOC_GFX_CLK, 0x3600c },
	{ "qcom,sm6115-gpucc", GPU_CC_GX_GFX3D_CLK, 0x1054 },
	{ "qcom,sm6115-gpucc", GPU_CC_CX_GMU_CLK, 0x1098 },
	{ "qcom,sm6115-dispcc", DISP_CC_MDSS_MDP_CLK, 0x2008 },
	{ "qcom,sm6115-dispcc", DISP_CC_MDSS_ROT_CLK, 0x2010 },
	{ "qcom,sm6115-dispcc", DISP_CC_MDSS_MDP_LUT_CLK, 0x2018 },
};
static struct clk *clks[ARRAY_SIZE(gates)];
static void __iomem *gcc, *gpucc, *dispcc;
static void get_clks(void)
{
	unsigned int i;
	for (i = 0; i < ARRAY_SIZE(gates); i++) {
		struct of_phandle_args spec = { .args_count = 1, .args = { gates[i].idx } };
		struct clk *c;
		if (clks[i]) continue;
		spec.np = of_find_compatible_node(NULL, NULL, gates[i].compat);
		if (!spec.np) continue;
		c = of_clk_get_from_provider(&spec);
		of_node_put(spec.np);
		if (!IS_ERR(c)) clks[i] = c;
	}
}
static void guard_run(void)
{
	u32 ad, ag;
	bool dok, gok;
	unsigned int i;
	if (!gcc) return;
	get_clks();
	ad = readl(gcc + 0x1700c); ag = readl(gcc + 0x36004);
	dok = ad != ~0u && !(ad & BIT(31));
	gok = ag != ~0u && !(ag & BIT(31));
	for (i = 1; i < ARRAY_SIZE(gates); i++) {
		void __iomem *base = i == 1 ? gcc : i < 4 ? (gok ? gpucc : NULL) : (dok ? dispcc : NULL);
		u32 reg;
		int ret;
		if (!base || !clks[i] || __clk_get_enable_count(clks[i])) continue;
		reg = readl(base + gates[i].reg);
		if (reg == ~0u || !(reg & BIT(0))) continue;
		ret = clk_prepare_enable(clks[i]);
		if (!ret) clk_disable_unprepare(clks[i]);
		pr_info("A9_R171_SLEEP guard=%u ret=%d\n", i, ret);
	}
}

static void setup_work(struct work_struct *work);
static DECLARE_DELAYED_WORK(setup, setup_work);
static void setup_work(struct work_struct *work)
{
	unsigned int c = 0, b = 0, e = 0, rows = 0;
	int ret = 0;
	if (!smp_load_acquire(&ready)) {
		get_clks();
		if (!clks[0]) goto retry;
		/* R170 bootrom-off through CCF; no MMIO census during boot. */
		ret = clk_prepare_enable(clks[0]);
		if (ret) goto retry;
		clk_disable_unprepare(clks[0]);
		if (flags & BUS0) ret = qcom_smd_rpm_a9_bus0_enable(&c, &b, &e);
		if (!ret && (flags & RET)) ret = qcom_smd_rpm_a9_corner_enable(16, A9_CORNER_CXMX, &rows, &e);
		if (ret || e) goto retry;
		selected_at = jiffies;
		WRITE_ONCE(walk_done, !(flags & CLKWALK));
		pr_info("A9_R171_SLEEP active flags=%u poll=%u bus0=%u cxmx_ret=%u clk=%u poll_ms=%u clk_rows=%u icc_rows=%u corner_rows=%u\n",
			flags, !!(flags & POLL), !!(flags & BUS0), !!(flags & RET), !!(flags & CLKWALK), a9_r171_poll_ms(), c, b, rows);
		smp_store_release(&ready, true);
	}
	if ((flags & CLKWALK) && !READ_ONCE(walk_done)) {
		unsigned long deadline = selected_at + 120 * HZ;
		unsigned int dg = 0, dm = 0;
		int rg, rm;
		if (time_before(jiffies, deadline)) { schedule_delayed_work(&setup, deadline - jiffies); return; }
		rg = a9_clk_disable_unused_names(gpu, ARRAY_SIZE(gpu), &dg);
		rm = a9_clk_disable_unused_names(misc, ARRAY_SIZE(misc), &dm);
		walk_ret = rg ? rg : rm; walk_disabled = dg + dm;
		pr_info("A9_R171_SLEEP clkwalk disp=skipped gpu_disabled=%u gpu_ret=%d misc_disabled=%u misc_ret=%d\n", dg, rg, dm, rm);
		smp_store_release(&walk_done, true);
	}
	return;
retry:
	pr_info_ratelimited("A9_R171_SLEEP wait ret=%d err=%u\n", ret, e);
	schedule_delayed_work(&setup, HZ);
}
static int policy_pm(struct notifier_block *nb, unsigned long event, void *unused)
{
	if (event == PM_SUSPEND_PREPARE) {
		if (!smp_load_acquire(&ready) || !smp_load_acquire(&walk_done)) return NOTIFY_BAD;
		atomic_set(&deep, 0); atomic_set(&masked, 0); atomic_set(&deadline_wakes, 0);
		atomic_set(&p86, 0); atomic_set(&last86, 0); atomic_set(&armed, 0);
		WRITE_ONCE(storm, false);
		guard_run();
		msleep(40); /* Existing R170 prepare/collector grace period. */
	} else if (event == PM_POST_SUSPEND) {
		pr_info("A9_R171_SLEEP post flags=%u deep=%d masked=%d deadline_wakes=%d storm=%u clkwalk=%s clk_ret=%d clk_disabled=%u\n",
			flags, atomic_read(&deep), atomic_read(&masked), atomic_read(&deadline_wakes), READ_ONCE(storm), READ_ONCE(walk_done) ? "done" : "pending", walk_ret, walk_disabled);
	}
	return NOTIFY_DONE;
}
static struct notifier_block nb = { .notifier_call = policy_pm, .priority = INT_MAX };
static int __init a9_release_init(void)
{
	int ret;
	if (!of_machine_is_compatible("hisense,hlte556n")) return 0;
	if (flags & ~15u) return -EINVAL;
	gcc = ioremap(0x01400000, 0x80000);
	gpucc = ioremap(0x05990000, 0x9000);
	dispcc = ioremap(0x05f00000, 0x20000);
	if (!gcc || !gpucc || !dispcc) return -ENOMEM;
	ret = register_pm_notifier(&nb);
	if (ret) return ret;
	WRITE_ONCE(enabled, true);
	schedule_delayed_work(&setup, HZ);
	return 0;
}
late_initcall(a9_release_init);
