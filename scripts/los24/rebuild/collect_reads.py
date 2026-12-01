#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""COORDINATOR ONLY: private syscall-path evidence for one explicit host stage.

No build starts without a supplied command. Unsupported/truncated paths refuse
collector completeness. Source pins, isolation and final validation are separate
gates; a trace is not a licence to use donor caches or operate a phone.
"""
import argparse
import ast
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
sys.dont_write_bytecode = True

LINE=re.compile(r'^\s*(\d+)\s+(\d+\.\d+)\s+(.*)$')
QUOTED=re.compile(r'"(?:[^"\\]|\\.)*"')
SIMPLE={'open','stat','lstat','stat64','lstat64','access','readlink','execve','chdir',
        'mkdir','rmdir','unlink','truncate','chmod','chown','lchown','utime','utimes','statfs'}
AT={'openat','openat2','newfstatat','fstatat64','faccessat','faccessat2','readlinkat',
    'execveat','mkdirat','unlinkat','fchmodat','fchownat','utimensat','statx'}
PROCESS={'clone','clone3','fork','vfork','execve','execveat','wait4','waitid','exit','exit_group'}


def normalize(text,cwd,stage):
    pending={};calls=[];errors=[]
    for number,line in enumerate(text.splitlines(),1):
        match=LINE.match(line)
        if not match:
            if line.strip() and not any(x in line for x in ('+++ exited','+++ killed','--- SIG','strace: Process')):
                errors.append({'line':number,'unresolved':True,'reason':'unparsed trace line'})
            continue
        pid=int(match[1]);stamp=float(match[2]);body=match[3]
        if body.startswith(('+++','---')):continue
        if '<unfinished ...>' in body:
            pending[pid]=(stamp,body.replace('<unfinished ...>',''),number);continue
        if body.startswith('<... '):
            if pid not in pending:
                errors.append({'line':number,'unresolved':True,'reason':'orphan resumed syscall'});continue
            stamp,prefix,start=pending.pop(pid)
            body=prefix+body.split(' resumed>',1)[-1];number=start
        calls.append((stamp,number,pid,body))
    if pending:errors.append({'unresolved':True,'reason':'unfinished trace at EOF'})
    directories={};events=[]
    def state(pid):
        return directories.setdefault(pid,{'cwd':cwd})
    for stamp,number,pid,body in sorted(calls):
        name=body.split('(',1)[0]
        if name in {'clone','clone3','fork','vfork'}:
            child=re.search(r'=\s*(\d+)\s*$',body)
            if child:directories[int(child[1])]=state(pid) if 'CLONE_FS' in body else dict(state(pid))
            continue
        if name in PROCESS-{'execve','execveat'}:continue
        strings=QUOTED.findall(body)
        if not strings:
            # FD-only operations can still carry the canonical path under -yy.
            fdpaths=re.findall(r'<(/[^>]*)>',body)
            if fdpaths:
                for path in fdpaths:events.append({'stage':stage,'path':path.removesuffix(' (deleted)'),'operation':name,'line':number})
                if name=='fchdir' and re.search(r'=\s*0\s*$',body):state(pid)['cwd']=fdpaths[-1]
                continue
            errors.append({'line':number,'unresolved':True,'reason':'no canonical file path'});continue
        if name not in SIMPLE|AT:
            errors.append({'line':number,'unresolved':True,'reason':'unsupported file syscall '+name});continue
        try:path=ast.literal_eval(strings[0])
        except (ValueError,SyntaxError):
            errors.append({'line':number,'unresolved':True,'reason':'unsupported pathname encoding'});continue
        parent=state(pid)['cwd']
        if name in AT:
            prefix=body.split(strings[0],1)[0]
            directory=re.findall(r'<(/[^>]*)>',prefix)
            if directory:parent=directory[-1]
            elif 'AT_FDCWD' not in prefix and not Path(path).is_absolute():
                errors.append({'line':number,'unresolved':True,'reason':'unresolved directory FD'});continue
        resolved=Path(path) if Path(path).is_absolute() else Path(parent)/path
        # Successful opens disclose the resolved symlink target, not merely
        # the user-supplied name. Failed probes remain boundary events too.
        opened=re.search(r'=\s*\d+<(/[^>]*)>',body)
        if name in {'open','openat','openat2'} and opened:resolved=Path(opened[1].removesuffix(' (deleted)'))
        event={'stage':stage,'path':str(resolved),'operation':name,'line':number}
        if '"...' in body:event['truncated']=True;errors.append(dict(event,unresolved=True,reason='truncated pathname'))
        events.append(event)
        if name=='chdir' and re.search(r'=\s*0\s*$',body):state(pid)['cwd']=str(resolved)
    events+=errors
    return {'stage':stage,'stages':[stage],'collector_complete':bool(events) and not errors,
        'events':events,'unresolved_events':len(errors),'scope':'private filesystem-path trace; not complete rebuild/source/materialization proof'}


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--stage',required=True);ap.add_argument('--cwd',type=Path,required=True)
    ap.add_argument('--strace',type=Path,required=True,help='explicit pinned host-tool executable')
    ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('command',nargs=argparse.REMAINDER)
    args=ap.parse_args();command=args.command
    if command and command[0]=='--':command=command[1:]
    if not command or any(Path(x).name in {'adb','fastboot','edl'} for x in command):ap.error('explicit host-only build command required')
    if args.out.exists():ap.error('fresh private trace output required')
    os.umask(0o077);args.out.mkdir(parents=True)
    trace=args.out/'access.trace.private'
    with (args.out/'command.private.log').open('wb') as log:
        result=sp.run([str(args.strace),'-f','-ttt','-yy','-s','1048576','-e','trace=%file,process',
            '-o',str(trace),'--',*command],cwd=args.cwd,stdin=sp.DEVNULL,stdout=log,stderr=sp.STDOUT)
    report=normalize(trace.read_text(errors='strict'),str(args.cwd.resolve()),args.stage)
    report['command_returncode']=result.returncode
    report['collector_complete']=report['collector_complete'] and result.returncode==0
    (args.out/'accesses.private.json').write_text(json.dumps(report,indent=2)+'\n')
    print('Collected host stage; complete='+str(report['collector_complete'])+'; unresolved='+str(report['unresolved_events']))
    return 0 if report['collector_complete'] else 1


if __name__=='__main__':sys.exit(main())
