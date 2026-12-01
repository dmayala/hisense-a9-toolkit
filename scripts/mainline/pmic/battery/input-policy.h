/* SPDX-License-Identifier: GPL-2.0-only */
/* Stock A9 SMB5 policy/USB51 encodings; see charging-control.md. */
static inline unsigned int stock_apsd_source(unsigned int source,
					    unsigned int status)
{
	unsigned int result = 0;

	if (!(status & 1))
		return 0;
	/* Stock smblib_get_apsd_result (VA 0xffffff8008a32248): exact
	 * results, not arbitrary unions of charger bits. QC includes DCP. */
	switch (source & 0x7f) {
	case 0x01: case 0x02: case 0x04: case 0x08: case 0x10:
	case 0x28: case 0x48:
		result = source & 0x7f;
	}
	/* APSD_STATUS QC_CHARGER promotes every result except HVDCP3 to
	 * HVDCP2 (stock VA 0xffffff8008a3230c..318). */
	if ((status & 2) && result != 0x48)
		result = 0x28;
	return result;
}

static inline int stock_usb_current(int ua)
{
	if (ua <= 25000)
		return 0;
	if (ua >= 900000)
		return 900000;
	if (ua >= 500000)
		return 500000;
	if (ua >= 150000)
		return 150000;
	return 100000;
}

static inline int stock_input_current(unsigned int source, unsigned int apsd_status,
				      int usb_ua, int dcp_ua, int float_ua)
{
	switch (stock_apsd_source(source, apsd_status)) {
	case 0x01: return stock_usb_current(usb_ua);
	case 0x04: return 1500000; /* CDP */
	case 0x02: /* OCP is stock USB_DCP. */
	case 0x08: return dcp_ua;
	case 0x28:
	case 0x48:
		/* Source recognition alone does not release stock's initial ICL.
		 * HVDCP_CHECK_TIMEOUT gates its QC vote (VA 0xffffff8008a34638).
		 * Keep 100 mA until bit6; then use only our board DCP ceiling,
		 * without QC voltage requests or stock's separate 3 A vote. */
		return apsd_status & 0x40 ? dcp_ua : 100000;
	case 0x10: return float_ua;
	default: return 100000;
	}
}

static inline unsigned int stock_usb51_options(int ua)
{
	return (ua == 150000 || ua == 900000 ? 4 : 0) |
		(ua >= 500000 ? 2 : 0);
}
