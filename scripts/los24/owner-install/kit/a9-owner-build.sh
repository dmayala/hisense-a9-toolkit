#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# a9-owner-build.sh: owner vendor.img + flashable ZIP from YOUR phone's backup (Linux, x86-64 or ARM64).
#
#   ./a9-owner-build.sh --backup A9-Owner/backup --stock-package stock/ --release rc2-assets/ --out build-out/
#
#   --backup         the directory `owner.sh backup` made in TWRP and you copied to this computer
#   --stock-package  folder with the ORIGINAL stock firmware files (L2037.6.04.06.00): NON-HLOS.bin,
#                    NON-HLOS_001360E1.bin, BTFM.bin, super_2.img (hashes pinned in stock-pins.json)
#   --release        the downloaded public release assets: system.img (or system.img.xz), boot.img, dtbo.img,
#                    a9-owner-lp, release.json, SHA256SUMS
#   --out            NEW directory; receives vendor.img, rc2-owner.zip, A9-Tools/
#   --work           scratch directory on a local disk (default: <out>.work; needs about 20 GiB free)
#   --allow-vendor-mismatch   continue when vendor.img differs from the release descriptor (different tool
#                             versions); the file-by-file readback still has to pass
#   --tools-only     only create <out> = the A9-Tools folder for the phone (needs --release), then exit
#   --skip-selftest  do not run the ARM helper's self-test (no qemu-aarch64); its sha256 is still checked
#
# Nothing leaves your computer. vendor.img and the ZIP contain firmware derived from YOUR stock files:
# do not upload them.
set -euo pipefail
KIT=$(cd "$(dirname "$0")" && pwd)
die() { echo "a9-owner-build: $*" >&2; exit 1; }
[ -d "$KIT/tools/bin" ] && PATH="$KIT/tools/bin:$KIT/tools/sbin:$PATH"
backup= stock= release= out= work= mismatch=0 selftest=1 tools_only=0
while [ $# -gt 0 ]; do
    case $1 in
        --backup) backup=$2; shift 2 ;; --stock-package) stock=$2; shift 2 ;; --release) release=$2; shift 2 ;;
        --out) out=$2; shift 2 ;; --work) work=$2; shift 2 ;;
        --tools-only) tools_only=1; shift ;; --allow-vendor-mismatch) mismatch=1; shift ;; --skip-selftest) selftest=0; shift ;;
        -h|--help) sed -n '2,20p' "$0"; exit 0 ;; *) die "unknown option $1" ;;
    esac
done
if [ "$tools_only" = 1 ]; then
    [ -n "$release" ] && [ -n "$out" ] && [ -f "$release/a9-owner-lp" ] || die "--tools-only needs --release (with a9-owner-lp) and --out"
    [ ! -e "$out" ] || die "output directory exists: choose a new one"
    mkdir -p "$out"; T=$KIT/toolkit/scripts/los24/owner-install
    cp "$T/owner.sh" "$T/common.sh" "$T/unpack-owner.py" "$out/"; cp "$release/a9-owner-lp" "$out/a9-owner-lp"; chmod 755 "$out/a9-owner-lp"
    echo "A9-Tools created in $out: copy it to the phone's internal storage"; exit 0
fi
[ -n "$backup" ] && [ -n "$stock" ] && [ -n "$release" ] && [ -n "$out" ] || die "need --backup, --stock-package, --release, --out (see --help)"
backup=$(cd "$backup" && pwd); stock=$(cd "$stock" && pwd); release=$(cd "$release" && pwd)
[ ! -e "$out" ] || die "output directory exists: choose a new one"
out=$(mkdir -p "$out" && cd "$out" && pwd); work=${work:-$out.work}

# ---- dependencies
for t in python3 debugfs mke2fs e2fsck lpunpack lpmake mcopy patchelf cc sha256sum xz; do
    command -v "$t" >/dev/null || die "missing tool: $t (see DEPENDENCIES.md; ./build-tools.sh builds e2fsprogs and patchelf)"
done
python3 -I -c 'import elftools, unicorn' 2>/dev/null || python3 -c 'import elftools, unicorn' 2>/dev/null ||
    die "python modules pyelftools and unicorn missing (pip install -r requirements.txt, ideally in a venv)"
want_e2fs=$(python3 -c "import json;print(json.load(open('$KIT/tools.lock.json'))['e2fsprogs']['version'])")
have_e2fs=$(mke2fs -V 2>&1 | sed -n 's/^mke2fs \([0-9.]*\).*/\1/p' | head -1)
[ "$have_e2fs" = "$want_e2fs" ] || echo "warning: e2fsprogs $have_e2fs found, $want_e2fs measured; vendor.img may differ (run ./build-tools.sh)" >&2
want_pe=$(python3 -c "import json;print(json.load(open('$KIT/tools.lock.json'))['patchelf']['version'])")
have_pe=$(patchelf --version | awk '{print $2}')
[ "$have_pe" = "$want_pe" ] || echo "warning: patchelf $have_pe found, $want_pe measured; a replayed ELF may not match its pin" >&2
free_kb=$(df -Pk "$(dirname "$out")" | awk 'NR==2{print $4}')
[ "$free_kb" -gt 31457280 ] || die "need about 30 GiB free next to the output directory"

# ---- kit integrity
(cd "$KIT" && sha256sum --quiet -c KIT-FILES.sha256) || die "kit files differ from KIT-FILES.sha256 (damaged download?)"

# ---- release assets: hashes against SHA256SUMS, descriptor against the files
cd "$release"
[ -f SHA256SUMS ] && [ -f release.json ] || die "release dir needs SHA256SUMS and release.json"
sha256sum --quiet --ignore-missing -c SHA256SUMS || die "release assets differ from SHA256SUMS"
mkdir -p "$out/images"
for f in boot.img dtbo.img; do cp "$release/$f" "$out/images/$f"; done
if [ -f system.img.xz ]; then echo "decompressing system.img.xz ..."; xz -dc system.img.xz > "$out/images/system.img"
else cp system.img "$out/images/system.img"; fi
python3 - "$release/release.json" "$out/images" <<'PY'
import hashlib, json, sys
from pathlib import Path
d = json.load(open(sys.argv[1])); img = Path(sys.argv[2])
for n in ('boot.img', 'dtbo.img', 'system.img'):
    with (img / n).open('rb') as f: h = hashlib.file_digest(f, 'sha256')
    row = d['images'][n]
    if h.hexdigest() != row['sha256'] or (img / n).stat().st_size != row['size']:
        sys.exit('%s differs from release.json' % n)
print('release assets match release.json')
PY

# ---- owner backup
(cd "$backup" && sha256sum --quiet -c SHA256SUMS) || die "owner backup differs from its SHA256SUMS"
[ -f "$backup/vbmeta.img" ] && [ -d "$backup/inputs" ] || die "not an owner.sh backup directory"

# ---- vendor.img from YOUR stock files
mkdir -p "$work"
expect=$(python3 -c "import json;print(json.load(open('$release/release.json'))['images']['vendor.img']['sha256'])")
echo "assembling vendor.img (several minutes) ..."
python3 -B "$KIT/toolkit/scripts/los24/owner-install/assemble-owner-vendor.py" --kit "$KIT" \
    --inputs "$backup/inputs" --stock-package "$stock" --local-work-root "$work" --out "$out/vendor-build" ||
    die "vendor assembly failed; see $out/vendor-build/owner.log"
vendor=$out/vendor-build/image-final/vendor.img
got=$(sha256sum "$vendor" | cut -d' ' -f1)
descriptor=$release/release.json
if [ "$got" != "$expect" ]; then
    [ "$mismatch" = 1 ] || die "vendor.img $got differs from the release descriptor $expect (tool versions? see DEPENDENCIES.md; --allow-vendor-mismatch to continue)"
    echo "warning: vendor.img differs from the release descriptor; the descriptor is rewritten locally" >&2
    python3 - "$release/release.json" "$vendor" "$out/release.local.json" <<'PY'
import hashlib, json, sys
d = json.load(open(sys.argv[1])); p = open(sys.argv[2], 'rb').read()
d['images']['vendor.img'] = {'sha256': hashlib.sha256(p).hexdigest(), 'size': len(p)}
json.dump(d, open(sys.argv[3], 'w'), indent=2, sort_keys=True); open(sys.argv[3], 'a').write('\n')
PY
    descriptor=$out/release.local.json
fi
cp "$vendor" "$out/images/vendor.img"

# ---- ZIP
data_id=$(python3 -c "import json;print(json.load(open('$descriptor'))['data_id'])")
flags=()
if [ "$selftest" = 0 ]; then flags=(--skip-selftest); fi
chmod +x "$release/a9-owner-lp" 2>/dev/null || true
python3 -B "$KIT/toolkit/scripts/los24/owner-install/package.py" --images "$out/images" --helper "$release/a9-owner-lp" \
    --output "$out/rc2-owner.zip" --tools-output "$out/A9-Tools" --data-id "$data_id" \
    --release-info "$descriptor" --owner-vbmeta "$backup/vbmeta.img" --operation fresh "${flags[@]}"
echo
echo "done:"
sha256sum "$out/rc2-owner.zip"
echo "  $out/rc2-owner.zip   (contains your firmware: keep it private)"
echo "  $out/A9-Tools/       (copy to the phone's internal storage, as in the README)"
echo "  Confirm the backup on the phone with (adb shell):"
echo "    echo $(sha256sum "$backup/SHA256SUMS" | cut -d' ' -f1) > /sdcard/A9-Owner/BACKUP-EXPORTED"
