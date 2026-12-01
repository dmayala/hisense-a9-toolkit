#!/usr/bin/env python3
"""Stage unmodified CAF AIDL QTI service and three missing interface DSOs."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess as sp

import aidl_bootctl as aidl
import make_a_ram as common

MODULES = {
 'android.hardware.boot-V1-ndk.so': 'hardware/interfaces/boot/aidl/android.hardware.boot-V1-ndk',
 'android.hardware.boot@1.1.so': 'hardware/interfaces/boot/1.1/android.hardware.boot@1.1',
 'android.hardware.boot@1.0.so': 'hardware/interfaces/boot/1.0/android.hardware.boot@1.0',
}
SOURCES = ('hardware/qcom-caf/bootctrl/aidl/Android.bp',
 'hardware/qcom-caf/bootctrl/aidl/BootControl.cpp', 'hardware/qcom-caf/bootctrl/aidl/BootControl.h',
 'hardware/qcom-caf/bootctrl/aidl/main.cpp',
 'hardware/qcom-caf/bootctrl/1.1/libboot_control_qti/libboot_control_qti.cpp',
 'hardware/qcom-caf/bootctrl/1.1/libboot_control_qti/libboot_control_qti.h',
 'hardware/qcom-caf/bootctrl/gpt-utils/gpt-utils.cpp', 'hardware/qcom-caf/bootctrl/gpt-utils/gpt-utils.h',
 'hardware/qcom-caf/bootctrl/gpt-utils/recovery-ufs-bsg.cpp',
 'hardware/qcom-caf/bootctrl/gpt-utils/recovery-ufs-bsg.h',
 'hardware/interfaces/boot/1.1/default/boot_control/libboot_control.cpp',
 'bootable/recovery/bootloader_message/bootloader_message.cpp')


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out',type=Path,default=aidl.DEFAULT_PAYLOAD)
    ap.add_argument('--system',type=Path,default=Path('/share/build/los24-out/img/img35-system.img'))
    a=ap.parse_args()
    if not a.out.resolve().is_relative_to(aidl.DEFAULT_PAYLOAD.parent) or a.out.exists():
        ap.error('fresh directory under '+str(aidl.DEFAULT_PAYLOAD.parent)+' required')
    hal=common.load('aidl_stage_elf',common.REPO/'scripts/mainline/android/check-hal-needed.py')
    reader=hal.READELF
    root=common.LOS/'out/soong/.intermediates'
    sources={aidl.EXEC:root/'hardware/qcom-caf/bootctrl/aidl/android.hardware.boot-service.qti/android_vendor_arm64_armv8-a/android.hardware.boot-service.qti'}
    sources.update({'lib64/'+name:root/module/'android_vendor_arm64_armv8-a_shared'/name for name,module in MODULES.items()})
    a.out.mkdir(parents=True)
    records={}
    for dest,source in sources.items():
        dynamic=sp.check_output([str(reader),'-d',str(source)],text=True)
        output=a.out/dest;output.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(source,output)
        if common.sha(source)!=common.sha(output):
            raise ValueError('byte-identical native payload required: '+dest)
        if re.search(r'\((?:RUNPATH|RPATH)\)',dynamic):
            raise ValueError('native payload must use ordinary vendor/LLNDK paths: '+dest)
        records[dest]=dict(source=str(source),source_sha256=common.sha(source),sha256=common.sha(output),
                           needed=re.findall(r'\(NEEDED\).*?\[(.*?)\]',dynamic),runpath=None,elf_rewritten=False)
    manifest=dict(protocol='caf-qti-aidl-bootctl-payload-v2',files={n:r['sha256'] for n,r in records.items()},
        artifacts=records,source={n:common.sha(common.LOS/n) for n in SOURCES},
        system_sha256=common.sha(a.system),
        build_backend='unmodified hardware/qcom-caf/bootctrl/aidl with static libgptutils.qti',
        libraries='Existing vendor runtime and paired SYSTEM LLNDK; only three absent boot interface DSOs added',
        phone_access=False,runtime_qualified=False)
    (a.out/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(json.dumps(manifest,indent=2))

if __name__=='__main__': main()
