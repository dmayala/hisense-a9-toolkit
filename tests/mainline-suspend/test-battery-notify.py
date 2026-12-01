#!/usr/bin/env python3
"""Actual battery functions; shared in-memory kernel services, no device I/O."""
import importlib.util
from pathlib import Path
import re
ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('battery_host',ROOT/'scripts/mainline/pmic/battery/test-drain-kernel.py')
f=importlib.util.module_from_spec(spec);spec.loader.exec_module(f)
setup=f.main[:f.main.index('int main(void)')]
extra = 'enum power_supply_property {POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,OTHER_PROP};\nunion power_supply_propval {int intval;};\n'
cases = r'''
int main(void){
 reset();fresh.source=2;fresh.status1=3;fresh.status5=1;
 poll(&b.work.work);assert(usb.changed==2&&b.bat_notified&&b.usb_notified);
 int n=usb.changed;for(int i=0;i<20;i++)poll(&b.work.work);assert(usb.changed==n);
 fresh.temp_dc+=5;poll(&b.work.work);assert(usb.changed==n);
 fresh.temp_dc+=5;poll(&b.work.work);assert(usb.changed==n+1);n=usb.changed;
 fresh.usb=0;poll(&b.work.work);assert(usb.changed>n);n=usb.changed;
 poll(&b.work.work);assert(usb.changed==n);
 fresh.usb=16;poll(&b.work.work);assert(usb.changed>n);
 union power_supply_propval v={.intval=100000};b.work.work.queued=0;
 assert(!usb_set(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&v)&&b.usb_voted&&b.usb_ua==100000&&b.work.work.queued);
 assert(usb_set(&usb,OTHER_PROP,&v)==-EINVAL);v.intval=-1;
 assert(usb_set(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&v)==-EINVAL);
 assert(!suspend(&platform));b.work.work.queued=0;v.intval=500000;
 assert(!usb_set(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&v)&&!b.work.work.queued);
 n=operations;poll(&b.work.work);assert(operations==n);assert(!resume(&platform)&&b.work.work.queued);
 puts("NOTIFY PASS: stable values do not notify, accumulated 1 C drift/cable edges notify; USB votes/validation and stopped worker ordering");
}
'''
f.compile_run(f.prefix+extra+f.struct+f.functions+f.piece('static int usb_set(', 'static int usb_writeable(')+setup+cases)
