#!/usr/bin/env python3
"""Coordinator-only offline R131 delta; no phone or /share/build publication.

Idempotent inside an owned per-commit output. Build the gate, apply source
transforms, zero unallocated ext4 blocks, verify metadata/manifests + scan.
"""
from pathlib import Path
import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess as sp
import sys
import tempfile

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[2]
ROOT=Path('/home/user/A9-build/los24-rc1/byakuya')
BOOT=Path('/share/build/los24-r131/boot-r131.img')
VENDOR=Path('/share/build/los24-r131/vendor-r131.img')
BOOT_PIN='b333a7e430cb0c81b211e4388e2c1f33b5bc3dd18a518898c4ace1e7ab70240c'
VENDOR_PIN='0a2d744562d5a9c78e0f5f5543abfa43a97cbeaeeebee9a30258c7e1170ad7dd'
NDK=Path('/nix/store/f2n16g0sj97brhnfvj6wavpgv0qix94b-android-sdk-ndk-27.0.12077973/libexec/android-sdk/ndk/27.0.12077973/toolchains/llvm/prebuilt/linux-x86_64/bin')
QEMU='/nix/store/abpmwxx8hzfv201mjri0bxmg4jsf4gw9-qemu-10.1.0/bin/qemu-aarch64'
sys.dont_write_bytecode=True


def sha(p):
    with Path(p).open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()


def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


def run(args,log,**kwargs):
    with log.open('ab') as f: sp.run(list(map(str,args)),stdout=f,stderr=sp.STDOUT,check=True,**kwargs)


def save(path,data): path.write_text(json.dumps(data,indent=2)+'\n')


def zero_free_blocks(image,log):
    """Do not distribute removed donor bytes in unallocated ext4 data blocks.

    dumpe2fs reports the actual allocation bitmaps. Parse per-group free ranges
    and require an exact free-block count before writing ONLY these ranges.
    No partition or input image is ever opened for writing.
    """
    text=sp.check_output(['dumpe2fs',str(image)],stderr=sp.DEVNULL,text=True)
    size=int(re.search(r'^Block size:\s+(\d+)',text,re.M)[1])
    count=int(re.search(r'^Block count:\s+(\d+)',text,re.M)[1])
    free=int(re.search(r'^Free blocks:\s+(\d+)',text,re.M)[1])
    ranges=[]; ingroup=False
    for line in text.splitlines():
        if line.startswith('Group '): ingroup=True
        if not ingroup or not re.match(r'^\s+Free blocks:',line): continue
        for item in line.split(':',1)[1].strip().split(','):
            if not item.strip():continue
            ends=list(map(int,item.strip().split('-')))
            begin,end=ends[0],ends[-1]
            if not 0<=begin<=end<count:raise ValueError('invalid free-block range')
            ranges.append((begin,end))
    ranges.sort()
    if sum(b-a+1 for a,b in ranges)!=free or any(a<=prev_b for (_,prev_b),(a,_) in zip(ranges,ranges[1:])):
        raise ValueError('free block enumeration mismatch')
    zeros=bytes(1024*1024)
    with image.open('r+b') as f:
        for a,b in ranges:
            f.seek(a*size); left=(b-a+1)*size
            while left:
                n=min(left,len(zeros));f.write(zeros[:n]);left-=n
    save(log,dict(free_blocks_zeroed=free,block_size=size,bytes=free*size,range_count=len(ranges)))


def owned_output(root, expected):
    """Reuse an interrupted build's matching owner; persistent lock files are
    not evidence of a live lock. The coordinator wrapper holds flock while
    this function runs, and never deletes a lock file or another owner's work.
    """
    root.mkdir(parents=True,exist_ok=True)
    owner=root/'owner.json'
    if owner.exists():
        if json.loads(owner.read_text())!=expected:raise ValueError('output ownership mismatch')
    elif any(root.iterdir()):raise ValueError('unowned nonempty output')
    else:save(owner,expected)
    return root


def new_attempt(root):
    # Do not rdump into, or patch, an earlier partial output. Retain its logs
    # and use fresh owned paths on every retry. No recursive deletion needed.
    attempts=root/'attempts';attempts.mkdir(exist_ok=True)
    return Path(tempfile.mkdtemp(prefix='attempt-',dir=attempts))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--commit',required=True)
    ap.add_argument('--system',type=Path,required=True,help='exact paired SYSTEM; policy compile + selected-form scan')
    a=ap.parse_args();os.umask(0o077)
    commit=sp.check_output(['git','-C',str(REPO),'rev-parse','HEAD'],text=True).strip()
    if commit!=a.commit or sp.check_output(['git','-C',str(REPO),'status','--porcelain','--untracked-files=no'],text=True).strip():
        raise ValueError('frozen clean source commit required')
    if sha(BOOT)!=BOOT_PIN or sha(VENDOR)!=VENDOR_PIN:raise ValueError('R131 input pin mismatch')
    expected=dict(source_commit=commit,source_clone=str(REPO),boot_pin=BOOT_PIN,vendor_pin=VENDOR_PIN)
    root=owned_output(ROOT/('assembly-'+commit[:12]),expected)
    if (root/'result.json').exists():
        result=json.loads((root/'result.json').read_text())
        if all(sha(root/n)==h for n,h in result['outputs'].items()):
            print('RC1-A assembly already complete; hashes verified');return
        raise ValueError('completed output changed')
    if shutil.disk_usage(root).free<19*1024**3:raise ValueError('15 GiB floor + 4 GiB build budget')
    out=new_attempt(root)
    print('RC1-A attempt directory: '+str(out),flush=True)
    # All subprocesses are offline. No AOSP build, fetch, publish or device tool.
    run([sys.executable,HERE/'test_identity.py'],out/'host-tests.log')
    run([sys.executable,HERE/'android_smoke.py'],out/'android-shell-tests.log')
    gate=out/'a9-bt-identity'
    run([NDK/'aarch64-linux-android30-clang','-O2','-Wall','-Wextra','-Werror','-static',
         REPO/'scripts/mainline/bluetooth/a9-bt-identity.c','-o',gate],out/'gate-build.log')
    run([QEMU,gate,'--self-test'],out/'gate-selftest.log')
    mount_helper=out/'a9-owner-mount'
    run([NDK/'aarch64-linux-android30-clang','-O2','-Wall','-Wextra','-Werror','-static',
         HERE/'a9-owner-mount.c','-o',mount_helper],out/'mount-build.log')
    run([QEMU,mount_helper,'--self-test'],out/'mount-selftest.log')
    delta=load('rc1a_delta',HERE/'delta.py')
    clean_boot,boot_info=delta.boot_delta(BOOT.read_bytes())
    (out/'boot-rc1a.img').write_bytes(clean_boot);save(out/'boot-delta.json',boot_info)
    old=BOOT.read_bytes();page=4096;pos=page
    blobs=[]
    for field in (8,16,24,1632,1648):
        n=struct.unpack_from('<I',old,field)[0];blobs.append(old[pos:pos+n]);pos+=(n+page-1)//page*page
    (out/'recovery_dtbo.img').write_bytes(blobs[3])
    base_tree=out/'base-tree';base_tree.mkdir(exist_ok=True)
    run(['debugfs','-R','rdump / '+str(base_tree),VENDOR],out/'base-rdump.log')
    changes,removals=delta.vendor_delta(base_tree,gate.read_bytes(),mount_helper.read_bytes())
    # Parse the generated ordering/empty-value triggers with Android's parser.
    init_checks=out/'init-checks';init_checks.mkdir()
    for name in ('etc/init/init.a9-owner-inputs.rc','etc/init/android.hardware.sensors-service.a9.rc'):
        rc=init_checks/Path(name).name;rc.write_bytes(changes[name])
        run(['/share/build/los24/out/host/linux-x86/bin/host_init_verifier',rc],out/'init-parser.log')
    common=load('rc1a_common',REPO/'scripts/los24/make_a_ram.py')
    meta=load('rc1a_metadata',REPO/'scripts/mainline/android/refresh-integrated-vendor.py')
    meta.vendor_files_cache=set(meta.vendor_files(VENDOR))
    newdirs={'etc/a9-identity'}
    label='u:object_r:vendor_configs_file:s0'
    inp=out/'inputs';inp.mkdir(exist_ok=True)
    commands=[]
    dirlabel=inp/'directory.label';dirlabel.write_bytes(label.encode()+b'\0')
    for d in sorted(newdirs):
        commands += ['mkdir /'+d, 'sif /'+d+' mode 040755','sif /'+d+' uid 0','sif /'+d+' gid 0',f'ea_set -f {dirlabel} /{d} security.selinux']
    metadata={}
    for i,name in enumerate(sorted(changes)):
        exists=name in meta.vendor_files_cache
        ref=name if exists else ('bin/a9ml-wifi-session.sh' if name.startswith('bin/') else 'etc/fstab.hlte556n')
        info=meta.metadata(VENDOR,ref)
        if not exists:
            info.update(uid='0',gid='0',mode='0755' if name.startswith('bin/') else '0644',label='u:object_r:vendor_file:s0' if name.startswith('bin/') else label)
        metadata[name]=info
        content=inp/str(i);content.write_bytes(changes[name]);lab=inp/(str(i)+'.label');lab.write_bytes(info['label'].encode()+b'\0')
        if exists:commands.append('rm /'+name)
        commands += [f'write {content} /{name}',f'sif /{name} mode 0{0o100000|int(info["mode"],8):o}',f'sif /{name} uid {info["uid"]}',f'sif /{name} gid {info["gid"]}',f'ea_set -f {lab} /{name} security.selinux']
        for field in ('atime','mtime','ctime','crtime'): commands.append(f'sif /{name} {field} @{int(info[field],16)}')
    commands += ['rm /'+n for n in sorted(removals)]
    script=out/'apply.debugfs';script.write_text('\n'.join(commands)+'\n')
    candidate=out/'vendor-rc1a.img'
    run(['cp','--reflink=auto','--sparse=always',VENDOR,candidate],out/'copy.log')
    run(['debugfs','-w','-f',script,candidate],out/'apply.log')
    for name,data in changes.items():
        if common.read(candidate,name)!=data:raise ValueError('vendor changed-file readback')
        actual=meta.metadata(candidate,name)
        if any(actual[k]!=metadata[name][k] for k in ('mode','uid','gid','label')):raise ValueError('vendor metadata readback')
    for name in removals:
        if 'Inode:' in meta.debug(candidate,'stat /'+name):raise ValueError('vendor removal readback')
    policy=load('rc1a_boot_policy',REPO/'scripts/mainline/release/boot-policy.py')
    policy_inputs=policy.collect(lambda n:policy.image_read(a.system,n),lambda n:policy.image_read(candidate,n))
    # Check symbol/structural compatibility of the actual A17 + vendor delta.
    # Final release normalization/user neverallow validation belongs to RC-B.
    policy_out=out/'policy-check'
    policy.compile_policy(policy_inputs,policy_out,policy.TOOLS/'secilc')
    zero_free_blocks(candidate,out/'free-block-scrub.json')
    run(['e2fsck','-fn',candidate],out/'e2fsck.log')
    tree=out/'final-tree';tree.mkdir(exist_ok=True)
    run(['debugfs','-R','rdump / '+str(tree),candidate],out/'final-rdump.log')
    # Full path/content delta; labels/modes for changed/new files checked above.
    def inventory(root):
        result={}
        for p in root.rglob('*'):
            n=str(p.relative_to(root))
            result[n]=['link',os.readlink(p)] if p.is_symlink() else (['dir'] if p.is_dir() else ['file',sha(p)])
        return result
    before,after=inventory(base_tree),inventory(tree)
    observed_removed=set(before)-set(after)
    observed_changed={n for n in set(before)&set(after) if before[n]!=after[n]}
    observed_added=set(after)-set(before)
    if observed_removed!=removals or observed_changed!={n for n in changes if n in before} or observed_added!={n for n in changes if n not in before}|newdirs:
        raise ValueError('full vendor delta differs from declared files')
    man=json.loads((tree/'etc/a9-wifi/session/manifest.json').read_text())
    if not all(sha(tree/n)==h for n,h in man['files'].items()):raise ValueError('session manifest')
    for line in (tree/'etc/a9-wifi/session/tools/SHA256SUMS').read_text().splitlines():
        h,n=line.split()
        if sha(tree/'etc/a9-wifi/session/tools'/n)!=h:raise ValueError('tool manifest')
    # REL2 method; scan raw images AFTER free-space scrub and unpacked vendor.
    paths=[out/'boot-rc1a.img',candidate,tree]
    if a.system: paths.append(a.system)
    run([sys.executable,HERE/'scan_images.py','--denylist','/home/user/A9/local/release/denylist.txt',
         '--device-json','/home/user/A9/local/device.json','--output',out/'identifier-scan.json',*paths],out/'identifier-scan.log')
    run([REPO/'scripts/abl-check.sh',out/'boot-rc1a.img','boot','--dtbo',out/'recovery_dtbo.img','--json'],out/'abl-check.log')
    result=dict(**expected,outputs={str((out/n).relative_to(root)):sha(out/n) for n in ('boot-rc1a.img','vendor-rc1a.img','a9-bt-identity','a9-owner-mount','recovery_dtbo.img')},
        attempt_directory=str(out.relative_to(root)),
        changed=sorted(changes),removed=sorted(removals),added_directories=sorted(newdirs),boot_delta=boot_info,
        free_blocks_scrubbed=True,checks='seven host/Android groups + Android init parser + actual paired split-policy compile + gate AArch64 selftest + full delta/metadata/manifests + fsck + raw/unpacked selected identifier forms + ABL',
        hardware_tested=False,phone_access=False,published=False)
    (root/'SHA256SUMS').write_text(''.join(h+'  '+n+'\n' for n,h in result['outputs'].items()))
    pending=root/'result.pending.json';save(pending,result);pending.replace(root/'result.json')
    print('RC1-A offline assembly PASS; hardware qualification pending')


if __name__=='__main__': main()
