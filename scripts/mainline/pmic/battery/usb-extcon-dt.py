#!/usr/bin/env python3
"""Link the R128 legacy QCOM glue to PMI632's extcon on a private DTB copy."""
import argparse
import importlib.util
from pathlib import Path
import struct
import subprocess as sp
HERE=Path(__file__).resolve().parent
CHARGER='/soc@0/spmi@1c40000/pmic@2/charger@1000'
USB='/soc@0/usb@4ef8800'
TOOLS=Path('/nix/store/yaiai057d2syqi8g5rnajklffq8f8jah-dtc-1.7.2/bin')

def properties(raw):
    spec=importlib.util.spec_from_file_location('a9_dtb',HERE.parents[1]/'boot-deadline/build-idle-c2.py')
    lib=importlib.util.module_from_spec(spec);spec.loader.exec_module(lib)
    return lib.fdt_properties(raw)

def apply(dtb,tools=TOOLS):
    dtb=Path(dtb);before=properties(dtb.read_bytes())
    assert b'qcom,dwc3\0' in before[USB+'/compatible']
    assert before[USB+'/usb@4e00000/dr_mode']==b'peripheral\0'
    assert before[CHARGER+'/compatible']==b'hisense,hlte556n-pmi632-battery\0'
    assert USB+'/extcon' not in before, 'do not replace an existing provider'
    key=CHARGER+'/phandle'
    if key in before:
        phandle=struct.unpack('>I',before[key])[0]
    else:
        handles=[struct.unpack('>I',v)[0] for k,v in before.items() if k.endswith('/phandle')]
        phandle=max(handles)+1
        assert 0<phandle<0xffffffff
        sp.run([str(tools/'fdtput'),'-t','x',str(dtb),CHARGER,'phandle',f'{phandle:x}'],check=True)
    sp.run([str(tools/'fdtput'),'-t','x',str(dtb),USB,'extcon',f'{phandle:x}'],check=True)
    after=properties(dtb.read_bytes())
    diff={k:after.get(k) for k in before.keys()|after.keys() if before.get(k)!=after.get(k)}
    expected={USB+'/extcon':struct.pack('>I',phandle)}
    if key not in before: expected[key]=struct.pack('>I',phandle)
    assert diff==expected,diff
    return {k:v.hex() for k,v in diff.items()}

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--dtb',type=Path,required=True)
    args=ap.parse_args();print(apply(args.dtb))
