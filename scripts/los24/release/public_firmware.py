#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Pinned public linux-firmware inputs; no owner/private/Nix cache fallback.

COORDINATOR ONLY collect/build commands download the full upstream tarball,
verify its pinned SHA before decoding, then select exact files and notices.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import tarfile
import urllib.request

HERE=Path(__file__).resolve().parent
PIN=HERE/'notices/public-linux-firmware.json'


def pin():return json.loads(PIN.read_text())


def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def whence_stanza(data,driver,upstream):
    blocks=re.split(rb'-{20,}\r?\n',data)
    matches=[b for b in blocks if ('Driver: '+driver).encode() in b and ('File: '+upstream+'\n').encode() in b]
    if len(matches)!=1:raise ValueError('upstream WHENCE stanza missing or ambiguous')
    return matches[0].strip(b'\n')+b'\n'


def whence_licences(stanza,upstream):
    # A driver stanza can contain multiple groups of File/Link lines followed
    # by different Licence lines. Select the licence following THIS member,
    # not a name that merely occurs elsewhere in the same driver stanza.
    after=stanza.split(('File: '+upstream+'\n').encode(),1)[1]
    line=next((line for line in after.splitlines() if line.startswith(b'Licence:')),None)
    if line is None:raise ValueError('upstream WHENCE member licence missing')
    return {name.decode() for name in re.findall(rb'(?:LICENSE|LICENCE)\.[A-Za-z0-9_.-]+|qcom/NOTICE\.txt',line)}


def archive_members(archive,value):
    if sha(archive)!=value['archive_sha256']:raise ValueError('upstream firmware tarball SHA256 differs')
    wanted={'WHENCE',*value['licence_members'],*[r['upstream'] for r in value['files']]}
    found={}
    with tarfile.open(archive,'r|xz') as tar:
        for info in tar:
            if not info.name.startswith(value['prefix']):continue
            name=info.name[len(value['prefix']):]
            if name not in wanted:continue
            if not info.isfile() or info.size>16*1024*1024 or name in found:
                raise ValueError('unexpected firmware/notice member form')
            found[name]=tar.extractfile(info).read()
    if set(found)!=wanted:raise ValueError('pinned upstream firmware/notice inventory incomplete')
    for row in value['files']:
        data=found[row['upstream']]
        if len(data)!=row['bytes'] or hashlib.sha256(data).hexdigest()!=row['sha256']:
            raise ValueError('tag does not contain the exact declared public firmware bytes: '+row['upstream'])
    return found


def selected_texts(members,value):
    texts={name:members[name] for name in value['licence_members']}
    for row in value['files']:
        stanza=whence_stanza(members['WHENCE'],row['whence_driver'],row['upstream'])
        # File groups within one driver stanza can have separate licences.
        # Retain the whole stanza and all selected applicable notices verbatim.
        if set(row['licence_members'])!=whence_licences(stanza,row['upstream']):
            raise ValueError('WHENCE member group does not name the declared licences')
        texts['WHENCE.'+row['whence_driver'].split(' - ')[0]]=stanza
    if any(not data.strip() for data in texts.values()):raise ValueError('empty upstream notice text')
    return texts


def collect(out,require_licences=False):
    value=pin();out=Path(out)
    if require_licences and (value['licence_status']!='verified-upstream-collection' or not value['texts']):
        raise ValueError('collect/import full upstream firmware notices, commit/restage before assembly')
    if out.exists():raise ValueError('fresh firmware collection directory required; no cache fallback')
    out.mkdir(parents=True)
    archive=out/'linux-firmware-20250917.tar.xz'
    # Fresh network acquisition in this build's own output. No source from
    # owner storage, retained build directories, package stores or private clones.
    with urllib.request.urlopen(value['url'],timeout=120) as source, archive.open('xb') as dest:
        shutil.copyfileobj(source,dest,1024*1024)
    members=archive_members(archive,value);texts=selected_texts(members,value)
    for name,data in texts.items():
        path=out/'texts'/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
    for row in value['files']:
        path=out/'files'/row['path'];path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(members[row['upstream']])
    actual={n:hashlib.sha256(data).hexdigest() for n,data in texts.items()}
    if require_licences and actual!=value['texts']:raise ValueError('full upstream firmware notice text changed')
    receipt={'status':'PASS','tag':value['tag'],'url':value['url'],'archive_sha256':value['archive_sha256'],
        'pin_sha256':sha(PIN),'texts':actual,'files':value['files'],'fresh_upstream_download':True}
    (out/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
    return receipt


def import_bundle(bundle):
    value=pin();bundle=Path(bundle)
    # Reverify actual archive and all selected bytes, not a self-asserted receipt.
    members=archive_members(bundle/'linux-firmware-20250917.tar.xz',value)
    texts=selected_texts(members,value)
    catalog_path=HERE/'notices/catalog.json';catalog=json.loads(catalog_path.read_text())
    catalog['texts']=[r for r in catalog['texts'] if not r['name'].startswith('public-linux-firmware/')]
    for name,data in texts.items():
        dest=HERE/'notices/texts/public-linux-firmware'/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
        digest=hashlib.sha256(data).hexdigest()
        catalog['texts'].append({'name':'public-linux-firmware/'+name,'path':str(dest.relative_to(HERE.parents[2])),
            'sha256':digest,'source':{'tag':value['tag'],'url':value['url'],'archive_sha256':value['archive_sha256'],'member':name}})
    value['licence_status']='verified-upstream-collection'
    value['texts']={n:hashlib.sha256(d).hexdigest() for n,d in texts.items()}
    PIN.write_text(json.dumps(value,indent=2)+'\n')
    catalog['public_linux_firmware']={'tag':value['tag'],'archive_sha256':value['archive_sha256'],'status':value['licence_status']}
    catalog_path.write_text(json.dumps(catalog,indent=2)+'\n')


def claim(path,digest):
    value=pin();row=next((r for r in value['files'] if '/'+r['path']==path),None)
    if row is None:return None
    if digest!=row['sha256']:raise ValueError('public firmware shipping hash differs')
    ready=value['licence_status']=='verified-upstream-collection' and bool(value['texts'])
    return {'sha256':digest,'status':'covered' if ready else 'covered-pending-public-linux-firmware',
        'component':'public linux-firmware '+value['tag'],
        'source':{'tag':value['tag'],'url':value['url'],'archive_sha256':value['archive_sha256'],
                  'member':row['upstream'],'fresh_public_build_download_required':True},
        'copyright_evidence':{'upstream_WHENCE_driver':row['whence_driver'],'applicable_licence_files':row['licence_members']},
        'texts':['public-linux-firmware/'+n for n in sorted(value['texts'])] if ready else []}


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='phase',required=True)
    x=sub.add_parser('collect');x.add_argument('--out',type=Path,required=True)
    x=sub.add_parser('import');x.add_argument('--bundle',type=Path,required=True)
    args=p.parse_args()
    if args.phase=='collect':
        print('COORDINATOR-RUN: fresh upstream linux-firmware 20250917 collection',flush=True)
        collect(args.out);print('verified archive, exact public payloads and full WHENCE/licence texts collected')
    else:
        import_bundle(args.bundle);print('Full verified upstream texts imported. Commit/restage a fresh recipe before assembly.')


if __name__=='__main__':main()
