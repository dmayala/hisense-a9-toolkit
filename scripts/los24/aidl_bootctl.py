"""CAF QTI AIDL BootControl payload and persistent image transformation."""
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import make_a_ram as common

DEFAULT_PAYLOAD = Path('/home/user/A9-build/los24/kenpachi-r53/payload')
EXEC = 'bin/hw/android.hardware.boot-service.qti'
RC = 'etc/init/android.hardware.boot-service.qti.rc'
XML = 'etc/vintf/manifest/android.hardware.boot-service.qti.xml'
OLD_RC = 'etc/init/android.hardware.boot@1.1-service.rc'
OLD_XML = 'etc/vintf/manifest/android.hardware.boot@1.1.xml'
HW = 'etc/init/hw/init.hlte556n.rc'
FC = 'etc/selinux/vendor_file_contexts'
LIBRARIES = {
    'lib64/android.hardware.boot-V1-ndk.so',
    'lib64/android.hardware.boot@1.1.so',
    'lib64/android.hardware.boot@1.0.so',
}
HERE = Path(__file__).resolve().parent


def payload(directory=DEFAULT_PAYLOAD):
    manifest = json.loads((directory/'MANIFEST.json').read_text())
    files = {}
    for name, pin in manifest['files'].items():
        if name.startswith('/') or '..' in Path(name).parts:
            raise ValueError('unsafe payload member')
        source = directory/name
        if common.sha(source) != pin:
            raise ValueError('AIDL payload differs: '+name)
        files[name] = source.read_bytes()
    if set(files) != {EXEC} | LIBRARIES:
        raise ValueError('unexpected payload members')
    return files


def changes(read, files):
    """Replace the HIDL service; leave inert stock binaries and GPT policy intact."""
    hw = read(HW)
    old = b'    start vendor.boot-hal-1-1\n'
    if hw.count(old) != 1:
        raise ValueError('one existing QTI BootControl start required')
    root = ET.fromstring(read(OLD_XML))
    hals = root.findall('hal')
    if len(hals) != 1 or hals[0].findtext('name') != 'android.hardware.boot':
        raise ValueError('expected dedicated HIDL boot fragment')
    fc = read(FC)
    if b'/vendor/bin/hw/android\\.hardware\\.boot-service\\.qti ' in fc:
        raise ValueError('AIDL bootctl already installed')
    fc = fc.rstrip()+b'\n'+(
        b'/vendor/bin/hw/android\\.hardware\\.boot-service\\.qti u:object_r:hal_bootctl_default_exec:s0\n')
    extra = {HW: hw.replace(old, b'    start vendor.boot-qti\n'), FC: fc,
             RC: (HERE/'init.a9-aidl-bootctl.rc').read_bytes(),
             XML: (HERE/'aidl-bootctl.xml').read_bytes()}
    return files | extra, {OLD_RC, OLD_XML}


def metadata(files):
    return {name: dict(mode='0755' if name == EXEC else '0644', uid='0', gid='0',
                       label='u:object_r:hal_bootctl_default_exec:s0' if name == EXEC
                             else 'u:object_r:vendor_configs_file:s0' if name.startswith('etc/')
                             else 'u:object_r:vendor_file:s0') for name in files if name != HW and name != FC}


DIRECTORIES = {}
