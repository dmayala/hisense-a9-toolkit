# RC1-M native FOSS producer contract

Pass an actual native producer `binding.json` to `--foss-bundle`. A source/NOTICE
collection result, coverage map, object-relink fixture or source ZIP is not this
binding. The producer must cover exactly the 21 installed paths listed below.
New native file hashes may differ from historical R7; record their actual values.
RC1-M will explain those changes against its reference inventory.

## binding.json

```json
{
  "foss": {
    "root": "/absolute/fresh-native-bundle/files",
    "receipt": "/absolute/fresh-native-bundle/receipt.json",
    "receipt_sha256": "<SHA256 of the final receipt.json bytes>"
  }
}
```

Use absolute paths. `root` must be a specific existing producer directory, not
`/`, `/share/build`, `/home` or `/nix/store`. The receipt file may be beside it.
The `foss` object is mandatory; a generic PASS/status object does not qualify.
`external_binding()` requires the receipt file to exist and delegates its
content/file checks to `assemble.bundle_records()`.

## receipt.json

The following shape shows one row; replace `files` with all 21 rows:

```json
{
  "schema": 1,
  "kind": "foss",
  "status": "PASS",
  "files": {
    "vendor/bin/diag-router": {
      "source": "vendor/bin/diag-router",
      "sha256": "<actual installed native file SHA256>",
      "module": "diag-router"
    }
  },
  "provenance": {
    "source_lock_sha256": "<SHA256 of the pinned source lock>",
    "recipe_sha256": "<SHA256 of the actual native build recipe>",
    "native_build_receipt_sha256": "<SHA256 of the successful native build receipt>"
  }
}
```

Required checker fields are `kind`, `status`, `files`, and those three nonempty
provenance identities. Emit `schema: 1` for the established producer format.
`module` is useful provenance and optional for kind=foss (mandatory for LOS).
Each `source` is a safe relative path under `root`; it must resolve to an actual
regular file within that root. Its actual SHA256 must equal the row's `sha256`.
Each installed map key must be a safe `vendor/...` path. The union of all
kind=foss records must equal the exact catalog set: no missing or extra rows.
Use complete 64-digit lowercase SHA256 values, not the angle-bracket examples.
Hash the complete final receipt bytes, then place that digest in binding.json.
There is no self-hash field in receipt.json.

The hashes do not authenticate a build history on their own. Preserve the
actual source lock, native recipe, successful build log/receipt, toolchain/input
identities and full source/NOTICE outputs for independent review. Do not label
retained installed binaries or source-collection receipts as new native builds.
The existing RC1-J r6 source/NOTICE collection remains useful source/license
input; it does not supply these 21 native file records. The separate iw rebuild
alone does not cover the remaining components.

## Exact installed path set

- `vendor/bin/diag-router`
- `vendor/bin/qrtr-lookup`
- `vendor/bin/rmtfs`
- `vendor/bin/tqftpserv`
- `vendor/etc/a9-wifi/session/tools/iw`
- `vendor/firmware/regulatory.db`
- `vendor/firmware/regulatory.db.p7s`
- `vendor/lib64/a9-camera/libcamera.so`
- `vendor/lib64/egl/libEGL_mesa.so`
- `vendor/lib64/egl/libGLESv1_CM_mesa.so`
- `vendor/lib64/egl/libGLESv2_mesa.so`
- `vendor/lib64/hw/camera.default.so`
- `vendor/lib64/hw/vulkan.adreno.so`
- `vendor/lib64/libcamera/ipa/ipa_soft_simple.so`
- `vendor/lib64/libgallium_dri.so`
- `vendor/libexec/libcamera/soft_ipa_proxy`
- `vendor/share/libcamera/ipa/simple/hi556.yaml`
- `vendor/share/libcamera/ipa/simple/hi846.yaml`
- `vendor/share/libcamera/ipa/simple/imx576_a6l.yaml`
- `vendor/share/libcamera/ipa/simple/s5k3t1.yaml`
- `vendor/share/libcamera/ipa/simple/uncalibrated.yaml`

## Read-only producer check

From the frozen RC1-M source, call:

```python
import json
from pathlib import Path
import real_materialize
catalog = json.loads(Path("producer-catalog.json").read_text())
wanted = {name for name, row in catalog["files"].items()
          if row["bucket"] == "RC1-J"}
real_materialize.external_binding(Path("/actual/native/binding.json"), "foss", wanted)
```

This checks structure, complete coverage, receipt and payload hashes without
materializing a vendor image. It does not replace native build/source review.
Keep the materializer's FOSS gate and use the real binding path in the final
COORDINATOR-RUN; a placeholder is not a passing producer.
