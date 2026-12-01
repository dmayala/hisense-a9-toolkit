#!/usr/bin/env python3
"""R131: production extcon publication and PM paths on the existing fake PMIC."""
import importlib.util
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('fixture',HERE/'test-drain-kernel.py')
f=importlib.util.module_from_spec(spec);spec.loader.exec_module(f)
setup=f.main[:f.main.index('int main(void)')]
cases=r'''
int main(void) {
 reset();struct extcon_dev e={0};b.extcon=&e;
 const int sources[]={1,4,0x10,2,8,0x28,0x48,0};
 const bool data[]={true,true,true,false,false,false,false,false};
 for(unsigned i=0;i<ARRAY_SIZE(sources);i++) {
  fresh.source=sources[i];fresh.apsd=0x41;
  poll(&b.work.work);assert(e.data==data[i]);
 }
 fresh.source=1;fresh.apsd=0;poll(&b.work.work);assert(!e.data);
 fresh.apsd=1;fresh.usb=0;poll(&b.work.work);assert(!e.data);
 puts("1 PASS: only present APSD-qualified SDP/CDP/FLOAT enable data; OCP/DCP/QC/unknown/unplugged remain off");

 reset();e=(struct extcon_dev){0};b.extcon=&e;
 poll(&b.work.work);assert(e.data&&e.calls==1);
 fresh.usb=0;poll(&b.work.work);assert(!e.data);
 fresh.usb=16;fresh.source=2;poll(&b.work.work);assert(!e.data&&map.data[0x1042]&&b.input_ua==2000000);
 fresh.source=1;poll(&b.work.work);assert(e.data&&b.input_ua==500000);
 puts("2 PASS: configured-host eligibility -> physical loss -> charging wall -> host reconnect uses real sampled source");

 fresh.source=2;poll(&b.work.work);assert(!e.data);
 int n=e.calls;poll(&b.work.work);assert(e.calls==n+1&&!e.data);
 e.data=true; // Model the legacy glue's forced-true initial/deferred probe/rebind.
 poll(&b.work.work);assert(!e.data&&e.calls==n+2);
 e.error=-ENOMEM;poll(&b.work.work);e.error=0;poll(&b.work.work);assert(!e.data);
 puts("3 PASS: existing worker resynchronizes unchanged false state after legacy probe/rebind; failed notification is retried");

 fresh.source=1;poll(&b.work.work);assert(e.data);
 n=e.calls;sample_error=-EIO;fresh.usb=0;poll(&b.work.work);
 assert(e.data&&e.calls==n&&!b.usb_sample_valid&&b.fault&&!map.data[0x1042]);
 sample_error=0;poll(&b.work.work);assert(!e.data&&b.usb_sample_valid);
 puts("4 PASS: read error preserves last data state without inventing absence; later valid unplug still publishes despite charge fault");

 reset();e=(struct extcon_dev){0};b.extcon=&e;fresh.source=2;
 poll(&b.work.work);n=e.calls;assert(!e.data&&map.data[0x1042]);
 assert(!suspend(&platform)&&map.data[0x1042]&&b.policy_alarm.ms==5000);
 assert(e.calls==n); // No notifier MMIO while a consumer may be suspended.
 assert(!resume(&platform)&&map.data[0x1042]&&e.calls==n);
 poll(&b.work.work);assert(e.calls==n+1&&!e.data);
 puts("5 PASS: PM callbacks do not touch extcon; thawed freezable worker publishes, charging and 5s RTC unchanged");
}
'''
if __name__=='__main__':
 f.compile_run(f.prefix+f.struct+f.functions+setup+cases)
