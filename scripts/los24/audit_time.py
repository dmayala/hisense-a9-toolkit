#!/usr/bin/env python3
"""Query the unchanged exact LOS24 policy for the R54 time service's operations."""
import argparse
import json
from pathlib import Path
import subprocess as sp
import make_a_ram as common
import timekeeping as time


def audit(bundle, out):
    out.mkdir()
    cc = Path('/nix/store/23wxjvr0712zdrjlkg3p4533g8f8g1if-gcc-wrapper-14.3.0/bin/gcc')
    lib = common.LOS/'out/soong/.intermediates/external/selinux/libsepol/libsepol/linux_glibc_x86_64_static/libsepol.a'
    command = [str(cc), '-B'+str(common.LOS/'prebuilts/clang/host/linux-x86/clang-r596125/bin'),
        '-fuse-ld=lld', '-O2', '-I'+str(common.LOS/'external/selinux/libsepol/include'),
        str(time.TIME/'policy-check.c'), str(lib), '-Wl,--wrap=sepol_polcap_getname', '-o', str(out/'policy-check')]
    sp.run(command, check=True)
    obj = lambda name: 'u:object_r:'+name+':s0'
    domain = lambda name: 'u:r:'+name+':s0'
    init, vendor_init, clock = map(domain, ('init','vendor_init','a9_time'))
    exe = obj('a9_time_exec')
    queries = [
        *[(init,exe,'file',p,'1') for p in ('execute','read','open','getattr')],
        (init,exe,'process','type_transition',clock),
        *[(init,clock,'process',p,'1') for p in ('transition','rlimitinh','siginh','noatsecure','sigkill')],
        *[(clock,exe,'file',p,'1') for p in ('entrypoint','execute','read','open','getattr','map')],
        (clock,init,'process','sigchld','1'),
        (clock,clock,'capability','sys_time','1'),
        *[(clock,obj('rtc_device'),'chr_file',p,'1') for p in ('open','read','getattr','ioctl')],
        (clock,obj('rtc_device'),'chr_file','write','0'),
        *[(clock,obj('a9_time_data_file'),'dir',p,'1') for p in ('open','read','getattr','search','write','add_name','remove_name')],
        *[(clock,obj('a9_time_data_file'),'file',p,'1') for p in ('create','open','read','write','getattr','rename','unlink')],
        *[(clock,clock,'anon_inode',p,'1') for p in ('create','getattr','read','write')],
        *[(clock,clock,'unix_dgram_socket',p,'1') for p in ('create','write','getattr')],
        (clock,obj('socket_device'),'dir','search','1'),
        (clock,obj('logdw_socket'),'sock_file','write','1'),
        (clock,domain('logd'),'unix_dgram_socket','sendto','1'),
        (clock,obj('system_file'),'dir','getattr','1'),
        *[(clock,obj(n),'dir','search','1') for n in ('system_data_root_file','vendor_data_file','device')],
        (vendor_init,obj('a9ml_prop'),'property_service','set','1'),
        *[(vendor_init,obj('a9_time_data_file'),'dir',p,'1') for p in ('create','search','setattr','relabelfrom','relabelto')],
        *[(clock,obj(n),'file','write','0') for n in ('vendor_persist_data_file','vendor_data_file','system_data_file')],
        (clock,obj('block_device'),'blk_file','write','0'),
    ]
    results = {}
    for profile, directory in [('mount-only','system-policy-check'),('initialize','initializer-policy-check')]:
        policy = bundle/directory/'policy'; rows = []
        with (out/(profile+'.log')).open('w') as log:
            for query in queries:
                result = sp.run([str(out/'policy-check'),str(policy),*query],capture_output=True,text=True)
                log.write(result.stdout+result.stderr)
                if result.returncode: raise ValueError('policy check failed: '+' '.join(query)+': '+result.stdout+result.stderr)
                rows.append(result.stdout.strip())
        results[profile] = dict(policy_sha256=common.sha(policy),query_count=len(rows),queries=rows,status='PASS')
    result = dict(status='PASS',command=command,query_library_sha256=common.sha(lib),
                  policy_bytes_modified=False,profiles=results)
    (out/'RESULT.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--bundle',type=Path,required=True);ap.add_argument('--out',type=Path,required=True)
    a=ap.parse_args();result=audit(a.bundle,a.out)
    print(json.dumps(dict(status=result['status'],queries={k:v['query_count'] for k,v in result['profiles'].items()})))

if __name__=='__main__': main()
