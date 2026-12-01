#!/usr/bin/env python3
"""Materialize RC1-G kernel source solely from the public kernel export + pinned Linux.

No compiler, retained objects, generated headers, private tree or image is used.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import tarfile
from release_policy import release_source
from r9_policy import apply as apply_r9

HERE = Path(__file__).resolve().parent
UPSTREAM = '7b20d05fd38de8e0be168956f6fd241d750c7d69'


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def prepare(export, upstream, output):
    export, upstream, output = map(lambda p: Path(p).resolve(), (export, upstream, output))
    if output.exists():
        raise ValueError('preserve existing source; choose a fresh output directory')
    output.mkdir(parents=True)
    rc = export/'scripts/mainline/kernel/rc1'
    new = export/'scripts/mainline/kernel/rc1g'
    mainline = export/'scripts/mainline'
    inputs = {}

    def copy(source, target):
        source, target = Path(source), Path(target)
        if source.is_symlink() or not source.is_file():
            raise ValueError('regular published input required: '+str(source))
        inputs[source.relative_to(export).as_posix()] = sha(source)
        dest = output/target
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)

    def overlay(source, target):
        for path in sorted(source.rglob('*')):
            if path.is_file() or path.is_symlink():
                # modpost regenerates this intermediate in the fresh O= tree.
                if path.name.endswith('.mod.c'):
                    continue
                copy(path, Path(target)/path.relative_to(source))

    observed = sp.check_output(['git', '-C', str(upstream), 'rev-parse', UPSTREAM+'^{commit}'], text=True).strip()
    if observed != UPSTREAM:
        raise ValueError('wrong upstream Git object')
    process = sp.Popen(['git', '-C', str(upstream), 'archive', UPSTREAM], stdout=sp.PIPE)
    try:
        with tarfile.open(fileobj=process.stdout, mode='r|') as archive:
            archive.extractall(output, filter='data')
    finally:
        process.stdout.close()
    if process.wait():
        raise RuntimeError('upstream source archive failed')
    patch = rc/'0001-v7.2.10-tracked-baseline.patch'
    inputs[patch.relative_to(export).as_posix()] = sha(patch)
    sp.run(['git', '-C', str(output), 'apply', '--check', str(patch)], check=True)
    sp.run(['git', '-C', str(output), 'apply', str(patch)], check=True)
    overlay(rc/'native-overlay', '.')
    overlay(rc/'module-inputs/a9_eink', 'drivers/gpu/drm/a9_eink')
    overlay(rc/'module-inputs/msm', 'drivers/gpu/drm/msm')
    # Use the source-layout R99 snapshots, with the real published PMIC header
    # already installed at include/linux/regulator/fp9929a.h by native-overlay.
    # This avoids the historical external include substitution entirely.
    for name in ('drivers/gpu/drm/bridge/tc358767.c',
                 'drivers/gpu/drm/panel/panel-hisense-hlte556n-eink.c'):
        copy(rc/'module-inputs/bridge-r99'/name, name)
    battery = mainline/'pmic/battery'
    for name in ('pmi632-battery.c', 'policy.h', 'profile.h', 'input-policy.h',
                 'status.h', 'drain-qg.h', 'pmi632-drain.h'):
        copy(battery/name, 'drivers/a9-fix11/'+name)
    copy(mainline/'pmic/pmi632-policy.h', 'drivers/a9-fix11/pmi632-policy.h')
    copy(mainline/'usb/a9-usb-compat.c', 'drivers/a9-fix11/a9-usb-compat.c')
    overlay(mainline/'fingerprint/driver', 'drivers/a9-fingerprint')
    for name in ('dw9714p-a9.c', 'pmi632-a9-torch.c'):
        copy(mainline/'cameras'/name, 'drivers/media/i2c/'+name)
    copy(rc/'r93.config', 'arch/arm64/configs/a9_rc1g_defconfig')
    copy(new/'sm6115-a9-rc1g.dts', 'arch/arm64/boot/dts/qcom/sm6115-a9-rc1g.dts')

    # R7 shipped later module-only inputs and two retained native fixes that
    # the sparse recovery omitted. Apply the published complete correction,
    # never an old object/header. Bind both its input and resulting file bytes.
    parity=json.loads((new/'r7-source-parity.json').read_text())
    correction=new/'r7-source-parity.patch'
    if sha(correction)!=parity['source_patch_sha256']:raise ValueError('R7 correction patch changed')
    for relative,row in parity['files'].items():
        path=output/relative
        observed=sha(path) if path.is_file() else None
        if observed!=row['before_sha256']:raise ValueError('R7 correction baseline changed: '+relative)
    sp.run(['git','-C',str(output),'apply','--check',str(correction)],check=True)
    sp.run(['git','-C',str(output),'apply',str(correction)],check=True)
    for relative,row in parity['files'].items():
        if sha(output/relative)!=row['after_sha256']:raise ValueError('R7 correction output differs: '+relative)
    for path in (correction,new/'r7-source-parity.json'):
        inputs[path.relative_to(export).as_posix()]=sha(path)

    # Batched r9 fixes are an explicit, hash-bound delta after historical parity.
    apply_r9(output, new)
    for name in ('r9-hang-gauge.patch', 'r9-hang-gauge.json', 'r9_policy.py'):
        path = new/name
        inputs[path.relative_to(export).as_posix()] = sha(path)

    def append(path, text):
        p = output/path
        p.write_text(p.read_text()+'\n'+text+'\n')

    copy(new/'release.config', 'arch/arm64/configs/a9_rc1g_release.config')
    append('arch/arm64/configs/a9_rc1g_defconfig', (new/'release.config').read_text())
    # Historical recovered source remains byte-preserved in rc1/native-overlay.
    # This explicit published transform is in the effective GPL source archive.
    deadline=output/'init/a9_boot_deadline.c'
    deadline.write_text(release_source(deadline.read_text()))
    inputs[(new/'release_policy.py').relative_to(export).as_posix()]=sha(new/'release_policy.py')
    append('init/Kconfig', '''config A9_BOOT_DEADLINE_DEFAULT_SECONDS
\tint "A9 trial boot deadline default seconds (release must be zero)"
\trange 0 3600
\tdefault 0
\thelp
\t  Release boots disarmed without USB configuration or a completion beacon.
\t  This does not disable the ordinary QCOM watchdog.''')

    append('init/Makefile', '# RC1-G: formerly manually linked, now normal Kbuild.\nobj-y += a9_boot_deadline.o')
    append('drivers/firmware/qcom/Kconfig', '''config QCOM_QSEECOM_ANDROID
	bool "Android QSEECom transport on Hisense A9"
	depends on QCOM_QSEECOM && DMA_SHARED_BUFFER
	help
	  Recovered existing A9 Android QSEECom transport; no new transport policy.''')
    append('drivers/firmware/qcom/Makefile', 'obj-$(CONFIG_QCOM_QSEECOM_ANDROID) += a9-qseecom.o')
    append('drivers/Makefile', 'obj-y += a9-fingerprint/')
    append('drivers/media/i2c/Makefile', 'obj-m += dw9714p-a9.o pmi632-a9-torch.o')
    append('arch/arm64/boot/dts/qcom/Makefile', 'dtb-$(CONFIG_ARCH_QCOM) += sm6115-a9-rc1g.dtb')
    # Catch accidental loss of the two manually wired retained objects before
    # spending compilation time. The compiler/linker performs the real check.
    assert 'obj-y += a9-fix11/' in (output/'drivers/Makefile').read_text()
    # Canonical source timestamps are ordinary reproducible-build inputs;
    # no host clock, unrelated file or generated build output is changed.
    for path in output.rglob('*'):
        os.utime(path, (0, 0), follow_symlinks=False)
    record = {'upstream_commit': UPSTREAM, 'export_inputs': inputs,
              'recipe_sha256': sha(new/'prepare.py'),
              'generated_inputs_borrowed': False,
              'retained_objects_borrowed': False,
              'source_status': 'fresh materialization; compilation/ABI validation required'}
    return record


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--export-root', type=Path, required=True)
    ap.add_argument('--upstream', type=Path, required=True,
                    help='Git repository containing pinned stable Linux; read only')
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--manifest', type=Path, required=True)
    args = ap.parse_args()
    record = prepare(args.export_root, args.upstream, args.out)
    args.manifest.write_text(json.dumps(record, indent=2)+'\n')
