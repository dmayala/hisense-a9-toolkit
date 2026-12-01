/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdio.h>
#include "input-policy.h"

int main(void)
{
	/* Stock A9 DT and update_sw_icl_max, not generic upstream SMB5 values. */
	assert(stock_input_current(1, 1, 500000, 2000000, 900000) == 500000);
	assert(stock_input_current(4, 1, 500000, 2000000, 900000) == 1500000);
	assert(stock_input_current(8, 1, 500000, 2000000, 900000) == 2000000);
	assert(stock_input_current(2, 1, 500000, 2000000, 900000) == 2000000);
	assert(stock_input_current(0x28, 1, 500000, 2000000, 900000) == 100000);
	assert(stock_input_current(0x48, 1, 500000, 2000000, 900000) == 100000);
	assert(stock_input_current(16, 1, 500000, 2000000, 900000) == 900000);
	/* USB reset, configure and suspend votes; CDP is independent of suspend. */
	assert(stock_input_current(1, 1, 100000, 2000000, 900000) == 100000);
	assert(stock_input_current(1, 1, 2000, 2000000, 900000) == 0);
	assert(stock_input_current(4, 1, 2000, 2000000, 900000) == 1500000);
	/* Exact four USB51 encodings in stock set_sdp_current. */
	assert(stock_usb51_options(100000) == 0);
	assert(stock_usb51_options(150000) == 4);
	assert(stock_usb51_options(500000) == 2);
	assert(stock_usb51_options(900000) == 6);
	/* Stock's exact HVDCP result includes DCP; QC_CHARGER status can also
	 * promote a result to HVDCP2, but cannot bypass APSD completion. */
	assert(stock_input_current(8, 0, 500000, 2000000, 900000) == 100000);
	assert(stock_input_current(0x20, 1, 500000, 2000000, 900000) == 100000);
	assert(stock_input_current(0x40, 1, 500000, 2000000, 900000) == 100000);
	/* Both exact QC results and every QC-promoted result retain 100 mA
	 * until the separate HVDCP_CHECK_TIMEOUT bit6, even with a USB vote. */
	const unsigned int qc_sources[] = {0x20, 0x40, 0x28, 0x48, 1, 2, 4, 8, 0x10};
	for (unsigned int i = 0; i < sizeof(qc_sources) / sizeof(qc_sources[0]); i++) {
		assert(stock_input_current(qc_sources[i], 0x03, 900000, 2000000, 900000) == 100000);
		assert(stock_input_current(qc_sources[i], 0x43, 900000, 2000000, 900000) == 2000000);
		assert(stock_input_current(qc_sources[i], 0x42, 900000, 2000000, 900000) == 100000);
	}
	assert(stock_input_current(0x28, 0x41, 500000, 2000000, 900000) == 2000000);
	assert(stock_input_current(0x48, 0x41, 500000, 2000000, 900000) == 2000000);
	assert(stock_apsd_source(0x48, 3) == 0x48);
	assert(stock_apsd_source(0x02, 3) == 0x28);
	assert(stock_apsd_source(0x28, 2) == 0);
	assert(stock_input_current(0x03, 1, 500000, 2000000, 900000) == 100000);
	assert(stock_input_current(0x60, 1, 500000, 2000000, 900000) == 100000);
	/* Board limits remain inputs, rather than a permanently inherited selector. */
	assert(stock_input_current(8, 1, 500000, 1500000, 700000) == 1500000);
	assert(stock_input_current(2, 1, 500000, 1500000, 700000) == 1500000);
	assert(stock_input_current(0x28, 0x41, 500000, 1500000, 700000) == 1500000);
	assert(stock_input_current(0x48, 0x41, 500000, 1500000, 700000) == 1500000);
	assert(stock_input_current(16, 1, 500000, 1500000, 700000) == 700000);
	/* F2 is inherited: a writable 900 mA USB vote still has its stock USB51
	 * encoding. R121 does not impose a new universal SDP 500 mA cap. */
	assert(stock_input_current(1, 1, 900000, 2000000, 900000) == 900000);
	puts("PASS: source limits, QC timeout gate, USB votes/encodings, APSD and board limits");
	return 0;
}
