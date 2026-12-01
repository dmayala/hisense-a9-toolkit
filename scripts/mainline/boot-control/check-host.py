#!/usr/bin/env python3
"""Two focused host groups: real payload rendering, then policy/init/ELF closure.

No mounted images, target execution, device nodes, GPT or phone access.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import subprocess as sp

HERE = Path(__file__).resolve().parent
MAIN = HERE.parent
BUILD = Path('/home/user/A9-build/mainline')


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--vendor',type=Path,default=BUILD/'integ-20261027-43/vendor.img')
    ap.add_argument('--stock',type=Path,default=BUILD/'android/ref/vendor_a.img')
    ap.add_argument('--system',type=Path,default=BUILD/'adsp/d2-v8-20261017/system-image/system')
    ap.add_argument('--out',type=Path,required=True)
    args=ap.parse_args();args.out.mkdir(parents=True,exist_ok=False)
    config=load('boot_config',HERE/'config.py')
    prepare=load('credential_prepare',MAIN/'credentials/prepare-vendor.py')
    cache={}
    def read(image,name):
        key=(str(image),name)
        if key not in cache:cache[key]=prepare.read(image,name)
        return cache[key]
    current=lambda name:read(args.vendor,name)
    stock=lambda name:read(args.stock,name)
    payload=config.payload(current,stock)
    again=config.payload(lambda n:payload.get(n,current(n)),stock)
    assert payload==again,'render must be idempotent'
    assert payload[config.FSTAB].replace(config.MISC+b'\n',b'')==current(config.FSTAB).replace(config.MISC+b'\n',b'')
    assert payload[config.HW].replace(config.START,b'')==current(config.HW).replace(config.START,b'')
    assert payload[config.HW].index(config.START)>payload[config.HW].index(config.ALIAS)
    try:config.payload(current,lambda n:stock(n)+b'corrupt')
    except ValueError:pass
    else:raise AssertionError('bad stock asset accepted')
    # A pure generic AOSP implementation would update misc, not ABL's GPT bits.
    assert all(config.PRIVATE+'/'+n in payload for n in ('libboot_control_qti.so','librecovery_updater.so'))
    payload.update(config.interfaces(prepare.VNDK_APEX,args.out))
    assert config.LD_PATH.encode() in payload[config.RC]
    assert all(config.PRIVATE+'/'+n in payload for n in ('libbase.so','libcutils.so'))
    print('PASS payload: stock/interface hashes, idempotence, order and unchanged Data flags')

    tools=BUILD/'android/dl/cf_arm64_x/otatools/bin'
    policy=args.out/'policy';policy.mkdir()
    compiled=prepare.compile_policy(args.vendor,policy,(HERE/'boot-control.cil').read_bytes(),tools/'secilc')
    rc=args.out/'boot-control.rc';rc.write_bytes(payload[config.RC])
    with (args.out/'init-verifier.log').open('w') as f:
        sp.run([tools/'host_init_verifier',rc],stdout=f,stderr=sp.STDOUT,check=True)
    hal=load('hal_closure',MAIN/'android/check-hal-needed.py')
    class Overlay(hal.Image):
        def info(self,p):return ('file',None) if p.lstrip('/') in payload else super().info(p)
        def read(self,p):return payload[p.lstrip('/')] if p.lstrip('/') in payload else super().read(p)
    fs=hal.Files(args.out);fs.mount('/vendor',Overlay(args.vendor));fs.mount('/system',hal.Tree(args.system))
    for name in ['system_ext','product']:
        if (args.system/name).is_dir():fs.mount('/'+name,hal.Tree(args.system/name))
    runtime=args.system/'apex/com.android.runtime.apex'
    fs.apex(runtime.read_bytes(),str(runtime),platform=True)
    llndk=(args.system/'etc/llndk.libraries.txt').read_text().splitlines()
    audit=hal.Audit(fs,args.out,llndk)  # Match the delivered VNDK-less vendor namespace.
    rows=[audit.check('/vendor/'+p,config.LD_PATH.split(':')) for p in (config.SERVICE,'lib64/hw/android.hardware.boot@1.0-impl-1.1-qti.so')]
    assert not audit.failures,audit.failures
    result=dict(host_only=True,device_tested=False,groups=2,passed=True,roots=rows,
                edges=audit.edges,failures=audit.failures,policy_compiled=True,init_verified=True,
                payload_sha256={p:prepare.sha(b) for p,b in payload.items()},
                policy_sha256={p:prepare.sha(b) for p,b in compiled.items()})
    (args.out/'checks.json').write_text(json.dumps(result,indent=2)+'\n')
    for source in fs.mounts.values():
        if isinstance(source,hal.Image) and source.path.parent==args.out:source.path.unlink()
    print('PASS init, enforcing policy compile and private-ABI HAL/plugin NEEDED closure (symbols checked separately)')

if __name__=='__main__':main()
