# Historical R7 versus release r6: systematic initialized-data audit

Release r7 restores the missing GCC HW_CTRL_TRIGGER flag, but it must be
superseded for complete historical parity. This audit additionally finds
CAMSS resource-pointer changes and omitted maXTouch recovery patches. The
source corrections are prepared separately from the running r7 checkout.
No device operation or running-output modification is performed.

## Scope and method

Read the historical R7 and completed r6 run-1 vmlinux, plus all 103 installed
R7 modules and the corresponding r6 package modules. All historical module
hashes match rc1/rc1a-modules-metadata.json. The exact vmlinux SHA256s are
R7 d3b45ee57130df179bec41fe044aa99d469772b11f8c9c2d164a5dc11ec65db2
and r6 a7d44ae51f68b594a521e968f4e06d26088e490eb7bbc2d3b5e98310404cc7e6.
Compare every common nonzero-sized
STT_OBJECT/STT_NOTYPE symbol with the same name and size in initialized .data,
.rodata and .init.data families. This also covers merged ro_after_init data,
.data..percpu and a separately labeled .rodata.text code extension. The actual
ELFs do not retain a separate .data..ro_after_init output section.

There are 41468 matched kernel symbols (5638282 bytes) and 7630 module symbols
(1923801 bytes). All 103 module pairs are inspected; none has an unmatched
sized data symbol. Duplicate local names use available source-file identity
and identical normalized content before link order; no non-identical duplicate
pair remains. Source-file context stripped from a module is not treated as a
missing named symbol.

Mask only encoded AArch64 RELA and decoded RELR fields, preserving every other
byte. No encountered data relocation type is unsupported. Then separately
normalize all 126096 kernel and 30494 module relocation destinations to named
symbols/addends or actual pooled-string bytes. This second step is essential:
relocatable modules can have identical zero placeholders while their relocation
targets change functionality. An anonymous nonprintable SCSI vendor string is
checked separately: its bytes 047c6a00 agree.

## Every common symbol with a non-address byte difference

| Symbol | Difference | Classification |
|---|---|---|
| gcc_vcodec0_gdsc | flags offset1442: 512 to 0 | Functional; corrected in release r7 |
| __pi_mmfr1 | PREL64 field48 increases by4 | Same mmfr1_vh_filter target; link address |
| __pi_mmfr2 | PREL64 field48 increases by4 | Same mmfr2_varange_filter target; link address |
| __pi_pfr0 | PREL64 field48 increases by4 | Same pfr0_sve_filter target; link address |
| __pi_pfr1 | PREL64 field120 increases by4 | Same pfr1_sme_filter target; link address |
| __pi_sw_features | PREL64 field72 increases by4 | Same hvhe_filter target; link address |
| init_uts_ns | Build counter and timestamp | Expected pinned release identity |
| primary_entry | Branch/ADRP/ADD encodings | Assembly in .rodata.text; same targets after linking |

The last row is code included by the extended section-family walk, not a C
data-field change. Its opcode/register sequence is unchanged. The relocated
calls/address pairs still name record_mmu_state, preserve_boot_args,
__pi_create_init_idmap, early_init_stack, __initdata_begin, dcache_inval_poc and
dcache_clean_poc. The five PI rows are explicitly decoded relative pointers;
they are not scalar feature-policy changes.

A further 22477 kernel symbols differ only in encoded addresses and resolve
to the same destinations. The complete per-symbol list, old/new hashes,
section/file identities, masks, byte differences and classifications are
retained in the coordinator evidence files vmlinux.json, classifications.json
and pointer-targets.json. There are no non-pointer module data differences.

## Functional module-pointer differences

In qcom-camss.ko these four arrays each have two changed pointer destinations:

| Symbol | Fields at byte offsets | R7 target | r6 target |
|---|---|---|---|
| csid_res_2290 | 4008, 4144 | csid1 | csid2 |
| csid_res_6115 | 4008, 4144 | csid1 | csid2 |
| csid_res_8x53 | 4008, 4144 | csid1 | csid2 |
| csid_res_8x96 | 4008, 4144 | csid1 | csid2 |

These are the CSID1 register-resource and IRQ-resource names. They select
CSID2 DT resources for the CSID1 subdevice in r6. The stale recovered camss.c
contains all eight wrong strings. Restore exactly these eight fields; do not
change unaffected resource arrays or clock/voltage/interconnect values.

Independent Ghidra readback of historical qcom-camss.ko confirms the relocated
CSID1 pointer/string: Evidence ev_987ca39a828359f1f1c12d01bfbb9ef523b3917177516d5da76539f41bf949e4
and ev_2cdc67ffe85a2fbf9cac497082552bcb5402f9adc567996f2453192df0ef1faf.
Those reads include loader fixups and are not raw relocation placeholders.

## One-sided or differently named/sized data

The complete inventory has 23 unmatched/count-changed kernel keys. They are
reported separately rather than described as compared/equal:

- Atmel clear.6 is missing: eight bytes 2e046f196f376f55 encode the shipped
  T46[4], T111[25], T111[55], T111[85] HSYNC clear sequence. The two recovery
  function-name strings and _rs.4/_rs.7 ratelimit states are also missing.
  The absent source changes are published patches 0068 and 0069: stock HSYNC
  recovery and release active slots on T5/T44 read failure. Restore both.
- Other Atmel __func__ suffixes and buttons_property/keymap_property suffixes
  are compiler ordinal renames; the corresponding bytes agree under renaming.
  All unmatched spellings and sizes remain in the detailed inventory.
- deadline (four bytes, historical default300) becomes
  a9_release_trial_deadline (four bytes, default0). This is the explicit release
  policy; the historical boot override is not an initial ELF data value.
- linux_banner and linux_proc_banner have changed lengths from the pinned
  release build identity/timestamp and binutils version. They are expected.

The native touch object hash dc64284d99027cabc80cfb6228fa6a33af7a1a93831d6efe0ba1f3d4c1394828
matches the retained-member index. Its recovery table agrees with the exact
historical Image. No other clk/gdsc, regulator, interconnect, pinctrl,
OF/platform resource data difference remains within the compared scope.

## Correction and gates

The cumulative source ledger now covers 20 files in nine families, with 94962
unchanged source files. Source reconstruction applies 0068 then 0069 and fixes
the eight CAMSS strings before either clean build. Exact input/output hashes
and the all103-alias preflight remain mandatory.

New native gates follow CAMSS ABS64 relocations to the actual resource names
and bind the touch clear table to vmlinux and raw Image, requiring both recovery
markers. The measured historical binaries pass; actual r6 refuses both gates.
Both new build records must attest data_policy_pass=true; older r6/r7 build
receipts cannot satisfy the new consumer. All existing GCC, deadline/watchdog,
config, CRC/vermagic/dependency, loader metadata, build-id and repeatability
gates remain. There is no timeout extension or metadata waiver.

This is initial-data/static source evidence. It does not certify runtime state,
all unreferenced anonymous bytes, zero-sized labels, arbitrary C layouts or
hardware operation. Unequal sizes and one-sided symbols are retained explicitly.
The replacement must complete fresh native builds and hardware qualification.
