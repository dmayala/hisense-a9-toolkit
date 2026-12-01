# SPDX-License-Identifier: GPL-2.0-only
"""Release R7 policy: compiled trial deadline zero, paired native modules.

The ordinary QCOM watchdog source/arguments are preserved. No cmdline disarm
is used. The unique initialized data symbol is checked in vmlinux AND Image.
"""
import gzip
import json
from pathlib import Path
import re
import struct
from common import boot_parts, sha

SYMBOL='a9_release_trial_deadline'
DEFAULT='CONFIG_A9_BOOT_DEADLINE_DEFAULT_SECONDS'
TRIAL_ARGUMENT=re.compile(r'\ba9_deadline(?:_selftest)?\b')
VENDOR_BEACON=b'''# LOS24 R42: kernel also requires actual USB CONFIGURED before disarm.
on property:sys.boot_completed=1
    write /sys/module/a9_boot_deadline/parameters/boot_completed 1
'''

# Exact vendor-only command replacement from Byakuya 222f599f,
# scripts/los24/runtime-identity/delta.py:platform_data_parent.
VENDOR_DATA_PARENT = b'    mkdir /data/misc 01771 system misc\n'
PLATFORM_DATA_PARENT = b'    # Platform post-fs-data owns the encrypted /data/misc parent.\n'


def release_source(text):
    original='static unsigned int deadline = 300;'
    if text.count(original)!=1:raise ValueError('unexpected historical deadline initializer')
    return text.replace(original,'''/* Release default is compiled, never supplied by a boot argument.
 * Keep the zero in PROGBITS for the vmlinux/Image default-value audit. */
static unsigned int deadline __asm__("a9_release_trial_deadline")
\t__section(".data..a9_boot_deadline") = CONFIG_A9_BOOT_DEADLINE_DEFAULT_SECONDS;''')


def check_arguments(text):
    # Reject even an explicit =0: compiled default is the release mechanism.
    if TRIAL_ARGUMENT.search(text) or re.search(r'\ba9_boot_deadline\s*[.{]',text):
        raise ValueError('release boot arguments/configuration contain a trial-deadline override')


def clean_header(raw):
    boot_parts(raw)
    first_field=raw[64:576].split(b'\0',1)[0];extra_field=raw[608:1632].split(b'\0',1)[0]
    # Standard mkbootimg can split a long token at byte512, with no NUL in
    # the first field. Join that case directly. Terminated separate fields
    # have a word boundary; emitted headers explicitly preserve that boundary.
    separator=b'' if len(first_field)==512 else b' '
    command=(first_field+separator+extra_field).strip().decode('ascii')
    tokens=command.split()
    # Use the validator's predicate: androidboot.a9_deadline is a stale trial
    # marker too, even though it does not arm the kernel deadline itself.
    kept=[t for t in tokens if not TRIAL_ARGUMENT.search(t)]
    value=' '.join(kept);check_arguments(value)
    if tokens==kept:return raw,[]
    split=0
    for i in range(1,len(kept)+1):
        if len(' '.join(kept[:i]).encode())<=510:split=i
        else:break
    if len(value.encode())<=511:split=len(kept)
    first=' '.join(kept[:split]).encode();extra=' '.join(kept[split:]).encode()
    if len(extra)>1023:raise ValueError('release boot cmdline too long')
    if first and extra:first+=b' '
    header=bytearray(raw)
    header[64:576]=first.ljust(512,b'\0')
    header[608:1632]=extra.ljust(1024,b'\0')
    return bytes(header),[t for t in tokens if t not in kept]


def check_ramdisk(items):
    for name,fields,data in items:
        if b'/sys/module/a9_boot_deadline/parameters/boot_completed' in data:
            raise ValueError('release ramdisk still contains a trial completion beacon: '+name)
        if 'bootconfig' in name or 'cmdline' in name:
            check_arguments(data.decode())


def release_vendor_init(data):
    # R7's beacon is unconditional on the trial marker. Remove exactly the
    # measured action and the duplicate fscrypt parent command. Platform
    # post-fs-data still owns encrypted parent creation after installkey.
    # Preserve every other init byte and inode attribute.
    if data.count(VENDOR_BEACON)!=1:raise ValueError('expected exactly one R7 vendor trial completion action')
    if data.count(VENDOR_DATA_PARENT)!=1:
        raise ValueError('expected exactly one duplicate vendor /data/misc parent mkdir')
    changed=data.replace(VENDOR_BEACON,b'',1).replace(VENDOR_DATA_PARENT,PLATFORM_DATA_PARENT,1)
    check_ramdisk([('vendor/etc/init/hw/init.hlte556n.rc',[],changed)])
    return changed


def check_config(effective):
    if effective.get(DEFAULT)!='0':raise ValueError('release trial deadline default must compile to zero')
    if effective.get('CONFIG_BOOT_CONFIG','n')!='n':raise ValueError('release bootconfig must remain disabled')
    check_arguments(effective.get('CONFIG_CMDLINE',''))
    if effective.get('CONFIG_QCOM_WDT')!='y':raise ValueError('ordinary QCOM watchdog must remain built in')


def image_default(vmlinux,image):
    """Read the real ELF object, then the corresponding raw Image data word."""
    data=Path(vmlinux).read_bytes();raw=Path(image).read_bytes()
    if data[:6]!=b'\x7fELF\x02\x01' or struct.unpack_from('<H',data,18)[0]!=183:
        raise ValueError('native ARM64 little-endian vmlinux required')
    offset=struct.unpack_from('<Q',data,40)[0];size,count=struct.unpack_from('<HH',data,58)
    if size!=64 or not count or offset+size*count>len(data):raise ValueError('invalid vmlinux section table')
    sections=[struct.unpack_from('<IIQQQQIIQQ',data,offset+i*size) for i in range(count)]
    found={}
    for section in sections:
        if section[1]!=2:continue
        strings=sections[section[6]];names=data[strings[4]:strings[4]+strings[5]]
        if section[9]!=24 or section[5]%24:raise ValueError('invalid native symbol table')
        for pos in range(section[4],section[4]+section[5],24):
            name,info,other,index,value,length=struct.unpack_from('<IBBHQQ',data,pos)
            label=names[name:].split(b'\0',1)[0].decode()
            if label in (SYMBOL,'_text'):
                if label in found:raise ValueError('ambiguous native release symbol')
                found[label]=(index,value,length,info)
    if set(found)!={SYMBOL,'_text'}:raise ValueError('native release default or Image base symbol absent')
    index,address,length,info=found[SYMBOL]
    if not 0<index<len(sections) or length!=4 or info&15!=1:raise ValueError('release default must be one uint32 object')
    section=sections[index]
    if section[1]!=1 or not section[2]&2 or not section[3]<=address<=section[3]+section[5]-4:
        raise ValueError('release default must exist in allocated PROGBITS, not implicit BSS')
    position=section[4]+address-section[3];image_offset=address-found['_text'][1]
    if not 0<=image_offset<=len(raw)-4:raise ValueError('release default lies outside built Image')
    encoded=data[position:position+4]
    if len(encoded)!=4 or raw[image_offset:image_offset+4]!=encoded:raise ValueError('vmlinux/Image default bytes differ')
    default=struct.unpack('<I',encoded)[0]
    if default!=0:raise ValueError('built Image arms trial deadline by default: '+str(default))
    return {'status':'PASS','default_seconds':default,'symbol':SYMBOL,'Image_offset':image_offset,
        'Image_sha256':sha(image),'vmlinux_sha256':sha(vmlinux),
        'mechanism':'compiled zero default; no USB prerequisite or completion beacon; normal QCOM watchdog retained'}


def verify_package(package):
    package=Path(package);value=json.loads((package/'release-policy.json').read_text())
    raw=(package/'Image').read_bytes();offset=value['Image_offset']
    if value.get('status')!='PASS' or value.get('default_seconds')!=0 or value.get('symbol')!=SYMBOL:
        raise ValueError('successful compiled release-default proof required')
    if sha(package/'Image')!=value['Image_sha256'] or not 0<=offset<=len(raw)-4 or raw[offset:offset+4]!=bytes(4):
        raise ValueError('packaged Image default no longer binds the release proof')
    if gzip.decompress((package/'Image.gz').read_bytes())!=raw:raise ValueError('Image.gz differs from paired Image')
    return value


def check_tuple_result(result):
    if (result.get('reproducible') is not True or result.get('tuple_compatible') is not True or
        result.get('release_policy_pass') is not True or result.get('gnu_build_id_equal') is not True or
        result.get('functional_parity_pass') is not True or result.get('video_power_policy_pass') is not True or result.get('data_policy_pass') is not True or
        result.get('module_count')!=103 or result.get('differences')):
        raise ValueError('two reproducible paired Image/module builds with compiled-zero policy required; R7 ABI is diagnostic')
    runs=result.get('runs',[])
    if len(runs)!=2 or runs[0]['artifacts']!=runs[1]['artifacts'] or any(
        r.get('tuple_compatible') is not True or r.get('release_policy_pass') is not True or
        r.get('functional_parity_pass') is not True or r.get('video_power_policy_pass') is not True or r.get('data_policy_pass') is not True for r in runs):
        raise ValueError('two matching complete native tuple artifact inventories required')
    if not runs[0].get('gnu_build_id') or runs[0]['gnu_build_id']!=runs[1].get('gnu_build_id'):
        raise ValueError('two equal observed native GNU build-ids required')
    if not runs[0].get('Image_build_id_notes') or runs[0]['Image_build_id_notes']!=runs[1].get('Image_build_id_notes'):
        raise ValueError('all embedded Image GNU build-id notes must match across runs')
