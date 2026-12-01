#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""RC1-H3: one distribution decision per H2 gap, with explicit exceptions.

Classification is a release policy, not a fabricated native build receipt.
Pending RC1-G and LOS compliance dependencies remain visible to final gates.
"""
import argparse
import hashlib
import json
import functools
from pathlib import Path
import public_firmware

HERE = Path(__file__).resolve().parent
POLICY = HERE/'notices/distribution-policy.json'
GPL_TEXTS = ['kernel/COPYING', 'kernel/preferred/GPL-2.0', 'kernel/exceptions/Linux-syscall-note',
             'kernel/preferred/LGPL-2.1', 'kernel/preferred/BSD-2-Clause',
             'kernel/preferred/BSD-3-Clause']
APACHE_TEXT = 'kernel/dual/Apache-2.0'
PUBLIC_FW_PATHS={'/'+r['path'] for r in public_firmware.pin()['files']}


@functools.lru_cache(maxsize=1)
def policy():
    return json.loads(POLICY.read_text())


def claim(path, digest, prior=None):
    """Apply the declared policy without confusing dependency coverage with GO."""
    row=next((r for r in policy()['files'] if r['path']==path),None)
    bucket,reason=decision(path,path.startswith('/boot/'))
    if bucket=='public-linux-firmware':return public_firmware.claim(path,digest)
    if bucket=='owner-supplied':return None  # owner_scope supplies provenance.
    if bucket=='project-apache':
        oldtexts=(prior or {}).get('texts',[])
        owned=json.loads((HERE/'notices/owned-source-map.json').read_text())
        mapping=next((r for r in owned['files'] if r['path']==path),None)
        return {'sha256':digest,'status':'covered','component':'A9 project integration',
            'spdx':'Apache-2.0','source':{'policy':'RC1-H3 project-owner Apache-2.0 grant',
                'path':path,'built_source_mapping':mapping,'prior_attribution':(prior or {}).get('source')},
            'copyright_evidence':{'project_owner_authorization':'RC1-H3 assignment',
                'upstream_terms_preserved':True,'prior':(prior or {}).get('copyright_evidence')},
            'texts':list(dict.fromkeys([APACHE_TEXT,'project/NOTICE',*oldtexts]))}
    if bucket=='gpl-via-rc1g':
        return {'sha256':digest,'status':'covered-pending-RC1-G','component':'GPL via RC1-G',
            'source':{'policy':'RC1-H3','clean_rebuild':'/share/build/los24-rc1g-kenpachi-r2',
                      'published_export_required':True,'tuple_validation_required':True},
            'copyright_evidence':{'policy_dependency':'RC1-G clean published-source build; preserve applicable upstream ramdisk terms'},
            'texts':GPL_TEXTS}
    if bucket=='los24-compliance':
        # Existing exact CF/source coverage remains valid. The policy closes
        # the requested 618 gaps; a broad filename family does not invalidate
        # a previously qualified producing-source receipt.
        if row is None: return None
        receipt=HERE/'notices/los24-compliance.json'
        selected=json.loads(receipt.read_text()) if receipt.exists() else {}
        bound=next((r for r in selected.get('bindings',[]) if r['path']==path),{})
        complete=(selected.get('status')=='PASS' and bound.get('retained_sha256')==digest and
                  bound.get('status')=='producer-byte-match' and selected.get('native_notice_sha256'))
        return {'sha256':digest,'status':'covered' if complete else 'covered-pending-LOS24-compliance',
            'component':'LOS24 producing-module compliance',
            'source':{'module_hint':module_hint(path),'binding':bound,'mode':selected.get('mode','pending-r4')},
            'copyright_evidence':{'metadata_source':'build-generated meta_lic; native textnotice/listshare resolution required'},
            'texts':['los24-compliance/NOTICE.txt'] if complete else []}
    return None

EXTERNAL_NAMES = {'rmtfs', 'tqftpserv', 'diag-router', 'qrtr-lookup', 'iw',
    'libEGL_mesa.so', 'libGLESv1_CM_mesa.so', 'libGLESv2_mesa.so',
    'vulkan.adreno.so', 'libgallium_dri.so', 'libcamera.so', 'camera.default.so',
    'ipa_soft_simple.so', 'soft_ipa_proxy', 'regulatory.db', 'regulatory.db.p7s'}
OWN_NATIVE = {'codec2-one-frame', 'venus-one-frame', 's1-listener', 's2-sns-probe'}
OWN_HAL = {'android.hardware.gnss-service.a9', 'android.hardware.radio-service.a9',
    'android.hardware.sensors-service.a9', 'android.hardware.thermal-service.a9',
    'android.hardware.usb.gadget-service.a9', 'android.hardware.vibrator-service.a9'}
OEM_CONFIGS = {'/vendor/etc/gpfspath_oem_config.xml', '/vendor/etc/seccomp_policy/imsrtp.policy'}
AOSP_CONFIGS = {'audio_effects.xml', 'audio_policy_engine_configuration.xml',
    'audio_policy_volumes.xml', 'bluetooth_with_le_audio_policy_configuration_7_0.xml',
    'cgroups.json', 'task_profiles.json', 'media_codecs_c2.xml',
    'media_codecs_google_audio.xml', 'media_codecs_google_telephony.xml', 'passwd', 'group'}


def decision(path, boot=False):
    name = Path(path).name
    if path in PUBLIC_FW_PATHS:
        return 'public-linux-firmware', 'coordinator public linux-firmware decision; exact 20250917 tarball/file/WHENCE pins, never owner or private cache inputs'
    if boot or path.startswith('/vendor/lib/modules/'):
        return 'gpl-via-rc1g', 'kernel/boot closure delegated to the clean published-source RC1-G tuple'
    if (path.startswith('/vendor/etc/sensors/') or path in OEM_CONFIGS or
        name.startswith('vendor.qti.') or
        (path.startswith('/vendor/firmware/') and name not in EXTERNAL_NAMES and not name.endswith('SHA256SUMS'))):
        return 'owner-supplied', 'stock OEM payload excluded from public distribution; acquire from owner firmware'
    if name in EXTERNAL_NAMES or path.startswith('/vendor/share/libcamera/'):
        return 'unclassified', 'standalone third-party upstream component; no LOS24 producer established by classification'
    if (name.startswith(('a9-', 'a9ml-', 'liba9-')) or name in OWN_NATIVE or name in OWN_HAL or
        path == '/vendor/build.prop' or path.startswith('/vendor/overlay/A9') or
        path.startswith(('/vendor/etc/a9-', '/vendor/etc/libcamera/', '/vendor/firmware/a9')) or
        name in {'fstab.default', 'fstab.hlte556n', 'mixer_paths_a9.xml',
                 'primary_audio_policy_configuration.xml', 'thermal-a9.conf',
                 'thermal-a9.kernel-image.sha256', 'ueventd.rc', 'gpio-keys.kl'} or
        (path.startswith('/vendor/etc/init/') and name != 'boringssl_self_test.rc') or
        path.startswith('/vendor/etc/selinux/') or
        (path.startswith('/vendor/etc/vintf/') and ('a9' in name or 'fingerprint' in name)) or
        path.startswith('/vendor/etc/wifi/') or path == '/vendor/etc/bluetooth/firmware.sha256'):
        return 'project-apache', 'our release integration, configuration, helper or overlay; project Apache-2.0 grant'
    if (path.startswith(('/vendor/lib64/', '/vendor/apex/', '/vendor/bin/hw/',
                         '/vendor/etc/aidl/', '/vendor/etc/vintf/', '/vendor/etc/permissions/')) or
        name in AOSP_CONFIGS or name == 'boringssl_self_test.rc' or
        path.startswith('/vendor/etc/seccomp_policy/android.hardware.')):
        return 'los24-compliance', 'bind the producing LOS24 module and use its native compliance graph/texts'
    return 'unclassified', 'no distribution policy rule applies'


def module_hint(path):
    name = Path(path).name
    if name.endswith('.so'):
        return name[:-3]
    return {'android.hardware.camera.provider@2.4-service.a9':'android.hardware.camera.provider@2.4-service_64',
            'android.hardware.audio.service-aidl.a9':'android.hardware.audio.service-aidl',
            'android.hardware.graphics.allocator-service.minigbm':'android.hardware.graphics.allocator-service.minigbm',
            'android.hardware.health-service.cuttlefish':'android.hardware.health-service.cuttlefish'}.get(name,name)


def classify(gaps):
    rows = []
    for part in ('vendor','boot'):
        for original in gaps[part]:
            path = original['path'] if part == 'vendor' else '/boot/'+original['path']
            bucket, reason = decision(path, part == 'boot')
            row = {'path':path, 'sha256':original['sha256'], 'bucket':bucket, 'reason':reason}
            if bucket == 'gpl-via-rc1g':
                row.update(status='covered-pending-RC1-G', texts=GPL_TEXTS,
                    dependency='/share/build/los24-rc1g-kenpachi-r2',
                    qualification='dependency bucket, not a relicensing of Apache init, public keys or e2fsck; retain original applicable terms')
            elif bucket == 'los24-compliance':
                row.update(status='covered-pending-LOS24-compliance', module_hint=module_hint(path))
            elif bucket == 'owner-supplied':
                row.update(status='owner-supplied', redistributed=False)
            elif bucket == 'public-linux-firmware':
                row.update(status='covered-pending-public-linux-firmware',
                           source='linux-firmware tag 20250917; verified upstream archive and full WHENCE/licences required')
            elif bucket == 'project-apache':
                row.update(status='covered', spdx='Apache-2.0', texts=[APACHE_TEXT])
            else:
                row.update(status='requires-coordinator-policy')
            rows.append(row)
    if len(rows) != 618 or len({r['path'] for r in rows}) != len(rows):
        raise ValueError('expected exactly the 618 unique accepted H2 gap rows')
    return rows


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--gaps',type=Path,required=True)
    p.add_argument('--out',type=Path,default=POLICY)
    args=p.parse_args();rows=classify(json.loads(args.gaps.read_text()))
    counts={b:sum(r['bucket']==b for r in rows) for b in sorted({r['bucket'] for r in rows})}
    value={'schema':1, 'scope':'all618 accepted H2 gaps, each exactly once',
        'input_sha256':hashlib.sha256(args.gaps.read_bytes()).hexdigest(), 'counts':counts,
        'empty_policy':'zero-length files never match an owner content hash; designated owner paths remain excluded',
        'files':rows, 'unclassified':[r['path'] for r in rows if r['bucket']=='unclassified']}
    args.out.write_text(json.dumps(value,indent=2)+'\n');print(json.dumps(counts,indent=2))


if __name__=='__main__':main()
