#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""RC manual-update policy. Pure host checks; no device or slot operations."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import re

BASE=('boot.img','dtbo.img','system.img','vendor.img')
FIELDS=('schema','release_id','sequence','sdk','sdk_full','security_patch',
        'vendor_security_patch','platform_cert_sha256','data_id','data_epoch')


def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def token(value):
    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,63}',value):
        raise ValueError('invalid release/epoch identifier')
    return value


def positive(value):
    if type(value) is not int or not 0<value<=2147483647:raise ValueError('missing/invalid numeric version')
    return value


def digest(value):
    if not isinstance(value,str) or not re.fullmatch('[0-9a-f]{64}',value):raise ValueError('missing/invalid SHA256')
    return value


def date(value):
    if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):raise ValueError('missing/invalid patch date')
    datetime.date.fromisoformat(value)
    return value


def validate(value):
    if not isinstance(value,dict) or type(value.get('schema')) is not int or value.get('schema')!=1 or value.get('device')!='HLTE556N':raise ValueError('unsupported version metadata')
    if value.get('keys')!='test' or value.get('gapps')!='none':raise ValueError('release composition differs')
    for key in ('release_id','data_epoch'):token(value.get(key))
    for key in ('sequence','sdk','sdk_full'):positive(value.get(key))
    # Android SDK_INT_FULL = major*100000 + minor. Never compare strings.
    if value['sdk_full']//100000!=value['sdk']:raise ValueError('SDK/full SDK disagree')
    for key in ('security_patch','vendor_security_patch'):date(value.get(key))
    for key in ('platform_cert_sha256','data_id'):digest(value.get(key))
    qualified=value.get('rollback_qualified_from')
    if not isinstance(qualified,list) or any(not isinstance(v,str) for v in qualified):
        raise ValueError('invalid qualified predecessor list')
    if len(qualified)!=len(set(qualified)) or any(token(v)==value['release_id'] for v in qualified):
        raise ValueError('invalid qualified predecessor list')
    if not isinstance(value.get('images'),dict) or set(value['images'])!=set(BASE):raise ValueError('complete steady tuple required')
    for row in value['images'].values():
        if not isinstance(row,dict):raise ValueError('invalid image metadata')
        digest(row.get('sha256'))
        if type(row.get('size')) is not int or row['size']<=0 or row['size']%512:raise ValueError('invalid image size')
    return value


def compatibility_tsv(value):
    validate(value)
    return ''.join(f'{key} {value[key]}\n' for key in FIELDS)+\
        'rollback_qualified_from '+(','.join(value['rollback_qualified_from']) or '-')+'\n'


def images_tsv(value):
    validate(value)
    return ''.join(f"{value['images'][name]['sha256']} {value['images'][name]['size']} {name}\n" for name in BASE)


def check(source,target,operation='update'):
    validate(source);validate(target)
    if operation not in ('update','rollback'):raise ValueError('invalid operation')
    errors=[]
    if source['release_id']==target['release_id']:errors.append('same release is not an update/rollback')
    if (operation=='update' and target['sequence']<=source['sequence']) or (operation=='rollback' and target['sequence']>=source['sequence']):
        errors.append('release sequence is not strictly '+('increasing' if operation=='update' else 'decreasing'))
    for key in ('platform_cert_sha256','data_id','data_epoch'):
        if source[key]!=target[key]:errors.append(key+' differs; shared Data transition required')
    lower=[key for key in ('sdk','sdk_full','security_patch','vendor_security_patch') if target[key]<source[key]]
    if lower:errors.append('downgrade below current Data floor: '+','.join(lower))
    advances=[key for key in ('sdk','sdk_full','security_patch','vendor_security_patch') if target[key]>source[key]]
    if advances:errors.append('version advance loses proven old-slot Data rollback: '+','.join(advances))
    newer,older=(target,source) if operation=='update' else (source,target)
    if older['release_id'] not in newer['rollback_qualified_from']:
        errors.append('exact predecessor has no published rollback qualification')
    return {'status':'REFUSE' if errors else 'PASS','operation':operation,
            'from':source['release_id'],'to':target['release_id'],'errors':errors,
            'scope':'manual TWRP full tuple; shared Data; no device access',
            'source_compat_sha256':hashlib.sha256(compatibility_tsv(source).encode()).hexdigest(),
            'source_images_sha256':hashlib.sha256(images_tsv(source).encode()).hexdigest()}


def describe(validation,images,release_id,sequence,data_epoch,data_id,qualified):
    proof=json.loads((validation/'validation.json').read_text())
    if proof.get('status')!='PASS':raise ValueError('final image validation must PASS')
    facts=proof.get('update_facts')
    if not isinstance(facts,dict):raise ValueError('final validation has no measured update facts; rerun final checks')
    value={'schema':1,'device':'HLTE556N','keys':'test','gapps':'none',
           **facts,'release_id':release_id,'sequence':sequence,'data_epoch':data_epoch,
           'data_id':data_id,'rollback_qualified_from':qualified,'images':{}}
    for name in BASE:
        path=images/name;h=sha(path)
        if proof['images'].get(name.removesuffix('.img'))!=h:raise ValueError('validation image differs: '+name)
        value['images'][name]={'sha256':h,'size':path.stat().st_size}
    return validate(value)


def full_sdk(text):
    # Mirrors the selected LOS24 android.os.Build.parseFullVersion property
    # syntax: "37" or "37.1", not an encoded SDK_INT_FULL property string.
    if not isinstance(text,str) or not re.fullmatch(r'[0-9]+(?:\.[0-9]+)?',text):
        raise ValueError('missing/invalid full SDK property')
    major,_,minor=text.partition('.')
    major=int(major);minor=int(minor or '0')
    if not 0<major<21474 or not 0<=minor<100000:raise ValueError('full SDK property out of range')
    return major*100000+minor


def measured_facts(properties,signers):
    values=properties['effective_version']
    def number(key):
        text=values.get(key)
        if not isinstance(text,str) or not re.fullmatch('[0-9]+',text):raise ValueError('missing/invalid measured property: '+key)
        return positive(int(text))
    platform=[r['certificates'] for r in signers if Path(r['path']).name=='framework-res.apk']
    if len(platform)!=1 or len(platform[0])!=1:raise ValueError('unambiguous measured framework-res signer required')
    facts={'sdk':number('ro.build.version.sdk'),'sdk_full':full_sdk(values.get('ro.build.version.sdk_full')),
           'security_patch':date(values.get('ro.build.version.security_patch')),
           'vendor_security_patch':date(values.get('ro.vendor.build.security_patch')),
           'platform_cert_sha256':digest(platform[0][0])}
    if facts['sdk_full']//100000!=facts['sdk']:raise ValueError('measured SDK/full SDK disagree')
    return facts


def reject_android_updater(trees):
    for tree in trees.values():
        for path in Path(tree).rglob('*'):
            if path.name.lower() in ('updater.apk','init.lineage-updater.rc') or 'updater' in [p.lower() for p in path.relative_to(tree).parts]:
                raise ValueError('unsupported in-Android Updater payload: '+path.name)
    return {'status':'PASS','mode':'manual TWRP only; Updater app and init hook absent'}


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='phase',required=True)
    d=sub.add_parser('describe');d.add_argument('--validation',type=Path,required=True);d.add_argument('--images',type=Path,required=True)
    d.add_argument('--release-id',required=True);d.add_argument('--sequence',type=int,required=True);d.add_argument('--data-epoch',required=True);d.add_argument('--data-id',required=True)
    d.add_argument('--rollback-qualified-from',action='append',default=[]);d.add_argument('--out',type=Path,required=True)
    c=sub.add_parser('check');c.add_argument('--source',type=Path,required=True);c.add_argument('--target',type=Path,required=True)
    c.add_argument('--operation',choices=['update','rollback'],default='update')
    args=p.parse_args()
    if args.phase=='describe':
        value=describe(args.validation,args.images,args.release_id,args.sequence,args.data_epoch,args.data_id,args.rollback_qualified_from)
        with args.out.open('x') as f:f.write(json.dumps(value,indent=2,sort_keys=True)+'\n')
    else:
        result=check(json.loads(args.source.read_text()),json.loads(args.target.read_text()),args.operation)
        print(json.dumps(result,indent=2));return 0 if result['status']=='PASS' else 1
    return 0


if __name__=='__main__':
    try:raise SystemExit(main())
    except (OSError,ValueError,KeyError,TypeError) as exc:raise SystemExit('Update policy REFUSE: '+str(exc))
