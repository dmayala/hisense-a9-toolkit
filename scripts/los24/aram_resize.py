#!/usr/bin/env python3
"""Host-only planning and full-slot comparison for optional fixed-A LP growth."""
import argparse
import json
from pathlib import Path
import re
from aram_plan import parse_lp,check_lp


def slots(directory):
    paths=sorted(directory.glob('lp[0-9]*.txt'))
    if not paths: raise ValueError('no LP metadata')
    count=re.search(r'^Metadata slot count: (\d+)$',paths[0].read_text(),re.M)
    if not count or not 1<=int(count[1])<=8: raise ValueError('invalid metadata slot count')
    if {p.name for p in paths}!={f'lp{i}.txt' for i in range(int(count[1]))}:
        raise ValueError('every metadata slot must be captured')
    for p in paths:
        counts=re.findall(r'^Metadata slot count: (\d+)\s*$',p.read_text(),re.M)
        if counts!=[count[1]]: raise ValueError('metadata slot counts differ')
    parsed=[parse_lp(p.read_text()) for p in paths]
    if any(p!=parsed[0] for p in parsed[1:]): raise ValueError('metadata slots differ')
    parsed[0]['metadata_slot_count']=int(count[1])
    return parsed[0]


def ota_state_idle(raw,snapshots_listing):
    """Recovery has no snapshotctl: decode /metadata/ota/state (libsnapshot
    SnapshotUpdateStatus protobuf) directly. Proven idle only when field 1
    (UpdateState) is absent or 0 (None) and /metadata/ota/snapshots is empty.
    Returns the snapshotctl-equivalent text for snapshot_clear()."""
    if snapshots_listing.strip(): raise ValueError('snapshot entries present')
    pos,state=0,0
    def varint():
        nonlocal pos
        val=shift=0
        while True:
            if pos>=len(raw) or shift>63: raise ValueError('malformed OTA state')
            b=raw[pos]; pos+=1; val|=(b&0x7f)<<shift; shift+=7
            if not b&0x80: return val
    while pos<len(raw):
        key=varint(); field,wire=key>>3,key&7
        if field==0: raise ValueError('malformed OTA state')
        if wire==0: v=varint()
        elif wire==1: pos+=8; v=None
        elif wire==5: pos+=4; v=None
        elif wire==2: n=varint(); pos+=n; v=None
        else: raise ValueError('malformed OTA state')
        if pos>len(raw): raise ValueError('malformed OTA state')
        if field==1:
            if wire!=0: raise ValueError('malformed OTA state')
            state=v
    if state!=0: raise ValueError('OTA update state is not None')
    return 'Update state: none\n'


def snapshot_clear(snapshot,lp_text):
    # Missing/unknown output never means no update. Both HAL fastboot status
    # and this snapshotctl+LP check are required by the installer.
    states=re.findall(r'^Update state: (\S+)\s*$',snapshot,re.M)
    # Dump() defaults to None on state-file read failure, and can also fall
    # back to None on malformed legacy data without failing its exit status.
    if re.search(r'Read state file failed|Unable to parse state file',snapshot):
        raise ValueError('snapshot state read/parse failure; idle is unproved')
    if states!=['none'] or re.search(r'^Snapshot:',snapshot,re.M):
        raise ValueError('snapshotctl does not prove no snapshots/update')
    if re.search(r'^\s*Attributes:.*\bupdated\b',lp_text,re.M|re.I):
        raise ValueError('LP updated attribute present')
    lp=parse_lp(lp_text)
    if any('cow' in n.lower() for n in lp['parts']): raise ValueError('LP COW partition present')


def plan(before,system_size,vendor_size):
    lp=slots(before)
    for p in before.glob('lp[0-9]*.txt'):snapshot_clear((before/'snapshot.txt').read_text(),p.read_text())
    if system_size<=0 or vendor_size<=0: raise ValueError('positive sizes required')
    target=(system_size+1048575)//1048576*1048576
    old=lp['parts']['system_a']['size']
    if vendor_size>lp['parts']['vendor_a']['size']:raise ValueError('vendor_a too small; not resized here')
    if system_size<=old: return {'grow':False,'system_a_bytes':old}
    keep={n:v for n,v in lp['parts'].items() if n not in ('product_a','system_ext_a','system_a')}
    total=sum(p['size'] for p in keep.values())+target
    if total>lp['size']-lp['first']*512:raise ValueError('insufficient simultaneous physical super space')
    group=lp['parts']['system_a']['group']
    if group not in lp['groups']:raise ValueError('missing A group limit')
    group_used=sum(p['size'] for p in keep.values() if p['group']==group)+target
    limit=lp['groups'][group]
    if limit and group_used>limit:raise ValueError('insufficient A group space')
    # Reuse extent bounds/overlap validation on the complete before metadata.
    text=(before/'lp0.txt').read_text()
    check_lp(text,text,{'system_a':old,'vendor_a':vendor_size})
    return {'grow':True,'system_a_bytes':target,'used_bytes_after':total,
            'remaining_bytes_after':lp['size']-lp['first']*512-total}


def unchanged_b(before,after,target,final=True):
    a,b=slots(before),slots(after)
    if (a['size'],a['first'],a['groups'],a['metadata_slot_count'])!=(b['size'],b['first'],b['groups'],b['metadata_slot_count']):raise ValueError('super geometry/groups/slot count changed')
    bp=lambda lp:{n:p for n,p in lp['parts'].items() if n.endswith('_b')}
    if not bp(a) or bp(a)!=bp(b):raise ValueError('B partition records/extents changed')
    other=lambda lp:{n:p for n,p in lp['parts'].items() if n not in ('system_a','product_a','system_ext_a')}
    if other(a)!=other(b):raise ValueError('non-resize partition changed')
    if set(b['parts'])-set(a['parts']):raise ValueError('unexpected new LP partition')
    if final and any(n in b['parts'] for n in ('product_a','system_ext_a')):raise ValueError('A spare partitions remain')
    if final and b['parts']['system_a']['size']!=target:raise ValueError('system_a allocation not requested size')
    text=(after/'lp0.txt').read_text()
    check_lp(text,text,{'system_a':b['parts']['system_a']['size'],'vendor_a':b['parts']['vendor_a']['size']})
    return {'b_records_identical':True,'all_slots_checked':True}


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='cmd',required=True)
    c=sub.add_parser('plan');c.add_argument('before',type=Path);c.add_argument('system',type=int);c.add_argument('vendor',type=int)
    c=sub.add_parser('compare');c.add_argument('before',type=Path);c.add_argument('after',type=Path);c.add_argument('target',type=int);c.add_argument('--intermediate',action='store_true')
    c=sub.add_parser('count');c.add_argument('lp0',type=Path)
    a=p.parse_args()
    if a.cmd=='count':
        m=re.search(r'^Metadata slot count: (\d+)\s*$',a.lp0.read_text(),re.M)
        if not m or not 1<=int(m[1])<=8:raise ValueError('invalid metadata slot count')
        print(m[1]);return
    if a.cmd=='plan':print(json.dumps(plan(a.before,a.system,a.vendor)))
    else:print(json.dumps(unchanged_b(a.before,a.after,a.target,not a.intermediate)))

if __name__=='__main__':main()
