// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (c) 2015, Sony Mobile Communications AB.
 * Copyright (c) 2012-2013, The Linux Foundation. All rights reserved.
 */

#include <linux/module.h>
#include <linux/platform_device.h>
#include <linux/of_platform.h>
#include <linux/of.h>
#include <linux/io.h>
#include <linux/interrupt.h>
#include <linux/slab.h>
#include <linux/spinlock.h>
#include <linux/atomic.h>
#include <linux/unaligned.h>
#include <linux/soc/qcom/a9-sleep.h>
#include <linux/soc/qcom/a9-sleep-diag.h>

#include <linux/rpmsg.h>
#include <linux/soc/qcom/smd-rpm.h>

#define RPM_REQUEST_TIMEOUT     (5 * HZ)

/**
 * struct qcom_smd_rpm - state of the rpm device driver
 * @rpm_channel:	reference to the smd channel
 * @dev:		rpm device
 * @ack:		completion for acks
 * @lock:		mutual exclusion around the send/complete pair
 * @ack_status:		result of the rpm request
 */
struct qcom_smd_rpm {
	struct rpmsg_endpoint *rpm_channel;
	struct device *dev;

	struct completion ack;
	struct mutex lock;
	int ack_status;
};

static DEFINE_RAW_SPINLOCK(a9_rpm_lock);
static bool a9_rpm_ready, a9_rpm_asleep, a9_rpm_uncertain;
static unsigned int a9_rpm_writers;
/* R161 bus-sleep0 */
static bool a9_r161_bus0;
static atomic_t a9_r161_rewrites = ATOMIC_INIT(0), a9_r161_suspends = ATOMIC_INIT(0);
static struct qcom_smd_rpm *a9_r161_rpm;
/* R162 cxmx-nom / cxmx-ret: sleep-set level rows of the selected resources forced to this vlvl (0 = off). */
static u32 a9_r162_level;
static unsigned int a9_r162_sel;
static atomic_t a9_r162_rewrites = ATOMIC_INIT(0), a9_r162_suspends = ATOMIC_INIT(0);

/* Sleep-set bus rate/bw KVPs are sent as 0 (== ACTIVE_ONLY consumers). */
static void a9_r161_zero_sleep(u32 type, u8 *p, size_t count)
{
	size_t off = 0;

	while (count - off >= 8) {
		u32 key = get_unaligned_le32(p + off);
		u32 size = get_unaligned_le32(p + off + 4);

		if (size > count - off - 8)
			break;
		if (size == 4 && a9_bus0_class(type, key) &&
		    get_unaligned_le32(p + off + 8)) {
			put_unaligned_le32(0, p + off + 8);
			atomic_inc(&a9_r161_rewrites);
		}
		off += 8 + size;
	}
}

/* Sleep-set level rows of the selected resources (a9_r162_sel) are sent as a9_r162_level. */
static void a9_r162_corner_sleep(u32 type, u8 *p, size_t count)
{
	size_t off = 0;
	u32 level = READ_ONCE(a9_r162_level);

	while (count - off >= 8) {
		u32 key = get_unaligned_le32(p + off);
		u32 size = get_unaligned_le32(p + off + 4);

		if (size > count - off - 8)
			break;
		if (size == 4 && a9_corner_class(type, key, READ_ONCE(a9_r162_sel)) &&
		    get_unaligned_le32(p + off + 8) != level) {
			put_unaligned_le32(level, p + off + 8);
			atomic_inc(&a9_r162_rewrites);
		}
		off += 8 + size;
	}
}

#if IS_BUILTIN(CONFIG_QCOM_SMD_RPM)
int qcom_smd_rpm_a9_sleep_begin(void)
{
	unsigned long flags;
	int ret = 0;

	raw_spin_lock_irqsave(&a9_rpm_lock, flags);
	if (!a9_rpm_ready || a9_rpm_writers || a9_rpm_asleep || a9_rpm_uncertain) {
		a9_sleep_event(!a9_rpm_ready ? A9_RPM_UNREADY :
			       a9_rpm_writers ? A9_RPM_WRITER :
			       a9_rpm_uncertain ? A9_RPM_TIMEOUT : A9_RPM_OWNED);
		ret = -EBUSY;
	} else
		a9_rpm_asleep = true;
	raw_spin_unlock_irqrestore(&a9_rpm_lock, flags);
	if (READ_ONCE(a9_r161_bus0)) {
		unsigned int n = atomic_inc_return(&a9_r161_suspends);

		/* First attempt and every 50th: ledger recount, deferred print. */
		if (n == 1 || !(n % 50)) {
			struct a9_bus0_sum s;

			a9_sleep_rpm_bus0_summary(&s);
			printk_deferred(KERN_INFO "A9_R161_BUS0 recount suspends=%u rewrites=%d clk_rows=%u clk_nz=%u icc_rows=%u icc_nz=%u bimc=%lld cnoc=%lld snoc=%lld mmnrt=%lld\n",
					n, atomic_read(&a9_r161_rewrites),
					s.clk_rows, s.clk_nz, s.icc_rows, s.icc_nz,
					s.bimc, s.cnoc, s.snoc, s.mmnrt);
		}
	}
	if (READ_ONCE(a9_r162_level)) {
		unsigned int n = atomic_inc_return(&a9_r162_suspends);

		/* First attempt and every 50th; the ledger rows are read by sysfs. */
		if (n == 1 || !(n % 50))
			printk_deferred(KERN_INFO "A9_R162_CORNER recount suspends=%u level=%u sel=%u rewrites=%d\n",
					n, READ_ONCE(a9_r162_level), READ_ONCE(a9_r162_sel),
					atomic_read(&a9_r162_rewrites));
	}
	return ret;
}

/* R161: from now on all sleep-set bus rows are 0; replay current non-zero rows. */
int qcom_smd_rpm_a9_bus0_enable(unsigned int *clk, unsigned int *icc, unsigned int *err)
{
	struct qcom_smd_rpm *rpm = READ_ONCE(a9_r161_rpm);
	struct a9_bus0_row *rows;
	unsigned int n, i;
	int ret = 0;

	/* Set first: any concurrent writer already sends 0. */
	WRITE_ONCE(a9_r161_bus0, true);
	if (!rpm) {
		(*err)++;
		return -ENODEV;
	}
	rows = kmalloc_array(A9_BUS0_ROWS, sizeof(*rows), GFP_KERNEL);
	if (!rows) {
		(*err)++;
		return -ENOMEM;
	}
	n = a9_sleep_rpm_bus0_rows(rows, A9_BUS0_ROWS);
	for (i = 0; i < n; i++) {
		struct {
			__le32 key, nbytes, value;
		} req = {
			.key = cpu_to_le32(rows[i].key),
			.nbytes = cpu_to_le32(4),
			.value = 0,
		};
		int r = qcom_rpm_smd_write(rpm, QCOM_SMD_RPM_SLEEP_STATE,
					   rows[i].type, rows[i].id,
					   &req, sizeof(req));

		if (r) {
			(*err)++;
			if (!ret)
				ret = r;
		} else if (a9_bus0_class(rows[i].type, rows[i].key) == A9_BUS0_CLK) {
			(*clk)++;
		} else {
			(*icc)++;
		}
	}
	kfree(rows);
	return ret;
}

/* R162: from now on every selected sleep-set level row is @level; replay the acknowledged rows. */
int qcom_smd_rpm_a9_corner_enable(u32 level, unsigned int sel, unsigned int *rows_done, unsigned int *err)
{
	struct qcom_smd_rpm *rpm = READ_ONCE(a9_r161_rpm);
	struct a9_bus0_row *rows;
	unsigned int n, i;
	int ret = 0;

	/* Level first: any concurrent writer already sends it. */
	WRITE_ONCE(a9_r162_sel, sel);
	WRITE_ONCE(a9_r162_level, level);
	if (!rpm) {
		(*err)++;
		return -ENODEV;
	}
	rows = kmalloc_array(A9_BUS0_ROWS, sizeof(*rows), GFP_KERNEL);
	if (!rows) {
		(*err)++;
		return -ENOMEM;
	}
	n = a9_sleep_rpm_corner_rows(rows, A9_BUS0_ROWS, sel);
	for (i = 0; i < n; i++) {
		struct {
			__le32 key, nbytes, value;
		} req = {
			.key = cpu_to_le32(rows[i].key),
			.nbytes = cpu_to_le32(4),
			.value = cpu_to_le32(level),
		};
		int r = qcom_rpm_smd_write(rpm, QCOM_SMD_RPM_SLEEP_STATE,
					   rows[i].type, rows[i].id,
					   &req, sizeof(req));

		if (r) {
			(*err)++;
			if (!ret)
				ret = r;
		} else {
			(*rows_done)++;
		}
	}
	kfree(rows);
	return ret;
}

void qcom_smd_rpm_a9_sleep_end(void)
{
	unsigned long flags;

	raw_spin_lock_irqsave(&a9_rpm_lock, flags);
	a9_rpm_asleep = false;
	raw_spin_unlock_irqrestore(&a9_rpm_lock, flags);
}

#endif

/**
 * struct qcom_rpm_header - header for all rpm requests and responses
 * @service_type:	identifier of the service
 * @length:		length of the payload
 */
struct qcom_rpm_header {
	__le32 service_type;
	__le32 length;
};

/**
 * struct qcom_rpm_request - request message to the rpm
 * @msg_id:	identifier of the outgoing message
 * @flags:	active/sleep state flags
 * @type:	resource type
 * @id:		resource id
 * @data_len:	length of the payload following this header
 */
struct qcom_rpm_request {
	__le32 msg_id;
	__le32 flags;
	__le32 type;
	__le32 id;
	__le32 data_len;
};

/**
 * struct qcom_rpm_message - response message from the rpm
 * @msg_type:	indicator of the type of message
 * @length:	the size of this message, including the message header
 * @msg_id:	message id
 * @message:	textual message from the rpm
 *
 * Multiple of these messages can be stacked in an rpm message.
 */
struct qcom_rpm_message {
	__le32 msg_type;
	__le32 length;
	union {
		__le32 msg_id;
		DECLARE_FLEX_ARRAY(u8, message);
	};
};

#define RPM_SERVICE_TYPE_REQUEST	0x00716572 /* "req\0" */

#define RPM_MSG_TYPE_ERR		0x00727265 /* "err\0" */
#define RPM_MSG_TYPE_MSG_ID		0x2367736d /* "msg#" */

/**
 * qcom_rpm_smd_write - write @buf to @type:@id
 * @rpm:	rpm handle
 * @state:	active/sleep state flags
 * @type:	resource type
 * @id:		resource identifier
 * @buf:	the data to be written
 * @count:	number of bytes in @buf
 */
int qcom_rpm_smd_write(struct qcom_smd_rpm *rpm,
		       int state,
		       u32 type, u32 id,
		       void *buf,
		       size_t count)
{
	static unsigned msg_id = 1;
	int left;
	int ret;
	unsigned long flags;
	bool tracked;
	struct {
		struct qcom_rpm_header hdr;
		struct qcom_rpm_request req;
		u8 payload[];
	} *pkt;
	size_t size = sizeof(*pkt) + count;

	/* SMD packets to the RPM may not exceed 256 bytes */
	if (WARN_ON(size >= 256))
		return -EINVAL;

	pkt = kmalloc(size, GFP_ATOMIC);
	if (!pkt)
		return -ENOMEM;

	raw_spin_lock_irqsave(&a9_rpm_lock, flags);
	tracked = a9_rpm_ready;
	if (tracked && a9_rpm_asleep) {
		raw_spin_unlock_irqrestore(&a9_rpm_lock, flags);
		kfree(pkt);
		return -EBUSY;
	}
	if (tracked)
		a9_rpm_writers++;
	raw_spin_unlock_irqrestore(&a9_rpm_lock, flags);
	mutex_lock(&rpm->lock);

	pkt->hdr.service_type = cpu_to_le32(RPM_SERVICE_TYPE_REQUEST);
	pkt->hdr.length = cpu_to_le32(sizeof(struct qcom_rpm_request) + count);

	pkt->req.msg_id = cpu_to_le32(msg_id++);
	pkt->req.flags = cpu_to_le32(state);
	pkt->req.type = cpu_to_le32(type);
	pkt->req.id = cpu_to_le32(id);
	pkt->req.data_len = cpu_to_le32(count);
	memcpy(pkt->payload, buf, count);
	if (state == QCOM_SMD_RPM_SLEEP_STATE && READ_ONCE(a9_r161_bus0))
		a9_r161_zero_sleep(type, pkt->payload, count);
	if (state == QCOM_SMD_RPM_SLEEP_STATE && READ_ONCE(a9_r162_level))
		a9_r162_corner_sleep(type, pkt->payload, count);

	ret = rpmsg_send(rpm->rpm_channel, pkt, size);
	if (ret)
		goto out;

	left = wait_for_completion_timeout(&rpm->ack, RPM_REQUEST_TIMEOUT);
	if (!left)
		ret = -ETIMEDOUT;
	else
		ret = rpm->ack_status;

out:
	/* Log acknowledged values while the sender lock still orders writes. */
	a9_sleep_rpm_vote(state, type, id, pkt->payload, count, ret);
	kfree(pkt);
	mutex_unlock(&rpm->lock);
	if (tracked) {
		raw_spin_lock_irqsave(&a9_rpm_lock, flags);
		if (ret == -ETIMEDOUT)
			a9_rpm_uncertain = true;
		a9_rpm_writers--;
		raw_spin_unlock_irqrestore(&a9_rpm_lock, flags);
	}
	return ret;
}
EXPORT_SYMBOL_GPL(qcom_rpm_smd_write);

static int qcom_smd_rpm_callback(struct rpmsg_device *rpdev,
				 void *data,
				 int count,
				 void *priv,
				 u32 addr)
{
	const struct qcom_rpm_header *hdr = data;
	size_t hdr_length = le32_to_cpu(hdr->length);
	const struct qcom_rpm_message *msg;
	struct qcom_smd_rpm *rpm = dev_get_drvdata(&rpdev->dev);
	const u8 *buf = data + sizeof(struct qcom_rpm_header);
	const u8 *end = buf + hdr_length;
	char msgbuf[32];
	int status = 0;
	u32 len, msg_length;

	if (le32_to_cpu(hdr->service_type) != RPM_SERVICE_TYPE_REQUEST ||
	    hdr_length < sizeof(struct qcom_rpm_message)) {
		dev_err(rpm->dev, "invalid request\n");
		return 0;
	}

	while (buf < end) {
		msg = (struct qcom_rpm_message *)buf;
		msg_length = le32_to_cpu(msg->length);
		switch (le32_to_cpu(msg->msg_type)) {
		case RPM_MSG_TYPE_MSG_ID:
			break;
		case RPM_MSG_TYPE_ERR:
			len = min_t(u32, ALIGN(msg_length, 4), sizeof(msgbuf));
			memcpy_fromio(msgbuf, msg->message, len);
			msgbuf[len - 1] = 0;

			if (!strcmp(msgbuf, "resource does not exist"))
				status = -ENXIO;
			else
				status = -EINVAL;
			break;
		}

		buf = PTR_ALIGN(buf + 2 * sizeof(u32) + msg_length, 4);
	}

	rpm->ack_status = status;
	complete(&rpm->ack);
	return 0;
}

static int qcom_smd_rpm_probe(struct rpmsg_device *rpdev)
{
	struct qcom_smd_rpm *rpm;
	unsigned long flags;
	int ret;

	rpm = devm_kzalloc(&rpdev->dev, sizeof(*rpm), GFP_KERNEL);
	if (!rpm)
		return -ENOMEM;

	mutex_init(&rpm->lock);
	init_completion(&rpm->ack);

	rpm->dev = &rpdev->dev;
	rpm->rpm_channel = rpdev->ept;
	dev_set_drvdata(&rpdev->dev, rpm);
	WRITE_ONCE(a9_r161_rpm, rpm);

	raw_spin_lock_irqsave(&a9_rpm_lock, flags);
	a9_rpm_ready = of_machine_is_compatible("hisense,hlte556n");
	a9_rpm_uncertain = false;
	raw_spin_unlock_irqrestore(&a9_rpm_lock, flags);
	ret = of_platform_populate(rpdev->dev.of_node, NULL, NULL, &rpdev->dev);
	if (ret) {
		raw_spin_lock_irqsave(&a9_rpm_lock, flags);
		a9_rpm_ready = false;
		raw_spin_unlock_irqrestore(&a9_rpm_lock, flags);
	}
	return ret;
}

static void qcom_smd_rpm_remove(struct rpmsg_device *rpdev)
{
	unsigned long flags;

	WRITE_ONCE(a9_r161_rpm, NULL);
	raw_spin_lock_irqsave(&a9_rpm_lock, flags);
	a9_rpm_ready = false;
	raw_spin_unlock_irqrestore(&a9_rpm_lock, flags);
	of_platform_depopulate(&rpdev->dev);
}

static const struct of_device_id qcom_smd_rpm_of_match[] = {
	{ .compatible = "qcom,glink-smd-rpm" },
	{ .compatible = "qcom,smd-rpm" },
	/*
	 * Don't add any more compatibles to the list, two previous entryes
	 * should match all defined devices.
	 */
	{ .compatible = "qcom,rpm-apq8084" },
	{ .compatible = "qcom,rpm-ipq6018" },
	{ .compatible = "qcom,rpm-ipq9574" },
	{ .compatible = "qcom,rpm-msm8226" },
	{ .compatible = "qcom,rpm-msm8909" },
	{ .compatible = "qcom,rpm-msm8916" },
	{ .compatible = "qcom,rpm-msm8936" },
	{ .compatible = "qcom,rpm-msm8953" },
	{ .compatible = "qcom,rpm-msm8974" },
	{ .compatible = "qcom,rpm-msm8976" },
	{ .compatible = "qcom,rpm-msm8994" },
	{ .compatible = "qcom,rpm-msm8996" },
	{ .compatible = "qcom,rpm-msm8998" },
	{ .compatible = "qcom,rpm-sdm660" },
	{ .compatible = "qcom,rpm-sm6115" },
	{ .compatible = "qcom,rpm-sm6125" },
	{ .compatible = "qcom,rpm-sm6375" },
	{ .compatible = "qcom,rpm-qcm2290" },
	{ .compatible = "qcom,rpm-qcs404" },
	{}
};
MODULE_DEVICE_TABLE(of, qcom_smd_rpm_of_match);

static struct rpmsg_driver qcom_smd_rpm_driver = {
	.probe = qcom_smd_rpm_probe,
	.remove = qcom_smd_rpm_remove,
	.callback = qcom_smd_rpm_callback,
	.drv  = {
		.name  = "qcom_smd_rpm",
		.of_match_table = qcom_smd_rpm_of_match,
	},
};

static int __init qcom_smd_rpm_init(void)
{
	return register_rpmsg_driver(&qcom_smd_rpm_driver);
}
arch_initcall(qcom_smd_rpm_init);

static void __exit qcom_smd_rpm_exit(void)
{
	unregister_rpmsg_driver(&qcom_smd_rpm_driver);
}
module_exit(qcom_smd_rpm_exit);

MODULE_AUTHOR("Bjorn Andersson <bjorn.andersson@sonymobile.com>");
MODULE_DESCRIPTION("Qualcomm SMD backed RPM driver");
MODULE_LICENSE("GPL v2");
