#!/usr/bin/env python3
"""Unpack the owner's TWRP files for the published RC1-D extractor. Host only."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('backup', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--device-tree', type=Path, required=True)
    p.add_argument('--toolkit', type=Path, required=True)
    p.add_argument('--extract-utils', type=Path, required=True)
    p.add_argument('--android-root', type=Path, required=True)
    a = p.parse_args()
    backup, output = a.backup.resolve(), a.output.resolve()
    if output.exists() or backup == output or backup in output.parents:
        p.error('use a new output directory outside the backup')
    # Verify without echoing the archive's original paths or contents.
    lines = (backup / 'SHA256SUMS').read_text().splitlines()
    for line in lines:
        digest, relative = line.split('  ', 1)
        member = backup / relative
        if not member.is_file() or member.is_symlink() or not member.resolve().is_relative_to(backup):
            p.error('unsafe or missing backup member')
        with member.open('rb') as f:
            if hashlib.file_digest(f, 'sha256').hexdigest() != digest:
                p.error('backup checksum differs')
    if not all((backup / 'inputs' / n).is_file() for n in ('vendor.img', 'modem.img', 'keymaster_a.bin', 'dtbo.img')):
        p.error('owner build inputs unavailable')
    output.mkdir(parents=True)
    vendor = output / 'vendor'; vendor.mkdir()
    modem = output / 'modem'; modem.mkdir()
    # debugfs may report errors with exit 0. RC1-D's exact inventory audit
    # below checks completeness; this command alone is not proof of extraction.
    subprocess.run(['debugfs', '-R', 'rdump / ' + str(vendor), str(backup / 'inputs/vendor.img')],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # RC1-F already captures stock system/product/system_ext in its private
    # original-slot backup. H3 makes these available to D's compatibility
    # source lookup too; no new phone action or partition read is introduced.
    stock_sources = []
    for partition in ('system', 'product', 'system_ext'):
        image = backup / (partition + '.img')
        if image.is_file() and image.stat().st_size:
            tree = output / ('stock-' + partition); tree.mkdir()
            subprocess.run(['debugfs', '-R', 'rdump / ' + str(tree), str(image)],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            stock_sources.append(tree)
    subprocess.run(['mcopy', '-s', '-i', str(backup / 'inputs/modem.img'), '::image', str(modem)],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for name in ('keymaster_a.bin', 'dtbo.img'):
        shutil.copyfile(backup / 'inputs' / name, output / name)
    # Explicit public checkout paths override the historical extractor defaults.
    command = ['python3', '-B', str(a.device_tree / 'extract-files.py'), str(output),
                    '--firmware-dir', str(modem), '--scripts', str(a.toolkit / 'scripts/mainline'),
                    '--extract-utils', str(a.extract_utils), '--output-root', str(a.android_root),
                    '--input-audit', str(output / 'input-audit.json')]
    for source in stock_sources:
        command += ['--extra-source', str(source)]
    subprocess.run(command, check=True)
    print('Owner source-form audit complete (D + H3 OEM selection). Keep these inputs private; installed transforms remain required.')


if __name__ == '__main__':
    main()
