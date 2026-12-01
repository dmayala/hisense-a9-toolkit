#!/usr/bin/env python3
"""Stage the daily vendor's USB init migration and brightness correction. Host only.

Keep the platform init.usb.configfs.rc and the USB state/wake bridge. Withdraw
the gadget HAL so UsbDeviceManager selects UsbHandlerLegacy. No phone I/O.
"""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
HARDWARE = 'etc/init/hw/init.hlte556n.rc'
USB_RC = 'etc/init/hw/init.a9.usb.rc'
HAL_RC = 'etc/init/android.hardware.usb.gadget-service.a9.rc'
MANIFEST = 'etc/vintf/manifest/android.hardware.usb.gadget-service.a9.xml'
HELPER = 'bin/a9ml-usb.sh'
MONITOR = 'bin/a9ml-usb-state'
NDK_BIN = Path('/nix/store/f2n16g0sj97brhnfvj6wavpgv0qix94b-android-sdk-ndk-27.0.12077973/libexec/android-sdk/ndk/27.0.12077973/toolchains/llvm/prebuilt/linux-x86_64/bin')


def build_monitor(output, source=None):
    subprocess.run([str(NDK_BIN/'aarch64-linux-android34-clang'), '-std=c11', '-O2',
                    '-Wall', '-Wextra', '-Werror', '-fPIE', '-pie',
                    '-fstack-protector-strong', '-D_FORTIFY_SOURCE=2',
                    '-Wl,-z,relro,-z,now', '-Wl,--build-id=sha1',
                    str(source or HERE/'udc-state-monitor.c'), '-o', str(output)], check=True)
    subprocess.run([str(NDK_BIN/'llvm-strip'), '--strip-unneeded', str(output)], check=True)


def payload(read):
    hardware = read(HARDWARE).decode()
    # Import through hardware.rc, BEFORE the platform configfs rc. AOSP init
    # imports hardware.rc first; ordinary vendor/etc/init/*.rc loads too late.
    line = 'import /vendor/' + USB_RC + '\n'
    if line not in hardware:
        hardware = line + hardware
    # The AOSP ffs.ready action binds early ADB after its descriptors exist.
    # Keep the volatile key directory, early adbd, controller and FFS mounts.
    hardware = hardware.replace('    write /config/usb_gadget/g1/UDC ${sys.usb.controller}\n', '')
    hardware = re.sub(r'^    exec_background [^\n]+ -- /system/bin/settings put system screen_brightness(?:_mode)? [^\n]+\n',
                      '', hardware, flags=re.M)
    # Drop an empty action after deleting only the brightness commands.
    hardware = re.sub(r'^on property:sys.boot_completed=1 && property:ro.a9ml.vendor=1\n(?=\s*\non |\s*\nservice |\s*$)',
                      '', hardware, flags=re.M)
    helper = read(HELPER).decode()
    # The daily helper only discovers the UDC and reports UDC state. Preserve
    # its CONFIGURED_REFRESH and SUSPENDED handling, including wake-vote repair.
    helper = helper.replace('setprop sys.usb.configfs 2\n', '')
    helper = helper.replace('# Release USB HAL handoff and generation-deduplicated compatibility uevents.',
                            '# UDC discovery and generation-deduplicated USB state/wake compatibility.')
    helper = helper.replace('# HAL switches can leave the property/bind/FFS values unchanged between polls.',
                            '# A short composition switch can fall entirely between polls.')
    if '# Begin bounded USB fallback\n' not in helper:
        helper = helper.replace('i=0\n', (HERE/'boot-fallback.sh').read_text()+'\ni=0\n', 1)
        anchor = '    bound=$(cat "$G/UDC" 2>/dev/null)\n'
        if helper.count(anchor) != 1:
            raise ValueError('daily USB helper poll anchor changed')
        helper = helper.replace(anchor, anchor+'    a9ml_usb_boot_fallback "$bound"\n')
    head, separator, _ = helper.partition('G=/config/usb_gadget/g1\n')
    if not separator:
        raise ValueError('daily USB helper gadget anchor changed')
    helper = head + (HERE/'session-monitor-loop.sh').read_text()
    with tempfile.TemporaryDirectory(prefix='a9-usb-state-build-') as temporary:
        binary = Path(temporary)/'a9ml-usb-state'
        build_monitor(binary)
        monitor = binary.read_bytes()
    return {
        HARDWARE: hardware.encode(),
        USB_RC: (HERE/'init.a9.usb.rc').read_bytes(),
        HELPER: helper.encode(),
        MONITOR: monitor,
        HAL_RC: b'# USB functions are owned by platform init.usb.configfs.rc + hw/init.a9.usb.rc.\n'
                b'# No gadget HAL service: keep UsbDeviceManager on UsbHandlerLegacy.\n',
        MANIFEST: b'<manifest version="1.0" type="device">\n'
                  b'    <!-- No gadget HAL: use the platform USB init property protocol. -->\n'
                  b'</manifest>\n',
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--base-vendor', type=Path, required=True)
    ap.add_argument('--overlay', type=Path, required=True)
    args = ap.parse_args()

    def read(name):
        p = subprocess.run(['debugfs', '-R', 'cat /'+name, str(args.base_vendor)],
                           capture_output=True, check=True)
        if not p.stdout or b'File not found' in p.stderr:
            raise ValueError('missing vendor member: '+name)
        return p.stdout

    for name, data in payload(read).items():
        dest = args.overlay/name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)


if __name__ == '__main__':
    main()
