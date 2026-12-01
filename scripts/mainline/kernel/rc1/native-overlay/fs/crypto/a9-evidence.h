/* SPDX-License-Identifier: GPL-2.0 */
/* Boot-lifetime successful FBE events, independent of printk and loggers.
 * Values identify only a block device, never a key or user.  No setter is
 * allowed, including via the kernel command line.  Last successful device
 * wins; a different device makes the acceptance probe fail closed.
 */
#ifndef _FSCRYPT_A9_EVIDENCE_H
#define _FSCRYPT_A9_EVIDENCE_H
#include <linux/kdev_t.h>
#include <linux/moduleparam.h>

static int a9_fbe_reject_set(const char *val, const struct kernel_param *kp)
{
	return -EPERM;
}

static int a9_fbe_device_get(char *buf, const struct kernel_param *kp)
{
	dev_t dev = READ_ONCE(*(dev_t *)kp->arg);

	return scnprintf(buf, PAGE_SIZE, "%u:%u\n", MAJOR(dev), MINOR(dev));
}

static const struct kernel_param_ops a9_fbe_device_ops = {
	.set = a9_fbe_reject_set,
	.get = a9_fbe_device_get,
};

#define A9_FBE_DEVICE(name) \
	static dev_t name; \
	module_param_cb(name, &a9_fbe_device_ops, &name, 0400)
#endif
