"""Stock QTI boot-success HAL payload; host reads only, no device/GPT I/O."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess as sp
import zipfile
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
SERVICE = 'bin/hw/android.hardware.boot@1.1-service'
RC = 'etc/init/android.hardware.boot@1.1-service.rc'
VINTF = 'etc/vintf/manifest/android.hardware.boot@1.1.xml'
HW = 'etc/init/hw/init.hlte556n.rc'
FSTAB = 'etc/fstab.hlte556n'
PRIVATE = 'lib64/a9-boot'
LD_PATH = '/vendor/' + PRIVATE + ':/vendor/lib64'
MISC = b'/dev/block/by-name/misc /misc emmc defaults defaults'
START = b'    start vendor.boot-hal-1-1\n'
ALIAS = b'    symlink /dev/block/platform/soc@0/4804000.ufshc /dev/block/bootdevice\n'


def append_contexts(data):
    # Label whole UFS LUNs only. Partitions, including NV/persist, retain their
    # existing types. QTI updates paired-slot GPT attributes, not just misc.
    for disk in 'abcde':
        path = '/dev/block/sd' + disk
        line = (path + ' u:object_r:a9_bootctrl_gpt_device:s0').encode()
        old = [x for x in data.splitlines() if x.split()[:1] == [path.encode()]]
        if old and old != [line]:
            raise ValueError('conflicting whole-LUN context: ' + path)
        if not old:
            data += b'\n' + line + b'\n'
    return data


def payload(read, stock_read):
    assets = json.loads((HERE / 'assets.json').read_text())
    result = {}
    for name, digest in assets.items():
        data = stock_read(name)
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError('stock boot-control input mismatch: ' + name)
        dest = PRIVATE + '/' + Path(name).name if name.startswith('lib64/') and '/hw/' not in name else name
        result[dest] = data
    # R's QTI backend imports libbase's std::string Basename ABI. The default
    # vendor libbase is newer; keep the R ABI local to this service. Its matching
    # libcutils is needed too: the default libcutils imports newer Tokenize.
    result[RC] = result[RC].rstrip(b'\n') + (
        '\n    setenv LD_LIBRARY_PATH ' + LD_PATH + '\n').encode()
    # The pinned stock fragment must declare exactly the intended HAL.
    root = ET.fromstring(result[VINTF])
    hals = root.findall('hal')
    if len(hals) != 1 or hals[0].findtext('name') != 'android.hardware.boot' or hals[0].findtext('fqname') != '@1.1::IBootControl/default':
        raise ValueError('unexpected boot-control manifest')
    # Start before the manually invoked vold mount, after bootdevice exists.
    # Normal class early_hal startup can otherwise occur after that worker.
    hw = read(HW).replace(START, b'')
    if hw.count(ALIAS) != 1:
        raise ValueError('one mainline UFS bootdevice alias required')
    result[HW] = hw.replace(ALIAS, ALIAS + START)
    fstab = read(FSTAB)
    rows = [l.split() for l in fstab.splitlines() if l.split() and not l.lstrip().startswith(b'#') and len(l.split()) > 1 and l.split()[1] == b'/misc']
    if rows and rows != [MISC.split()]:
        raise ValueError('conflicting misc fstab row')
    # bootcontrol_init's Virtual A/B message helper locates misc through fstab.
    result[FSTAB] = fstab if rows else fstab.rstrip(b'\n') + b'\n' + MISC + b'\n'
    fc = append_contexts(read('etc/selinux/vendor_file_contexts'))
    private_context = b'/vendor/lib64/a9-boot(/.*)? u:object_r:vendor_file:s0'
    if private_context not in fc.splitlines():
        fc += b'\n' + private_context + b'\n'
    result['etc/selinux/vendor_file_contexts'] = fc
    contexts = 'etc/selinux/vendor_hwservice_contexts'
    hc = read(contexts)
    line = b'android.hardware.boot::IBootControl u:object_r:hal_bootctl_hwservice:s0'
    old = [x.split() for x in hc.splitlines() if x.split()[:1] == [line.split()[0]]]
    if old and old != [line.split()]:
        raise ValueError('conflicting boot-control hwservice label')
    result[contexts] = hc if old else hc + b'\n' + line + b'\n'
    return result


def interfaces(apex, work):
    """Install HIDL interfaces plus a service-private, matching R ABI bundle.

    Reuse the matching GSI VNDK30 APEX pinned by Gatekeeper; do not change the
    vendor's global linker namespace or depend on platform-private libraries.
    """
    pin = json.loads((HERE/'interfaces.json').read_text())
    with Path(apex).open('rb') as src:
        if hashlib.file_digest(src, 'sha256').hexdigest() != pin['apex_sha256']:
            raise ValueError('boot-control interface APEX mismatch')
    image = Path(work)/'boot-interfaces.img'
    result = {}
    try:
        with zipfile.ZipFile(apex) as archive, archive.open('apex_payload.img') as src, image.open('xb') as dest:
            shutil.copyfileobj(src, dest)
        for name, digest in pin['members'].items():
            data = sp.check_output(['debugfs','-R','cat /'+name,str(image)],stderr=sp.DEVNULL)
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError('boot-control interface mismatch: '+name)
            result[PRIVATE + '/' + Path(name).name] = data
        for name, digest in pin['private_members'].items():
            data = sp.check_output(['debugfs','-R','cat /'+name,str(image)],stderr=sp.DEVNULL)
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError('boot-control private ABI mismatch: '+name)
            result[PRIVATE + '/' + Path(name).name] = data
    finally:
        image.unlink(missing_ok=True)
    return result
