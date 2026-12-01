#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Assemble the owner-local RC2 vendor.img on the OWNER's machine, from the owner's own dump.

This is the pipeline that produced the qualified vb4 vendor, run end to end:
  1. golden_owner.py   661 owner files from the owner's vendor/modem/keymaster (+ original stock
                       package members), every one checked against its pinned reference hash;
  2. rebind            swap the owner bundle into the release kit's base plan (root path only: the
                       receipt hash is content-derived and must not change);
  3. rc2-vb/prepare.py add the RC2 source overlay, release kernel modules, owner CDSP firmware;
  4. assemble.build    fresh ext4 from typed producers (no donor blocks).
The result never leaves the owner's computer: it contains stock-derived firmware.

Inputs are either an EDL-shaped dump (--edl-backup: lun0/super.bin, lun4/modem_a.bin,
lun4/keymaster_a.bin) or an installer backup (--inputs: vendor.img, modem.img, keymaster_a.bin as
written by owner.sh); the latter is wrapped into a one-partition super for golden_owner.
The Python used must provide pyelftools and unicorn (the E Ink control template is extracted by
emulating the owner's own composer).

Kit mode (the public release kit, see make-kit.py and a9-owner-build.sh): `--kit KIT --stock-package DIR`
derives every other path from the kit directory; no maintainer path is used. The explicit options remain
for maintainers.
"""
import argparse, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent
sys.path.insert(0, str(TOOLS / 'rc2-vb')); sys.path.insert(0, str(TOOLS / 'vendor-source'))


def sh(cmd, **kw):
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def wrap_inputs(inputs, stage, lpmake='lpmake'):
    """owner.sh inputs -> EDL-shaped directory (vendor_a in a minimal super)."""
    for n in ('vendor.img', 'modem.img', 'keymaster_a.bin'):
        if not (inputs / n).is_file():
            raise SystemExit('owner input missing: ' + n)
    (stage / 'lun0').mkdir(parents=True); (stage / 'lun4').mkdir()
    size = (inputs / 'vendor.img').stat().st_size
    sh([lpmake, '--metadata-size', '65536', '--super-name', 'super', '--metadata-slots', '2',
        '--device', 'super:%d' % (size + (64 << 20)), '--group', 'owner:%d' % (size + (32 << 20)),
        '--partition', 'vendor_a:readonly:%d:owner' % size, '--image', 'vendor_a=' + str(inputs / 'vendor.img'),
        '--force-full-image', '--output', stage / 'lun0/super.bin'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.symlink((inputs / 'modem.img').resolve(), stage / 'lun4/modem_a.bin')
    os.symlink((inputs / 'keymaster_a.bin').resolve(), stage / 'lun4/keymaster_a.bin')
    return stage


def resolve_kit(value, kit):
    """Replace the relocatable @KIT@ token in a manifest (bindings use kit-relative paths)."""
    if isinstance(value, str):
        return value.replace('@KIT@', str(kit)) if value.startswith('@KIT@') else value
    if isinstance(value, dict):
        return {k: resolve_kit(v, kit) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve_kit(v, kit) for v in value]
    return value


def local_package_inputs(pins, stock_dir, out):
    """kit stock-pins.json + the owner's stock package folder -> hash-pinned descriptor."""
    d = json.loads(pins.read_text())
    images = {}
    for key, row in d['images'].items():
        f = stock_dir / row['file']
        if not f.is_file():
            raise SystemExit('stock package file missing: %s (see DEPENDENCIES.md, "stock package")' % row['file'])
        images[key] = {k: v for k, v in row.items() if k != 'file'} | {'path': str(f.resolve())}
    desc = out / 'package-inputs.json'
    desc.write_text(json.dumps({**{k: v for k, v in d.items() if k != 'images'}, 'images': images}, indent=2, sort_keys=True) + '\n')
    return desc


def find_tools(out):
    tools = {}
    for name in ('debugfs', 'lpunpack', 'mcopy', 'patchelf'):
        path = shutil.which(name)
        if not path:
            raise SystemExit('required tool not found on PATH: ' + name + ' (see DEPENDENCIES.md)')
        tools[name] = path
    (out / 'owner-tools.json').write_text(json.dumps(tools, indent=2, sort_keys=True) + '\n')
    return out / 'owner-tools.json'


def rebind(kit_manifest, owner_binding, out, kit=None):
    m = json.loads(kit_manifest.read_text())
    if kit is not None:
        m['bindings'] = {k: (v if k == 'owner' else resolve_kit(v, kit)) for k, v in m['bindings'].items()}
    old, new = m['bindings']['owner'], json.loads(owner_binding.read_text())['owner']
    if old['receipt_sha256'] != new['receipt_sha256']:
        # Different owner inputs record different input hashes: re-pin every owner row.
        for row in m['files'].values():
            p = row.get('producer') or {}
            if p.get('bundle') == 'owner':
                p['receipt_sha256'] = new['receipt_sha256']
    m['bindings']['owner'] = new
    out.write_text(json.dumps(m, indent=2, sort_keys=True) + '\n')
    return old['receipt_sha256'] == new['receipt_sha256']


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument('--edl-backup', type=Path); g.add_argument('--inputs', type=Path)
    p.add_argument('--kit', type=Path, help='release kit directory (kit mode)')
    p.add_argument('--stock-package', type=Path, help='kit mode: folder with the original stock firmware files')
    for n in ('kit-manifest', 'kernel-modules', 'materializer', 'device', 'toolkit', 'tools', 'package-inputs',
              'stock-firmware-image', 'wifi-bin-dir'):
        p.add_argument('--' + n, type=Path)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--package-inputs-sha256'); p.add_argument('--stock-firmware-sha256')
    p.add_argument('--expect-vendor-sha256'); p.add_argument('--local-work-root', type=Path)
    a = p.parse_args()
    out = a.out.resolve(); out.mkdir(parents=True)
    kit = a.kit.resolve() if a.kit else None
    if kit:
        if not a.stock_package: p.error('kit mode needs --stock-package')
        pins = json.loads((kit / 'stock-pins.json').read_text())
        a.kit_manifest = kit / 'manifest.json'; a.kernel_modules = kit / 'kernel/native-modules'
        a.toolkit = kit / 'toolkit'; a.materializer = a.toolkit / 'scripts/los24/vendor-source'
        a.device = kit / 'device'; a.wifi_bin_dir = kit / 'wifi-bin'
        a.tools = find_tools(out)
        a.package_inputs = local_package_inputs(kit / 'stock-pins.json', a.stock_package.resolve(), out)
        sys.path.insert(0, str(a.materializer))
        import inventory
        a.package_inputs_sha256 = inventory.sha(a.package_inputs)
        a.stock_firmware_image = a.stock_package.resolve() / pins['stock_firmware']['file']
        a.stock_firmware_sha256 = pins['stock_firmware']['sha256']
        if not a.stock_firmware_image.is_file(): p.error('stock package file missing: ' + pins['stock_firmware']['file'])
        a.expect_vendor_sha256 = a.expect_vendor_sha256 or None
    missing = [n for n in ('kit_manifest', 'kernel_modules', 'materializer', 'device', 'toolkit', 'tools', 'package_inputs',
                           'stock_firmware_image', 'wifi_bin_dir', 'package_inputs_sha256', 'stock_firmware_sha256') if not getattr(a, n)]
    if missing: p.error('missing: ' + ', '.join(missing) + ' (or use --kit)')
    sys.path.insert(0, str(TOOLS / 'rc2-vb')); sys.path.insert(0, str(a.materializer))
    for mod in ('elftools', 'unicorn'):
        try: __import__(mod)
        except ImportError: p.error('python module %s required (nix-shell -p "python3.withPackages (ps: [ps.pyelftools ps.unicorn])")' % mod)
    if a.local_work_root: os.environ['A9_VENDOR_LOCAL_WORK_ROOT'] = str(a.local_work_root)  # also for golden_owner
    backup = a.edl_backup
    if a.inputs:
        backup = wrap_inputs(a.inputs.resolve(), out / 'owner-stage')
    owner = out / 'owner'
    sh([sys.executable, '-B', a.materializer / 'golden_owner.py', '--backup', backup, '--device', a.device, '--toolkit', a.toolkit,
        '--tools', a.tools, '--out', owner, '--stock-firmware-image', a.stock_firmware_image,
        '--stock-firmware-sha256', a.stock_firmware_sha256, '--package-inputs', a.package_inputs,
        '--package-inputs-sha256', a.package_inputs_sha256], stdout=(out / 'owner.log').open('w'), stderr=subprocess.STDOUT)
    same = rebind(a.kit_manifest, owner / 'binding.json', out / 'manifest-owner.json', kit)
    import prepare, assemble
    modem = (backup / 'lun4/modem_a.bin')
    prepare.prepare(out / 'manifest-owner.json', a.kernel_modules, modem, out / 'producer-final', a.wifi_bin_dir)
    # e2fsprogs stamps the superblock and root inode with the wall clock (debugfs) or with
    # SOURCE_DATE_EPOCH (set by nix-shell to 315532800). Pin it to the qualified build's clock so every
    # owner gets the identical bytes (measured: vb4 c791c643 reproduced exactly; vb5 differs only in two helper binaries with this value).
    os.environ.pop('SOURCE_DATE_EPOCH', None); os.environ['E2FSPROGS_FAKE_TIME'] = '1796107560'
    if a.local_work_root: os.environ['A9_VENDOR_LOCAL_WORK_ROOT'] = str(a.local_work_root)
    image = out / 'image-final'; image.mkdir()
    tools = json.loads(a.tools.read_text())
    assemble.build(assemble.load(out / 'producer-final/manifest.json'), image, Path(tools['debugfs']),
                   Path(shutil.which('mke2fs')), Path(shutil.which('e2fsck')))
    sha = subprocess.run(['sha256sum', image / 'vendor.img'], capture_output=True, text=True, check=True).stdout.split()[0]
    (out / 'result.json').write_text(json.dumps({'vendor_sha256': sha, 'owner_receipt_unchanged': same}, indent=1) + '\n')
    print('owner vendor.img', sha, '(owner receipt identical to kit base: %s)' % same)
    if a.expect_vendor_sha256 and sha != a.expect_vendor_sha256:
        raise SystemExit('vendor differs from expected ' + a.expect_vendor_sha256)


if __name__ == '__main__':
    main()
