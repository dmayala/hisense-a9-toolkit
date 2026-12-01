#!/usr/bin/env python3
"""Three property controls and real boot-header argument placement, host only."""
import argparse
import importlib.util
import json
from pathlib import Path
import shlex
import subprocess as sp

HERE=Path(__file__).resolve().parent
CC='/nix/store/0ipbg2q4qyvxgypabjagh6i1hnnx8p1i-gcc-wrapper-14.3.0/bin/gcc'


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--boot',type=Path,required=True)
    ap.add_argument('--out',type=Path,required=True)
    a=ap.parse_args();work=a.out.resolve();work.mkdir(parents=True)
    source=HERE.parent/'boot-deadline/trial-complete.c'
    getprop=work/'fake-getprop';node=work/'cancel-node';test=work/'test-complete.c'
    test.write_text('#define _GNU_SOURCE\n#include <unistd.h>\n#define chroot(path) 0\n#define TRIAL_TEST 1\n#define TRIAL_GETPROP '+json.dumps(str(getprop))+'\n#define TRIAL_NODE '+json.dumps(str(node))+'\n#include '+json.dumps(str(source))+'\n#include <assert.h>\nint main(int argc,char **argv){bool expected=argc>1 && !strcmp(argv[1],"yes");bool got=boot_completed();assert(got==expected);if(got){assert(request_cancel());assert(node_value()==1);}else{assert(node_value()==0);}return 0;}\n')
    cmd=[CC,'-O2','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-Wno-unused-function','-Wno-unused-variable',str(test),'-o',str(work/'test-complete')]
    sp.run(cmd,check=True)
    checks=[]
    for value,expected in [('0','no'),('1','yes'),('1\njunk','no')]:
        node.write_text('0');getprop.write_text('#!/run/current-system/sw/bin/bash\nprintf "%s\\n" '+shlex.quote(value)+'\n');getprop.chmod(0o700)
        sp.run([str(work/'test-complete'),expected],check=True,timeout=3)
        checks.append(dict(value=value,expected=expected,status='PASS'))
    spec=importlib.util.spec_from_file_location('trial',HERE/'build-dogfood-trial.py')
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    raw=a.boot.read_bytes();new=m.commandline(raw,240)
    primary=new[64:576].split(b'\0')[0].decode().split()
    combined=primary+new[608:1632].split(b'\0')[0].decode().split()
    assert all(t in primary for t in ['a9_deadline=240','qcom_pon.beacon=2','enforcing=1','androidboot.init_fatal_reboot_target=bootloader'])
    assert [t for t in combined if t.startswith('a9_deadline=')]==['a9_deadline=240']
    assert not any(t.startswith('a9_deadline_selftest=') for t in combined)
    assert new[1632:]==raw[1632:]
    (work/'smoke.json').write_text(json.dumps(dict(property_cases=checks,primary_cmdline='PASS'),indent=2)+'\n')
    print('PASS: three real property-query/cancel controls and primary-header arguments')


if __name__=='__main__':main()
