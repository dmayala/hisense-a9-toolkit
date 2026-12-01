#!/usr/bin/env python3
"""Value-free REL2 denylist-form scan of raw images and unpacked boot payloads.

Reuse pii_scan.load_deny; detect case-insensitive text, compact/colon/dash MAC,
normal/reverse raw six-byte MAC forms. Includes gzip boot components. ext4 raw
scan catches selected literals even in free blocks; caller additionally scans
an extracted final vendor/SYSTEM tree. This is not a packed NV decoder or a
complete privacy certificate. Identifiers and matching bytes are NEVER printed.
"""
import argparse
import gzip
import importlib.util
import json
import mmap
from pathlib import Path
import re
import struct

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('rc1a_pii', HERE.parents[1]/'release/pii_scan.py')
pii=importlib.util.module_from_spec(spec); spec.loader.exec_module(pii)


def forms(deny):
    result=[]
    for category, value in deny:
        literals={value.encode()}
        if re.fullmatch(r'(?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}',value) or re.fullmatch(r'[0-9a-fA-F]{12}',value):
            compact=value.replace(':','').replace('-','')
            octets=[compact[i:i+2] for i in range(0,12,2)]
            literals |= {''.join(octets).encode(), ':'.join(octets).encode(), '-'.join(octets).encode()}
            raw=bytes.fromhex(''.join(octets))
            result += [(category,raw,False),(category,raw[::-1],False)]
        result += [(category,lit,True) for lit in literals if lit]
    return sorted(set((cat,lit.lower() if text else lit,text) for cat,lit,text in result))


def scan_data(data, patterns):
    # Chunked byte search avoids repeated Python regex walks of multi-GB raw
    # images. Fold each chunk once for case-insensitive textual forms. Keep an
    # overlap so selected identifiers crossing chunk boundaries are detected.
    counts={}
    overlap=max((len(lit)-1 for _,lit,_ in patterns),default=0)
    step=4*1024*1024
    for begin in range(0,len(data),step):
        chunk=data[begin:min(begin+step+overlap,len(data))]
        folded=chunk.lower()
        for cat,lit,text in patterns:
            haystack=folded if text else chunk
            pos=haystack.find(lit)
            while 0<=pos<step:
                counts[cat]=counts.get(cat,0)+1
                pos=haystack.find(lit,pos+len(lit))
    return counts


def scan_path(path, patterns):
    if path.stat().st_size == 0: return {}
    with path.open('rb') as f, mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as data:
        result=scan_data(data,patterns)
        if data[:8]==b'ANDROID!' and struct.unpack_from('<I',data,40)[0]==2:
            page=struct.unpack_from('<I',data,36)[0]; pos=page
            for field in (8,16,24,1632,1648):
                n=struct.unpack_from('<I',data,field)[0]; blob=data[pos:pos+n]
                if blob[:2]==b'\x1f\x8b':
                    decoded=gzip.decompress(blob)
                    for cat,count in scan_data(decoded,patterns).items(): result[cat]=result.get(cat,0)+count
                pos+=(n+page-1)//page*page
        return result


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--denylist',type=Path,required=True)
    ap.add_argument('--device-json',type=Path)
    ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('paths',type=Path,nargs='+')
    a=ap.parse_args()
    deny=pii.load_deny(str(a.denylist),str(a.device_json) if a.device_json else None)
    if not deny: raise ValueError('empty denylist')
    patterns=forms(deny)
    # Silent positive control of every exact generated pattern.
    assert all(scan_data(lit,[(cat,lit,fold)]).get(cat) for cat,lit,fold in patterns)
    rows=[]
    for root in a.paths:
        files=sorted(p for p in root.rglob('*') if p.is_file() and not p.is_symlink()) if root.is_dir() else [root]
        totals={}
        for p in files:
            for cat,count in scan_path(p,patterns).items(): totals[cat]=totals.get(cat,0)+count
        rows.append(dict(input_index=len(rows),regular_files=len(files),bytes=sum(p.stat().st_size for p in files),categories=totals,clean=not totals))
    report=dict(method='REL2 literal/text/raw-MAC + boot gzip, value-free',denylist_entries=len(deny),generated_forms=len(patterns),inputs=rows,clean=all(r['clean'] for r in rows),
        limitations='No packed NV decoder; APK/APEX decompression is outside this selected-form scan. Source closure inventory must separately exclude private seed artifacts.')
    a.output.write_text(json.dumps(report,indent=2)+'\n')
    print('RC1-A selected identifier forms: '+('PASS' if report['clean'] else 'FAIL')+'; values withheld')
    return 0 if report['clean'] else 1


if __name__=='__main__': raise SystemExit(main())
