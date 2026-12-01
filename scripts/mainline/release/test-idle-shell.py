#!/usr/bin/env python3
"""Execute changed daily shell paths in Android mksh with temporary files."""
from pathlib import Path
import os
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
MAIN = HERE.parent
QEMU = '/nix/store/va22pj11gdvzz2vzb8410f62lj53mjq2-qemu-user-10.1.0/bin/qemu-aarch64'
SYSROOT = Path('/home/user/A9-build/mainline/adsp/review77/manifest-sysroot/system')


def main():
    env = dict(os.environ, LD_LIBRARY_PATH=str(SYSROOT/'lib64'))
    with tempfile.TemporaryDirectory(prefix='a9-idle-shell-') as temporary:
        root = Path(temporary)
        code = (MAIN/'android/vendor/bin/a9ml-eink.sh').read_text()
        code = code.replace('SYS=${A9ML_SYS',
            'getprop() { [ "$1" != ro.vendor.a9ml.retain ] || echo 1; }\nSYS=${A9ML_SYS', 1)
        script = root/'eink.sh'; script.write_text(code)
        result = sp.run([QEMU, '-L', '/', str(SYSROOT/'bin/linker64'), str(SYSROOT/'bin/sh'), str(script), 'watch'],
            env=dict(env, A9ML_KMSG=str(root/'log'), A9ML_SYS=str(root/'missing-sys')),
            capture_output=True, text=True, timeout=5)
        assert result.returncode == 0, result.stderr
        assert 'kernel recovery remains active' in (root/'log').read_text()
        print('PASS Android daily EInk watcher exits before diagnostic sysfs read/poll')
        code = (MAIN/'usb/session-monitor-loop.sh').read_text()
        code = code.replace('/vendor/bin/a9ml-usb-state "$UDC"', '(sleep 0.1)')
        code = code.replace('    sleep 2', '    echo unexpected-poll; exit 9')
        code = code.replace('        usb_state_pid=\n        continue',
                            '        echo builtin-wait-returned; exit 0')
        script = root/'usb.sh'; script.write_text('usb_fb_done=1; UDC=test\n' + code)
        result = sp.run([QEMU, '-L', '/', str(SYSROOT/'bin/linker64'), str(SYSROOT/'bin/sh'), str(script)],
                        env=env, capture_output=True, text=True, timeout=5)
        assert result.returncode == 0 and 'builtin-wait-returned' in result.stdout
        assert 'unexpected-poll' not in result.stdout
        print('PASS Android USB owner waits without configfs/sleep poll after fallback')


if __name__ == '__main__':
    main()
