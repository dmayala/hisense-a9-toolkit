#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build the A9 vkms camera/decoder minigbm core and a pure mock-DRM probe.

Reuse the pinned offline container, free-lock admission and source restoration
of the Wi-Fi native producer. This entry point never prepares or assembles images.
"""
import argparse
from pathlib import Path
import shutil
import wifi_native as native

MODULE='a9_rc1m_minigbm_gralloc'
TARGET='vendor/lib64/libminigbm_gralloc.so'


def targets(p):
    return [p['payload'],p['probe'],p['metadata'],
            p['out_dir']+'/soong/compliance-metadata/lineage_a9_gsi/compliance-metadata.db']


def build_script(p,stage):
    return native.build_script(p,stage,targets(p))


def collect(p,out):
    root=Path(p['root']);outputs={}
    for name,path in (('payload',p['payload']),('metadata',p['metadata'])):
        source=(root/path).resolve()
        if not source.is_relative_to(root/p['out_dir']) or not source.is_file():
            raise ValueError('gralloc native output absent: '+name)
        dest=out/'native-outputs'/Path(path).name;dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(source,dest)
        if native.sha(dest)!=native.sha(source):raise ValueError('gralloc output copy changed')
        outputs[name]={'path':str(dest),'sha256':native.sha(dest),'bytes':dest.stat().st_size}
    probe=(root/p['probe']).resolve()
    if not probe.is_relative_to(root/p['out_dir']) or not probe.is_file():raise ValueError('gralloc layout probe absent')
    dest=out/'native-outputs'/probe.name;shutil.copyfile(probe,dest)
    outputs['probe']={'path':str(dest),'sha256':native.sha(dest),'bytes':dest.stat().st_size}
    notice=out/'source-stage/aosp-notice/NOTICE.xml.gz'
    outputs['notice']={'path':str(notice),'sha256':native.sha(notice)}
    return outputs


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan',type=Path,required=True)
    parser.add_argument('--plan-sha256',required=True)
    parser.add_argument('--execute',action='store_true')
    args=parser.parse_args()
    if native.sha(args.plan)!=args.plan_sha256:parser.error('gralloc plan changed')
    p=native.load(args.plan)
    guard,selection=native.verify(p,'los-native-gralloc-plan','rc1m-gralloc/')
    if (Path(p['root'])/'.build-lock').read_text().strip()!='free':
        parser.error('LOS lock not free; do not break it')
    if not args.execute:
        print('Gralloc native read-only PASS; one patched vkms core plus non-shipped layout probe, offline container, local CID; no output consumed')
        return
    native.execute(p,args.plan_sha256,guard,selection,{
        'kind':'los-native-gralloc','module':MODULE,'target':TARGET,
        'owner_prefix':'rc1m-gralloc-native-','build_script':build_script,'collect':collect,
        'message':'Gralloc native build PASS; shared sources restored; one patched vkms core plus non-shipped layout probe and AOSP NOTICE'})


if __name__=='__main__':main()
