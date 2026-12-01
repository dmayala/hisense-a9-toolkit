/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef __QCOM_A9_SLEEP_H
#define __QCOM_A9_SLEEP_H
#include <linux/compiler.h>
#include <linux/errno.h>
#include <linux/types.h>
struct generic_pm_domain;
struct notifier_block;
#if IS_BUILTIN(CONFIG_ARM_PSCI_CPUIDLE)
bool psci_a9_mpm_s2idle(void);
int psci_a9_mpm_publish(struct generic_pm_domain *pd, unsigned int idx, u32 state);
#else
static inline bool psci_a9_mpm_s2idle(void) { return false; }
static inline int psci_a9_mpm_publish(struct generic_pm_domain *pd, unsigned int idx, u32 state) { return -EOPNOTSUPP; }
#endif
#if IS_BUILTIN(CONFIG_QCOM_MPM)
bool qcom_mpm_a9_ready(void);
#else
static inline bool qcom_mpm_a9_ready(void) { return false; }
#endif
#if IS_ENABLED(CONFIG_A9_BC) && IS_BUILTIN(CONFIG_QCOM_MPM)
/* R158 diagnostic: 1=mpm-timer-5s, 2=no-cci, call before UFS mode commit. */
int qcom_mpm_a9_r158_select(unsigned int mode);
#else
static inline int qcom_mpm_a9_r158_select(unsigned int mode) { return -EOPNOTSUPP; }
#endif
#if IS_BUILTIN(CONFIG_REGULATOR_QCOM_SMD_RPM)
/* R159 diagnostic: mirror RPM regulator requests to the sleep set. */
int qcom_rpm_reg_a9_mirror_enable(unsigned int *writes, unsigned int *errs);
#else
static inline int qcom_rpm_reg_a9_mirror_enable(unsigned int *writes, unsigned int *errs) { return -EOPNOTSUPP; }
#endif
#if IS_BUILTIN(CONFIG_QCOM_RPMPD)
/* R159 diagnostic: mirror rpmpd enable requests to the sleep set. */
int qcom_rpmpd_a9_mirror_enable(unsigned int *writes, unsigned int *errs);
#else
static inline int qcom_rpmpd_a9_mirror_enable(unsigned int *writes, unsigned int *errs) { return -EOPNOTSUPP; }
#endif
/* R160 diagnostic: remoteproc selection state, owned by the UFS mode selector. */
#define A9_R160_RPROC_NONE 0u
#define A9_R160_RPROC_STOP 1u	/* no-rproc: refuse/stop every PAS remoteproc */
#define A9_R160_RPROC_XO   2u	/* rproc-xo: PAS proxy never holds bi_tcxo */
#if IS_ENABLED(CONFIG_A9_BC) && IS_BUILTIN(CONFIG_SCSI_UFS_QCOM)
extern unsigned int a9_r160_rproc_mode;
static inline unsigned int a9_r160_rproc_mode_get(void) { return READ_ONCE(a9_r160_rproc_mode); }
int a9_r160_rproc_register(struct notifier_block *nb);
void a9_r160_rproc_unregister(struct notifier_block *nb);
#else
static inline unsigned int a9_r160_rproc_mode_get(void) { return A9_R160_RPROC_NONE; }
static inline int a9_r160_rproc_register(struct notifier_block *nb) { return 0; }
static inline void a9_r160_rproc_unregister(struct notifier_block *nb) { }
#endif
/* R160 diagnostic: late unused-resource cleanup skipped by *_ignore_unused. */
int a9_clk_disable_unused_runtime(unsigned int *disabled, unsigned int *unprepared);
/* R165: same walk (disable pass only), restricted to the named clocks. */
int a9_clk_disable_unused_names(const char * const *names, unsigned int n, unsigned int *disabled);
#if IS_BUILTIN(CONFIG_PM_GENERIC_DOMAINS)
int a9_genpd_power_off_unused(unsigned int *domains);
#else
static inline int a9_genpd_power_off_unused(unsigned int *domains) { return -EOPNOTSUPP; }
#endif
#if IS_BUILTIN(CONFIG_REGULATOR)
int a9_regulator_late_cleanup(unsigned int *disabled);
#else
static inline int a9_regulator_late_cleanup(unsigned int *disabled) { return -EOPNOTSUPP; }
#endif
#if IS_BUILTIN(CONFIG_QCOM_SMD_RPM)
int qcom_smd_rpm_a9_sleep_begin(void);
void qcom_smd_rpm_a9_sleep_end(void);
/* R161 bus-sleep0: force every sleep-set bus rate/bw row to 0 from now on. */
int qcom_smd_rpm_a9_bus0_enable(unsigned int *clk, unsigned int *icc, unsigned int *err);
/* R162 cxmx-nom / cxmx-ret / lpi-ret: force the sleep-set level rows selected by @sel to @level from now on. */
int qcom_smd_rpm_a9_corner_enable(u32 level, unsigned int sel, unsigned int *rows, unsigned int *err);
#else
static inline int qcom_smd_rpm_a9_sleep_begin(void) { return -EOPNOTSUPP; }
static inline void qcom_smd_rpm_a9_sleep_end(void) { }
static inline int qcom_smd_rpm_a9_bus0_enable(unsigned int *clk, unsigned int *icc, unsigned int *err) { return -EOPNOTSUPP; }
static inline int qcom_smd_rpm_a9_corner_enable(u32 level, unsigned int sel, unsigned int *rows, unsigned int *err) { return -EOPNOTSUPP; }
#endif
#if IS_BUILTIN(CONFIG_RPMSG_QCOM_GLINK_RPM)
int qcom_glink_rpm_a9_sleep_begin(void);
void qcom_glink_rpm_a9_sleep_end(void);
#else
static inline int qcom_glink_rpm_a9_sleep_begin(void) { return -EOPNOTSUPP; }
static inline void qcom_glink_rpm_a9_sleep_end(void) { }
#endif
#endif

int qcom_smd_rpm_a9_bus0_enable(unsigned int *, unsigned int *, unsigned int *);
int qcom_smd_rpm_a9_corner_enable(u32, unsigned int, unsigned int *, unsigned int *);
