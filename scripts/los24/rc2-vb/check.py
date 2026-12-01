"""Host checks for a freshly assembled RC2 owner image; no device access."""
from pathlib import Path
import argparse, gzip, hashlib, importlib.util, json, os, re, shutil, subprocess as sp, sys, zipfile
import xml.etree.ElementTree as ET
HERE=Path(__file__).resolve().parent
sys.dont_write_bytecode=True
sys.path.insert(0,str(HERE.parent/'vendor-source'))
import assemble, inventory

def save(p,v): p.write_text(json.dumps(v,indent=2,sort_keys=True)+'\n')
def module(n,p):
    spec=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def run(argv,out,**kw):
    with out.open('wb') as f: r=sp.run(list(map(str,argv)),stdout=f,stderr=sp.STDOUT,**kw)
    return r.returncode

def check(out,producer,system,loader,hostroot,magiskboot,image_dir=None):
    image_dir=image_dir or out/'image'
    receipt=assemble.load(image_dir/'assembly.json');tree=Path(receipt['source_tree']);manifest=assemble.load(producer/'manifest.json')
    assert inventory.sha(image_dir/'vendor.img')==receipt['image_sha256']
    # Exact CIL selection from the chosen system (r5 while RC2 user rebuild runs).
    policy=module('rc2_policy',HERE.parents[1]/'mainline/release/boot-policy.py')
    sr=lambda n:policy.image_read(system,n)
    vr=lambda n:(tree/n).read_bytes() if (tree/n).is_file() else None
    inputs=policy.collect(sr,vr);pd=out/'policy';shutil.rmtree(pd,ignore_errors=True);pd.mkdir()
    paths=[]
    for i,(n,data) in enumerate(inputs.items()):
        assert b'(typepermissive ' not in data,n
        p=pd/(str(i)+'-'+Path(n).name);p.write_bytes(data);paths.append(p)
    prefix=[loader,'--library-path',hostroot/'lib64']
    argv=[*prefix,hostroot/'bin/secilc','-m','-M','true','-G','-N','-c','33',*paths,'-o',pd/'policy','-f','/dev/null']
    assert run(argv,pd/'compile.log')==0
    assert run([*prefix,hostroot/'bin/sepolicy-analyze',pd/'policy','permissive'],pd/'permissive.log')==0
    assert not (pd/'permissive.log').read_text().strip()
    full=[v for v in argv if v!='-N'];full[full.index(pd/'policy')]=pd/'neverallow-policy'
    neverallow=run(full,pd/'neverallow.log')
    save(out/'policy-result.json',dict(status='PASS_RUNTIME_REPLAY',system=str(system),system_sha256=inventory.sha(system),
        inputs={n:hashlib.sha256(d).hexdigest() for n,d in inputs.items()},policy_sha256=inventory.sha(pd/'policy'),
        permissive_domains=0,neverallow_rc=neverallow,compiler=str(hostroot/'bin/secilc'),
        limitation='Runtime split-policy replay uses Android init -N. Neverallow result separately recorded; final RC2 user system replay required.'))
    # Extract exactly init parser inputs, not a second system image/tree.
    root=out/'init-platform';shutil.rmtree(root,ignore_errors=True);root.mkdir()
    for part,relative in [('system','system'),('system_ext','system/system_ext'),('product','system/product')]:
        d=root/part; (d/'etc').mkdir(parents=True)
        for sub in ['etc/init','etc/selinux']:
            assert run(['debugfs','-R','rdump /'+relative+'/'+sub+' '+str(d/'etc'),system],out/('init-extract-'+part+'-'+Path(sub).name+'.log'))==0
        data=sr(relative+'/etc/passwd')
        if data:(d/'etc/passwd').write_bytes(data)
    argv=[*prefix,hostroot/'bin/host_init_verifier']
    partitions={'system':root/'system','system_ext':root/'system_ext','product':root/'product','vendor':tree}
    for part,path in partitions.items():
        argv+=['--out_'+part+'='+str(path)]
        if (path/'etc/passwd').is_file():argv+=['-p',path/'etc/passwd']
    init_rc=run(argv,out/'init-verifier.log')
    save(out/'init-result.json',dict(status='PASS' if init_rc==0 else 'FAIL',rc=init_rc,argv=list(map(str,argv)),
        scope='all vendor/platform etc/init and property contexts/passwd from selected r5 system; no runtime execution'))
    # NOTICE parse, referential integrity, retained baseline texts, RC2 supplement.
    xml=ET.fromstring(gzip.decompress((tree/'etc/NOTICE.xml.gz').read_bytes()))
    content={e.attrib['contentId']:''.join(e.itertext()) for e in xml.findall('file-content')}
    assert content and all(e.attrib['contentId'] in content for e in xml.findall('file-name'))
    supplement=json.loads((tree/'etc/NOTICE.rc2-source.json').read_text())
    assert supplement['redistribute_stock_blobs'] is False
    for name,digest in supplement['source_files'].items(): assert inventory.sha(HERE/name)==digest
    save(out/'notice-result.json',dict(status='PASS',texts=len(content),file_references=len(xml.findall('file-name')),
        rc2_source_files=len(supplement['source_files']),retained_inherited_text=True,
        scope='owner-local NOTICE plus RC2 Apache/MIT/GPL source supplement; no stock blob redistribution permission'))
    # Structural MagiskBoot patch/repack rehearsal. This is not app/UI proof.
    md=out/'magisk-dry';shutil.rmtree(md,ignore_errors=True);md.mkdir()
    assert run([magiskboot,'unpack',out/'boot.img'],md/'unpack.log',cwd=md)==0
    assert run([magiskboot,'cpio','ramdisk.cpio','test'],md/'test.log',cwd=md)==0
    env=dict(os.environ,KEEPVERITY='true',KEEPFORCEENCRYPT='true')
    assert run([magiskboot,'cpio','ramdisk.cpio','patch'],md/'patch.log',cwd=md,env=env)==0
    assert run([magiskboot,'repack',out/'boot.img',md/'repacked.img'],md/'repack.log',cwd=md)==0
    from bootlib import parts,records
    before=parts((out/'boot.img').read_bytes());after=parts((md/'repacked.img').read_bytes())
    assert all(before[i]==after[i] for i in [2,3,4]) and gzip.decompress(before[0])==gzip.decompress(after[0])  # kernel is recompressed by magiskboot; payload identical
    entries={n for n,_,_ in records(gzip.decompress(after[1]))[0]};assert 'debug_ramdisk' in entries
    save(out/'magisk-result.json',dict(status='PASS_HOST_DRY_PATCH_REPACK',tool_sha256=inventory.sha(magiskboot),
        original_sha256=inventory.sha(out/'boot.img'),repacked_sha256=inventory.sha(md/'repacked.img'),
        keeps_wrapped_encryption=True,keeps_debug_ramdisk=True,scope='MagiskBoot stock detection + ramdisk patch + repack; full Magisk app/installation remains device test'))
    scanner=module('rc2_scanner',HERE.parent/'runtime-identity/scan_images.py')
    private=Path(os.environ.get('A9_RELEASE_PRIVATE_ROOT','/home/user/A9'))
    deny=scanner.pii.load_deny(str(private/'local/release/denylist.txt'),str(private/'local/device.json'))
    assert len(deny)==46,len(deny)
    patterns=scanner.forms(deny);scan=[]
    for p in [image_dir/'vendor.img',out/'boot.img',out/'boot-adbsafe.img']:
        result=scanner.scan_path(p,patterns);scan.append(dict(name=p.name,clean=not result,categories=result))
    results={}
    for p in tree.rglob('*'):
        if p.is_file() and not p.is_symlink():
            for category,count in scanner.scan_path(p,patterns).items():results[category]=results.get(category,0)+count
    scan.append(dict(name='decoded-vendor-files',clean=not results,categories=results))
    save(out/'identifier-scan.json',dict(status='PASS' if all(r['clean'] for r in scan) else 'FAIL',denylist_entries=len(deny),
        generated_forms=len(patterns),inputs=scan,method='raw ext4, decoded vendor files, raw boot plus decoded gzip kernel/ramdisk; values withheld',
        limitation='literal/text/raw/reverse MAC forms, not a packed NV decoder'))
    assert all(r['clean'] for r in scan)
    assert init_rc==0,'init verifier failed; inspect init-verifier.log'
    print('RC2 policy/zero-permissive, init, NOTICE, MagiskBoot dry patch/repack, 46-entry identifier scan PASS')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for n in ['out','producer','system','loader','hostroot','magiskboot']:p.add_argument('--'+n,type=Path,required=True)
    a=p.parse_args();check(a.out,a.producer,a.system,a.loader,a.hostroot,a.magiskboot)
