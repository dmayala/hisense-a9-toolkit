# RC1-K follow-up: public linux-firmware, not owner inputs

Coordinator decision, 2026-11-13. RC1-K hardware-kit source was completed first in commit `cde9234a`. This follow-up removes exactly three non-stock rows from owner extraction and classifies them as public redistributable linux-firmware. It does not change the installed bytes or the other owner stock inputs.

Pinned source: linux-firmware tag `20250917`, official archive `https://cdn.kernel.org/pub/linux/kernel/firmware/linux-firmware-20250917.tar.xz`; SHA256 `120575b756915a11e736f599316a756b6a29a76d6135ad86208868b21c58fb75`. The archive hash was checked against [kernel.org's published checksum file](https://cdn.kernel.org/pub/linux/kernel/firmware/sha256sums.asc). The exact licence mapping was checked in [upstream WHENCE at the tag](https://gitlab.com/kernel-firmware/linux-firmware/-/raw/20250917/WHENCE).

| Installed path (under /vendor) | Upstream member | Bytes | Exact SHA256 |
| --- | --- | ---: | --- |
| firmware/a9gpu/qcom/a630_sqe.fw | qcom/a630_sqe.fw | 34188 | 1c21b527d9183487cc550dabbb3f43e555df5a977a461934fc61f0635a9aa90c |
| firmware/qcom/a630_sqe.fw | qcom/a630_sqe.fw | 34188 | 1c21b527d9183487cc550dabbb3f43e555df5a977a461934fc61f0635a9aa90c |
| firmware/ath10k/WCN3990/hw1.0/hisense/hlte556n/firmware-5.bin | ath10k/WCN3990/hw1.0/qcm2290/firmware-5.bin | 60 | 80daf4f3a89e6ea8222e45387bb362c854fcd30c02e9da59ca723b39b269cdd2 |

A630 is WHENCE v2.07 (0x207), with `LICENSE.qcom` and `qcom/NOTICE.txt`. The selected ath10k feature descriptor is the **qcm2290** member and its following WHENCE licence group names those same two texts. The base WCN3990 member is also60 bytes but has SHA `fef6539e0127579536bc977be57a90d018b83f2931fedc3a8870fbe38d6c4127` and belongs to the preceding `LICENSE.QualcommAtheros_ath10k` group; it is not a substitute. The entire adreno and ath10k WHENCE stanzas remain verbatim, with the selected files' applicable licence/notice texts. The collector checks the licence following the exact File entry, rather than accepting any licence name elsewhere in the driver stanza. These firmware licences are not relabelled GPL or Apache.

Machine pins: toolkit `scripts/los24/release/notices/public-linux-firmware.json`; device `proprietary/rc1-public-linux-firmware.json` records the public-build source and exact hashes. Current 618-row policy counts: GPL/G121, LOS259, projectApache140, owner74, public-linux-firmware3, unclassified21. Owner selection is now659 inputs (657 installed paths); the H3/D2 stock delta is74/74, with those three public paths absent from proprietary-files.txt and the owner deny catalog. The original stock SQE `.stock` bytes remain owner-only and denied. The unchanged selected empty-file rule remains in force.

## Completed import and D2 merge

Coordinator rc1k-r3 collection PASS:
`/home/user/A9-build/los24-rc1/toshiro/rc1k-linux-firmware-20250917-r2`.
The worker ran the source import locally, independently rehashing that entire
archive and decoding the selected payloads, full notices and WHENCE stanzas.
The catalog now carries four full raw texts with exact hashes; the pin status
is `verified-upstream-collection`. Each of the three exact shipping firmware
hashes is `covered`, with all four texts. Changed shipping hashes still fail.
No archive or raw firmware payload was committed or added to the public kit.

Imported full-text hashes:

| Text | SHA256 |
| --- | --- |
| LICENSE.qcom | be904cd28cb292b80cdb6cf412ab0d9159d431671e987ad433c1f62e0988a9bc |
| qcom/NOTICE.txt | fa43e1b9a13b341a07adca9dbe73d0f9072d7966fdfe811c01f0dd2872d7309a |
| WHENCE.adreno | f907fcd833143cdeb9b9dc2911cae6f3bf76d8328064c8f51a0c46ad9e49b446 |
| WHENCE.ath10k | f97589be776f41d3ecebd2f2666b3f2773564ef275127c0e8cb5ef75f7e7e19c |

Kenpachi D2 is merged through toolkit `d1052561` and device `973b654`.
The corrected coordinator owner-dump-d2-r2 summary records **74/74 fresh stock
additions exact,659 selected,zero missing,657/657 combined individual installed
proofs**. Both release owner catalogs record the summary/proof/audit hashes and
its bounded scope. `owner-inputs.json` now correctly says h3_delta_inputs=74.
The device manifest, proprietary selection, reference inventory and public pin
agree. All1,428 reference paths/digests/modes are preserved. The extractor now
requires the added owner files to match their exact installed hash, tries later
candidates after a wrong version, and removes rejected image-read output.
The stock SQE0x190 companions remain owner-only and hash-denied publicly.

The accepted D2 verifier was not rerun. Its original77-file failure and older
immutable bundles remain historical evidence. The merge retains Kenpachi's
accepted public default of plain visuals, the secure user defaults and no GApps.

**One release collector:** `scripts/los24/release/public_firmware.py`.
Kenpachi's independent collector and receipt remain cross-checks in his clone;
the duplicate fetch/import/build-hook files were excluded when merging. Its
historical receipt in the device inventory retains its original provenance;
WHENCE stanza outer-newline normalization accounts for its different stanza
hashes. No second collector or renderer input hook is wired into this release.

Eleven exact upstream attribution email values in the full qcom/NOTICE.txt are
allowlisted by category, exact path, value SHA and full-file SHA. The unmodified
file has zero findings; copying it to another path or changing its revision
produces21 email findings. No directory-wide or general email exemption is used.

## Validation and remaining scope

Host tests:52 release tests,5 qualification groups and3 D2 extraction groups.
Controls cover the independently recorded upstream tar listing and rejected old
ath10k pin, per-member WHENCE licence groups, import revalidation, exact public
hash claims/full text hashes, pending notices refusing coverage, accepted D2
catalog consistency, owner wrong-version directory/image reads, and scoped
upstream attribution. Tests use synthetic firmware; no device or native build.

Fresh retained-r7 host preview:
`/home/user/A9-build/los24-rc1/toshiro/rc1k-r4-host-preview`.
Debug PASS:65 services,88 actions,19 helper loops;115 validated full licence
texts. The three public firmware claims are covered. Full NOTICE remains
INCOMPLETE for380 pending kernel/LOS bindings and21 standalone exceptions;
those pre-existing RC1-G/build-compliance/RC1-J dependencies are not waived.
The preview is not a final image or public-export result.

Restaged bundle:
`/home/user/A9-build/los24-rc1/toshiro/rc1k-r4`.
Its integration-inputs.json pins both clean merged commits; both manifests must
verify. Old bundles and collection outputs are preserved. Qualification run
order and procedures remain in HANDOFF.md.

Native assembly must still use a fresh upstream download in its own output,
verify the imported notice hashes and materialize the three firmware paths
from that download. Cached vendor firmware is not their build source. The
assembly provenance, final decoded owner/identifier scan, fresh public filesystem
and NOTICE gates remain mandatory. The source import changes recipe identity;
new native assembly/check/exports must use this newly staged source, never edit
old PASS receipts. Integrate actual accepted RC1-G source/hash pins before
assembly; current R7/R131 pins are not a qualification claim for RC1-G bytes.
Coordinator retains r4/G/recovery/phone/native jobs and cleanup. No worker job,
lock, mount, device action, push, network acquisition or escalation is left.

TOSHIRO DONE
