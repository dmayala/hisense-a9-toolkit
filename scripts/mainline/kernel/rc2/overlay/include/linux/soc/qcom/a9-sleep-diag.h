/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef __A9_SLEEP_DIAG_H
#define __A9_SLEEP_DIAG_H
#define A9_SLEEP_DIAG 1
#include <linux/types.h>
struct generic_pm_domain;
#include <linux/soc/qcom/smd-rpm.h>
/* R161 bus-sleep0: RPM bus rate/bandwidth rows that must stay 0 in the sleep set.
 * Clock rows: KHz key on bimc/bus/mmaxi/qup/ipa/ce/aggre/qpic. ICC rows: bw key on bmas/bslv.
 * XO/branch (Enab, swen, pccb) and regulator rows are never touched.
 */
#define A9_RPM_KEY_BW 0x00007762
#define A9_BUS0_NONE 0u
#define A9_BUS0_CLK 1u
#define A9_BUS0_ICC 2u
#define A9_BUS0_ROWS 256
static inline unsigned int a9_bus0_class(u32 type, u32 key)
{
 switch (type) {
 case QCOM_SMD_RPM_MEM_CLK: case QCOM_SMD_RPM_BUS_CLK:
 case QCOM_SMD_RPM_MMAXI_CLK: case QCOM_SMD_RPM_QUP_CLK:
 case QCOM_SMD_RPM_IPA_CLK: case QCOM_SMD_RPM_CE_CLK:
 case QCOM_SMD_RPM_AGGR_CLK: case QCOM_SMD_RPM_QPIC_CLK:
  return key == QCOM_RPM_SMD_KEY_RATE ? A9_BUS0_CLK : A9_BUS0_NONE;
 case QCOM_SMD_RPM_BUS_MASTER: case QCOM_SMD_RPM_BUS_SLAVE:
  return key == A9_RPM_KEY_BW ? A9_BUS0_ICC : A9_BUS0_NONE;
 }
 return A9_BUS0_NONE;
}
struct a9_bus0_row { u32 type, id, key, value; };
/* R162 corner modes: sleep-set level (vlvl) rows of CX/MX (sel & 1) and/or LPI_CX/LPI_MX (sel & 2). */
#define A9_CORNER_CXMX 1u
#define A9_CORNER_LPI 2u
#define A9_RPM_T_RWCX 0x78637772
#define A9_RPM_T_RWMX 0x786d7772
#define A9_RPM_T_RWLC 0x636c7772
#define A9_RPM_T_RWLM 0x6d6c7772
#define A9_RPM_KEY_VLVL 0x6c766c76
static inline bool a9_corner_class(u32 type, u32 key, unsigned int sel)
{
 if (key != A9_RPM_KEY_VLVL)
  return false;
 return ((sel & A9_CORNER_CXMX) && (type == A9_RPM_T_RWCX || type == A9_RPM_T_RWMX)) ||
        ((sel & A9_CORNER_LPI) && (type == A9_RPM_T_RWLC || type == A9_RPM_T_RWLM));
}
/* Values are -1 when the row was never acknowledged. */
struct a9_bus0_sum {
 unsigned int clk_rows, clk_nz, icc_rows, icc_nz;
 s64 bimc, cnoc, snoc, mmnrt;
};

unsigned int a9_sleep_rpm_bus0_rows(struct a9_bus0_row *, unsigned int);
void a9_sleep_rpm_bus0_summary(struct a9_bus0_sum *);
unsigned int a9_sleep_rpm_corner_rows(struct a9_bus0_row *, unsigned int, unsigned int);

enum a9_sleep_event {
 A9_MPM_ATTEMPT, A9_MPM_CONTEXT, A9_DEADLINE_READ, A9_DEADLINE_FINITE,
 A9_RPM_UNREADY, A9_RPM_WRITER, A9_RPM_TIMEOUT, A9_RPM_OWNED,
 A9_ACK_UNREADY, A9_ACK_PENDING, A9_ACK_RX, A9_ACK_STATE, A9_ACK_AFFINITY,
 A9_WAKE_AFFINITY, A9_STATUS, A9_MAILBOX, A9_PUBLISH_FAIL,
 A9_PUBLISHED, A9_MPM_SUCCESS, A9_RESUMED, A9_SLEEPSTATE_PROBE,
 A9_SLEEPSTATE_PREPARE, A9_SLEEPSTATE_RESUME, A9_SLEEPSTATE_ERROR,
 A9_S2IDLE_ENTER, A9_S2IDLE_CPU_PM_REJECT, A9_CTX_RUNTIME, A9_CTX_IRQS_ON, A9_CTX_NOT_FROZEN, A9_MPM_STATE_MISSING, A9_PD_VISIT, A9_PD_NOT_ON, A9_PD_ALWAYS_ON, A9_PD_DEV_BUSY, A9_PD_CHILD_ON, A9_PD_CHILD_SHALLOW, A9_PD_GOV_REJECT, A9_PD_ALLOWED,
 A9_EVENT_COUNT
};
#ifdef A9_SLEEP_DIAG
void a9_sleep_event(enum a9_sleep_event event);
void a9_sleep_mpm_pd_event(struct generic_pm_domain *pd, enum a9_sleep_event event);
void a9_sleep_rpm_vote(int state, u32 type, u32 id, const void *buf, size_t count, int ret);
void a9_sleep_psci(u32 state, int ret, bool s2idle);
void a9_sleep_psci_raw(u32 state, int ret);
void a9_sleep_irq_wakeup(unsigned int irq, const char *name);
void a9_sleep_pd_add(unsigned int id, struct generic_pm_domain *pd);
void a9_sleep_pd_del(struct generic_pm_domain *pd);
#else
static inline void a9_sleep_event(enum a9_sleep_event event) { }
static inline void a9_sleep_mpm_pd_event(struct generic_pm_domain *pd, enum a9_sleep_event event) { }
static inline void a9_sleep_rpm_vote(int state, u32 type, u32 id, const void *buf, size_t count, int ret) { }
static inline void a9_sleep_psci(u32 state, int ret, bool s2idle) { }
static inline void a9_sleep_psci_raw(u32 state, int ret) { }
static inline void a9_sleep_irq_wakeup(unsigned int irq, const char *name) { }
static inline void a9_sleep_pd_add(unsigned int id, struct generic_pm_domain *pd) { }
static inline void a9_sleep_pd_del(struct generic_pm_domain *pd) { }
#endif
#endif
