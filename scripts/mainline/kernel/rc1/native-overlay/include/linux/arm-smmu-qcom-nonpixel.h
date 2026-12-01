/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef _LINUX_ARM_SMMU_QCOM_NONPIXEL_H
#define _LINUX_ARM_SMMU_QCOM_NONPIXEL_H

#include <linux/kconfig.h>
#include <linux/types.h>

struct iommu_domain;

/* True only after the SM6115 nonpixel root table was shared with VMID11. */
#if IS_REACHABLE(CONFIG_ARM_SMMU) && IS_ENABLED(CONFIG_ARM_SMMU_QCOM)
bool qcom_smmu_nonpixel_domain_ready(struct iommu_domain *domain);
#else
static inline bool qcom_smmu_nonpixel_domain_ready(struct iommu_domain *domain)
{
	return false;
}
#endif

#endif
