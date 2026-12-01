# R7 source parity audit and release corrections

R7 is a composite retained-object build, not one kernel Git commit. Its raw
Image is SHA256 85c4f1ba155ed02b273660568565938afc0721efdebba8143a0b245c60056694
(compressed c68cebc480916c8869ebd921d24688bd97ed6169db7a239c5a08d7323526010e).
The upstream base is v7.2.10, commit
7b20d05fd38de8e0be168956f6fd241d750c7d69. The cumulative tracked bring-up tree
ends at ab3d710164c746028ff2045e01e2e7b9d610f5ab. Neither commit alone produced
R7. The actual native link retains 2884 members indexed, with their original
hashes, in ../rc1/r93-original-members.json.

The ordered composite is: tracked baseline; boot-reliability/FIX11 native
inputs; INTEG36/43 native replacements; R90 FP9929A replacement and display
modules; R93 GENI replacement; R99 bridge/panel modules; R131 battery/USB
inputs. Later module-only Venus and audio inputs and the ADSP patch also ship.
../rc1/source-lineage.json records the sparse native overlay; the per-module
R7 installed identities are in ../rc1/rc1a-modules-metadata.json. Some stages
were uncommitted builds. A version string or source candidate is not an exact
historical source-to-binary proof.

Release r6 passed native reproducibility and static coverage but regressed
hardware encoding. [R7-VIDEO-POWER.md](R7-VIDEO-POWER.md) resolves the stale GCC
source exception: its shipped VCODEC0 HW_CTRL_TRIGGER flag was absent. Release
r7 restores it and verifies the actual flag word in vmlinux and Image.

## Complete correction list relative to the r5 effective source

r7-source-parity.json names every changed file, with before/after SHA256s and
module binding tables. r7-source-parity.patch applies after the recovered
native/module overlays and current battery/camera inputs, before the release
policy transformation. Its 20 files cover these nine families:

| Family | Source changes |
|---|---|
| SM6115 Venus | core.c resources/OF match, vdec.c, venc.c, hfi.c, hfi_cmds.c, hfi_helper.h, hfi_venus.c, helpers.c, pm_helpers.c; a9-enc-diag.h and a9-stock-hvenc.h |
| Touch recovery | drivers/input/touchscreen/atmel_mxt_ts.c: restore published 0068 HSYNC and 0069 read-error handling |
| Camera resource data | drivers/media/platform/qcom/camss/camss.c: restore eight CSID1 register/IRQ names |
| Video power provider | drivers/clk/qcom/gcc-sm6115.c: restore the measured VCODEC0 HW_CTRL_TRIGGER flag |
| USB suspend | drivers/usb/dwc3/dwc3-qcom-legacy.c: save/restore QSCRATCH on SM6115 |
| ADSP | drivers/remoteproc/qcom_q6v5_pas.c: shipped opt-in manual-start mode |
| DRM fence lifetime | drivers/gpu/drm/drm_crtc.c: remove detached-ops BUG_ON; RCU grace period before cleanup |
| fscrypt zeroout | fs/crypto/bio.c: preserve dm-default-key bypass after bio allocation/reset |
| Audio | drivers/a9-fix11/a9-audio-card.c and a9-aw87519.c: later mixer-controlled card/amp pair, replacing the earlier stream-export pair |

The Venus patch order, all already published under scripts/mainline/video, is
sm6115-stock-firmware.patch, sm6115-encoder-diag.patch,
sm6115-mapped-eos.patch, sm6115-encoder-variants.patch,
sm6115-first-frame.patch, sm6115-stock-encoder-buffers.patch. The last adds
protected internal-buffer ownership and the clock floor; restoring the two
aliases alone would not restore the encoder. The existing nonpixel IOMMU
backend is already in the native overlay and is retained.

The provider correction is the published sm6115-vcodec-hw-trigger.patch.
The other original sources are the published USB QSCRATCH patch, ADSP patch,
DRM patch 0061 (Andre Draszik's paired upstream fixes, attribution retained in
that original exported patch), FIX11 archived fscrypt bio source, and the later
published audio card/amp sources. The cumulative correction includes their
actual C changes and preserves the original upstream source headers.

## All-module and Image comparisons

Measured .modinfo was read directly from all 103 hash-verified R7 ELF modules
and both completed r5 builds. Exactly one module loses aliases: venus-core
has 22 instead of 24, missing of:N*T*Cqcom,sm6115-venus and its C* form. All
other alias sets match. All softdep sets match. The only depends difference
is snd-soc-a9-audio adding snd-soc-a9-aw87519. Parameter/firmware comparison
also finds the missing ADSP manual-start and Venus stock/encoder parameters;
all other module parameter/firmware declarations match. r7-loader-metadata.json
contains the complete measured reference, including installed hashes.

All 2884 R7 native object paths occur in r5's linked object inventory. The 32
extra paths are EFI stub objects included by normal Kbuild. All 2652 linked
driver/match/init symbol names match. Of 1901 exact NUL-delimited
compatible-shaped strings (vendor/device names at least three characters),
the only missing r5 string is qcom,sm6115-dwc3, restored with QSCRATCH handling.
These are static coverage checks, not runtime device binding or encoder proof.
The complete required native objects, driver/match/init symbols and compatible
strings are published in r7-image-coverage.json.

The retained-member primary-source walk covers all 2884 members: 2841 source
candidates equal r5, five differ, 23 lack a normal primary-source .cmd record,
and 15 primary paths are unavailable/generated. Three of the five differences
are the missing native fixes above (USB, DRM, fscrypt bio); GENI is the expected
later R93 replacement already captured by the overlay. The remaining TCPMSS
path resolves incorrectly through a case-folded archive link: the actual R7
and r5 TCPMSS object .text bytes are identical, so the unrelated lowercase
matcher source is not substituted. The 38 exceptional rows are retained in the
private source audit rather than silently described as original source proof.
They include manual replacements, generated PI/ASN.1/Unicode/logo/VT/certificate
sources and a stale GCC clock path. Native object/driver/compatible coverage,
full config comparison and new ELF metadata checks remain mandatory. The old
retained build's complete byte provenance cannot be retroactively certified
from these records; r6 publishes and rebuilds its complete effective source.

## Deliberate release differences

The complete effective config delta from r93.config in r5 is four entries:
CONFIG_A9_BOOT_DEADLINE_DEFAULT_SECONDS absent -> 0 (the coordinator's compiled
release policy), CONFIG_AS_HAS_LSUI n -> y, AS_VERSION 24400 -> 24600 and
LD_VERSION 24400 -> 24600 (toolchain probes). ARM64_LSUI remains disabled.
No other functional config change is admitted; r6 repeats that comparison.
CONFIG_QCOM_WDT=y and qcom_wdt.a9_guard=0 retain the ordinary QCOM watchdog.

Normal Kbuild wiring replaces manual linking of deadline/QSEECom and external
module preparation. Canonical C/assembly file/debug prefix maps, fixed build
identity and timestamps are reproducibility changes. The compiled deadline is
zero; the release removes both trial cmdline tokens and the vendor completion
beacon. DT properties/reservations and minimal recovery-DTBO remain bound to
the existing reference. Native Image and modules always ship together; R7
CRC/vermagic differences remain diagnostics, never permission to mix tuples.

## Gates before and during the two builds

The source-only alias preflight runs before either compiler pass. It binds
94962 unchanged source files to the measured r5 source digest and all 20
corrective files to exact resulting hashes. Module binding tables are unchanged
except Venus; its OF table generates all 24 expected aliases. Every one of the
103 predicted alias sets must equal the measured R7 reference. The test also
replays the actual r5 missing-alias failure. This predicts source aliases; it
does not claim new native modules exist.

Each fresh native build independently compares every selected module's alias,
depends, softdep, parameter/type and firmware declarations, then checks the
Image's native object paths, driver/match/init symbols and compatible strings.
A mismatch refuses before starting the second clean build. The old swap check
is unchanged. Both new runs must pass these gates and full artifact/GNU build-id
reproducibility before the tuple consumer accepts functional_parity_pass=true.

The r7 native gate also verifies gcc_vcodec0_gdsc.flags=512 against both the
ELF and actual Image and requires video_power_policy_pass in both runs. R6's
matching aliases/driver names do not supersede its observed hardware failure.

The systematic [data audit](R7-DATA-AUDIT.md) also checks relocation targets,
which raw placeholder bytes cannot establish. It requires native CAMSS and
touch recovery data gates in both replacement builds. Release r7 is superseded
for complete parity; its running output remains untouched.
