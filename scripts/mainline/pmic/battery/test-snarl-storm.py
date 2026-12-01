#!/usr/bin/env python3
"""R130: production IRQs, input logging and PM watchdog pets on a fake PMIC."""
import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('fixture', HERE/'test-drain-kernel.py')
f = importlib.util.module_from_spec(spec)
spec.loader.exec_module(f)
prefix = f.prefix.replace('#define dev_info(...) ((void)0)', r'''
static int source_logs, queued_calls, pet_calls;
static s64 last_pet, max_pet_gap;
static void dev_info(void *dev, const char *fmt, ...) {
 (void)dev;if (!strncmp(fmt,"USB source=",11)) source_logs++;
}
''')
prefix = prefix.replace('w->work.queued=1;', 'w->work.queued=1;queued_calls++;')
prefix = prefix.replace('if(!rc)m->data[r]=v;return rc;', '''if(!rc){m->data[r]=v;
 if(r==0x1643){pet_calls++;if(last_pet && clock_ms-last_pet>max_pet_gap)max_pet_gap=clock_ms-last_pet;last_pet=clock_ms;}}
 return rc;''')
setup = f.main[:f.main.index('int main(void)')]
watchdog = f.piece('\tret = update(b, 0x1648', '\t/* No autonomous SOC comparison')
setup += 'static int program_watchdog(struct battery *b) { int ret;\n'+watchdog+'return ret; }\n'
setup += r'''
static void start(void) {
 reset();source_logs=queued_calls=pet_calls=0;last_pet=max_pet_gap=0;wake_events=0;
 irq_requested=irq_enabled=irq_disabled=irq_released=irq_fail=0;
 struct platform_device pd={0};assert(!request_wake_irqs(&pd,&b));
}
'''
cases = r'''
int main(void) {
 start();
 for(unsigned inherited=0;inherited<256;inherited++) {
  map.data[0x1653]=inherited;assert(!program_watchdog(&b));
  assert(map.data[0x1653]==0xf3&&map.data[0x1651]==0x42);
 }
 assert(b.nr_wake_irqs==13&&irq_enabled==13);
 puts("1 PASS: all inherited selectors become snarl8s/bark16s/bite8s with bite-disable and all wake IRQs retained");

 start();assert(!refresh_locked(&b));assert(source_logs==1);
 int ops=operations,writes=charger_writes,logs=source_logs,pets=pet_calls;
 int applied=b.applied_ua;queued_calls=wake_events=0;b.work.work.queued=0;
 for(int i=0;i<1600;i++) assert(charger_irq(b.wake_irqs[12],&b)==IRQ_HANDLED);
 assert(operations==ops&&charger_writes==writes&&pet_calls==pets&&source_logs==logs);
 assert(!queued_calls&&!wake_events&&!b.work.work.queued&&b.applied_ua==applied);
 b.stopped=true;charger_irq(b.wake_irqs[12],&b);
 assert(!queued_calls&&!wake_events&&operations==ops);
 puts("2 PASS: 1600 snarl events do no policy work, I/O, ICL invalidation, logs or extra wake votes");

 start();assert(!refresh_locked(&b));map.data[0x1310]=16;
 queued_calls=wake_events=0;writes=charger_writes;logs=source_logs;applied=b.applied_ua;
 for(int i=0;i<160;i++) charger_irq(b.wake_irqs[2],&b);
 assert(!queued_calls&&!wake_events&&charger_writes==writes&&source_logs==logs&&b.applied_ua==applied);
 map.data[0x1310]=24;fresh.usb=24;charger_irq(b.wake_irqs[2],&b);
 assert(queued_calls==1&&wake_events==1&&b.applied_ua==applied);
 poll(&b.work.work);assert(!map.data[0x1042]);
 queued_calls=wake_events=0;
 for(int i=0;i<160;i++) charger_irq(b.wake_irqs[2],&b);
 assert(!queued_calls&&!wake_events&&source_logs==logs);
 map.data[0x1310]=16;fresh.usb=16;charger_irq(b.wake_irqs[2],&b);
 assert(queued_calls==1&&wake_events==1);poll(&b.work.work);
 assert(map.data[0x1042]&&source_logs==logs);
 queued_calls=0;fail_at=operations+1;charger_irq(b.wake_irqs[2],&b);assert(queued_calls==1);
 puts("3 PASS: stale/duplicate USBOV events do no policy loop; real edges stop/recover charging; read failure requests refresh");

 start();assert(!refresh_locked(&b));
 for(int i=0;i<100;i++){b.applied_ua=-1;assert(!refresh_locked(&b));}
 assert(source_logs==1);
 fresh.source=2;assert(!refresh_locked(&b)&&source_logs==2);
 fresh.source=8;assert(!refresh_locked(&b)&&source_logs==3); /* Same ICL/mode, source changed. */
 fresh.source=1;assert(!refresh_locked(&b)&&source_logs==4);
 b.usb_ua=900000;assert(!refresh_locked(&b)&&source_logs==5);
 for(int i=0;i<100;i++)assert(!refresh_locked(&b));
 assert(source_logs==5);
 puts("4 PASS: USB source logs only tuple changes, including source changes with equal ICL/mode");

 start();assert(!program_watchdog(&b));assert(!refresh_locked(&b));
 for(int i=0;i<12;i++){
  assert(!suspend(&platform)&&b.policy_alarm.ms==5000);
  clock_ms+=7000; /* 5s RTC plus 2s modelled PM/dispatch overhead. */
  policy_alarm(&b.policy_alarm,clock_ms);
  charger_irq(b.wake_irqs[12],&b);
  assert(!resume(&platform)&&map.data[0x1042]&&map.data[0x1643]==1);
 }
 assert(pet_calls>=25&&max_pet_gap==7000&&max_pet_gap<8000);
 int before=pet_calls;map.data[0x1643]=0;charger_irq(b.wake_irqs[11],&b);poll(&b.work.work);
 assert(pet_calls>before&&map.data[0x1643]==1); /* Bark retains immediate policy/pet. */
 sample_error=-EIO;assert(!resume(&platform)&&b.fault&&!map.data[0x1042]);
 puts("5 PASS: actual PM/policy paths pet within 7s in model, bark still pets; telemetry fault stops charging");
}
'''

if __name__ == '__main__':
    f.compile_run(prefix+f.struct+f.functions+setup+cases)
