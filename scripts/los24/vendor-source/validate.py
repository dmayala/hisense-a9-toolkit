#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""COORDINATOR ONLY: label, init, VINTF and static linker checks; no device IO."""
import argparse
import base64
import ctypes
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
sys.dont_write_bytecode=True
import assemble
import inventory


def labels(manifest,contexts,library):
    """Use libselinux's real regex/mode lookup, not a Python approximation.

    API constants come from upstream libselinux/include/selinux/label.h:
    SELABEL_CTX_FILE=0, SELABEL_OPT_PATH=3. Compare the full raw context, not
    just its type. The fresh image readback separately verifies raw xattrs.
    """
    class Option(ctypes.Structure):
        _fields_=[('type',ctypes.c_int),('value',ctypes.c_char_p)]
    lib=ctypes.CDLL(str(library),use_errno=True)
    lib.selabel_open.argtypes=[ctypes.c_uint,ctypes.POINTER(Option),ctypes.c_uint]
    lib.selabel_open.restype=ctypes.c_void_p
    lib.selabel_lookup_raw.argtypes=[ctypes.c_void_p,ctypes.POINTER(ctypes.c_char_p),ctypes.c_char_p,ctypes.c_int]
    lib.selabel_lookup_raw.restype=ctypes.c_int
    lib.selabel_close.argtypes=[ctypes.c_void_p];lib.freecon.argtypes=[ctypes.c_void_p]
    option=Option(3,str(contexts).encode());handle=lib.selabel_open(0,ctypes.pointer(option),1)
    if not handle:raise ValueError('libselinux refused file_contexts')
    errors=[]
    try:
        for name,row in manifest['files'].items():
            expected=base64.b64decode(row['xattrs'].get('security.selinux',''),validate=True).rstrip(b'\0')
            result=ctypes.c_char_p();path=('/vendor/'+name).rstrip('/')
            mode={'file':stat.S_IFREG,'directory':stat.S_IFDIR,'symlink':stat.S_IFLNK}[row['kind']]|int(row['mode'],8)
            rc=lib.selabel_lookup_raw(handle,ctypes.byref(result),path.encode(),mode)
            if rc!=0:errors.append({'path':path,'reason':'no file_contexts match'})
            elif not expected or result.value!=expected:
                errors.append({'path':path,'reason':'full raw SELinux label differs from file_contexts'})
            if result:lib.freecon(ctypes.cast(result,ctypes.c_void_p))
    finally:lib.selabel_close(handle)
    return {'status':'FAIL' if errors else 'PASS','checked':len(manifest['files']),'errors':errors}


def run(command,log):
    with log.open('wb') as stream:
        result=subprocess.run(list(map(str,command)),stdout=stream,stderr=subprocess.STDOUT,
            env={k:v for k,v in os.environ.items() if k not in ('LD_PRELOAD','LD_LIBRARY_PATH','LD_AUDIT')})
    return {'status':'PASS' if result.returncode==0 else 'FAIL','exit_status':result.returncode,'log_sha256':inventory.sha(log)}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('manifest','assembly','system-root','file-contexts','libselinux','host-init-verifier',
                 'checkvintf','readelf','toolkit','kernel-release','kernel-config','out'):
        p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--report-only',action='store_true',help='informational offline checks; coordinator hardware qualification is binding')
    p.add_argument('--partition',action='append',default=[],help='system_ext|product|odm=PATH from the same clean platform build')
    p.add_argument('--property',action='append',default=[],help='explicit offline VINTF property KEY=VALUE; no device lookup')
    p.add_argument('--host-loader',type=Path,help='pinned glibc loader for Android Linux host tools on a NixOS host')
    p.add_argument('--host-library-dir',type=Path,help='qualified staged host library directory')
    args=p.parse_args();out=assemble.fresh(args.out,host=True)
    if bool(args.host_loader)!=bool(args.host_library_dir):p.error('host loader and library directory must be supplied together')
    prefix=[args.host_loader,'--inhibit-cache','--library-path',args.host_library_dir] if args.host_loader else []
    manifest=assemble.load(args.manifest);receipt=assemble.load(args.assembly/'assembly.json')
    identity=hashlib.sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest()
    if receipt['status']!='PASS' or receipt['manifest_sha256']!=identity:
        p.error('assembly does not bind this exact producer/metadata manifest')
    local=assemble.load(args.assembly/'local-workspace.json')
    if local['manifest_sha256']!=identity or local['assembly_output']!=str(args.assembly.resolve()):
        p.error('local staging ownership does not bind this assembly')
    if receipt['source_tree']!=local['source_tree'] or receipt['local_workspace']!=local['workspace']:
        p.error('local staging receipt differs')
    image=args.assembly/'vendor.img';vendor=Path(receipt['source_tree'])
    if vendor.resolve()!=Path(local['workspace']).resolve()/'source-tree' or not vendor.is_dir():
        p.error('retained local populate tree required for native validation')
    if inventory.sha(image)!=receipt['image_sha256']:p.error('fresh image changed')
    if assemble.load(args.assembly/'readback-comparison.json')['status']!='PASS':
        p.error('fresh image metadata/content readback required')
    actual={'':{'kind':'directory'}}
    for path in vendor.rglob('*'):
        name=path.relative_to(vendor).as_posix()
        if path.is_symlink():actual[name]={'kind':'symlink','target':str(path.readlink())}
        elif path.is_dir():actual[name]={'kind':'directory'}
        elif path.is_file():actual[name]={'kind':'file','sha256':inventory.sha(path)}
        else:p.error('unsupported staged object')
    wanted={name:{key:row[key] for key in ('kind','sha256','target') if key in row}
        for name,row in manifest['files'].items()}
    if actual!=wanted:p.error('staged check inputs changed since image assembly')
    partitions={'system':args.system_root,'vendor':vendor}
    for selected in args.partition:
        name,sep,value=selected.partition('=')
        if not sep or name not in ('system_ext','product','odm') or name in partitions:p.error('invalid/duplicate partition binding')
        partitions[name]=Path(value)
    if any(not path.is_dir() for path in partitions.values()):p.error('all selected native partition roots must exist')
    # A new plain-text filename avoids libselinux silently preferring a stale
    # neighboring .bin cache. All regex selection is still done by libselinux.
    context_data=args.file_contexts.read_bytes()
    if b'\0' in context_data:p.error('combined plain-text source file_contexts required')
    context_data.decode('utf-8')
    contexts=out/'file_contexts';contexts.write_bytes(context_data)
    report={'file_contexts':labels(manifest,contexts,args.libselinux)}
    command=[*prefix,args.host_init_verifier]
    for name,root in partitions.items():command.append('--out_'+name+'='+str(root))
    for name,root in partitions.items():
        for contexts in sorted((root/'etc/selinux').glob('*property_contexts')):
            command.append('--property_contexts='+str(contexts))
        if (root/'etc/passwd').is_file():command.extend(['-p',root/'etc/passwd'])
    report['init']=run(command,out/'init.private.log')
    command=[*prefix,args.checkvintf,'--check-compat','--kernel',str(args.kernel_release)+':'+str(args.kernel_config)]
    for name,root in partitions.items():command.extend(['--dirmap','/'+name+':'+str(root)])
    for value in args.property:
        if '=' not in value or '\n' in value or '\0' in value:p.error('invalid offline VINTF property')
        command.extend(['--property',value])
    report['VINTF']=run(command,out/'vintf.private.log')
    checker=args.toolkit/'scripts/mainline/android/check-hal-needed.py'
    report['static_linker']=run([sys.executable,'-B',checker,'--system-root',args.system_root,
        '--vendor-root',vendor,'--readelf',args.readelf,'--out',out/'linker'],out/'linker.private.log')
    report.update(status='REPORT_ONLY' if args.report_only else ('PASS' if all(row['status']=='PASS' for row in report.values()) else 'FAIL'),
        image_sha256=receipt['image_sha256'],hardware_tested=False,
        qualification='offline full label lookup, Android init parser, platform/vendor/kernel VINTF and existing static NEEDED check; not symbol-version/dlopen/TA/runtime qualification',
        tools={str(path):inventory.sha(path) for path in (args.libselinux,args.host_init_verifier,args.checkvintf,args.readelf,checker)},
        file_contexts_sha256=inventory.sha(args.file_contexts))
    if args.host_loader:report['host_loader']={'path':str(args.host_loader),'sha256':inventory.sha(args.host_loader),
        'native_library_directory':str(args.host_library_dir)}
    inventory.save(out/'validation.json',report)
    print('Vendor offline validation '+report['status']+'; hardware qualification remains separate.')
    return 0 if args.report_only or report['status']=='PASS' else 1


if __name__=='__main__':sys.exit(main())
