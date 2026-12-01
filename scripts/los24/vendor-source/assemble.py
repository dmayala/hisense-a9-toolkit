#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""COORDINATOR ONLY: construct vendor from typed producers, never an old image.

plan consumes comparison metadata, not extracted reference payloads. build has
no reference-image or reference-tree argument. Missing producers stop before
filesystem creation. Native validation is a separate mandatory host step.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
sys.dont_write_bytecode = True
import inventory
import modern_cas

KINDS={'los','kernel','owner','firmware','foss','project','repo'}
HERE=Path(__file__).resolve().parent
EMPTY=hashlib.sha256(b'').hexdigest()


def load(path): return json.loads(Path(path).read_text())
def save(path,value): inventory.save(Path(path),value)


def component_files():
    # Python imports may populate ignored caches after a successful preflight.
    # They are interpreter products, not published materializer source inputs.
    return (p for p in HERE.rglob('*') if p.is_file()
            and '__pycache__' not in p.relative_to(HERE).parts
            and p.suffix not in ('.pyc','.pyo'))


def source_identity():
    rows={p.relative_to(HERE).as_posix():inventory.sha(p) for p in component_files()}
    return hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest()


def contained(root,name):
    inventory.safe(name)
    root=Path(root).resolve();target=(root/name).resolve()
    if not target.is_relative_to(root): raise ValueError('producer path escapes its declared root')
    return target


def fresh(out,host=False):
    out=Path(out).resolve()
    if host and not out.is_relative_to('/share/build'): raise ValueError('NEW /share/build output required')
    if not inventory.SAFE.fullmatch(str(out)):raise ValueError('native scratch paths must not contain whitespace or command syntax')
    out.mkdir(parents=True,exist_ok=False)
    return out


def filesystem_type(path,mountinfo=None):
    path=Path(path).resolve();selected=None
    text=Path('/proc/self/mountinfo').read_text() if mountinfo is None else mountinfo
    for line in text.splitlines():
        left,separator,right=line.partition(' - ')
        if not separator:raise ValueError('invalid host mount inventory')
        fields=left.split()
        mount=Path(re.sub(r'\\([0-7]{3})',lambda m:chr(int(m[1],8)),fields[4]))
        if path.is_relative_to(mount) and (selected is None or len(mount.parts)>selected[0]):
            selected=(len(mount.parts),right.split()[0])
    if selected is None:raise ValueError('cannot identify local staging filesystem')
    return selected[1]


def local_workspace(manifest,out):
    default=Path.home()/'.cache/a9-owner-work'
    root=Path(os.environ.get('A9_VENDOR_LOCAL_WORK_ROOT',str(default))).resolve()
    if not inventory.SAFE.fullmatch(str(root)):raise ValueError('safe local staging path required')
    if root.is_relative_to(out.resolve()) or out.resolve().is_relative_to(root):
        raise ValueError('local staging and image output roots must be separate')
    kind=filesystem_type(root)
    if kind not in {'ext2','ext3','ext4','xfs','btrfs','tmpfs','ramfs','overlay','zfs','f2fs'}:
        raise ValueError('populate/readback trees require a local filesystem, not '+kind)
    root.mkdir(parents=True,exist_ok=True)
    payload=sum(row.get('size',0) for row in manifest['files'].values())
    reserve=16*1024**2 if kind in {'tmpfs','ramfs'} else 16*1024**3
    if shutil.disk_usage(root).free<reserve+2*payload:
        raise ValueError('insufficient local populate/readback budget (disk retains 15 GiB plus scratch)')
    workspace=Path(tempfile.mkdtemp(prefix='vendor-',dir=root))
    record={'assembly_output':str(out.resolve()),'workspace':str(workspace),
        'source_tree':str(workspace/'source-tree'),'filesystem':kind,
        'manifest_sha256':hashlib.sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest(),
        'cleanup_owner':'coordinator; retain for validation and failed-run diagnosis'}
    save(workspace/'owner.json',record);save(out/'local-workspace.json',record)
    return workspace


def check_staged_xattrs(manifest,tree):
    """Never let mke2fs import host ACLs or other undeclared attributes.

    Image labels/capabilities are installed explicitly after population, so
    declared attributes may be absent on the host. Any present attribute must
    have both the declared name and exact declared bytes. Never strip it.
    """
    for name,row in manifest['files'].items():
        path=tree/name;present=set(os.listxattr(path,follow_symlinks=False))
        unexpected=present-set(row['xattrs'])
        if unexpected:raise ValueError('undeclared staged xattr at '+(name or '/')+': '+','.join(sorted(unexpected)))
        for attribute in present:
            actual=os.getxattr(path,attribute,follow_symlinks=False)
            if actual!=base64.b64decode(row['xattrs'][attribute],validate=True):
                raise ValueError('staged xattr differs from manifest at '+(name or '/')+': '+attribute)


def bundle_records(bindings):
    """A receipt binds installed names to actual source-built/owner files.

    Receipts do not authenticate their own history. Native build/acquisition
    receipts and the RC1-L complete input trace remain independently required.
    A producer's filesystem tree or matching filename alone is insufficient.
    """
    result={}
    for name,selected in bindings.items():
        root=Path(selected['root']).resolve();receipt=Path(selected['receipt']).resolve()
        if selected['receipt_sha256']!=inventory.sha(receipt): raise ValueError('producer receipt changed')
        data=load(receipt);kind=data['kind']
        if kind not in KINDS or data.get('status')!='PASS': raise ValueError('unqualified producer bundle')
        if not root.is_dir() or root in {Path('/'),Path('/share/build'),Path('/home'),Path('/nix/store')}:
            raise ValueError('specific producer root required')
        evidence=data.get('provenance',{})
        if not evidence.get('source_lock_sha256') or not evidence.get('recipe_sha256'):
            raise ValueError('source lock and recipe identity required')
        if kind not in ('owner','repo') and not evidence.get('native_build_receipt_sha256'):
            raise ValueError('actual native producer receipt required')
        if kind=='owner' and not evidence.get('owner_extraction_receipt_sha256'):
            raise ValueError('owner extraction proof required')
        for target,row in data['files'].items():
            inventory.safe(target)
            if not target.startswith('vendor/'): raise ValueError('bundle target outside vendor')
            if kind=='los' and not row.get('module'):raise ValueError('actual LOS producing module required')
            source=contained(root,row['source'])
            if not source.is_file() or inventory.sha(source)!=row['sha256']:
                raise ValueError('producer output differs from receipt')
            result.setdefault(target,[]).append({'bundle':name,'kind':kind,
                'source':row['source'],'sha256':row['sha256'],
                'module':row.get('module'),'receipt_sha256':selected['receipt_sha256']})
    return result


def generated(row):
    producer=row['producer']
    if producer['kind']=='empty': return b''
    if producer['kind']=='properties':
        config=load(HERE/'vendor-properties.json')
        if inventory.sha(HERE/'vendor-properties.json')!=producer['source_sha256']:
            raise ValueError('property source changed')
        lines=[];seen=set()
        for key,value in config['properties']:
            if key in seen or any(c in key+value for c in ('\n','\r','\0')) or '=' in key:
                raise ValueError('invalid or duplicate generated property')
            seen.add(key);lines.append(key+'='+value+'\n')
        return ('# SPDX-License-Identifier: Apache-2.0\n'+''.join(lines)).encode()
    raise ValueError('unknown generated producer')


def compare(expected,actual,differences):
    """Each exception binds the complete before/after object, not a path glob."""
    observed=[];unexplained=[]
    for path in sorted(set(expected)|set(actual)):
        before=expected.get(path);after=actual.get(path)
        if before==after:continue
        row={'path':path,'before':before,'after':after}
        allow=differences.get(path)
        if not allow or allow.get('before')!=before or allow.get('after')!=after or not allow.get('reason'):
            unexplained.append(row)
        else:observed.append(dict(row,reason=allow['reason']))
    unused=set(differences)-{r['path'] for r in observed}
    if unused:unexplained.append({'reason':'unused/stale declared difference','paths':sorted(unused)})
    return {'status':'FAIL' if unexplained else 'PASS','documented':observed,'unexplained':unexplained}


def logical(rows):
    result={}
    for name,row in rows.items():
        entry={k:row[k] for k in ('kind','mode','uid','gid','xattrs')}
        for key in ('sha256','size','target','hardlink_to'):
            if key in row:entry[key]=row[key]
        result[name]=entry
    return result


def validate_rows(rows):
    if rows.get('',{}).get('kind')!='directory':raise ValueError('explicit filesystem root required')
    for name,row in rows.items():
        inventory.safe(name)
        for parent in Path(name).parents:
            key='' if str(parent)=='.' else parent.as_posix()
            if key not in rows or rows[key]['kind']!='directory':
                raise ValueError('every ancestor must be an explicit directory, never a symlink')
        if row['kind'] not in ('file','directory','symlink'):raise ValueError('unsupported inode type')
        if not __import__('re').fullmatch(r'[0-7]{3,4}',row['mode']):raise ValueError('invalid mode')
        if any(type(row[k]) is not int or not 0<=row[k]<2**32 for k in ('uid','gid')):
            raise ValueError('invalid inode ownership')
        for attribute,encoded in row['xattrs'].items():
            if attribute not in ('security.selinux','security.capability'):raise ValueError('unsupported xattr')
            base64.b64decode(encoded,validate=True)


def known_differences(report,catalog):
    """Explain only exact committed source changes and explicit H3 removals.

    Native output changes are never automatically accepted by a category name.
    They need separate exact before/after exceptions and qualification.
    """
    result={}
    for row in report['logical_comparison']['unexplained']:
        name=row.get('path')
        if name is None:continue
        claim=catalog['files'].get('vendor/'+name,{})
        before=row['before'];after=row['after'];reason=None
        if after is None and claim.get('omit'):
            reason=claim['omit']
        elif after is None and name in catalog.get('omit_directories',[]):
            reason='H3 removes the empty private early-adbd library directory'
        elif before and after and before['kind']==after['kind']=='file':
            # No permission/label/capability exception is inferred from a
            # content source update. Those need separate explicit review.
            metadata=lambda obj:{k:v for k,v in obj.items() if k not in ('sha256','size')}
            if metadata(before)!=metadata(after):continue
            if claim.get('bucket')=='repo' and after['sha256']==claim.get('source_sha256'):
                reason='Exact published integration source; H3 release transforms/attribution and documented portable configuration corrections in integration-source.json'
            elif claim.get('generated',{}).get('kind')=='properties':
                data=generated({'producer':claim['generated']})
                if after['sha256']==hashlib.sha256(data).hexdigest():
                    reason='Vendor properties generated from committed source: H3 user/security settings and identical duplicate normalization; SDK/ABI/patch fields preserved'
        if reason:result[name]={'before':before,'after':after,'reason':reason}
    return result


def plan(reference,catalog,bindings,out,differences):
    records=bundle_records(bindings);rows={};blocked=[];unknown=[]
    additions=modern_cas.additions(reference,catalog)
    for name,meta in (reference['files']|additions).items():
        inventory.safe(name);row={k:v for k,v in meta.items() if k not in ('inode','native_kind','links')}
        if row['kind']=='directory':row['producer']={'kind':'directory','declaration':'explicit manifest topology'}
        elif row['kind']=='symlink':row['producer']={'kind':'symlink','declaration':'explicit manifest literal target'}
        else:
            key='vendor/'+name;claim=catalog['files'].get(key)
            if not claim:
                unknown.append(key);row['producer']={'kind':'UNEXPLAINED'}
            elif name not in additions and claim['reference_sha256']!=meta['sha256']:
                unknown.append('catalog/reference content mismatch: '+key)
                row['producer']={'kind':'UNEXPLAINED'}
            elif claim.get('omit'):
                continue
            elif claim.get('generated'):
                row['producer']=claim['generated'];data=generated(row)
                row.update(sha256=hashlib.sha256(data).hexdigest(),size=len(data))
            else:
                candidates=[r for r in records.get(key,[]) if r['kind'] in claim['producer_kinds']]
                if len(candidates)!=1:
                    blocked.append({'path':key,'reason':'missing or ambiguous qualified producer',
                        'required':claim,'matches':len(candidates)})
                    row['producer']={'kind':'MISSING','claim':claim}
                else:
                    row['producer']=candidates[0]
                    source=contained(bindings[candidates[0]['bundle']]['root'],candidates[0]['source'])
                    row.update(sha256=candidates[0]['sha256'],size=source.stat().st_size)
        rows[name]=row
    actual_regular={'vendor/'+name for name,row in reference['files'].items() if row['kind']=='file'}
    unknown.extend('catalog path absent from selected image: '+name for name in sorted(set(catalog['files'])-actual_regular-{'vendor/'+n for n in additions}))
    # Omit directories whose entire subtree is explicitly removed only when
    # the catalog names that directory. Never infer removals from an empty tree.
    for name in catalog.get('omit_directories',[]):
        if any(p.startswith(name+'/') for p in rows):raise ValueError('nonempty omitted directory')
        rows.pop(name,None)
    validate_rows(rows)
    status=compare(logical(reference['files']),logical(rows),differences)
    result={'schema':1,'filesystem':{'type':'ext4','bytes':reference['image_bytes'],
                'block_size':4096,'epoch':1794009600,'uuid':'94c1a900-0000-5000-8000-000000000001'},
            'comparison_image_sha256':reference['image_sha256'],'catalog_sha256':hashlib.sha256(json.dumps(catalog,sort_keys=True).encode()).hexdigest(),
            'files':rows,'bindings':bindings,'differences':differences,
            'status':'PASS' if not blocked and not unknown and status['status']=='PASS' else 'FAIL',
            'missing_producers':blocked,'unexplained_paths':unknown,'comparison':status}
    save(out/'manifest.json',result)
    save(out/'diff.json',{'status':result['status'],'unexplained_paths':unknown,
        'unmaterialized_producers':blocked,'logical_comparison':status,
        'reference_regular_files':sum(r['kind']=='file' for r in reference['files'].values()),
        'candidate_regular_files':sum(r['kind']=='file' for r in rows.values()),
        'qualification':'Reference inode metadata only; no reference payload is an assembly producer.'})
    return result


def stage(manifest,tree):
    if manifest['status']!='PASS': raise ValueError('complete producer/difference plan required')
    validate_rows(manifest['files'])
    for selected in manifest['bindings'].values():
        root=Path(selected['root']).resolve()
        if tree.resolve().is_relative_to(root) or root.is_relative_to(tree.resolve()):
            raise ValueError('producer inputs and fresh outputs must not overlap')
    records=bundle_records(manifest['bindings']);tree.mkdir()
    for name,row in sorted(manifest['files'].items(),key=lambda item:(item[0].count('/'),item[0])):
        target=tree/name;kind=row['kind'];producer=row['producer']
        if kind=='directory':target.mkdir(exist_ok=True)
        elif kind=='symlink':target.symlink_to(row['target'])
        elif producer['kind'] in ('empty','properties'):
            target.write_bytes(generated(row))
        else:
            match=[r for r in records.get('vendor/'+name,[]) if r==producer]
            if len(match)!=1:raise ValueError('frozen producer no longer qualified')
            source=contained(manifest['bindings'][producer['bundle']]['root'],producer['source'])
            # Reference images/trees are absent from this build interface.
            with source.open('rb') as src,target.open('xb') as dst:shutil.copyfileobj(src,dst,1024*1024)
        if kind=='file' and inventory.sha(target)!=row['sha256']:raise ValueError('staged content differs')
    # Preserve declared hardlink topology after each content is verified.
    for name,row in manifest['files'].items():
        if row.get('hardlink_to',name)!=name:
            other=manifest['files'][row['hardlink_to']]
            if any(row[k]!=other[k] for k in ('sha256','mode','uid','gid','xattrs')):
                raise ValueError('inconsistent hardlink metadata')
            (tree/name).unlink();os.link(tree/row['hardlink_to'],tree/name)
    check_staged_xattrs(manifest,tree)


def build(manifest,out,debugfs,mke2fs,e2fsck):
    if shutil.disk_usage('/').free<15*1024**3:raise ValueError('retain 15 GiB on the host root filesystem')
    if shutil.disk_usage(out).free<manifest['filesystem']['bytes']*3+1024**3:
        raise ValueError('insufficient new-filesystem/staging/readback budget')
    workspace=local_workspace(manifest,out)
    tree=workspace/'source-tree';stage(manifest,tree)
    fs=manifest['filesystem'];image=out/'vendor.img'
    if fs['type']!='ext4' or fs['bytes']%4096 or fs['bytes']<=0:raise ValueError('unsupported filesystem geometry')
    with image.open('xb') as stream:stream.truncate(fs['bytes'])
    environment=dict(os.environ,E2FSPROGS_FAKE_TIME=str(fs['epoch']))
    with (workspace/'mke2fs.private.log').open('wb') as log:
        subprocess.run([str(mke2fs),'-q','-t','ext4','-F','-b',str(fs['block_size']),'-m','0',
            '-U',fs['uuid'],'-L','vendor','-O','^has_journal',
            '-E','lazy_itable_init=0,lazy_journal_init=0,hash_seed='+fs['uuid'],
            '-d',str(tree),str(image)],env=environment,stdout=log,stderr=subprocess.STDOUT,check=True)
    commands=[];attrs=workspace/'attributes';attrs.mkdir()
    types={'file':stat.S_IFREG,'directory':stat.S_IFDIR,'symlink':stat.S_IFLNK}
    for i,(name,row) in enumerate(manifest['files'].items()):
        inventory.safe(name)
        commands.extend([f'sif /{name} mode 0{types[row["kind"]]|int(row["mode"],8):o}',
            f'sif /{name} uid {row["uid"]}',f'sif /{name} gid {row["gid"]}'])
        for j,(attribute,encoded) in enumerate(row['xattrs'].items()):
            if attribute not in ('security.selinux','security.capability'):raise ValueError('unsupported xattr')
            path=attrs/(str(i)+'-'+str(j));path.write_bytes(base64.b64decode(encoded,validate=True))
            commands.append(f'ea_set -f {path} /{name} {attribute}')
        for field in ('atime','mtime','ctime','crtime'):
            commands.extend([f'sif /{name} {field} @{fs["epoch"]}',f'sif /{name} {field}_extra 0'])
    if 'lost+found' not in manifest['files']:commands.append('rmdir /lost+found')
    batch=workspace/'metadata.debugfs';batch.write_text('\n'.join(commands)+'\n')
    inventory.run([debugfs,'-w','-f',batch,image],workspace/'metadata.private.log')
    inventory.run([e2fsck,'-fn',image],workspace/'fsck.private.log')
    actual=inventory.inventory(image,workspace/'readback',debugfs)
    save(out/'readback-inventory.json',actual)
    compared=compare(logical(manifest['files']),logical(actual['files']),{})
    save(out/'readback-comparison.json',compared)
    if compared['status']!='PASS':raise ValueError('fresh filesystem content/metadata readback differs')
    save(out/'assembly.json',{'status':'PASS','image_sha256':inventory.sha(image),
        'source_tree':str(tree),'local_workspace':str(workspace),
        'manifest_sha256':hashlib.sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest(),
        'construction':'new sparse-zero ext4, mke2fs -d from typed producers; no donor blocks or payloads',
        'timestamps':'all inode times normalized to source epoch; physical allocation/inode IDs/journal/UUID differ from reference',
        'metadata_and_content_readback':'PASS','boot_relevant_validation':'NOT RUN; mandatory validate.py step',
        'hardware_tested':False,'tools':{str(p):inventory.sha(p) for p in (debugfs,mke2fs,e2fsck)}})


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='action',required=True)
    planp=sub.add_parser('plan')
    for name in ('reference-inventory','catalog','bindings','differences','out'):planp.add_argument('--'+name,type=Path,required=True)
    buildp=sub.add_parser('build')
    for name in ('manifest','debugfs','mke2fs','e2fsck','out'):buildp.add_argument('--'+name,type=Path,required=True)
    args=p.parse_args();os.umask(0o077);out=fresh(args.out,host=True)
    if args.action=='plan':
        if load(args.reference_inventory)['image_sha256']!=inventory.REFERENCE_SHA256:
            p.error('the exact selected r7 reference inventory is required')
        result=plan(load(args.reference_inventory),load(args.catalog),load(args.bindings),out,load(args.differences))
        print('Vendor producer plan '+result['status']+': '+str(len(result['unexplained_paths']))+' unexplained paths, '+str(len(result['missing_producers']))+' unmaterialized producers')
        return 0 if result['status']=='PASS' else 1
    build(load(args.manifest),out,args.debugfs,args.mke2fs,args.e2fsck)
    print('Fresh vendor filesystem PASS; run mandatory offline validation before tuple use.')
    return 0


if __name__=='__main__':sys.exit(main())
