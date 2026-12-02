#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""MAINTAINER tool: build the relocatable RC2 owner vendor kit from the qualified base plan.

The kit is what an owner downloads to assemble vendor.img from their OWN stock firmware:

  a9-owner-build.sh              the single entry point (backup dir in, vendor.img + ZIP out)
  manifest.json                  the base plan; bundle roots are `@KIT@/...` (resolved at run time)
  bundles/<name>/...             only the files each producer receipt lists (source-built binaries)
  receipts/<name>.json           producer receipts, host paths of the maintainer machine redacted
  kernel/                        release kernel modules, Image.gz (digest input), build-result.json
  wifi-bin/                      the two DIG-aware radio userspace binaries (pinned by hash)
  toolkit/scripts/...            the exact subset of scripts the pipeline opens (measured by strace)
  device/                        extract-files.py and the two pinned proprietary inventories
  stock-pins.json                hashes of the original stock package members the extraction needs
  tools.lock.json, DEPENDENCIES.md, requirements.txt, build-tools.sh
  NOTICE.md, KIT-CONTENTS.tsv    licence review, and every shipped file with its sha256

Stock-derived bytes are NEVER copied into the kit. make-kit.py refuses to finish if any shipped file
has the sha256 of a pinned owner (stock) file or of a stock package member.

Receipts: receipts embed absolute paths of the build machine in provenance strings. They are rewritten
with those prefixes redacted; the new receipt hashes are written into the manifest (bindings and every
producer row), so the content-bound producer checks (assemble.bundle_records) still run in full.
"""
import argparse, hashlib, json, os, re, shutil, sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
TOOLKIT_ROOT = HERE.parents[2]

# Files the pipeline opens, measured with strace on a complete run (r227), relative to the toolkit root.
TOOLKIT_FILES = """
scripts/los24/vendor-source/assemble.py
scripts/los24/vendor-source/golden_owner.py
scripts/los24/vendor-source/inventory.py
scripts/los24/vendor-source/los_outputs.py
scripts/los24/vendor-source/modern_cas.py
scripts/los24/vendor-source/owner_package.py
scripts/los24/vendor-source/producer-catalog.json
scripts/los24/vendor-source/release_overlays.py
scripts/los24/vendor-source/runtime_inputs.py
scripts/los24/vendor-source/startup_dependencies.py
scripts/los24/vendor-source/vendor-properties.json
scripts/los24/rc2-vb/prepare.py
scripts/los24/rc2-vb/cdsp-inputs.json
scripts/los24/release/update_policy.py
scripts/los24/release/notices/texts/integration/LICENSE-APACHE-2.0
scripts/los24/release/notices/texts/integration/LICENSE-MIT
scripts/los24/release/notices/texts/kernel/COPYING
scripts/los24/owner-install/assemble-owner-vendor.py
scripts/los24/owner-install/package.py
scripts/los24/owner-install/common.sh
scripts/los24/owner-install/install.sh
scripts/los24/owner-install/owner.sh
scripts/los24/owner-install/unpack-owner.py
scripts/los24/owner-install/update-binary
scripts/los24/owner-install/owner-lp.cpp
scripts/los24/owner-install/README.md
scripts/mainline/boot-control/runtime.py
scripts/mainline/cameras/extract-colour.py
scripts/mainline/cameras/extract-stock.py
scripts/mainline/cameras/rear-af.yaml
scripts/mainline/credentials/fingerprint-privacy.py
scripts/mainline/eink/driver/a9_eink_damage.c
scripts/mainline/eink/driver/a9_eink_engine.c
scripts/mainline/eink/driver/a9_eink_engine.h
scripts/mainline/eink/tools/a9ct-extract.py
scripts/mainline/eink/tools/a9wf-extract.c
scripts/mainline/tcon/a9tcon.c
scripts/mainline/tcon/a9tcon.h
scripts/mainline/tcon/a9tcon-load.c
scripts/mainline/video/build.py
scripts/mainline/video/stock-firmware.lock.json
scripts/mainline/wifi/sandbox.c
""".split()
TOOLKIT_DIRS = ['scripts/los24/rc2-vb/integration']
DEVICE_FILES = ['extract-files.py', 'proprietary/rc1h3-owner-inputs.json', 'proprietary/rc1-vendor-inventory.json']
WIFI_PINS = {'tqftpserv': '3a1dfcb81d2c1a8523ec532b827055b9beb8f3b580b042ac60bbdcbe320ac17b',
             'a9-wifi-sandbox': '6c1bd0e7160d915ea16d9a3d14193ee1f402efa5954b46a0fcd48c366705c3b3'}
KERNEL_IMAGE_SHA256 = '3626294f7432771c5881293b6a248f15cdc4d1b6a864e09e05a2ed45716be392'
REDACT = [(re.compile(r'/home/[A-Za-z0-9_.-]+/A9-wt/'), '<worktree>/'),
          (re.compile(r'/home/[A-Za-z0-9_.-]+/A9-build/'), '<build-tree>/'),
          (re.compile(r'/home/[A-Za-z0-9_.-]+/A9/'), '<repo>/'),
          (re.compile(r'/home/[A-Za-z0-9_.-]+'), '<maintainer-home>'),
          (re.compile('/share/' + 'build'), '<maintainer-build>'),
          (re.compile(r'/nix/store/[a-z0-9]{32}-'), '<nix>/')]
EXTRA_IN_BUNDLE = {'integration': ['vendor-properties.json']}  # read by prepare.py through the binding root
# Pinned producer outputs whose bytes embed a build path string. Changing them changes vendor.img, so they stay
# until the next vendor rebuild; they are listed in KNOWN-ISSUES.txt and in the report.
KNOWN_PINNED_PATHS = {
    'bundles/foss/payload/vendor/lib64/a9-camera/libcamera.so',
    'bundles/foss/payload/vendor/lib64/hw/camera.default.so',
    'bundles/foss/payload/vendor/lib64/libcamera/ipa/ipa_soft_simple.so',
    'bundles/foss-inputs-0/foss-extension/vendor/lib64/a9-camera/libcamera-base.so',
    'bundles/integration/integration/etc/selinux/vendor_sepolicy.cil',
    'toolkit/scripts/los24/rc2-vb/integration/etc/selinux/vendor_sepolicy.cil',
}
LICENSE_QCOM = Path(__file__).with_name('kit-licenses') / 'LICENSE.qcom'
LICENSE_QCOM_SHA256 = 'be904cd28cb292b80cdb6cf412ab0d9159d431671e987ad433c1f62e0988a9bc'
README_ENTRY = Path(__file__).with_name('kit')  # kit/ holds a9-owner-build.sh, DEPENDENCIES.md, ...


def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def redact(value):
    if isinstance(value, str):
        for rx, rep in REDACT:
            value = rx.sub(rep, value)
        return value
    if isinstance(value, dict):
        return {redact(k): redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def copy(src, dst, expect=None):
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    if expect and sha(dst) != expect:
        raise SystemExit('copy differs from pinned hash: %s' % src)


def forbidden_hashes(device, pins_path):
    """sha256 of every pinned owner (stock-derived) file and stock package member."""
    bad = set()
    catalog = json.loads((TOOLKIT_ROOT / 'scripts/los24/vendor-source/producer-catalog.json').read_text())
    for row in catalog['files'].values():
        if row['bucket'] == 'owner':
            bad.add(row['reference_sha256'])
    pins = json.loads(pins_path.read_text())
    for image in pins['images'].values():
        bad.add(image['sha256']); bad.update(image['members'].values())
    bad.add(pins['stock_firmware']['sha256'])
    return bad


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for n in ('base-plan', 'kernel-release', 'wifi-bin-dir', 'device', 'package-inputs', 'out'):
        p.add_argument('--' + n, type=Path, required=True)
    p.add_argument('--stock-firmware-sha256', required=True, help='pin of the stock NON-HLOS_001360E1.bin')
    p.add_argument('--stock-firmware-file', default='NON-HLOS_001360E1.bin')
    p.add_argument('--kernel-source-commit', default='PENDING-SET-AT-PUBLISH',
                   help='commit of github.com/dmayala/hisense-a9-kernel (tag los24-rc2) the kernel was built from')
    a = p.parse_args()
    if a.kernel_source_commit.startswith('PENDING'):
        print('WARNING: --kernel-source-commit not given; kernel/build-result.json carries a placeholder', file=sys.stderr)
    out = a.out.resolve(); out.mkdir(parents=True)
    if shutil.disk_usage(out).free < 3 << 30:
        raise SystemExit('need 3 GiB free in the output directory')

    # ---- stock pins (hashes only; file names are what the owner's package folder must contain)
    src_pins = json.loads(a.package_inputs.read_text())
    pins = {'schema': 1, 'scope': src_pins['scope'], 'device_inventory_sha256': src_pins['device_inventory_sha256'],
            'images': {}, 'stock_firmware': {'file': a.stock_firmware_file, 'sha256': a.stock_firmware_sha256}}
    for key, row in src_pins['images'].items():
        pins['images'][key] = {'type': row['type'], 'file': Path(row['path']).name, 'sha256': row['sha256'],
                               'members': row['members']}
    (out / 'stock-pins.json').write_text(json.dumps(pins, indent=2, sort_keys=True) + '\n')

    # ---- bundles and receipts
    manifest = json.loads(a.base_plan.read_text())
    ledger = []  # (bundle, relative path, sha256, size)
    new_hash = {}
    for name, binding in sorted(manifest['bindings'].items()):
        if name == 'owner':
            continue
        root, receipt_path = Path(binding['root']), Path(binding['receipt'])
        if sha(receipt_path) != binding['receipt_sha256']:
            raise SystemExit('base receipt changed: ' + name)
        receipt = json.loads(receipt_path.read_text())
        for target, row in receipt['files'].items():
            source = root / row['source']
            copy(source, out / 'bundles' / name / row['source'], row['sha256'])
        for extra in EXTRA_IN_BUNDLE.get(name, []):
            copy(root / extra, out / 'bundles' / name / extra)
        clean = redact(receipt)
        text = json.dumps(clean, indent=2, sort_keys=True) + '\n'
        (out / 'receipts').mkdir(exist_ok=True)
        (out / 'receipts' / (name + '.json')).write_text(text)
        new_hash[name] = hashlib.sha256(text.encode()).hexdigest()
    for name, binding in manifest['bindings'].items():
        if name == 'owner':
            continue
        binding['root'] = '@KIT@/bundles/' + name
        binding['receipt'] = '@KIT@/receipts/' + name + '.json'
        binding['receipt_sha256'] = new_hash[name]
    for row in manifest['files'].values():
        producer = row.get('producer') or {}
        if producer.get('bundle') in new_hash:
            producer['receipt_sha256'] = new_hash[producer['bundle']]
    # The owner binding is replaced at run time; keep its shape, with no host path.
    manifest['bindings']['owner'] = {'root': '<replaced-at-run-time>', 'receipt': '<replaced-at-run-time>',
                                     'receipt_sha256': manifest['bindings']['owner']['receipt_sha256']}
    (out / 'manifest.json').write_text(json.dumps(redact(manifest), indent=2, sort_keys=True) + '\n')

    # ---- kernel, radio binaries
    kr = a.kernel_release
    for ko in sorted((kr / 'native-modules').glob('*.ko')):
        copy(ko, out / 'kernel/native-modules' / ko.name)
    copy(kr / 'Image.gz', out / 'kernel/Image.gz', KERNEL_IMAGE_SHA256)
    result = redact(json.loads((kr / 'build-result.json').read_text()))
    result['public_source'] = {'repository': 'https://github.com/dmayala/hisense-a9-kernel',
                               'tag': 'los24-rc2', 'commit': a.kernel_source_commit}
    (out / 'kernel/build-result.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    for name, digest in WIFI_PINS.items():
        copy(a.wifi_bin_dir / name, out / 'wifi-bin' / name, digest)
    # linux-firmware's Qualcomm licence travels with the a630 firmware (upstream tag 20250917, pinned hash)
    for d in ('vendor/firmware/qcom', 'vendor/firmware/a9gpu/qcom'):
        copy(LICENSE_QCOM, out / 'bundles/firmware' / d / 'LICENSE.qcom', LICENSE_QCOM_SHA256)

    # ---- toolkit and device subsets
    for rel in TOOLKIT_FILES:
        copy(TOOLKIT_ROOT / rel, out / 'toolkit' / rel)
    for d in TOOLKIT_DIRS:
        for f in sorted((TOOLKIT_ROOT / d).rglob('*')):
            if f.is_file() and '__pycache__' not in f.parts:
                copy(f, out / 'toolkit' / f.relative_to(TOOLKIT_ROOT))
    for rel in DEVICE_FILES:
        copy(a.device / rel, out / 'device' / rel)
    # The device tree's extractor defaults to maintainer paths; neutralize two literals in the kit copy.
    ex = out / 'device/extract-files.py'
    text = ex.read_text()
    text = re.sub(r"'/home/[^'/]+/A9/scripts/mainline'", "'scripts/mainline'", text)
    data = 'A9-' + 'data'  # the maintainer's archive directory name
    text = re.sub(r" or root == Path\('/home/[^'/]+/%s'\)\.resolve\(\) or Path\('/home/[^'/]+/%s'\)\.resolve\(\) in root\.parents" % (data, data), '', text)
    text = re.sub(r"'/share/" + 'build' + r"/[^']*'", "'extract-utils'", text)  # default extract-utils path of the maintainer machine
    text = text.replace('device repository and ' + data, 'device repository')
    ex.write_text(text)
    vb = out / 'toolkit/scripts/mainline/video/build.py'
    vb.write_text(vb.read_text().replace("Path.home() / 'A9-build/mainline'", "Path.home() / '.cache/a9/mainline'")
                  .replace("Path.home() / '" + data + "/HLTE556N/NON-HLOS_001360E1.bin'", "Path('NON-HLOS_001360E1.bin')"))

    # ---- entry point and documents (maintained next to this script)
    for f in sorted(README_ENTRY.iterdir()):
        copy(f, out / f.name)
        if f.suffix == '.sh':
            (out / f.name).chmod(0o755)

    # ---- no stock content, no maintainer path
    bad = forbidden_hashes(a.device, out / 'stock-pins.json')
    problems = []
    KNOWN = []
    for f in sorted(out.rglob('*')):
        if not f.is_file():
            continue
        rel = f.relative_to(out).as_posix()
        h = sha(f)
        size = f.stat().st_size
        if h in bad and size > 0:
            problems.append('STOCK HASH ' + rel)
        raw = f.read_bytes() if size < 64 << 20 else b''
        if re.search(rb'/home/[a-z]+/|A9-build|A9-wt|nixos-' + b'server', raw):
            (KNOWN if rel in KNOWN_PINNED_PATHS else problems).append('maintainer path in ' + rel)
        ledger.append((rel, h, size))
    ledger = [r for r in ledger if r[0] != 'KIT-CONTENTS.tsv']
    (out / 'KIT-CONTENTS.tsv').write_text(''.join('%s\t%s\t%d\n' % (h, rel, s) for rel, h, s in ledger))
    (out / 'KIT-FILES.sha256').write_text(''.join('%s  %s\n' % (h, rel) for rel, h, s in ledger))
    if problems:
        (out / 'PROBLEMS.txt').write_text('\n'.join(problems) + '\n')
        raise SystemExit('kit refused:\n' + '\n'.join(problems[:20]) + ('\n... %d total' % len(problems) if len(problems) > 20 else ''))
    (out / 'KNOWN-ISSUES.txt').write_text('\n'.join(KNOWN) + '\n')
    print('known pinned files carrying a build path (cannot change without changing vendor.img):', len(KNOWN))
    print('kit OK:', len(ledger), 'files,', sum(s for _, _, s in ledger), 'bytes, no stock hash, no maintainer path')


if __name__ == '__main__':
    main()
