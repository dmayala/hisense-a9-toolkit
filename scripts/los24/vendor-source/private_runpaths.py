# SPDX-License-Identifier: Apache-2.0
"""Restore finite private RUNPATH contracts on qualified native copies.

The compiler's immutable output and receipt stay untouched. A separate trace
names its raw hash, the public recipe, pinned patchelf and transformed hash.
No symbol rewrite, ELF dependency change, owner binary or signing operation.
"""
from pathlib import Path
import shutil
import subprocess
import assemble
import inventory
RULES=Path(__file__).with_name('private-runpaths.json')

def stage(resolved,out,tool):
    rules=assemble.load(RULES);binary=Path(tool['path'])
    if inventory.sha(binary)!=tool['sha256']:raise ValueError('private RUNPATH tool changed')
    result=dict(resolved);traces={}
    for target,rule in rules.items():
        row=resolved.get(target)
        if row is None:continue
        if row['kind']!='los':raise ValueError('private RUNPATH requires qualified public native input')
        raw=assemble.contained(row['producer_root'],row['source'])
        if inventory.sha(raw)!=row['sha256']:raise ValueError('private RUNPATH raw native output changed')
        before=subprocess.check_output([str(binary),'--print-needed',str(raw)])
        proof=row['native_build_receipt_sha256'];root=Path(out)/'private-runpaths'/proof
        dest=root/target;dest.parent.mkdir(parents=True,exist_ok=True)
        with raw.open('rb') as src,dest.open('xb') as dst:shutil.copyfileobj(src,dst)
        subprocess.run([str(binary),'--set-rpath',rule['runpath'],str(dest)],check=True)
        if (subprocess.check_output([str(binary),'--print-rpath',str(dest)],text=True).strip()!=rule['runpath'] or
                subprocess.check_output([str(binary),'--print-needed',str(dest)])!=before):
            raise ValueError('private RUNPATH transform changed dependencies or path')
        if inventory.sha(raw)!=row['sha256']:raise ValueError('private RUNPATH changed original input')
        trace={'raw_path':str(raw),'raw_sha256':row['sha256'],'raw_native_receipt_sha256':proof,
               'tool':tool,'recipe_sha256':inventory.sha(RULES),'runpath':rule['runpath'],
               'reason':rule['reason'],'sha256':inventory.sha(dest),
               'qualification':'Post-link private search path only; transformed bytes are not compiler-sealed bytes.'}
        traces[target]=trace
        result[target]=dict(row,producer_root=str(root),source=target,sha256=trace['sha256'],postlink_trace=trace)
    if traces:inventory.save(Path(out)/'private-runpaths/receipt.json',{'schema':1,'files':traces})
    return result
