#!/usr/bin/env python3
"""Give an A-RAM bundle a self-recovering trial boot (host only).

Rebuilds boot-los24-a-ram.img with build-dogfood-trial.py: a9_deadline=<seconds>,
qcom_pon.beacon=2 and init_fatal_reboot_target=bootloader, so a boot that never
reaches sys.boot_completed (with USB configured) lands in bootloader fastboot
instead of hanging on the splash. Updates MANIFEST.json and the .sha256 file;
the original boot is kept as boot-los24-a-ram.plain.img.
Usage: trialize-bundle.py <bundle-dir> [--seconds 240]
"""
import argparse, hashlib, importlib.util, json, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    'trial', HERE.parent/'mainline/release/build-dogfood-trial.py')
trial = importlib.util.module_from_spec(spec); spec.loader.exec_module(trial)

ap = argparse.ArgumentParser(); ap.add_argument('bundle', type=Path)
ap.add_argument('--seconds', type=int, default=240); a = ap.parse_args()
b = a.bundle; boot = b/'boot-los24-a-ram.img'; plain = b/'boot-los24-a-ram.plain.img'
m = json.loads((b/'MANIFEST.json').read_text())
if m.get('trial_boot'): sys.exit('bundle already has a trial boot')
rec = m['images'][boot.name]
if hashlib.sha256(boot.read_bytes()).hexdigest() != rec['sha256']: sys.exit('boot differs from manifest')
with tempfile.TemporaryDirectory() as t:
    out = Path(t)/'out/boot.img'
    receipt = trial.build(boot, out, Path(t)/'work', a.seconds)
    with (Path(t)/'abl.log').open('wb') as log:
        rc = subprocess.run([str(HERE.parent/'abl-check.sh'), str(out), 'boot', '--dtbo', str(b/'dtbo.img'), '--json'],
                            stdout=log, stderr=subprocess.STDOUT).returncode
    abl = (Path(t)/'abl.log').read_text(errors='replace')
    if rc or '"result": "PASS"' not in abl: sys.exit('abl-check failed on trial boot:\n'+abl[-2000:])
    shutil.copy2(boot, plain); shutil.copyfile(out, boot)
    (b/'abl-check.trial.log').write_text(abl)
data = boot.read_bytes(); digest = hashlib.sha256(data).hexdigest()
m['images'][boot.name] = {**rec, 'size': len(data), 'sha256': digest}
m['trial_boot'] = {**receipt, 'plain_boot': plain.name, 'plain_sha256': rec['sha256']}
(b/'MANIFEST.json').write_text(json.dumps(m, indent=2)+'\n')
(b/(boot.name+'.sha256')).write_text(f'{digest}  {boot.name}\n')
print(json.dumps({'boot_sha256': digest, 'deadline': a.seconds}, indent=2))
