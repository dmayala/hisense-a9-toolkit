#!/usr/bin/env python3
"""Collect explicit LOS vendor providers, preserving signed Gatekeeper APEX bytes."""
import hashlib
from pathlib import Path
import re
import shutil
import subprocess as sp
import tempfile
import zipfile
import xml.etree.ElementTree as ET

KM='android.hardware.security.keymint-service.nonsecure'
GK='com.android.hardware.gatekeeper.nonsecure'


def needed(path):
    data=path.read_bytes()
    if data[:5] != b'\x7fELF\x02' or int.from_bytes(data[18:20],'little') != 183:
        raise ValueError('provider dependency must be ELF64 AArch64: '+str(path))
    r=sp.run(['readelf','-dW',str(path)],check=True,capture_output=True,text=True)
    return re.findall(r'\(NEEDED\).*?\[([^\]]+)\]',r.stdout)


def close_dependencies(roots, resolve, inspect=None):
    """resolve(name, requester) returns (path, origin), or (None, LLNDK)."""
    inspect=inspect or needed
    queue=list(roots); seen=set(); records=[]
    while queue:
        path=queue.pop()
        if str(path) in seen: continue
        seen.add(str(path))
        for name in inspect(path):
            if not re.fullmatch(r'[A-Za-z0-9_.+\-]+\.so',name):
                raise ValueError('unsafe DT_NEEDED name: '+name)
            dep,origin=resolve(name,path)
            if dep is None and origin!='LLNDK': raise ValueError('unresolved dependency: '+name)
            records.append({'requester':str(path),'needed':name,'origin':origin})
            if dep is not None: queue.append(dep)
    return records


def collect(product, base, files, read, no_gatekeeper=False):
    product=product.resolve(); vendor=product/'vendor'
    changes={}; labels={}; roots=[]; proof={}
    # Do not silently infer exported system libraries from arbitrary system DSOs.
    llndk_path=product/'system/etc/llndk.libraries.txt'
    llndk={l.strip() for l in llndk_path.read_text().splitlines() if l.strip() and not l.startswith('#')}
    built_policy=(vendor/'etc/selinux/vendor_sepolicy.cil').read_text()
    built_fc=(vendor/'etc/selinux/vendor_file_contexts').read_text()
    old_policy=read(base,'etc/selinux/vendor_sepolicy.cil').decode()
    for typ in ['hal_keymint_default_exec']+([] if no_gatekeeper else ['hal_gatekeeper_default_exec']):
        for policy in (built_policy,old_policy):
            if not re.search(r'\(type '+typ+r'\)',policy): raise ValueError('missing exec type '+typ)
    def add(rel, path, label, executable=False):
        if path.is_symlink() or not path.is_file(): raise ValueError('regular installed output required: '+str(path))
        changes[rel]=path.read_bytes()
        labels[rel]={'label':label,'mode':'755' if executable else '644','uid':'0','gid':'0'}
    key=vendor/'bin/hw'/KM
    add('bin/hw/'+KM,key,'u:object_r:hal_keymint_default_exec:s0',True); roots.append(key)
    rc=vendor/'etc/init'/(KM+'.rc')
    if '/vendor/bin/hw/'+KM not in rc.read_text(): raise ValueError('unexpected KeyMint RC path')
    add('etc/init/'+rc.name,rc,'u:object_r:vendor_configs_file:s0')
    # Use generated installed fragments and replace the round-4 loose combined
    # fragment. Gatekeeper's VINTF and init stay inside its unchanged signed APEX.
    for name in ('android.hardware.security.keymint-service.xml',
                 'android.hardware.security.sharedsecret-service.xml',
                 'android.hardware.security.secureclock-service.xml'):
        matches=list((vendor/'etc/vintf').rglob(name))
        if len(matches)!=1: raise ValueError('one installed fragment required: '+name)
        ET.parse(matches[0])
        add('etc/vintf/manifest/'+name,matches[0],'u:object_r:vendor_configs_file:s0')
    with tempfile.TemporaryDirectory(prefix='aram-providers-',dir='/tmp') as td:
        td=Path(td); apexroot=None
        if not no_gatekeeper:
            apex=vendor/'apex'/(GK+'.apex')
            add('apex/'+apex.name,apex,'u:object_r:vendor_apex_file:s0')
            payload=td/'payload.img'; apexroot=td/'apex'; apexroot.mkdir()
            with zipfile.ZipFile(apex) as z:
                info=z.getinfo('apex_payload.img')
                if info.file_size>256*1024**2: raise ValueError('unexpectedly large Gatekeeper APEX')
                with z.open(info) as src,payload.open('wb') as dst: shutil.copyfileobj(src,dst)
            # rdump creates regular host scratch; installed APEX keeps original
            # xattrs, manifest, certificates, payload and signature byte-for-byte.
            sp.run(['debugfs','-R','rdump / '+str(apexroot),str(payload)],check=True,capture_output=True)
            exe=apexroot/'bin/hw/android.hardware.gatekeeper-service.nonsecure'
            label=td/'exec.label'
            sp.run(['debugfs','-R','ea_get -f '+str(label)+' /bin/hw/'+exe.name+' security.selinux',str(payload)],check=True,capture_output=True)
            if label.read_bytes().rstrip(b'\0')!=b'u:object_r:hal_gatekeeper_default_exec:s0':
                raise ValueError('incorrect Gatekeeper APEX exec label')
            for expected in ('etc/android.hardware.gatekeeper-service.nonsecure.rc',
                             'etc/vintf/android.hardware.gatekeeper-service.nonsecure.xml',
                             'etc/vintf/android.hardware.security.sharedsecret-gatekeeper.xml'):
                if not (apexroot/expected).is_file(): raise ValueError('missing APEX file '+expected)
            roots.append(exe)
        def resolve(name,requester):
            if apexroot is not None and requester.is_relative_to(apexroot):
                p=apexroot/'lib64'/name
                if p.is_file(): return p,'Gatekeeper APEX'
            # Only LLNDK can cross the vendor/system boundary. These exports are
            # checked by name; actual generated namespace/symbol ABI is later.
            if name in llndk: return None,'LLNDK'
            rel='lib64/'+name
            if (vendor/rel).is_file():
                p=vendor/rel
                if rel not in changes: add(rel,p,'u:object_r:vendor_file:s0')
                return p,'injected vendor'
            if rel in files:
                p=td/name
                if not p.exists(): p.write_bytes(read(base,rel))
                return p,'retained vendor'
            raise ValueError('unresolved non-LLNDK dependency: '+name)
        proof['dependencies']=close_dependencies(roots,resolve)
    # Exact labels from the module file_contexts, verified against both policies.
    # The generic built vendor contexts can omit the .nonsecure suffix; append
    # the exact service rule instead of relabeling the entire legacy vendor.
    rows=[]
    for rel,meta in labels.items():
        rows.append('/vendor/'+re.escape(rel)+' '+meta['label'])
    fc=read(base,'etc/selinux/vendor_file_contexts').decode()
    changes['etc/selinux/vendor_file_contexts']=(fc.rstrip()+'\n# LOS24 injected provider paths\n'+'\n'.join(rows)+'\n').encode()
    proof.update({'product':str(product),'gatekeeper':not no_gatekeeper,
                  'built_policy_sha256':hashlib.sha256(built_policy.encode()).hexdigest(),
                  'built_contexts_sha256':hashlib.sha256(built_fc.encode()).hexdigest(),
                  'llndk_sha256':hashlib.sha256(llndk_path.read_bytes()).hexdigest(),
                  'inputs':{p:hashlib.sha256(v).hexdigest() for p,v in changes.items()}})
    return changes,labels,proof
