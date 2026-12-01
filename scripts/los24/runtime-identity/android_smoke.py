#!/usr/bin/env python3
"""Same host groups with retained Android mksh/awk/Toybox; no phone access."""
from pathlib import Path
import json
import os
import shlex
import shutil
import struct
import subprocess as sp
import tempfile

HERE=Path(__file__).resolve().parent
Q='/nix/store/abpmwxx8hzfv201mjri0bxmg4jsf4gw9-qemu-10.1.0/bin/qemu-aarch64'
SYS=Path('/home/user/A9-build/mainline/android/dl/cf_arm64_x/tf/VENDOR_BOOT/RAMDISK/system')
AWK=Path('/home/user/A9-build/los24-r131/compare/r131/bin/awk')


def main():
    with tempfile.TemporaryDirectory(prefix='rc1a-android-',dir='/home/user/A9-build/los24-rc1/byakuya') as temp:
        wrappers=Path(temp)/'wrappers'; wrappers.mkdir()
        # Archive extraction retained 0644 modes. QEMU requires executable
        # target files, including the explicit Android loader. Normalize only
        # these private copies, never cached input artifacts.
        binaries=Path(temp)/'bin'; binaries.mkdir()
        for name,source in [('linker64',SYS/'bin/linker64'),('sh',SYS/'bin/sh'),
                            ('toybox',SYS/'bin/toybox'),('awk',AWK)]:
            dest=binaries/name; shutil.copyfile(source,dest);dest.chmod(0o700)
        linker=binaries/'linker64'
        bash=shutil.which('bash');assert bash
        for app in ('od','stat','sed','tr','find','du','cp','mkdir','rm','head','wc','dd','timeout','awk','flock','mv','readlink','ln','grep','cat','sort','tar','sha256sum','rmdir','chmod'):
            if app=='awk':
                raw=AWK.read_bytes();off=struct.unpack_from('<Q',raw,32)[0];size,n=struct.unpack_from('<HH',raw,54)
                dynamic=any(struct.unpack_from('<I',raw,off+i*size)[0]==3 for i in range(n))
                cmd=[Q,'-L','/',str(linker),str(binaries/'awk')] if dynamic else [Q,str(binaries/'awk')]
            else: cmd=[Q,'-L','/',str(linker),str(binaries/'toybox'),app]
            script=wrappers/app
            script.write_text('#!'+bash+'\nexec '+shlex.join(cmd)+' "$@"\n');script.chmod(0o700)
        env=dict(os.environ,LD_LIBRARY_PATH=str(SYS/'lib64'),PATH=str(wrappers)+':'+os.environ['PATH'],
            A9_IDENTITY_TEST_SHELL=json.dumps([Q,'-L','/',str(linker),str(binaries/'sh')]))
        probe=sp.run([*json.loads(env['A9_IDENTITY_TEST_SHELL']),'-c','echo RC1A_ANDROID_SHELL_READY'],
            env=env,text=True,capture_output=True,timeout=10)
        if probe.returncode or probe.stdout.strip()!='RC1A_ANDROID_SHELL_READY':
            raise RuntimeError('Android shell startup failed: '+probe.stderr)
        sp.run([shutil.which('python3'),str(HERE/'test_identity.py')],env=env,check=True,timeout=180)


if __name__=='__main__':main()
