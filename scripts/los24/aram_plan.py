#!/usr/bin/env python3
"""Host-only manifest and simultaneous LP-fit checks for install-a-ram.sh."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct


def sha(path):
    with path.open('rb') as f: return hashlib.file_digest(f, 'sha256').hexdigest()


def bundle(path, require_ready=False):
    m = json.loads((path/'MANIFEST.json').read_text())
    if m.get('schema') != 1 or m.get('profile') != 'los24-a-ram-milestone1':
        raise ValueError('not an A-RAM milestone1 bundle')
    result = {}
    for key,name in [('BOOT','boot-los24-a-ram.img'),('VENDOR','vendor-los24-a-ram.img'),('DTBO','dtbo.img')]:
        p = path/name; record = m['images'][name]
        if p.stat().st_size != record['size'] or sha(p) != record['sha256']:
            raise ValueError('image differs from manifest: '+name)
        result[key] = {'path':str(p.resolve()), **record}
    raw = Path(result['BOOT']['path']).read_bytes()
    if raw[:8] != b'ANDROID!' or struct.unpack_from('<I',raw,40)[0] != 2:
        raise ValueError('boot header is not v2')
    cmd = raw[64:576].split(b'\0')[0].split()
    if [t for t in cmd if t.startswith(b'androidboot.slot_suffix=')] != [b'androidboot.slot_suffix=_a']:
        raise ValueError('A slot pin required')
    system = m.get('system', {})
    p = Path(system.get('path',''))
    if p.is_file() and 'sha256' in system:
        if p.stat().st_size != system['size'] or sha(p) != system['sha256']:
            raise ValueError('SYSTEM differs from manifest')
        with p.open('rb') as f: f.seek(1080); magic=f.read(2)
        if magic != b'\x53\xef': raise ValueError('raw ext4 SYSTEM required; never write sparse container')
        result['SYSTEM'] = {**system, 'path':str(p.resolve())}
    if require_ready and (not m.get('install_ready') or 'SYSTEM' not in result or m.get('pending')):
        raise ValueError('bundle is PREPARATORY; final system/provider/policy validation pending')
    return result, m


def parse_lp(text):
    parts, groups = {}, {}
    for block in text.split('------------------------'):
        part = re.search(r'Name: (\S+)\s+Group: (\S+).*?Extents:(.*)', block, re.S)
        if part:
            # Capture logical and physical sector ranges. Zero/other target
            # types are refused instead of silently understating allocation.
            ext=[]
            for line in part[3].splitlines():
                if not line.strip(): continue
                e=re.fullmatch(r'\s*(\d+) \.\. (\d+) linear super (\d+)\s*',line)
                if not e: raise ValueError('unhandled LP extent: '+line.strip())
                start,end,phys=map(int,e.groups())
                if end<start: raise ValueError('inverted extent')
                ext.append((start,end,phys))
            if part[1] in parts: raise ValueError('duplicate LP partition')
            attrs=re.search(r'^\s*Attributes:\s*([^\n]*)',block,re.M)
            parts[part[1]]={'group':part[2],'attributes':attrs[1].strip() if attrs else '', 'extents':ext,'size':sum(e-s+1 for s,e,p in ext)*512}
        group=re.search(r'Name: (\S+)\s+Maximum size: (\d+) bytes',block)
        if group: groups[group[1]]=int(group[2])
    dev=re.search(r'Partition name: super\s+First sector: (\d+)\s+Size: (\d+) bytes',text)
    if not dev or not parts: raise ValueError('cannot parse physical super/partitions')
    return {'parts':parts,'groups':groups,'first':int(dev[1]),'size':int(dev[2])}


def check_lp(text0,text1,sizes,tables=None,super_dev=None):
    a,b=parse_lp(text0),parse_lp(text1)
    if a != b: raise ValueError('LP metadata slots differ; no write or resize is allowed')
    if set(sizes) != {'system_a','vendor_a'}: raise ValueError('only system_a/vendor_a are writable')
    all_ext=[]
    for name,part in a['parts'].items():
        for lo,hi,at in part['extents']:
            if at<a['first'] or (at+hi-lo+1)*512>a['size']: raise ValueError('extent outside super')
            all_ext.append((at,at+hi-lo+1,name))
    all_ext.sort()
    for x,y in zip(all_ext,all_ext[1:]):
        if y[0]<x[1]: raise ValueError('overlapping physical extents')
    aligned=lambda x:(x+1048575)//1048576*1048576
    replaced=set(sizes)
    others=sum(v['size'] for n,v in a['parts'].items() if n not in replaced)
    new_total=others+sum(aligned(n) for n in sizes.values())
    capacity=a['size']-a['first']*512
    if new_total>capacity: raise ValueError('simultaneous replacements exceed super pool')
    for group,limit in a['groups'].items():
        used=sum(v['size'] for n,v in a['parts'].items() if v['group']==group and n not in replaced)
        used+=sum(aligned(size) for n,size in sizes.items() if a['parts'][n]['group']==group)
        if limit and used>limit: raise ValueError('replacement exceeds group '+group)
    # Deliberately no resize: direct mapper writes preserve every B extent.
    for name,size in sizes.items():
        p=a['parts'].get(name)
        if p is None or size>p['size']: raise ValueError('A partition requires separate owner resize: '+name)
        if tables is not None:
            got=[]
            for line in tables[name].splitlines():
                m=re.fullmatch(r'\s*(\d+)-(\d+):\s+linear,\s+(\d+:\d+)\s+(\d+)\s*',line)
                if not m: raise ValueError('unhandled mapper table')
                start,end,device,phys=m.groups()
                if super_dev is not None and device!=super_dev: raise ValueError('mapper is not on physical super')
                got.append((int(start),int(end)-1,int(phys)))
            if got!=p['extents']: raise ValueError('live mapper differs from fresh LP '+name)
    return {'super_bytes':a['size'],'allocatable_bytes':capacity,'replacement_total_bytes':new_total,
            'remaining_bytes':capacity-new_total,'b_extents_preserved':True,
            'current_allocations_unchanged':True}


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='mode',required=True)
    c=sub.add_parser('bundle');c.add_argument('dir',type=Path);c.add_argument('--ready',action='store_true');c.add_argument('--shell',action='store_true')
    c=sub.add_parser('fit');c.add_argument('dir',type=Path);c.add_argument('lp0',type=Path);c.add_argument('lp1',type=Path);c.add_argument('table_system',type=Path);c.add_argument('table_vendor',type=Path);c.add_argument('super_dev',type=Path)
    a=p.parse_args();records,m=bundle(a.dir, a.mode=='fit' or getattr(a,'ready',False))
    if a.mode=='bundle':
        if a.shell:
            for key in ('BOOT','VENDOR','SYSTEM','DTBO'):
                r=records[key]
                if '\t' in r['path'] or '\n' in r['path']: raise ValueError('path contains control characters')
                print('\t'.join([key,r['path'],r['sha256'],str(r['size'])]))
        else: print(json.dumps({'images':records,'install_ready':m['install_ready'],'pending':m['pending']},indent=2))
    else:
        sizes={'system_a':records['SYSTEM']['size'],'vendor_a':records['VENDOR']['size']}
        tables={'system_a':a.table_system.read_text(),'vendor_a':a.table_vendor.read_text()}
        device=':'.join(str(int(x,16)) for x in a.super_dev.read_text().strip().split(':'))
        print(json.dumps(check_lp(a.lp0.read_text(),a.lp1.read_text(),sizes,tables,device),indent=2))

if __name__=='__main__':main()
