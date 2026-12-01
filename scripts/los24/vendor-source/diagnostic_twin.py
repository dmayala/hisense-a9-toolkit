#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Coordinator-only diagnostic clone; never changes or qualifies the release image."""
import argparse
import base64
import os
from pathlib import Path
import shutil
import stat
import sys
sys.dont_write_bytecode=True
import assemble
import inventory

HERE=Path(__file__).resolve().parent
RC='etc/init/init.rc1m-boot-diagnostic.rc'
SCRIPT='bin/rc1m-boot-capture.sh'
RUNTIME={'bin/a9ml-adbd',*assemble.load(HERE.parents[1]/'mainline/boot-control/early-adbd.json')}
ALLOWED=RUNTIME|{RC,SCRIPT,'lib64/a9ml-adbd'}


def inputs(config):
    if config.get('schema')!=1 or set(config['files'])!=ALLOWED:raise ValueError('exact diagnostic additions required')
    rows={}
    for name,row in config['files'].items():
        inventory.safe(name)
        if row['kind']=='file':
            source=Path(row['source'])
            if not inventory.SAFE.fullmatch(str(source)):raise ValueError('diagnostic source path contains command syntax')
            if source.is_symlink() or not source.is_file() or inventory.sha(source)!=row['sha256']:
                raise ValueError('diagnostic payload changed: '+name)
            if source.stat().st_size!=row['size']:raise ValueError('diagnostic payload size differs')
        elif name!='lib64/a9ml-adbd' or row['kind']!='directory':raise ValueError('unexpected diagnostic inode')
        rows[name]={k:v for k,v in row.items() if k!='source'}
    for name,source in ((RC,HERE/'diagnostic/init.rc'),(SCRIPT,HERE/'diagnostic/capture.sh')):
        if inventory.sha(source)!=rows[name]['sha256']:raise ValueError('diagnostic source differs from frozen toolkit')
    return rows


def compare(base,actual,added):
    expected=assemble.logical(base);expected.update(assemble.logical(added))
    return assemble.compare(expected,assemble.logical(actual),{})


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('release-result','diagnostic-inputs','out','debugfs','e2fsck'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--check',action='store_true')
    a=p.parse_args();os.umask(0o077)
    if not inventory.SAFE.fullmatch(str(a.out.resolve())):raise ValueError('diagnostic output path contains command syntax')
    cfg=assemble.load(a.diagnostic_inputs);extra=inputs(cfg)
    release=a.release_result.parent;result=assemble.load(a.release_result)
    image=release/'vendor-src.img';manifest=assemble.load(release/'plan/manifest.json')
    readback=assemble.load(release/'image/readback-inventory.json')
    if (result['status']!='PASS' or manifest['status']!='PASS' or result['unexplained_rows']!=0
            or result['vendor_src_sha256']!=inventory.sha(image)
            or readback['image_sha256']!=result['vendor_src_sha256']):raise ValueError('completed release image/result/readback differs')
    if assemble.logical(manifest['files'])!=assemble.logical(readback['files']):raise ValueError('release readback differs from plan')
    if set(extra)&set(manifest['files']):raise ValueError('diagnostic addition overlaps release')
    for tool in (a.debugfs,a.e2fsck):
        if inventory.sha(tool)!=cfg['tools'][tool.name]:raise ValueError('diagnostic tool changed')
    if a.out.exists():raise ValueError('fresh diagnostic output required')
    if a.check:
        print('Diagnostic twin read-only intake PASS: '+str(len(extra))+' additions; release bytes/metadata retained; no image built');return
    a.out.mkdir(parents=True);target=a.out/'vendor-diagnostic.img';shutil.copyfile(image,target)
    attrs=a.out/'attributes';attrs.mkdir();commands=[]
    for i,(name,row) in enumerate(sorted(extra.items(),key=lambda item:(item[0].count('/'),item[0]))):
        if row['kind']=='directory':commands.append('mkdir /'+name)
        else:commands.append('write '+cfg['files'][name]['source']+' /'+name)
        mode=(stat.S_IFDIR if row['kind']=='directory' else stat.S_IFREG)|int(row['mode'],8)
        commands.extend([f'sif /{name} mode 0{mode:o}',f'sif /{name} uid {row["uid"]}',f'sif /{name} gid {row["gid"]}'])
        for j,(key,value) in enumerate(row['xattrs'].items()):
            if key not in ('security.selinux','security.capability'):raise ValueError('unexpected diagnostic xattr')
            path=attrs/(str(i)+'-'+str(j));path.write_bytes(base64.b64decode(value,validate=True))
            commands.append(f'ea_set -f {path} /{name} {key}')
        for key in ('atime','mtime','ctime','crtime'):
            commands.extend([f'sif /{name} {key} @{manifest["filesystem"]["epoch"]}',f'sif /{name} {key}_extra 0'])
    batch=a.out/'inject.debugfs';batch.write_text('\n'.join(commands)+'\n')
    inventory.run([a.debugfs,'-w','-f',batch,target],a.out/'inject.private.log')
    inventory.run([a.e2fsck,'-fn',target],a.out/'fsck.private.log')
    actual=inventory.inventory(target,a.out/'readback',a.debugfs)
    delta=compare(manifest['files'],actual['files'],extra)
    inventory.save(a.out/'logical-delta.json',delta)
    if delta['status']!='PASS':raise ValueError('diagnostic clone altered a release file or undeclared inode')
    if inventory.sha(image)!=result['vendor_src_sha256']:raise ValueError('release image changed during cloning')
    inventory.save(a.out/'result.json',{'status':'PASS','diagnostic_only':True,'publishable':False,'hardware_tested':False,
        'release_image':str(image),'release_sha256':result['vendor_src_sha256'],
        'release_files_unchanged':len(manifest['files']),'diagnostic_sha256':inventory.sha(target),
        'diagnostic_inputs_sha256':inventory.sha(a.diagnostic_inputs),'additions':sorted(extra),
        'retained_vendor_dependency_origin':cfg['origin'],'authentication':'release properties unchanged; existing user-authorized data key required',
        'logs':'/data/vendor/rc1m-boot-diagnostic/<boot-id>; runtime success not yet observed'})
    print('Diagnostic vendor clone PASS; release image untouched. Hardware test pending.')

if __name__=='__main__':main()
