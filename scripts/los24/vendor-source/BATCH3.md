# Final native build and vendor image

The combined batch supplies 34 installed paths: six HALs, BootControl,
hostapd, the JAR and RROs, HIDL Codec2, health, storage-health APEX, BPF,
legacy libion/configstore and current vendor protobuf. ICU comes from the
hash-verified completed LOS target files; libcamera-base retains its FOSS
producer receipt. ClearKey CAS uses current LOS protobuf 6.33.5; the obsolete
4.25.8 runtime is omitted. Closed consumers retain libion/configstore ABIs.

The coordinator runs the frozen `batch3_native.py --execute --plan PLAN
--plan-sha256 SHA --profile PROFILE --profile-sha256 SHA`. It builds with
Ninja `-k 0`, verifies both APKs using the built apksigner, restores sources,
releases its LOS lock, and prepares all vendor inputs. Every attempt needs a
fresh output and local CID. The offline container, exact pinned sources,
source restoration, correct signer, export PII/blob policy, and zero missing
files remain binding. A default invocation without `--execute` checks sources
without acquiring the lock or starting a container. Never break the LOS lock.

The signer parser accepts legacy `Signer #N` and `Vx.y Signer` certificate
lines, requiring one distinct certificate equal to the plan. It preserves a
real v3-only fixture. Source overlays grant only the published package
visibility changes and restore the selected original files after the container
terminates. Evidence is excluded from Soong discovery with `.find-ignore`.
The source-only visibility scan precedes every attempt; Soong, Kati and Ninja
remain authoritative for actual build failures. Install collision and host
command analyses are retained as reports, without extra refusal gates.

AOSP's unchanged `gen_notice_xml` resolves native licenses, including package
defaults and transitive static dependencies. The generic GSI install list has no
vendor partition, so its ordinary vendor NOTICE is empty. The runner builds
that standard target and feeds the exact shipped native selection into an
output-local copy of its compliance database. Only installed destinations and
alias rows change; module, package, license and static-dependency metadata stay
from AOSP. Nonshipping build/release/toolchain/aconfig metadata is not promoted
to shipped input. The unmodified AOSP tool runs while source overlays exist.
Its unresolved providers and any shipped files without returned license text
are listed in `aosp-notice/report.json`, without blocking the candidate.

`aosp_notice.py` adds the pinned kernel, firmware, FOSS and project texts as an
appendix. Original AOSP gzip and all appendix source hashes are retained.
XML-forbidden pagination controls are displayed as visible Unicode escapes;
complete text and original bytes remain available. No per-metadata-node direct
`license_texts` requirement remains in the hardware profile.

The whole-vendor symbol model runs as a non-blocking report. Layout, static
linkage, init, VINTF and file-context diagnostics do not establish hardware
compatibility and do not stop assembly. The binding check is the coordinator's
boot of this exact vendor image, followed by logcat/dmesg checks for every vendor
service: `CANNOT LINK`, `dlopen failed` and linker errors. Until that run,
`hardware_tested` and `full_RC1_tuple_proved` remain false.

Preparation writes `final-inputs/prepared-inputs.json`, the consumer ABI report
and `notice/binding.json`. The final readiness check requires all selected
physical files, including the generated NOTICE, with their receipt hashes.
Then assemble without repeating owner extraction:

```sh
python3 -B scripts/los24/vendor-source/real_materialize.py \
  --profile PROFILE --foss-bundle FOSS_BINDING \
  --prepared-inputs NATIVE_OUT/final-inputs/prepared-inputs.json \
  --out FRESH_IMAGE_OUT
```

This writes `vendor-src.img`, `full-diff.json`, `file_contexts`, validation
reports and `result.json`. Populate/readback staging stays on local disk;
only image outputs use NFS. File hashes, declared metadata and staged xattrs
still protect the actual image assembly. No image is flashed by this runner.

Owner extraction uses the backup plus explicitly pinned original stock package
inputs when required by the existing selected hashes. The backup's modem FAT
has a different signed Venus metadata pair; the original supported stock FAT
image supplies the unchanged locked split set. Two stock firmware variants must
remain separate. Stock modem/BT members and stock system/VNDK libraries are read
through a finite image/member manifest from the published owner reconstruction
provenance. These inputs do not add selected owner files or change any firmware
or installed hash. Old extraction caches are never discovered as input sources.
The outer preparation checks original image hashes before consuming an output.
Successful owner extraction retains the 661 installed outputs and source/hash
receipts, then removes only its owned temporary raw staging. `golden_owner.py`
also supports a fresh local scratch output for authorized host-only proofs.
