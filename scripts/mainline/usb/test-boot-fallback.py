#!/usr/bin/env python3
"""Run the actual bounded fallback in cached Android mksh with fake time/USB."""
import os
from pathlib import Path
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
SYSROOT = Path('/home/user/A9-build/mainline/adsp/review77/manifest-sysroot/system')
QEMU = '/nix/store/va22pj11gdvzz2vzb8410f62lj53mjq2-qemu-user-10.1.0/bin/qemu-aarch64'
PRELUDE = r'''
set -eu
D=$1; G=$D/gadget; UDC=fixture.udc
boot=0; config=; sets=0; race=0; fail_read=0
now() { printf '%s.00 0\n' "$1" > "$D/uptime"; }
empty() { : > "$G/UDC"; : > "$D/kmsg"; }
getprop() {
    case "$1" in
        sys.boot_completed) printf '%s\n' "$boot" ;;
        sys.usb.config) printf '%s\n' "$config" ;;
        *) exit 1 ;;
    esac
}
setprop() {
    [ "$1" = sys.usb.config ] && [ "$2" = adb ]
    config=$2; sets=$((sets + 1))
    if [ "$race" = 1 ]; then printf 'normal.udc\n' > "$G/UDC"; fi
}
cat() {
    [ "$fail_read" = 0 ] || return 1
    value=
    IFS= read -r value < "$1" || :
    printf '%s' "$value"
}
now 123
empty
. "$D/fallback.sh"
'''
CASES = {
    '60s deadline and one attempt': r'''
now 182; a9ml_usb_boot_fallback ""
[ "$sets" = 0 ] && [ ! -s "$G/UDC" ] && [ ! -s "$D/kmsg" ]
now 183; a9ml_usb_boot_fallback ""
[ "$sets" = 1 ] && [ "$config" = adb ]
[ "$(cat "$G/UDC")" = fixture.udc ]
[ "$(cat "$D/kmsg")" = 'a9ml: usb fallback bind' ]
empty; now 300; a9ml_usb_boot_fallback ""
[ "$sets" = 1 ] && [ ! -s "$G/UDC" ] && [ ! -s "$D/kmsg" ]
''',
    'boot completion +20s or earlier 60s deadline': r'''
boot=1; now 133; a9ml_usb_boot_fallback ""
now 152; a9ml_usb_boot_fallback ""; [ ! -s "$G/UDC" ]
now 153; a9ml_usb_boot_fallback ""; [ "$(cat "$G/UDC")" = fixture.udc ]
now 123; . "$D/fallback.sh"; empty; boot=0
now 172; a9ml_usb_boot_fallback ""
boot=1; now 173; a9ml_usb_boot_fallback ""
now 182; a9ml_usb_boot_fallback ""; [ ! -s "$G/UDC" ]
now 183; a9ml_usb_boot_fallback ""; [ "$(cat "$G/UDC")" = fixture.udc ]
''',
    'normal binding permanently retires fallback': r'''
printf 'normal.udc\n' > "$G/UDC"
now 124; a9ml_usb_boot_fallback "normal.udc"
[ "$usb_fb_done" = 1 ] && [ "$(cat "$G/UDC")" = normal.udc ]
empty; now 183; a9ml_usb_boot_fallback ""
[ "$sets" = 0 ] && [ ! -s "$G/UDC" ] && [ ! -s "$D/kmsg" ]
''',
    'live bind checks including bind during setprop': r'''
printf 'normal.udc\n' > "$G/UDC"
now 183; a9ml_usb_boot_fallback ""
[ "$sets" = 0 ] && [ ! -s "$D/kmsg" ] && [ "$(cat "$G/UDC")" = normal.udc ]
now 123; . "$D/fallback.sh"; empty; config=none; race=1
now 183; a9ml_usb_boot_fallback ""
[ "$sets" = 1 ] && [ "$config" = adb ]
[ ! -s "$D/kmsg" ] && [ "$(cat "$G/UDC")" = normal.udc ]
''',
    'preserve active config; read failure never binds': r'''
config=mtp,adb; now 183; a9ml_usb_boot_fallback ""
[ "$sets" = 0 ] && [ "$config" = mtp,adb ] && [ "$(cat "$G/UDC")" = fixture.udc ]
now 123; . "$D/fallback.sh"; empty; fail_read=1; config=none
now 183; a9ml_usb_boot_fallback ""
[ "$sets" = 0 ] && [ "$usb_fb_done" = 1 ] && [ ! -s "$G/UDC" ] && [ ! -s "$D/kmsg" ]
fail_read=0; now 300; a9ml_usb_boot_fallback ""
[ "$sets" = 0 ] && [ ! -s "$G/UDC" ]
''',
}


def main():
    for name, case in CASES.items():
        with tempfile.TemporaryDirectory(prefix='a9-usb-fallback-') as temp:
            root = Path(temp)
            (root/'gadget').mkdir()
            code = (HERE/'boot-fallback.sh').read_text()
            # Only redirect kernel/proc paths; execute the shipped shell code.
            code = code.replace('/proc/uptime', '"$D/uptime"').replace('/dev/kmsg', '"$D/kmsg"')
            (root/'fallback.sh').write_text(code)
            sp.run([QEMU, '-L', '/', str(SYSROOT/'bin/linker64'), str(SYSROOT/'bin/sh'),
                    '-c', PRELUDE+case, 'test', str(root)], check=True, timeout=10,
                   env=dict(os.environ, LD_LIBRARY_PATH=str(SYSROOT/'lib64')))
        print('PASS: '+name, flush=True)


if __name__ == '__main__':
    main()
