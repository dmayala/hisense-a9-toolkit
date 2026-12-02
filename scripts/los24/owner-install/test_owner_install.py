#!/usr/bin/env python3
"""Five focused groups. Every external phone operation uses temporary fakes.

Optional A9_OWNER_TEST_SHELL is a JSON argv array for retained Android mksh.
It changes only the harness; product scripts have no test/device-root override.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess as sp
import tempfile
import tarfile
import unittest
import zipfile

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('package', HERE / 'package.py')
pkg = importlib.util.module_from_spec(spec); spec.loader.exec_module(pkg)
SHELL = json.loads(os.environ.get('A9_OWNER_TEST_SHELL', '["sh"]'))

FAKE = r'''#!/usr/bin/env python3
import json, os, pathlib, shutil, subprocess, sys
r=pathlib.Path(os.environ['FIXTURE']); s=json.loads((r/'state').read_text()); a=sys.argv[1:]; name=pathlib.Path(sys.argv[0]).name
def save(): (r/'state').write_text(json.dumps(s))
def event(v):
 with (r/'events').open('a') as f:f.write(v+'\n')
if name=='id': print(0)
elif name=='getprop':
 print({'ro.twrp.version':'3.7.1','ro.product.device':s.get('model','HLTE556N'),'ro.product.model':'A9',
 'ro.boot.flash.locked':'','ro.boot.verifiedbootstate':s.get('vbstate','orange'),'ro.boot.slot_suffix':'_'+('a' if s['current']==0 else 'b')}.get(a[0],''))
elif name=='blockdev':
 if a[0]=='--getsize64':print(100663296 if 'recovery_' in a[1] else pathlib.Path(a[1]).stat().st_size)
elif name=='bootctl':
 # Models the real TWRP bootctl (HAL 1.1): answers are exit codes with NO stdout, 70 = false/unsupported.
 cmd=a[0]
 if cmd=='get-current-slot':print(s['current'])
 elif cmd=='get-active-boot-slot':sys.stderr.write('Error getting bootctrl v1.2 module\n');sys.exit(70)
 elif cmd=='set-slot-as-unbootable':s['bootable'][a[1]]=False;s['marked'][a[1]]=s['marked'][a[1]] if s.get('sticky_marked') else False;event('block:'+a[1]);save()
 elif cmd=='is-slot-bootable':sys.exit(0 if s['bootable'][a[1]] else 70)
 elif cmd=='is-slot-marked-successful':sys.exit(0 if s['marked'][a[1]] else 70)
 elif cmd=='set-active-boot-slot':s['active']=int(a[1]);s['bootable'][a[1]]=True;event('select:'+a[1]);save()
 else:sys.exit(2)
elif name=='dmctl':
 cmd,n=a[:2]; link=r/'mapper'/n
 if cmd=='getpath':
  if not link.exists():sys.exit(1)
  print(link)
 elif cmd=='create':
  if link.exists():sys.exit(1)
  link.symlink_to(a[5]);event('map')
 elif cmd=='delete':
  if link.exists():link.unlink();event('unmap')
  else:sys.exit(1)
elif name=='a9-owner-lp':
 cmd=a[0]
 if cmd=='claim':pathlib.Path(a[1]).mkdir(mode=0o700)
 elif cmd=='journal':
  if s.get('journal_fail') or a[2] not in ('source-slot','target-slot','data-id','phase','tuple-id','backup-id','slot'):sys.exit(1)
  pathlib.Path(a[1],a[2]).write_text(a[3]+'\n')
 elif cmd=='idle':
  if s.get('snapshot'):sys.exit(1)
 elif cmd=='size':print((r/'lp'/a[2]).stat().st_size if (r/'lp'/a[2]).exists() else 0)
 elif cmd=='table':
  part=r/'lp'/a[2];print('linear 0',part.stat().st_size//512,part,'0')
 elif cmd=='capture':pathlib.Path(a[2]).write_text('saved original layout')
 elif cmd=='plan':
  if s.get('no_space'):sys.exit(1)
  pathlib.Path(a[5]).write_text('before');pathlib.Path(a[6]).write_text(json.dumps(a[2:5]));print('super_free_bytes=1048576')
 elif cmd=='apply':
  suffix,system,vendor=json.loads(pathlib.Path(a[4]).read_text())
  for n,size in [('system',system),('vendor',vendor)]:
   with (r/'lp'/(n+'_'+suffix)).open('r+b') as f:f.truncate(int(size))
  event('apply:'+suffix)
 else:sys.exit(2)
elif name=='twrp':
 if a==['format','data']:
  event('format')
  if s.get('wipe_sdcard'):
   shutil.rmtree(r/'sdcard/A9-Owner',ignore_errors=True);shutil.rmtree(r/'sdcard/A9-Install',ignore_errors=True)
  rows=[l for l in (r/'mounts').read_text().splitlines() if not l.split()[1].endswith(('/metadata','/cache'))]
  (r/'mounts').write_text('\n'.join(rows)+'\n')
  pathlib.Path(os.environ['FIXTURE'],'tools/owner.sh').unlink(missing_ok=True);shutil.rmtree(r/'metadata/vold',ignore_errors=True);shutil.rmtree(r/'metadata/a9-los24-initialize',ignore_errors=True)
  (r/'recovery.log').open('a').write('Data format complete\n' if not s.get('format_fail') else 'Unable to wipe Metadata\n')
 elif a[0]=='restore':event('restore');(r/'recovery.log').write_text('Data restore complete\n')
 else:sys.exit(2)
elif name=='mount':
 # Real TWRP leaves /metadata and /cache unmounted after `twrp format data`; mount appends them back.
 dev,point=a[-2],a[-1];event('mount:'+pathlib.Path(point).name)
 with (r/'mounts').open('a') as f:f.write(f'{dev} {point} ext4 rw 0 0\n')
elif name=='sync':pass
elif name=='df':print('Filesystem 1K-blocks Used Available Use% Mounted\nfake 999999999 1 999999998 1% /')
elif name=='dd':
 dest=next((v[3:] for v in a if v.startswith('of=')),'')
 if s.get('short_write') and 'a9_owner_io' in dest:
  pathlib.Path(dest).write_bytes(b'bad');event('short-write');sys.exit(1)
 sys.exit(subprocess.run(['/usr/bin/env','dd',*a],env=dict(os.environ,PATH=os.environ['REAL_PATH'])).returncode)
else:sys.exit(2)
'''


def version(images,release_id='RC1',sequence=1,qualified=None):
    return dict(schema=1,device='HLTE556N',keys='test',gapps='none',release_id=release_id,sequence=sequence,
        sdk=37,sdk_full=3700000,security_patch='2026-11-05',vendor_security_patch='2022-04-05',
        platform_cert_sha256='b'*64,data_id='a'*64,data_epoch='los24-v1',
        rollback_qualified_from=qualified or [],images=images)


class Fixture:
    def __init__(self, source='a'):
        self.temp = tempfile.TemporaryDirectory(prefix='a9-owner-fake-')
        self.root = r = Path(self.temp.name)
        for n in ('by-name', 'mapper', 'lp', 'metadata', 'cache', 'sdcard/A9-Owner/backup/data', 'tools', 'bin', 'images'):
            (r / n).mkdir(parents=True)
        self.owner = r / 'sdcard/A9-Owner'
        self.source = source; self.target = 'b' if source == 'a' else 'a'
        self.state = dict(current=int(source == 'b'), active=int(source == 'b'), bootable={'0':True,'1':True},marked={'0':True,'1':True})
        self.save()
        (r/'events').touch(); (r/'battery').write_text('80\n'); (r/'recovery.log').write_text('ready\nFailed to Get_Password_Data\nUnable to mount /external_sd\nerror reading something\n')
        for n in ('metadata','cache','misc','super'):
            (r/'by-name'/n).write_bytes(b'P'*4096)
        for suffix in ('a','b'):
            for base in ('boot','dtbo','vbmeta','recovery','modem','keymaster'):
                (r/'by-name'/f'{base}_{suffix}').write_bytes((base[0]+suffix).encode()*4096)
            for base in ('system','vendor','product','system_ext'):
                (r/'lp'/f'{base}_{suffix}').write_bytes((base[0]+suffix).encode()*4096)
        (r/'metadata/vold/metadata_encryption/key').mkdir(parents=True)
        (r/'mounts').write_text(f'{r}/by-name/metadata {r}/metadata ext4 rw 0 0\n{r}/by-name/cache {r}/cache ext4 rw 0 0\n{r}/by-name/userdata /data f2fs rw 0 0\n')
        self.env = dict(os.environ, FIXTURE=str(r), REAL_PATH=os.environ['PATH'], PATH=str(r/'bin')+':'+os.environ['PATH'])
        (r/'bin/fake').write_text(FAKE); (r/'bin/fake').chmod(0o755)
        for name in ('id','getprop','blockdev','bootctl','dmctl','twrp','sync','dd','df','mount'):
            (r/'bin'/name).symlink_to('fake')
        (r/'tools/a9-owner-lp').symlink_to(r/'bin/fake')
        for name in ('common.sh','install.sh','owner.sh'):
            text = (HERE/name).read_text()
            replacements = {'/dev/block/by-name':str(r/'by-name'),'/dev/block/mapper':str(r/'mapper'),
                            '/proc/mounts':str(r/'mounts'),'/sys/class/power_supply/battery/capacity':str(r/'battery'),
                            '/metadata':str(r/'metadata'),'/cache':str(r/'cache'),'/sdcard':str(r/'sdcard'),
                            '/data/media/0':str(r/'sdcard'),'/system/bin/sh':shutil.which('sh'),'/tmp/recovery.log':str(r/'recovery.log')}
            replacements['/data/user_de/0']=str(r/'user_de/0')
            # Single replacement pass: do not recursively rewrite fixture paths.
            import re
            text = re.sub('(?:'+'|'.join(map(re.escape, replacements))+')(?![A-Za-z0-9_])', lambda m:replacements[m.group()], text)
            text = text.replace('[ -b "$mapped" ]','[ -f "$mapped" ]')
            (r/'tools'/name).write_text(text)
            if name=='owner.sh': self.owner_text=text
        (r/'tools/data-id').write_text('a'*64+'\n')
        self.zip = r/'release.zip'
        rows=[];extra=[]
        with zipfile.ZipFile(self.zip,'w') as z:
            for n in (*pkg.BASE,*pkg.EXTRA):
                content=(n[0].encode()*4096)
                (r/'images'/n).write_bytes(content)
                z.writestr('images/'+n,content)
                (extra if n in pkg.EXTRA else rows).append(f'{hashlib.sha256(content).hexdigest()} {len(content)} {n}\n')
        (r/'tools/images.tsv').write_text(''.join(rows))
        (r/'tools/extra.tsv').write_text(''.join(extra))
        target_images={n:dict(sha256=pkg.digest(r/'images'/n),size=(r/'images'/n).stat().st_size) for n in pkg.BASE}
        self.target_version=version(target_images,'RC2',2,['RC1'])
        (r/'tools/compat.tsv').write_text(pkg.policy.compatibility_tsv(self.target_version))
        (r/'tools/steady-images.tsv').write_text(pkg.policy.images_tsv(self.target_version))
        (r/'tools/operation').write_text('fresh\n')
        self.backup()

    def prepare_update(self,rollback=False):
        r=self.root;images={}
        for n in pkg.BASE:
            p=(r/'lp'/f'{n[:-4]}_{self.source}') if n in ('system.img','vendor.img') else r/'by-name'/f'{n[:-4]}_{self.source}'
            images[n]=dict(sha256=pkg.digest(p),size=p.stat().st_size)
        source=version(images,'RC2' if rollback else 'RC1',2 if rollback else 1,['RC1'] if rollback else [])
        if rollback:self.target_version=version(self.target_version['images'])
        (r/'tools/compat.tsv').write_text(pkg.policy.compatibility_tsv(self.target_version))
        (r/'tools/operation').write_text(('rollback' if rollback else 'update')+'\n')
        (r/'tools/source-compat.tsv').write_text(pkg.policy.compatibility_tsv(source))
        (r/'tools/source-images.tsv').write_text(pkg.policy.images_tsv(source))
        receipt=r/'cache/a9-owner-installed';receipt.mkdir()
        (receipt/'data-id').write_text('a'*64+'\n');(receipt/'slot').write_text(self.source+'\n')
        (receipt/'compat.tsv').write_text(pkg.policy.compatibility_tsv(source))
        (receipt/'steady-images.tsv').write_text(pkg.policy.images_tsv(source))
        return receipt

    def save(self): (self.root/'state').write_text(json.dumps(self.state))
    def reload(self): self.state=json.loads((self.root/'state').read_text())
    def events(self): return (self.root/'events').read_text().splitlines()
    def backup(self):
        b=self.owner/'backup';b.mkdir(exist_ok=True)
        (b/'source-slot').write_text(self.source+'\n'); (b/'READY').write_text('owner-backup-v1\n')
        for base in ('boot','dtbo','vbmeta'):
            shutil.copyfile(self.root/'by-name'/f'{base}_{self.source}',b/(base+'.img'))
        for base in ('system','vendor','product','system_ext'):
            shutil.copyfile(self.root/'lp'/f'{base}_{self.source}',b/(base+'.img'))
        (b/'data/data.f2fs.win000').write_bytes(b'original Data fixture')
        (self.root/'sdcard/personal').write_bytes(b'original personal file')
        with tarfile.open(b/'internal.tar','w') as archive:archive.add(self.root/'sdcard/personal',arcname='./personal')
        (b/'internal.sha256').write_text(pkg.digest(self.root/'sdcard/personal')+'  ./personal\n')
        rows=[pkg.digest(f)+'  '+str(f.relative_to(b))+'\n' for f in sorted(b.rglob('*')) if f.is_file() and f.name not in ('SHA256SUMS','READY')]
        (b/'SHA256SUMS').write_text(''.join(rows))
        (self.owner/'BACKUP-EXPORTED').write_text(pkg.digest(b/'SHA256SUMS')+'\n')
    def run(self, phase):
        (self.owner/'request').write_text(phase+'\n')
        return sp.run([*SHELL,str(self.root/'tools/install.sh'),str(self.zip),str(self.root/'tools')],
                      env=self.env,text=True,capture_output=True,timeout=45)
    def owner_run(self, action):
        # Format Data deleted the script from /sdcard; the guide has the owner copy A9-Tools back.
        if not (self.root/'tools/owner.sh').exists(): (self.root/'tools/owner.sh').write_text(self.owner_text)
        return sp.run([*SHELL,str(self.root/'tools/owner.sh'),action],env=self.env,text=True,capture_output=True,timeout=45)
    def reboot(self, slot):
        self.reload();self.state['current']=self.state['active']=int(slot=='b');self.save()
    def close(self):self.temp.cleanup()


class OwnerInstallTests(unittest.TestCase):
    def test_1_package_and_extraction_contract(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);images=root/'images';images.mkdir()
            for name in (*pkg.BASE,*pkg.EXTRA):
                data=bytearray(12288)
                if name=='vbmeta.img':
                    data[:4]=b'AVB0';struct.pack_into('>II',data,4,1,0);struct.pack_into('>I',data,120,3)
                elif name=='boot.img':
                    data[:8]=b'ANDROID!';struct.pack_into('<II',data,36,4096,2);struct.pack_into('<I',data,1648,4096)
                elif name=='dtbo.img':struct.pack_into('>8I',data,0,0xd7b7ab1e,4096,32,32,1,32,4096,0)
                else:data[1080:1082]=b'\x53\xef'
                (images/name).write_bytes(data)
            elf=bytearray(120);elf[:6]=b'\x7fELF\x02\x01';struct.pack_into('<H',elf,18,183);struct.pack_into('<Q',elf,32,64);struct.pack_into('<HH',elf,54,56,1)
            helper=root/'helper';helper.write_bytes(elf)
            out=root/'release.zip';info=version({n:dict(sha256=pkg.digest(images/n),size=(images/n).stat().st_size) for n in pkg.BASE})
            pkg.build(images,helper,out,'a'*64,root/'A9-Tools',release_info=info)
            with zipfile.ZipFile(out) as z:
                self.assertNotIn('installer/has-initializer',z.namelist());self.assertIn('installer/extra.tsv',z.namelist())
                self.assertNotIn('vbmeta.img',z.read('installer/images.tsv').decode())
                self.assertEqual(len(z.namelist()),len(set(z.namelist())))
                self.assertIn('META-INF/com/google/android/update-binary',z.namelist())
                release=json.loads(z.read('release.json'));self.assertEqual(release['gapps'],'none')
                self.assertNotIn(str(root),z.read('release.json').decode())
            rc2=version(info['images'],'RC2',2,['RC1'])
            update=root/'update.zip'
            pkg.build(images,helper,update,'a'*64,root/'Update-Tools',release_info=rc2,against=info,operation='update')
            with zipfile.ZipFile(update) as z:
                self.assertEqual(z.read('installer/source-compat.tsv').decode(),pkg.policy.compatibility_tsv(info))
                self.assertEqual(z.read('installer/source-images.tsv').decode(),pkg.policy.images_tsv(info))
                self.assertNotIn('images/vendor-initialize.img',z.namelist());self.assertIn('images/vbmeta.img',z.namelist())
                self.assertEqual(z.read('installer/operation'),b'update\n')
            with self.assertRaisesRegex(ValueError,'source version'):
                pkg.build(images,helper,root/'missing-source.zip','a'*64,release_info=rc2,operation='update')
            self.assertFalse((root/'missing-source.zip').exists())
            wrong=version({**info['images'],'boot.img':dict(sha256='d'*64,size=12288)})
            with self.assertRaisesRegex(ValueError,'different images'):
                pkg.build(images,helper,root/'wrong-images.zip','a'*64,release_info=wrong)
            self.assertFalse((root/'wrong-images.zip').exists())
            stock=bytearray(65536);stock[:4]=b'AVB0';struct.pack_into('>II',stock,4,1,0);stock[200:210]=b'stock-body'
            patched=pkg.disable_vbmeta(bytes(stock));self.assertEqual(struct.unpack_from('>I',patched,120)[0],3)
            self.assertEqual(patched[:120]+patched[124:],bytes(stock)[:120]+bytes(stock)[124:]);self.assertEqual(len(patched),65536)
            with self.assertRaises(ValueError):pkg.disable_vbmeta(b'\0'*512)
            boot=images/'boot.img';bad=bytearray(boot.read_bytes());bad[64:90]=b'androidboot.slot_suffix=_a\0';boot.write_bytes(bad)
            with self.assertRaises(ValueError):pkg.validate_image(boot)
            self.assertIn("'--input-audit'",(HERE/'unpack-owner.py').read_text())
            self.assertIn("'--extract-utils'",(HERE/'unpack-owner.py').read_text())

    def test_2_preflight_refuses_without_partition_or_slot_mutation(self):
        for case in ('model','battery','slots','space','snapshot','backup','journal','locked'):
            with self.subTest(case=case):
                f=Fixture()
                try:
                    if case=='model':f.state['model']='other'
                    if case=='locked':f.state['vbstate']='green'
                    if case=='battery':(f.root/'battery').write_text('20\n')
                    if case=='slots':f.state['bootable']['0' if f.source=='a' else '1']=False
                    if case=='space':f.state['no_space']=True
                    if case=='snapshot':f.state['snapshot']=True
                    if case=='journal':f.state['journal_fail']=True
                    if case=='backup':(f.owner/'BACKUP-EXPORTED').unlink()
                    f.save();result=f.run('fresh')
                    self.assertNotEqual(result.returncode,0,result.stdout+result.stderr)
                    self.assertEqual(f.events(),[])
                finally:f.close()

    def test_3_fresh_install_both_directions_preserves_source(self):
        for source in ('a','b'):
            f=Fixture(source)
            try:
                before={p.name:p.read_bytes() for p in (f.root/'lp').iterdir() if p.name.endswith('_'+source)}
                boot=(f.root/'by-name'/f'boot_{source}').read_bytes()
                result=f.run('fresh');self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                # The ZIP itself never formats and never selects the slot (twrp command pipe deadlock, r226).
                self.assertNotIn('format',f.events());self.assertFalse(any(e.startswith('select:') for e in f.events()))
                self.assertEqual((f.root/'cache/a9-owner-install/phase').read_text(),'awaiting-format\n')
                self.assertNotEqual(f.owner_run('return').returncode,0)
                result=f.owner_run('finish');self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                ev=f.events();self.assertLess(ev.index('block:'+str(int(source=='b'))),ev.index('format'))
                self.assertLess(ev.index('format'),ev.index('select:'+str(int(f.target=='b'))))
                self.assertEqual(ev.count('format'),1);self.assertEqual((f.root/'by-name/misc').read_bytes()[:2048],b'\0'*2048)
                self.assertNotEqual(f.owner_run('finish').returncode,0)
                f.reload();self.assertEqual(f.state['active'],int(f.target=='b'))
                self.assertFalse(f.state['bootable'][str(int(source=='b'))])
                self.assertEqual(before,{n:(f.root/'lp'/n).read_bytes() for n in before})
                self.assertEqual((f.root/'cache/a9-owner-install/phase').read_text(),'complete\n')
                self.assertEqual((f.root/'by-name'/f'vbmeta_{f.target}').read_bytes(),b'v'*4096)
                self.assertEqual((f.root/'by-name'/f'vbmeta_{source}').read_bytes(),(b'v'+source.encode())*4096)
                self.assertTrue((f.root/'cache/a9-owner-installed/slot').read_text()==f.target+'\n')
                self.assertEqual(boot,(f.root/'by-name'/f'boot_{source}').read_bytes())
                self.assertLess(f.events().index('block:'+str(int(source=='b'))),f.events().index('format'))
                self.assertEqual((f.root/'by-name/misc').read_bytes()[2048:],b'P'*2048)
                count=f.events().count('format');self.assertNotEqual(f.run('fresh').returncode,0)
                self.assertEqual(f.events().count('format'),count)
                self.assertFalse((f.root/'mapper/a9_owner_io').exists())
            finally:f.close()

    def test_7_format_log_only_after_format_starts(self):
        # Benign failures before the format (seeded in the fixture log) must not stop finish.
        f=Fixture()
        try:
            self.assertIn('Failed to Get_Password_Data',(f.root/'recovery.log').read_text())
            self.assertEqual(f.run('fresh').returncode,0)
            result=f.owner_run('finish');self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertEqual((f.root/'cache/a9-owner-install/phase').read_text(),'complete\n')
        finally:f.close()
        # A real failure written by the format itself is still refused, and not retried.
        f=Fixture()
        try:
            self.assertEqual(f.run('fresh').returncode,0)
            f.reload();f.state['format_fail']=True;f.save()
            result=f.owner_run('finish');self.assertNotEqual(result.returncode,0)
            self.assertIn('format recovery log',result.stderr)
            self.assertEqual(f.events().count('format'),1)
            self.assertNotEqual((f.root/'cache/a9-owner-install/phase').read_text(),'complete\n')
        finally:f.close()

    def test_4_write_failure_and_update_identity(self):
        f=Fixture()
        try:
            f.state['short_write']=True;f.save();result=f.run('fresh')
            self.assertNotEqual(result.returncode,0)
            self.assertNotIn('format',f.events());self.assertFalse(any(e.startswith('select:') for e in f.events()))
            self.assertFalse((f.root/'mapper/a9_owner_io').exists())
            self.assertNotEqual(f.run('fresh').returncode,0)
        finally:f.close()
        f=Fixture()
        try:
            receipt=f.prepare_update()
            (receipt/'data-id').write_text('b'*64+'\n')
            self.assertNotEqual(f.run('update').returncode,0);self.assertEqual(f.events(),[])
            (receipt/'data-id').write_text('a'*64+'\n')
            result=f.run('update');self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertNotIn('format',f.events());f.reload();self.assertTrue(f.state['bootable']['0'])
        finally:f.close()

    def test_6_version_and_rollback_preflight(self):
        for key,value in [('sequence','1'),('sdk','36'),('sdk_full','3600000'),
                          ('security_patch','2026-10-05'),('platform_cert_sha256','c'*64),
                          ('rollback_qualified_from','RC0')]:
            with self.subTest(key=key):
                f=Fixture()
                try:
                    f.prepare_update();p=f.root/'tools/compat.tsv'
                    lines=[line.split(' ',1) for line in p.read_text().splitlines()]
                    p.write_text(''.join(k+' '+(value if k==key else v)+'\n' for k,v in lines))
                    result=f.run('update');self.assertNotEqual(result.returncode,0,result.stdout+result.stderr)
                    self.assertEqual(f.events(),[])
                finally:f.close()
        for missing in ('compat.tsv','steady-images.tsv'):
            f=Fixture()
            try:
                receipt=f.prepare_update();(receipt/missing).unlink()
                result=f.run('update');self.assertNotEqual(result.returncode,0)
                self.assertEqual(f.events(),[])
            finally:f.close()
        f=Fixture()
        try:
            f.prepare_update();(f.root/'lp'/f'system_{f.source}').write_bytes(b'changed source image')
            result=f.run('update');self.assertNotEqual(result.returncode,0)
            self.assertFalse(any(e.startswith(('block:','select:')) or e=='apply' for e in f.events()))
        finally:f.close()
        for source in ('a','b'):
            f=Fixture(source)
            try:
                f.prepare_update(rollback=True)
                before=(f.root/'by-name'/f'boot_{f.source}').read_bytes()
                result=f.run('rollback');self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                self.assertEqual(before,(f.root/'by-name'/f'boot_{f.source}').read_bytes())
                self.assertNotIn('format',f.events());f.reload()
                self.assertTrue(f.state['bootable'][str(int(source=='b'))])
            finally:f.close()

    def test_5_return_and_owner_backup(self):
        f=Fixture()
        try:
            result=f.run('fresh');self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            result=f.owner_run('finish');self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            f.reboot(f.target)
            result=f.owner_run('return');self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertEqual((f.root/'by-name'/f'boot_{f.target}').read_bytes()[:4096],b'\0'*4096)
            self.assertEqual(f.events().count('format'),2)
            self.assertNotEqual(f.owner_run('return').returncode,0)
            self.assertEqual(f.events().count('format'),2)
            f.reboot(f.source)
            (f.root/'metadata/vold/metadata_encryption/key').mkdir(parents=True)
            (f.root/'user_de/0').mkdir(parents=True)
            result=f.owner_run('restore');self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertIn('restore',f.events());self.assertEqual((f.root/'cache/a9-owner-install/phase').read_text(),'returned\n')
            self.assertNotEqual(f.owner_run('restore').returncode,0)
        finally:f.close()
        f=Fixture()
        try:
            shutil.rmtree(f.owner/'backup')
            backup=f.root/'sdcard/TWRP/BACKUPS/fixture/pre-los24';backup.mkdir(parents=True)
            (backup/'data.f2fs.win000').write_bytes(b'fake encrypted Data archive')
            (f.root/'sdcard/personal-file').write_bytes(b'private fixture')
            result=f.owner_run('backup');self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertTrue((f.owner/'backup/inputs/keymaster_a.bin').is_file())
            self.assertFalse(any('modemst' in p.name or p.name=='persist' for p in (f.owner/'backup').rglob('*')))
            result=sp.run(['tar','-tf',str(f.owner/'backup/internal.tar')],text=True,capture_output=True,check=True)
            self.assertIn('./personal-file',result.stdout);self.assertNotIn('./A9-Owner/',result.stdout)
        finally:f.close()

    def test_8_backup_without_product_and_system_ext(self):
        # Bug 6: a source slot with no product_<s>/system_ext_<s> backs up those as empty images.
        f=Fixture()
        try:
            for base in ('product','system_ext'):(f.root/'lp'/f'{base}_a').unlink()
            shutil.rmtree(f.owner/'backup')
            backup=f.root/'sdcard/TWRP/BACKUPS/fixture/pre-los24';backup.mkdir(parents=True)
            (backup/'data.f2fs.win000').write_bytes(b'fake encrypted Data archive')
            result=f.owner_run('backup');self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            for base in ('product','system_ext'):self.assertEqual((f.owner/f'backup/{base}.img').stat().st_size,0)
            self.assertGreater((f.owner/'backup/system.img').stat().st_size,0)
        finally:f.close()

    def test_9_finish_mounts_metadata_and_cache_after_format(self):
        f=Fixture()
        try:
            self.assertEqual(f.run('fresh').returncode,0)
            result=f.owner_run('finish');self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            ev=f.events();self.assertLess(ev.index('format'),ev.index('mount:metadata'));self.assertIn('mount:cache',ev)
        finally:f.close()

    def test_10_finish_resumes_from_reset_consumed(self):
        # Crash after the format, before complete: finish must not format again and must finish.
        f=Fixture()
        try:
            self.assertEqual(f.run('fresh').returncode,0)
            (f.root/'cache/a9-owner-install/phase').write_text('reset-consumed\n')
            self.assertEqual(sp.run(['twrp','format','data'],env=f.env).returncode,0)
            (f.root/'tools/owner.sh').write_text(f.owner_text)
            result=f.owner_run('finish');self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            ev=f.events();self.assertEqual(ev.count('format'),1);self.assertEqual(ev.count('select:'+str(int(f.target=='b'))),1)
            self.assertEqual((f.root/'cache/a9-owner-install/phase').read_text(),'complete\n')
            self.assertEqual((f.root/'cache/a9-owner-installed/slot').read_text(),f.target+'\n')
            self.assertNotEqual(f.owner_run('finish').returncode,0)
        finally:f.close()
        # Reset-consumed but the format did not happen (old metadata key still there): refuse, no format.
        f=Fixture()
        try:
            self.assertEqual(f.run('fresh').returncode,0)
            (f.root/'cache/a9-owner-install/phase').write_text('reset-consumed\n')
            result=f.owner_run('finish');self.assertNotEqual(result.returncode,0)
            self.assertNotIn('format',f.events());self.assertFalse(any(e.startswith('select:') for e in f.events()))
        finally:f.close()

    def test_12_resume_after_format_deleted_sdcard_backup(self):
        # Real format deletes /sdcard/A9-Owner (backup + BACKUP-EXPORTED): resume proves the session from Cache.
        f=Fixture()
        try:
            self.assertEqual(f.run('fresh').returncode,0)
            f.reload();f.state['wipe_sdcard']=True;f.save()
            (f.root/'cache/a9-owner-install/phase').write_text('reset-consumed\n')
            self.assertEqual(sp.run(['twrp','format','data'],env=f.env).returncode,0)
            self.assertFalse((f.owner/'backup').exists());self.assertFalse((f.owner/'BACKUP-EXPORTED').exists())
            result=f.owner_run('finish');self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            ev=f.events();self.assertEqual(ev.count('format'),1);self.assertEqual((f.root/'cache/a9-owner-install/phase').read_text(),'complete\n')
        finally:f.close()
        # Inconsistent session (target image changed, or record missing) is refused without formatting.
        for damage in ('image','record'):
            f=Fixture()
            try:
                self.assertEqual(f.run('fresh').returncode,0)
                s=f.root/'cache/a9-owner-install';s.joinpath('phase').write_text('reset-consumed\n')
                if damage=='image':(f.root/'by-name'/f'boot_{f.target}').write_bytes(b'X'*4096)
                else:(s/'backup-id').unlink()
                result=f.owner_run('finish');self.assertNotEqual(result.returncode,0)
                self.assertNotIn('format',f.events());self.assertFalse(any(e.startswith('select:') for e in f.events()))
            finally:f.close()

    def test_13_resume_with_bootable_source_reblocks_it(self):
        f=Fixture()
        try:
            self.assertEqual(f.run('fresh').returncode,0)
            (f.root/'cache/a9-owner-install/phase').write_text('reset-consumed\n')
            self.assertEqual(sp.run(['twrp','format','data'],env=f.env).returncode,0)
            sn=str(int(f.source=='b'));f.reload();f.state['bootable'][sn]=True;f.save()
            result=f.owner_run('finish');self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            ev=f.events();self.assertLess(ev.index('block:'+sn),ev.index('select:'+str(int(f.target=='b'))))
            f.reload();self.assertFalse(f.state['bootable'][sn])
        finally:f.close()
        # Failed target image check: refuse and do NOT block the source.
        f=Fixture()
        try:
            self.assertEqual(f.run('fresh').returncode,0)
            (f.root/'cache/a9-owner-install/phase').write_text('reset-consumed\n')
            sn=str(int(f.source=='b'));f.reload();f.state['bootable'][sn]=True;f.save()
            (f.root/'by-name'/f'boot_{f.target}').write_bytes(b'X'*4096)
            before=f.events().count('block:'+sn)
            self.assertNotEqual(f.owner_run('finish').returncode,0)
            f.reload();self.assertTrue(f.state['bootable'][sn]);self.assertEqual(f.events().count('block:'+sn),before)
        finally:f.close()

    def test_11_selection_with_stale_successful_flag(self):
        # r231: the HAL kept successful=1 on the target. Selection still completes (bootable proved).
        f=Fixture()
        try:
            self.assertEqual(f.run('fresh').returncode,0)
            f.reload();f.state['sticky_marked']=True;f.state['marked']['1' if f.target=='b' else '0']=True;f.save()
            result=f.owner_run('finish');self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertIn('still marked successful',result.stderr)
            f.reload();self.assertEqual(f.state['active'],int(f.target=='b'));self.assertTrue(f.state['bootable'][str(int(f.target=='b'))])
        finally:f.close()
        # Normal HAL: unbootable then active leaves the target not marked successful.
        f=Fixture()
        try:
            f.reload();f.state['marked']={'0':False,'1':False};f.save()
            self.assertEqual(f.run('fresh').returncode,0)
            self.assertEqual(f.owner_run('finish').returncode,0)
        finally:f.close()


def make_public(f):
    """Turn a Fixture into a public-ZIP install: no vbmeta in the ZIP, a real AVB vbmeta on the phone,
    no computer backup, no request file."""
    r=f.root
    for s in ('a','b'):
        v=bytearray(os.urandom(65536));v[:4]=b'AVB0';struct.pack_into('>II',v,4,1,0);struct.pack_into('>I',v,120,0)
        (r/'by-name'/f'vbmeta_{s}').write_bytes(bytes(v))
    shutil.rmtree(f.owner);(r/'tools/public').write_text('1\n');(r/'tools/extra.tsv').write_text('')
    with zipfile.ZipFile(f.zip,'w') as z:
        for n in pkg.BASE:z.writestr('images/'+n,(r/'images'/n).read_bytes())
    (r/'sdcard/A9-Install').mkdir()
    return r/'sdcard/A9-Install'


class PublicInstallTests(unittest.TestCase):
    def run_public(self,f):
        return sp.run([*SHELL,str(f.root/'tools/install.sh'),str(f.zip),str(f.root/'tools')],env=f.env,text=True,capture_output=True,timeout=45)

    def test_1_package(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);images=root/'images';images.mkdir()
            for name in pkg.BASE:
                data=bytearray(12288)
                if name=='boot.img':
                    data[:8]=b'ANDROID!';struct.pack_into('<II',data,36,4096,2);struct.pack_into('<I',data,1648,4096)
                elif name=='dtbo.img':struct.pack_into('>8I',data,0,0xd7b7ab1e,4096,32,32,1,32,4096,0)
                else:data[1080:1082]=b'\x53\xef'
                (images/name).write_bytes(data)
            elf=bytearray(120);elf[:6]=b'\x7fELF\x02\x01';struct.pack_into('<H',elf,18,183);struct.pack_into('<Q',elf,32,64);struct.pack_into('<HH',elf,54,56,1)
            helper=root/'helper';helper.write_bytes(elf)
            info=version({n:dict(sha256=pkg.digest(images/n),size=(images/n).stat().st_size) for n in pkg.BASE})
            out=root/'public.zip';pkg.build(images,helper,out,'a'*64,release_info=info,operation='fresh',public=True)
            with zipfile.ZipFile(out) as z:
                names=z.namelist();self.assertIn('installer/public',names);self.assertNotIn('images/vbmeta.img',names)
                self.assertEqual(z.read('installer/extra.tsv'),b'');self.assertTrue(all(z.getinfo('images/'+n).compress_type==zipfile.ZIP_DEFLATED for n in pkg.BASE))
                self.assertEqual(z.read('installer/operation'),b'fresh\n')
            (images/'vbmeta.img').write_bytes(b'x'*512)
            with self.assertRaisesRegex(ValueError,'vbmeta'):pkg.build(images,helper,root/'b.zip','a'*64,release_info=info,operation='fresh',public=True)
            (images/'vbmeta.img').unlink()
            with self.assertRaises(ValueError):pkg.build(images,helper,root/'c.zip','a'*64,release_info=info,operation='update',against=info,public=True)

    def test_2_refusals_leave_phone_untouched(self):
        for case in ('no-confirm','wrong-confirm','vbmeta-not-avb','battery'):
            with self.subTest(case=case):
                f=Fixture()
                try:
                    inst=make_public(f)
                    if case!='no-confirm':(inst/'confirm').write_text('yes\n' if case=='wrong-confirm' else 'I-HAVE-A-BACKUP\n')
                    if case=='vbmeta-not-avb':(f.root/'by-name'/f'vbmeta_{f.source}').write_bytes(b'v'*65536)
                    if case=='battery':(f.root/'battery').write_text('20\n')
                    r=self.run_public(f);self.assertNotEqual(r.returncode,0,r.stdout+r.stderr);self.assertEqual(f.events(),[])
                    self.assertFalse((f.root/'cache/a9-owner-install').exists())
                finally:f.close()

    def test_3_install_finish_both_directions(self):
        for source in ('a','b'):
            f=Fixture(source)
            try:
                inst=make_public(f);(inst/'confirm').write_text('I-HAVE-A-BACKUP\n')
                own=(f.root/'by-name'/f'vbmeta_{source}').read_bytes()
                r=self.run_public(f);self.assertEqual(r.returncode,0,r.stdout+r.stderr)
                self.assertIn('/sdcard/A9-Install/owner.sh finish'.replace('/sdcard',str(f.root/'sdcard')),r.stdout)
                self.assertNotIn('format',f.events())
                got=(f.root/'by-name'/f'vbmeta_{f.target}').read_bytes()
                self.assertEqual(struct.unpack_from('>I',got,120)[0],3);self.assertEqual(got[:120]+got[124:],own[:120]+own[124:])
                self.assertEqual((f.root/'by-name'/f'vbmeta_{source}').read_bytes(),own)  # source slot untouched
                for n in ('owner.sh','common.sh','a9-owner-lp'):self.assertTrue((inst/n).exists(),n)
                self.assertEqual((f.root/'cache/a9-owner-install/backup-id').read_text().strip(),hashlib.sha256(b'I-HAVE-A-BACKUP').hexdigest())
                self.assertEqual((f.root/'cache/a9-owner-install/phase').read_text(),'awaiting-format\n')
                fin=lambda:sp.run([*SHELL,str(inst/'owner.sh'),'finish'],env=f.env,text=True,capture_output=True,timeout=45)
                r=fin();self.assertEqual(r.returncode,0,r.stdout+r.stderr)
                ev=f.events();self.assertEqual(ev.count('format'),1);self.assertLess(ev.index('format'),ev.index('select:'+str(int(f.target=='b'))))
                self.assertEqual((f.root/'cache/a9-owner-install/phase').read_text(),'complete\n')
                self.assertNotEqual(fin().returncode,0)   # never formats twice
                self.assertEqual(f.events().count('format'),1)
                self.assertNotEqual(self.run_public(f).returncode,0)   # confirm was consumed with /sdcard? here: still needs a fresh confirm run
            finally:f.close()

    def test_4_finish_refuses_without_confirm(self):
        f=Fixture()
        try:
            inst=make_public(f);(inst/'confirm').write_text('I-HAVE-A-BACKUP\n')
            self.assertEqual(self.run_public(f).returncode,0);(inst/'confirm').unlink()
            r=sp.run([*SHELL,str(inst/'owner.sh'),'finish'],env=f.env,text=True,capture_output=True,timeout=45)
            self.assertNotEqual(r.returncode,0);self.assertNotIn('format',f.events())
        finally:f.close()


if __name__=='__main__':unittest.main(verbosity=2)
