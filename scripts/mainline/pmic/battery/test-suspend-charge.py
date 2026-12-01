#!/usr/bin/env python3
"""R125: execute production PM/IRQ/policy/QG code with an in-memory PMIC."""
import importlib.util
import os
from pathlib import Path
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('fixture', HERE/'test-drain-kernel.py')
f = importlib.util.module_from_spec(spec)
spec.loader.exec_module(f)
setup = f.main[:f.main.index('int main(void)')]
watchdog=f.piece('\tret = update(b, 0x1648', '\t/* No autonomous SOC comparison')
setup+='static int program_watchdog(struct battery *b) { int ret;\n'+watchdog+'return ret; }\n'
cases = r'''
int main(void) {
 /* Healthy wall source: leave battery enable, ICL, FV/FCC programmed. */
 reset();assert(!program_watchdog(&b));
 assert(map.data[0x1653]==0xf3&&map.data[0x1651]==0x42);
 assert(map.data[0x10a2]==2); /* Safety timer unchanged. */
 fresh.source=2;b.s=fresh;b.charge_uams=(s64)2000000*3600000;
 assert(!refresh_locked(&b));
 assert(map.data[0x1042]==1&&map.data[0x1370]==40&&map.data[0x1061]==60&&map.data[0x1070]==85);
 assert(!suspend(&platform)&&b.stopped&&b.policy_alarm.armed&&b.policy_alarm.ms==5000);
 assert(map.data[0x1042]==1&&map.data[0x1370]==40&&map.data[0x1061]==60&&map.data[0x1070]==85);
 assert(b.sleep_qg&&!b.drain_active&&!b.drain_held);
 assert(map.data[0x1643]==1);map.data[0x1643]=0;
 policy_alarm(&b.policy_alarm,clock_ms);assert(wake_events==1);
 batch(0,10,-1000);s64 before=b.charge_uams;
 assert(!resume(&platform)&&!b.stopped&&!b.policy_alarm.armed);
 assert(map.data[0x1042]==1&&map.data[0x1370]==40&&map.data[0x1643]==1);
 assert(b.charge_uams==before+152588000&&!b.counter_gap&&!b.charge_unknown);
 assert(b.last_ms==clock_ms); /* First resumed sample cannot double count sleep. */
 puts("1 PASS: attached suspend keeps charge enable + 2 A ICL; RTC wakes; signed QG sleep charge reconciles");

 reset();struct platform_device pd={0};irq_requested=irq_enabled=irq_disabled=irq_released=irq_fail=0;
 assert(!request_wake_irqs(&pd,&b)&&b.nr_wake_irqs==13&&irq_enabled==13);
 b.usb_ua=900000;b.usb_voted=true;fresh.source=2;assert(!suspend(&platform));
 fresh.usb=0;int queued=b.work.work.queued;
 assert(charger_irq(b.wake_irqs[0],&b)==IRQ_HANDLED&&!b.usb_voted&&b.usb_ua==500000);
 assert(b.work.work.queued==queued); /* Frozen worker is resumed by PM, not IRQ I/O. */
 assert(!resume(&platform)&&b.input_ua==0&&!map.data[0x1042]);
 assert(!suspend(&platform)&&!b.policy_alarm.armed); /* Unplugged: no new periodic wake. */
 fresh.usb=16;fresh.source=1;assert(charger_irq(b.wake_irqs[0],&b)==IRQ_HANDLED);
 assert(!resume(&platform)&&map.data[0x1042]==1&&b.input_ua==500000&&map.data[0x1370]==10);
 fresh.source=2;assert(!suspend(&platform));assert(!resume(&platform)&&b.input_ua==2000000);
 cleanup(&b);assert(irq_disabled==13&&irq_released==13&&!b.nr_wake_irqs&&!b.policy_alarm.armed&&!map.data[0x1042]);
 reset();irq_requested=irq_enabled=irq_disabled=irq_released=0;irq_fail=4;
 assert(request_wake_irqs(&pd,&b)==-EIO&&b.nr_wake_irqs==3);cleanup(&b);
 assert(irq_disabled==3&&irq_released==3);irq_fail=0;
 puts("2 PASS: all 13 wake IRQs, unplug/replug in suspend, fresh SDP/OCP policy and partial-probe cleanup");

 reset();fresh.source=0x28;fresh.apsd=3;assert(!suspend(&platform));
 assert(map.data[0x1042]&&b.input_ua==100000&&map.data[0x1370]==2);
 assert(!resume(&platform)&&b.input_ua==100000);
 fresh.apsd=0x43;charger_irq(101,&b);poll(&b.work.work);
 assert(b.input_ua==2000000&&map.data[0x1370]==40);
 assert(!suspend(&platform));fresh.apsd=3;assert(!resume(&platform)&&b.input_ua==100000);
 for(unsigned i=0;i<4;i++){
  const int src[]={1,2,4,8},ua[]={500000,2000000,1500000,2000000};
  fresh.source=src[i];fresh.apsd=1;assert(!suspend(&platform));assert(!resume(&platform)&&b.input_ua==ua[i]);
 }
 puts("3 PASS: R121 QC timeout admission across suspend/resume and SDP/OCP/CDP/DCP limits");

 reset();fresh.source=2;assert(!suspend(&platform));fresh.temp_dc=500;
 assert(!resume(&platform)&&map.data[0x1061]==24&&map.data[0x1070]==50);
 assert(!suspend(&platform));fresh.temp_dc=531;assert(!resume(&platform)&&!map.data[0x1042]);
 fresh.temp_dc=250;assert(!suspend(&platform));fresh.status7=BIT(2);
 charger_irq(101,&b);assert(!resume(&platform)&&!map.data[0x1042]);
 reset();fresh.source=2;have_rtc=0;assert(suspend(&platform)==-ENODEV&&!b.stopped&&!b.policy_alarm.armed);
 reset();fresh.source=2;assert(!suspend(&platform));sample_error=-EIO;
 assert(!resume(&platform)&&b.fault&&b.error==-EIO&&!map.data[0x1042]);
 reset();fresh.usb=0;assert(!suspend(&platform)&&!b.policy_alarm.armed&&!b.sleep_qg&&!map.data[0x1042]);
 before=b.charge_uams;clock_ms+=60000;assert(!resume(&platform));
 assert(b.charge_uams==before&&b.charge_unknown&&!b.counter_gap);
 puts("4 PASS: warm/hot/cold, sample fault, missing RTC refusal and unchanged unplugged sleep");

 reset();fresh.source=2;assert(!suspend(&platform));before=b.charge_uams;
 clock_ms+=1000; /* No QG samples: never invent 1 second of cell charge. */
 assert(!resume(&platform)&&b.charge_uams==before&&b.charge_unknown);
 reset();fresh.source=2;b.charge_unknown=true;assert(!suspend(&platform));batch(0,10,-1000);
 assert(!resume(&platform)&&b.charge_unknown); /* New coverage cannot repair an older gap. */
 reset();fresh.source=1;b.charge_uams=(s64)2000000*3600000;
 assert(!suspend(&platform));before=b.charge_uams;batch(0,10,1000);
 assert(!resume(&platform)&&b.charge_uams==before-152588000&&!b.charge_unknown);
 reset();fresh.source=2;assert(drain_measure_store(&sysdev,NULL,"1",1)==1);
 assert(!suspend(&platform)&&!b.sleep_qg&&b.drain_active);
 batch(1,64,-1000);assert(!resume(&platform)&&b.charge_unknown);
 drain_work(&b.drain_work);assert(b.drain_sample_ms==19200&&b.drain_active);
 cleanup(&b);assert(!b.drain_alarm.armed&&!b.policy_alarm.armed&&!b.drain_held);
 puts("5 PASS: missing coverage stays unknown, older uncertainty retained, diagnostic QG owner preserved");
}
'''

if __name__ == '__main__':
 with tempfile.TemporaryDirectory(prefix='a9-r125-') as tmp:
    c=Path(tmp)/'test.c';c.write_text(f.prefix+f.struct+f.functions+setup+cases)
    cc=os.environ.get('CC','/nix/store/23wxjvr0712zdrjlkg3p4533g8f8g1if-gcc-wrapper-14.3.0/bin/gcc')
    exe=Path(tmp)/'test'
    sp.run([cc,'-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-Wno-unused-function',
            '-Wno-unused-variable','-Wno-sign-compare','-Wno-misleading-indentation',
            '-fsanitize=undefined,address','-fno-omit-frame-pointer','-I',str(HERE),str(c),'-o',str(exe)],check=True)
    # This runner is traced by the host sandbox; LSan cannot inspect ptraced
    # processes. Address/undefined checks remain enabled (fixture has no heap).
    sp.run([str(exe)],check=True,env=dict(os.environ,ASAN_OPTIONS='detect_leaks=0'))
