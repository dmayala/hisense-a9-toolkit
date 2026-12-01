#!/usr/bin/env python3
"""Freeze local r9 coordinator controls from the clean committed own worktree.

No builds, Nix daemon, network, device or writes to other workers' checkouts.
The output runner is byte-identical to its tracked copy; the self-hash is in
an external pins file so source revision and contents have no circular hash.
"""
from pathlib import Path
import ast
import hashlib
import json
import subprocess as sp

REPO=Path(__file__).resolve().parents[3]
OUT=Path('/home/user/A9-build/los24-rc1/toshiro/rc1g-r9')
PARENT='aef56dca05b702c8c818944d1890f7445aad23eb'
OLD=Path('/home/user/A9-build/los24-rc1/kenpachi')


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def main():
    if sp.check_output(['git','-C',str(REPO),'status','--porcelain']):
        raise ValueError('commit the r9 source and controls before freezing')
    commit=sp.check_output(['git','-C',str(REPO),'rev-parse','HEAD'],text=True).strip()
    if sp.check_output(['git','-C',str(REPO),'rev-parse','HEAD^'],text=True).strip()!=PARENT:
        raise ValueError('r9 must be one explicit commit extending aef56dca')
    runner=OUT/'coordinator-build-rc1g-r9.py'
    tracked=Path(__file__).with_name(runner.name)
    if runner.read_bytes()!=tracked.read_bytes():raise ValueError('runner differs from committed copy')
    ast.parse(runner.read_text())
    pinpath=OUT/'rc1g-inputs-r9.json'
    if pinpath.exists():raise ValueError('preserve existing frozen controls; choose a new control revision')
    pins=json.loads((OLD/'rc1g-inputs-r8.json').read_text())
    source=set(pins['source_files'])
    source.update(str(p.relative_to(REPO)) for p in (REPO/'scripts/mainline/kernel/rc1g').iterdir() if p.is_file())
    source.update(str(p.relative_to(REPO)) for p in Path(__file__).parent.iterdir() if p.is_file())
    pins.update(task='RC1-G r9 batched encoder/gauge/pstore/watchdog plus vendor fscrypt parent',
                toolkit_commit=commit,runner_sha256=sha(runner),default_output='/share/build/los24-rc1g-toshiro-r9',
                source_files={name:sha(REPO/name) for name in sorted(source)},
                r8_parent_commit=PARENT,r8_parent_completion='/share/build/los24-rc1g-kenpachi-r8/result.json',
                r8_baseline_source='/share/build/los24-rc1g-kenpachi-r8/build/run-1/source',
                runner_parent_sha256=sha(OLD/'coordinator-build-rc1g-r8.py'),
                fscrypt_source_commit='222f599f',
                hardware_status='UNTESTED r9; no new device or native build result claimed')
    pins['r8_parent_completion_sha256']=sha(pins['r8_parent_completion'])
    pins.pop('native_r8',None)
    pins['native_r9']='COORDINATOR-RUN; original two clean builds, all103 paired modules, alias/video/data, zero deadline, GNU IDs, strict reproducibility, swap and ABL; no native result yet'
    pins['checks']='see coordinator host-tests.log; pre-fix coordinator reported 4/5 r9 groups, PM harness counter collision corrected; no fabricated later PASS'
    if Path(pins['default_output']).exists():raise ValueError('fresh r9 native output required')
    pinpath.write_text(json.dumps(pins,indent=2)+'\n')
    print('R9_CONTROLS_FROZEN commit='+commit+' runner='+sha(runner)+' pins='+sha(pinpath))


if __name__=='__main__':main()
