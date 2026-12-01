#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build the camera transport with a Binder domain matching its AIDL allocator.

Reuse the pinned offline container, free-lock admission and source restoration
of the Wi-Fi native producer. This entry point never prepares or assembles images.
"""
import argparse
from pathlib import Path
import shutil
import wifi_native as native

MODULE='a9_rc1m_camera_provider'
TARGET='vendor/bin/hw/android.hardware.camera.provider@2.4-service.a9'


def targets(p):
    return [p['payload'],p['metadata'],
            p['out_dir']+'/soong/compliance-metadata/lineage_a9_gsi/compliance-metadata.db']


def build_script(p,stage):
    return native.build_script(p,stage,targets(p))


def collect(p,out):
    root=Path(p['root']);outputs={}
    for name,path in (('payload',p['payload']),('metadata',p['metadata'])):
        source=(root/path).resolve()
        if not source.is_relative_to(root/p['out_dir']) or not source.is_file():
            raise ValueError('camera native output absent: '+name)
        dest=out/'native-outputs'/Path(path).name;dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(source,dest)
        if native.sha(dest)!=native.sha(source):raise ValueError('camera output copy changed')
        outputs[name]={'path':str(dest),'sha256':native.sha(dest),'bytes':dest.stat().st_size}
    notice=out/'source-stage/aosp-notice/NOTICE.xml.gz'
    outputs['notice']={'path':str(notice),'sha256':native.sha(notice)}
    return outputs


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan',type=Path,required=True)
    parser.add_argument('--plan-sha256',required=True)
    parser.add_argument('--execute',action='store_true')
    args=parser.parse_args()
    if native.sha(args.plan)!=args.plan_sha256:parser.error('camera plan changed')
    p=native.load(args.plan)
    guard,selection=native.verify(p,'los-native-camera-plan','rc1m-camera/')
    if (Path(p['root'])/'.build-lock').read_text().strip()!='free':
        parser.error('LOS lock not free; do not break it')
    if not args.execute:
        print('Camera native read-only PASS; one transport, offline container, local CID; no output consumed')
        return
    native.execute(p,args.plan_sha256,guard,selection,{
        'kind':'los-native-camera','module':MODULE,'target':TARGET,
        'owner_prefix':'rc1m-camera-native-','build_script':build_script,'collect':collect,
        'message':'Camera native build PASS; shared sources restored; one transport and AOSP NOTICE'})


if __name__=='__main__':main()
