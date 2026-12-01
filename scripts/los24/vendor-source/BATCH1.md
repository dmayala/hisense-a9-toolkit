# Vendor source closure: first batch

The source catalog now consumes eight committed public configurations and two
original VINTF declarations. `config-source/produce.py` regenerates the configs
from manifest-pinned public Git blobs and hash-verified exported toolkit files;
it needs no historical toolkit Git objects. Complete upstream notices and
modification declarations accompany them. The reference tree is comparison
evidence only. All eight retain r7 parsed settings and array order; five retain
identical bytes. Back/front camera JSON serialization and the retained public
BoringSSL comment explain the other byte differences.

The original Keymaster declaration advertises HIDL 4.1 IKeymasterDevice/default.
The original Widevine declaration advertises HIDL 1.3 ICryptoFactory/widevine
and IDrmFactory/widevine. `declarative-hal-contracts.json` records the published
initializer contracts and sanitized evidence. No stock XML text was copied and
owner extraction selection is unchanged. Inherited lower HIDL versions remain
part of those interfaces. Declarations alone do not establish cryptographic,
provisioning or playback qualification. The combined VINTF offline check remains
mandatory during assembly.

`audio-source/` publishes the two audio source patches and the coordinator-only
native runner. Its finite intake in `batch1_inputs.py` accepts exactly two audio
outputs and four vendor aconfig stores from a restored, plan-bound native run.
Absent completion stays pending; changed source/tool/metadata/output or incomplete
coverage fails. The accepted standalone helper retains its original source root
and commit, independently of this new materializer revision.

Final vendor NOTICE is still pending. The GSI compliance database has zero vendor
installed rows. Generating from that database would yield an empty vendor notice.
Build a separate database from the final selected destination-to-producer mapping,
including recursive static/whole-static dependencies, full applicable license
texts, source copies, public firmware, original helpers and owner-file dispositions.
Resolve exact variants and refuse missing or ambiguous mappings. Stage pinned
METADATA and license inputs in an isolated workspace, then run the pinned native
`gen_notice_xml` with `--partition vendor`. Final NOTICE coverage and relocated
module flag-cache coverage must be complete before accepting the assembled vendor.
