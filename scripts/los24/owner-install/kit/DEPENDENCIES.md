# Owner kit dependencies (Linux only, x86-64 or ARM64)

Everything runs on YOUR computer. Nothing is uploaded. About 30 GiB free disk is needed next to the output
directory (the vendor image is assembled twice in scratch space), and about 2 GiB RAM.

## Tools

| Tool | Measured version | Notes |
|---|---|---|
| Python | 3.14.8 (3.11+ should work) | |
| pyelftools | 0.32 | `pip install -r requirements.txt` (a venv is fine) |
| unicorn | 2.1.4 | same; used to run the E Ink control-table extraction against your own composer binary |
| e2fsprogs (`debugfs`, `mke2fs`, `e2fsck`) | **1.47.4** | ext4 layout depends on the version. `./build-tools.sh` builds it into `./tools` |
| patchelf | **0.15.2** | replays two recorded ELF edits, each checked against a pinned hash. `./build-tools.sh` |
| mtools (`mcopy`) | 4.0.48 | reads your modem and Bluetooth FAT images |
| android-tools (`lpunpack`, `lpmake`) | 37.0.0p1 (any recent) | AOSP `partition_tools`; distro packages are often called `android-sdk-libsparse-utils` or `android-tools-*` |
| C compiler (`cc`) | gcc 16.2.0 measured | builds two small host helpers shipped as source in the kit |
| xz | any | decompresses `system.img.xz` (needs about 65 MiB RAM) |
| qemu-aarch64 (optional) | any | only for the ARM helper's self-test on an x86 host; otherwise pass `--skip-selftest` |

`E2FSPROGS_FAKE_TIME=1796107560` is set by the script, so the result does not depend on the clock.
With e2fsprogs 1.47.4 the assembled vendor.img is bit-identical on every phone with the same stock
firmware (sha256 recorded in `release.json`). With another e2fsprogs the script stops unless you pass
`--allow-vendor-mismatch`; the per-file readback against the plan must still pass.

NixOS: `nix-shell -p "python3.withPackages (ps: [ps.pyelftools ps.unicorn])" e2fsprogs mtools android-tools patchelf gcc`.

## Stock package (you must obtain it; we cannot ship it)

The extraction needs four files from the ORIGINAL Hisense stock firmware package `L2037.6.04.06.00`
(QFIL/EDL package, 2022-07-12), in one folder:

| File | sha256 |
|---|---|
| `NON-HLOS.bin` | `500bfb9ebc446fe82152fdfe7ec37555bec26ea3134ed53cbf4bcb14e5bc4eb1` |
| `NON-HLOS_001360E1.bin` | `b6caadf56572732e3dc182f966787a8c455eb323408337f36d014c2099762ef2` |
| `BTFM.bin` | `97c0f68adcd0b5ed7bab01e995b7be79d8a1c9bd2a5b9d76fdef82cc71a704ce` |
| `super_2.img` | `645323843390057afc5e4cf25a5c78f4115bc4e5a8716e7f85fa8744ea3165e6` |

Every member read out of them is checked against `stock-pins.json`. Files with other hashes are refused;
the script never substitutes the copies from your phone.

## Entry point

```
./build-tools.sh                      # only if your e2fsprogs/patchelf differ from the table
./a9-owner-build.sh --backup A9-Owner/backup --stock-package stock/ --release rc2-assets/ --out out/
```
