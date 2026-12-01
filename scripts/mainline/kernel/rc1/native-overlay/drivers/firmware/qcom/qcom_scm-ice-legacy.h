/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef __QCOM_SCM_ICE_LEGACY_H
#define __QCOM_SCM_ICE_LEGACY_H

/*
 * A9 stock crypto_qti_program_key @ 0xffffff800862bcd0,
 * crypto_qti_invalidate_key @ 0xffffff800862bf20, and
 * crypto_qti_tz_raw_secret @ 0xffffff800862bfd8 (package kernel).
 * These are storage commands 5/6/7, not the HWKM commands 3/4/7.
 * crypto_qti_init @ 0xffffff8009c940d4 selects storage_type=10 for UFS.
 * Keep descriptor construction shared with the host marshalling tests.
 */
#define QCOM_SCM_ES_LEGACY_SET_ICE_KEY 0x05
#define QCOM_SCM_ES_LEGACY_INVALIDATE_ICE_KEY 0x06
#define QCOM_SCM_ICE_LEGACY_UFS 10

static inline struct qcom_scm_desc
qcom_scm_ice_legacy_set_desc(u32 slot, u64 key_phys, u32 key_size, u32 dusize)
{
	return (struct qcom_scm_desc) {
		.svc = QCOM_SCM_SVC_ES,
		.cmd = QCOM_SCM_ES_LEGACY_SET_ICE_KEY,
		.arginfo = QCOM_SCM_ARGS(6, QCOM_SCM_VAL, QCOM_SCM_RW,
				       QCOM_SCM_VAL, QCOM_SCM_VAL,
				       QCOM_SCM_VAL, QCOM_SCM_VAL),
		.args = { slot, key_phys, key_size, 3, dusize,
			  QCOM_SCM_ICE_LEGACY_UFS },
		.owner = ARM_SMCCC_OWNER_SIP,
	};
}

static inline struct qcom_scm_desc qcom_scm_ice_legacy_evict_desc(u32 slot)
{
	return (struct qcom_scm_desc) {
		.svc = QCOM_SCM_SVC_ES,
		.cmd = QCOM_SCM_ES_LEGACY_INVALIDATE_ICE_KEY,
		.arginfo = QCOM_SCM_ARGS(2),
		.args = { slot, QCOM_SCM_ICE_LEGACY_UFS },
		.owner = ARM_SMCCC_OWNER_SIP,
	};
}

static inline struct qcom_scm_desc
qcom_scm_ice_legacy_derive_desc(u64 key_phys, u32 key_size, u64 secret_phys)
{
	return (struct qcom_scm_desc) {
		.svc = QCOM_SCM_SVC_ES,
		.cmd = QCOM_SCM_ES_DERIVE_SW_SECRET,
		.arginfo = QCOM_SCM_ARGS(4, QCOM_SCM_RW, QCOM_SCM_VAL,
				       QCOM_SCM_RW, QCOM_SCM_VAL),
		.args = { key_phys, key_size, secret_phys, 32 },
		.owner = ARM_SMCCC_OWNER_SIP,
	};
}
#endif
