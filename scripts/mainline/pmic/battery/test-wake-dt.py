#!/usr/bin/env python3
"""Exercise the real DT mutator and compare its IRQ ABI with driver and DTS."""
import importlib.util
from pathlib import Path
import re
import subprocess as sp
import tempfile

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('wake_irqs',HERE/'wake-irqs.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
TOOLS=Path('/nix/store/yaiai057d2syqi8g5rnajklffq8f8jah-dtc-1.7.2/bin')
with tempfile.TemporaryDirectory(prefix='r125-dt-') as tmp:
    tmp=Path(tmp);src=tmp/'fixture.dts';dtb=tmp/'fixture.dtb'
    src.write_text('/dts-v1/; / { retained = <123>; charger { compatible = "hisense,hlte556n-pmi632-battery"; }; };')
    sp.run([TOOLS/'dtc','-I','dts','-O','dtb','-o',dtb,src],check=True)
    m.apply(dtb,'/charger',TOOLS)
    names=sp.check_output([TOOLS/'fdtget',dtb,'/charger','interrupt-names'],text=True).split()
    cells=[int(v,16) for v in sp.check_output([TOOLS/'fdtget','-t','x',dtb,'/charger','interrupts'],text=True).split()]
    assert names==[r[0] for r in m.IRQS] and cells==[v for r in m.IRQS for v in r[1:]]
    assert sp.check_output([TOOLS/'fdtget','-t','i',dtb,'/','retained'],text=True).strip()=='123'
    driver=(HERE/'pmi632-battery.c').read_text().split('static const char * const wake_irq_names[] = {')[1].split('};')[0]
    assert re.findall(r'"([^"]+)"',driver)==names
    dtsi=(HERE.parent/'a9-pmi632.dtsi').read_text()
    text=dtsi.split('interrupts = ')[1].split(';')[0]
    text=text.replace('IRQ_TYPE_EDGE_BOTH','3').replace('IRQ_TYPE_EDGE_RISING','1')
    assert [int(v,0) for v in re.findall(r'0x[0-9a-f]+|[0-9]+',text)]==cells
    assert re.findall(r'"([^"]+)"',dtsi.split('interrupt-names = ')[1].split(';')[0])==names
print('PASS: 13 derived DTB IRQ specifiers match driver + board DTS; unrelated property retained')
