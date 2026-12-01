#!/usr/bin/env python3
"""RC2 public Step C boot, with all three development cmdline keys absent."""
from pathlib import Path
import argparse, gzip, hashlib, json, os, shutil, subprocess as sp
from bootlib import parts, pack, records, NAMES
from compare import sha

def build(stepc,diag,dtbo,out):
    out.mkdir(exist_ok=True,parents=True)
    assert sha(stepc)=='57617065acb9c9c7d41294c36e1ed081ca8a6a617516fc16256656ab3bcbb385'
    raw=stepc.read_bytes();ps=parts(raw)
    entries={n:(f,d) for n,f,d in records(gzip.decompress(ps[1]))[0]}
    assert 'debug_ramdisk' in entries and entries['debug_ramdisk'][0][1]&0o170000==0o040000
    assert not {'init.android','a9-mainline-logger','a9-adbkey.pub','force_debuggable'}&set(entries)
    old=raw[64:576].split(b'\0',1)[0].split()
    forbidden={b'a9_deadline',b'qcom_pon.beacon',b'androidboot.init_fatal_reboot_target',b'init_fatal_reboot_target'}
    new=[t for t in old if t.split(b'=',1)[0] not in forbidden]
    assert len(old)-len(new)==3
    result=pack(raw,ps,new);assert parts(result)==ps
    (out/'boot.img').write_bytes(result)
    assert sha(diag)=='c1bf8640024201b444eb43c39fb16627416be80840bef2b41e95dde92effecb8'
    # The donor lab image hardcodes androidboot.slot_suffix=_a, which makes B boot A's system.
    # The ABL supplies the real suffix, so the twin is repacked with that one token removed.
    draw=diag.read_bytes();dps=parts(draw);dold=draw[64:576].split(b'\0',1)[0].split()
    dnew=[t for t in dold if t.split(b'=',1)[0]!=b'androidboot.slot_suffix']
    assert len(dold)-len(dnew)==1
    dres=pack(draw,dps,dnew);assert parts(dres)==dps
    (out/'boot-adbsafe.img').write_bytes(dres);shutil.copyfile(dtbo,out/'recovery_dtbo.img')
    env=dict(os.environ,PATH='/nix/store/xahxrjs30p3mw0a42bqg9ikgkikskw8m-python3-3.14.8/bin:'+os.environ['PATH'],PYTHONPATH='/nix/store/qxkgv8cry6ikxm0xcjqzr4783l7syi7l-python3.14-unicorn-2.1.4/lib/python3.14/site-packages',PYTHONDONTWRITEBYTECODE='1')
    for name in ['boot','boot-adbsafe']:
        argv=['bash','/home/user/A9/scripts/abl-check.sh',str(out/(name+'.img')),'boot','--dtbo',str(out/'recovery_dtbo.img'),'--json','--save-dtb',str(out/(name+'-merged.dtb'))]
        with (out/(name+'-abl.json')).open('w') as stream,(out/(name+'-abl.stderr')).open('w') as err:sp.run(argv,env=env,check=True,stdout=stream,stderr=err)
        assert json.loads((out/(name+'-abl.json')).read_text())['result']=='PASS'
    assert (out/'boot-merged.dtb').read_bytes()==(out/'boot-adbsafe-merged.dtb').read_bytes()
    report=dict(status='PASS_HOST_ONLY',boot_sha256=sha(out/'boot.img'),adbsafe_sha256=sha(out/'boot-adbsafe.img'),adbsafe_removed=[t.decode() for t in dold if t not in dnew],removed=[t.decode() for t in old if t not in new],cmdline=b' '.join(new).decode(),
        unchanged_components={n:hashlib.sha256(p).hexdigest() for n,p in zip(NAMES,ps)},debug_ramdisk=True,
        ramdisk_unchanged=True,hardware_tested=False,public_boot_tokens_absent=True)
    (out/'boot-result.json').write_text(json.dumps(report,indent=2)+'\n')
    print('RC2 public boot and diagnostic twin: ABL PASS; Step C payloads unchanged')

if __name__=='__main__':
    p=argparse.ArgumentParser();
    for n in ['stepc','diag','dtbo','out']:p.add_argument('--'+n,type=Path,required=True)
    a=p.parse_args();build(a.stepc,a.diag,a.dtbo,a.out)
