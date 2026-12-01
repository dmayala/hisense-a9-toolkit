# SPDX-License-Identifier: GPL-2.0-only
"""Focused offline r9 tests of patched C, not a second Python gauge model.

Set A9_R9_BASELINE_SOURCE to an already materialized r8 source directory.
Only pinned source files are copied; no objects/headers/kernel build are used.
C fixtures use an in-memory regmap and stub PM/printk, never real hardware.
"""
import ast
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
import unittest

import parity
import r9_policy

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
BASE = Path(os.environ.get('A9_R9_BASELINE_SOURCE', '/share/build/los24-rc1g-kenpachi-r8/build/run-1/source'))
PMIC = REPO/'scripts/mainline/pmic/battery'


def piece(source, start, end):
    pos = source.index(start)
    return source[pos:source.index(end, pos)]


def c_run(code, include=()):
    with tempfile.TemporaryDirectory(prefix='r9-c-') as temporary:
        root = Path(temporary)
        source, exe = root/'test.c', root/'test'
        source.write_text(code)
        result = sp.run(['cc', '-std=gnu11', '-O2', '-Wall', '-Werror=implicit-function-declaration',
                         *['-I'+str(x) for x in include], source, '-o', exe],
                        capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(result.stderr)
        return sp.check_output([exe], text=True)


class R9(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not BASE.is_dir():
            raise RuntimeError('provide materialized r8 source via A9_R9_BASELINE_SOURCE; no implicit build/download')
        cls.temporary = tempfile.TemporaryDirectory(prefix='r9-source-')
        cls.source = Path(cls.temporary.name)
        paths = set(r9_policy.ledger()['files']) | set(json.loads((HERE/'r7-source-parity.json').read_text())['files'])
        for rel in paths:
            if not (BASE/rel).exists():
                continue
            target = cls.source/rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(BASE/rel, target)
        r9_policy.apply(cls.source)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def test_1_source_alias_and_release_policy(self):
        manifest = json.loads((BASE.parent/'source-manifest.json').read_text())
        manifest.update({rel: row['after_sha256'] for rel, row in r9_policy.ledger()['files'].items()})
        self.assertEqual(parity.check_source(self.source, manifest)['module_count'], 103)
        manifest['not-an-r9-file.c'] = 'changed'
        with self.assertRaisesRegex(ValueError, 'outside the explicit'):
            parity.check_source(self.source, manifest)
        with self.assertRaisesRegex(ValueError, 'baseline changed'):
            r9_policy.apply(self.source)
        cfg = {k: 'y' for k in ('CONFIG_PSTORE', 'CONFIG_PSTORE_RAM', 'CONFIG_PSTORE_CONSOLE', 'CONFIG_PSTORE_PMSG', 'CONFIG_QCOM_WDT')}
        r9_policy.check_config(cfg)
        with self.assertRaises(ValueError):
            r9_policy.check_config(dict(cfg, CONFIG_PSTORE_CONSOLE='n'))

    def test_2_encoder_held_pm_and_failed_resume(self):
        src = (self.source/'drivers/media/platform/qcom/venus/venc.c').read_text()
        callback = piece(src, 'static void venc_stop_streaming(', 'static const struct vb2_ops venc_vb2_ops')
        prefix = r'''
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <stdbool.h>
struct venus_core {int unused;};
struct venus_inst {struct venus_core *core; int session_error;};
struct vb2_queue {struct venus_inst *inst; int type;};
static int refs, pm_gets, pm_puts, errors, helpers, failure, touched;
#define VB2_BUF_STATE_ERROR 7
static void a9_pm_trace(struct venus_core*c,const char*o,const char*p,int r){(void)c;(void)o;(void)p;(void)r;}
static struct venus_inst *vb2_get_drv_priv(struct vb2_queue*q){return q->inst;}
static int venc_pm_get(struct venus_inst*i){(void)i;pm_gets++;if(failure)return -EIO;refs++;return 0;}
static int venc_pm_put(struct venus_inst*i,bool autosuspend){(void)i;assert(autosuspend&&refs==1&&touched);pm_puts++;refs--;return 0;}
static void venc_pm_touch(struct venus_inst*i){(void)i;assert(refs==1);touched++;}
static void venus_helper_vb2_stop_streaming(struct vb2_queue*q){(void)q;assert(refs==1);helpers++;}
static void venus_helper_buffers_done(struct venus_inst*i,int t,int state){(void)i;assert(t==10&&state==7&&!refs);errors++;}
'''
        main = r'''
int main(void){struct venus_core c;struct venus_inst i={.core=&c};struct vb2_queue q={.inst=&i,.type=10};
venc_stop_streaming(&q);assert(pm_gets==1&&pm_puts==1&&helpers==1&&!refs&&!errors);
failure=1;venc_stop_streaming(&q);assert(pm_gets==2&&pm_puts==1&&helpers==1&&errors==1&&i.session_error);
printf("held PM across stop; failed resume did not send HFI or leak PM ref\n");}
'''
        self.assertIn('held PM', c_run(prefix+callback+main))
        self.assertIn('.stop_streaming = venc_stop_streaming,', src)

    def gauge_fixture(self, main, actual_sample=False):
        # Reuse the existing fake-regmap scaffold, not its historical assertions.
        tree = ast.parse((PMIC/'test-drain-kernel.py').read_text())
        prefix = next(ast.literal_eval(node.value) for node in tree.body
                      if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'prefix' for t in node.targets))
        prefix += '\n#define div_u64(x,y) ((x)/(y))\n'
        src = (self.source/'drivers/a9-fix11/pmi632-battery.c').read_text()
        if actual_sample:
            prefix += r"""
#undef dev_err_ratelimited
static char sample_log[1024];
#define dev_err_ratelimited(d,fmt,...) do {if(strstr(fmt,"stage="))snprintf(sample_log,sizeof(sample_log),fmt,##__VA_ARGS__);} while(0)
struct iio_channel {int value,error;};
static int initial_soc=-1,qg_churn;
static int iio_read_channel_processed(struct iio_channel*c,int*v){if(c->error)return c->error;*v=c->value;return 0;}
"""
            prefix = prefix.replace('int rc=io();if(!rc)memcpy(p,m->data+r,n);',
                                    'int rc=io();if(!rc){memcpy(p,m->data+r,n);if(r==0x48c0&&qg_churn)((u8*)p)[0]^=operations&1;}')
            # The declaration is used by regmap_bulk_read earlier in the scaffold.
            prefix = prefix.replace('static s64 clock_ms;', 'static int qg_churn; static s64 clock_ms;').replace('initial_soc=-1,qg_churn', 'initial_soc=-1')
        body = piece(src, '/* Plausibility only:', '/* Optional known stock percentage')
        body += piece(src, 'struct battery_notice {', 'static int sample(')
        if actual_sample:
            body += piece(src, 'static int sample(', '/* Charge-counter coverage')
        else:
            body += r'''
static int sample(struct battery*b,struct a9_sample*s){
 if(sample_error)return sample_error;
 *s=*fresh_source;s->enabled=b->map->data[0x1042];s->suspend=b->map->data[0x1340];
 return 0;
}
static int seed_counter(struct battery*b){(void)b;return -ENODATA;}
'''
        body += piece(src, '/* Charge-counter coverage', '#include "pmi632-drain.h"')
        body += '\n#include "pmi632-drain.h"\n'
        body += piece(src, 'static unsigned int changed_supplies(', 'static enum power_supply_property bat_props')
        body += piece(src, 'static int suspend(', 'static DEFINE_SIMPLE_DEV_PM_OPS')
        if actual_sample:
            props = ('MODEL_NAME STATUS HEALTH PRESENT TECHNOLOGY VOLTAGE_NOW CURRENT_NOW TEMP CAPACITY '
                     'CHARGE_COUNTER CHARGE_FULL CHARGE_FULL_DESIGN CONSTANT_CHARGE_VOLTAGE_MAX '
                     'CONSTANT_CHARGE_CURRENT_MAX ONLINE USB_TYPE INPUT_CURRENT_LIMIT CURRENT_MAX VOLTAGE_MAX').split()
            body += '\nenum power_supply_property {'+','.join('POWER_SUPPLY_PROP_'+x for x in props)+'};\n'
            body += '#define POWER_SUPPLY_TECHNOLOGY_LION 1\nunion power_supply_propval {int intval;const char*strval;};\n'
            body += piece(src, 'static int bat_get(', 'static enum power_supply_property usb_props')
            body += piece(src, 'static int usb_get(', '/* DWC3')
            body += r"""
static int capacity(struct battery*b){struct power_supply psy={.b=b};union power_supply_propval v;int ret=bat_get(&psy,POWER_SUPPLY_PROP_CAPACITY,&v);return ret?ret:v.intval;}
static int property(struct battery*b,enum power_supply_property prop){struct power_supply psy={.b=b};union power_supply_propval v;int ret=bat_get(&psy,prop,&v);return ret?ret:v.intval;}
"""
        else:
            capacity = piece(src, '\tcase POWER_SUPPLY_PROP_CAPACITY:', '\tcase POWER_SUPPLY_PROP_CHARGE_COUNTER:')
            body += '''
#define POWER_SUPPLY_PROP_CAPACITY 1
static int capacity(struct battery*b){struct {int intval;} value={0},*v=&value;int ret=0;switch(1){
'''+capacity+'}\nreturn ret ? ret : value.intval;}\n'
        setup = r'''
static struct regmap map;static struct battery b;static struct device platform;
static struct power_supply usb;static struct a9_sample fresh;
static void reset(void){
 memset(&map,0,sizeof(map));memset(&b,0,sizeof(b));
 platform=(struct device){.data=&b};usb=(struct power_supply){.b=&b};
 b.dev=&platform;b.map=&map;b.usb=&usb;b.bat=&usb;b.seeded=true;b.sample_valid=true;b.scale=152588;b.fcc_uah=4000000;
 b.charge_uams=(s64)b.fcc_uah*3600000*96/100;
 b.usb_ua=500000;b.dcp_ua=2000000;b.float_ua=900000;b.applied_ua=-1;
 fresh=(struct a9_sample){.uv=4100000,.temp_dc=250,.usb=0,.qg=1,.apsd=1,.source=1,.powerpath=0x11,.fv_raw=85,.fcc_raw=60};
 b.s=fresh;fresh_source=&fresh;
 map.data[0x4851]=(7<<3)|6;map.data[0x4852]=10;map.data[0x485d]=2;
 map.data[0x1042]=1;clock_ms=1000;operations=fail_at=sample_error=0;fail_from=1;fail_to=0;have_rtc=1;
}
static void batch(int raw){
 map.data[0x480a]=0;map.data[0x488e]=50;
 int sum=raw*50;for(int i=0;i<3;i++)map.data[0x488b+i]=(unsigned)sum>>(8*i);
 clock_ms+=5000;
}
static void ocv(unsigned raw){map.data[0x4874]=raw;map.data[0x4875]=raw>>8;}
'''
        return c_run(prefix+body+setup+main, [self.source/'drivers/a9-fix11', PMIC])

    def test_3_unplugged_qg_accounting_and_rtc(self):
        main = r'''
int main(void){
 reset();s64 initial=b.charge_uams;
 for(int i=0;i<20880;i++){
  assert(!suspend(&platform));assert(b.sleep_qg&&b.policy_alarm.armed&&b.policy_alarm.ms<=5000);
  assert(capacity(&b)>=0);batch(1000);assert(!resume(&platform));assert(soc_valid(&b));
 }
 assert(clock_ms==104401000&&b.charge_uams==0&&capacity(&b)==0&&initial>0);
 reset();fresh.usb=16;initial=b.charge_uams;assert(!suspend(&platform));batch(-1000);assert(!resume(&platform));
 assert(b.charge_uams>initial&&soc_valid(&b));
 reset();have_rtc=0;assert(suspend(&platform)==-ENODEV&&!b.policy_alarm.armed&&!b.stopped);
 reset();b.drain_active=true;assert(!suspend(&platform));assert(!b.sleep_qg&&b.policy_alarm.armed);batch(1000);resume(&platform);assert(capacity(&b)>=0);
 puts("29h unplugged hardware batches consumed charge; signed charge, RTC refusal and diagnostic ownership pass");
}
'''
        self.assertIn('29h unplugged', self.gauge_fixture(main))

    def test_4_gap_stale_ocv_and_qualified_reseed(self):
        main = r'''
int main(void){
 reset();assert(!suspend(&platform));clock_ms+=200000;assert(!resume(&platform));
 assert(!soc_valid(&b)&&capacity(&b)>=0);
 b.sleep_started_ms=clock_ms-2000;b.sleep_s3_valid=true;b.sleep_s3_raw=19000;ocv(19000);map.data[0x4809]=2;
 reconcile_s3_locked(&b);assert(!soc_valid(&b)); /* latched stale good flag */
 ocv(19500);map.data[0x4809]=0;reconcile_s3_locked(&b);assert(!soc_valid(&b));
 map.data[0x4809]=2;reconcile_s3_locked(&b);assert(soc_valid(&b)&&capacity(&b)<50);
 b.charge_unknown=true;b.s.uv=3770000;b.s.ua=0;
 for(int i=0;i<12;i++){clock_ms+=5000;reconcile_rest_locked(&b,clock_ms);}
 assert(!soc_valid(&b));clock_ms+=5000;reconcile_rest_locked(&b,clock_ms);assert(soc_valid(&b)&&capacity(&b)<50);
 b.charge_unknown=true;b.s.ua=30000;for(int i=0;i<20;i++){clock_ms+=5000;reconcile_rest_locked(&b,clock_ms);}assert(!soc_valid(&b));
 b.s.ua=0;reconcile_rest_locked(&b,clock_ms);clock_ms+=60001;reconcile_rest_locked(&b,clock_ms);assert(!soc_valid(&b));
 b.s.usb=16;for(int i=0;i<20;i++){clock_ms+=5000;reconcile_rest_locked(&b,clock_ms);}assert(!soc_valid(&b));
 puts("overflow invalidates counter coverage; stale/unqualified OCV refused; fresh S3 and observed rest reseed");
}
'''
        self.assertIn('overflow invalidates', self.gauge_fixture(main))


    def test_6_transient_sample_recovery_and_hardware_latch(self):
        main = r"""
static struct iio_channel therm={900000,0},vbus={5000000,0},die={25000,0};
static void raw16(int reg,unsigned v){map.data[reg]=v;map.data[reg+1]=v>>8;}
static void adc_reset(void){
 reset();b.therm=&therm;b.vbus=&vbus;b.die=&die;
 therm.error=vbus.error=die.error=qg_churn=0;therm.value=900000;
 map.data[0x1310]=16;map.data[0x4808]=1;map.data[0x1307]=1;
 map.data[0x1308]=1;map.data[0x110b]=0x11;map.data[0x1070]=85;map.data[0x1061]=60;
 map.data[0x1006]=3;map.data[0x100b]=7;
 raw16(0x48c0,22967);raw16(0x48c2,0);raw16(0x4870,22000);
}
int main(void){
 /* Exact observed startup shape: three ERANGEs, then initial seed/charge. */
 adc_reset();b.seeded=b.sample_valid=false;therm.value=2000000;
 for(int i=0;i<3;i++){
  assert(refresh_locked(&b)==-ERANGE&&!b.fault&&!b.seeded);
  assert(capacity(&b)==-ENODATA&&!map.data[0x1042]);clock_ms+=1000;
 }
 assert(strstr(sample_log,"stage=therm")&&strstr(sample_log,"therm_uv=2000000")&&strstr(sample_log,"uv=447"));
 therm.value=900000;assert(!refresh_locked(&b));
 assert(b.seeded&&soc_valid(&b)&&!b.fault&&!b.error&&capacity(&b)>0);
 assert(b.health==POWER_SUPPLY_HEALTH_GOOD&&map.data[0x1042]);
 /* Every sensor stage can return EIO; none is a PMIC failure. Cached SOC
  * survives both the failure and next poll, while invalid current coverage
  * remains invalid rather than integrating the rejected readings. */
 struct iio_channel*channels[]={&therm,&vbus,&die};
 for(unsigned i=0;i<ARRAY_SIZE(channels);i++){
  int cached=capacity(&b);struct a9_sample saved=b.s;
  clock_ms+=1000;channels[i]->error=-EIO;
  assert(refresh_locked(&b)==-EIO&&!b.fault&&b.error==-EIO);
  assert(!memcmp(&saved,&b.s,sizeof(saved))&&capacity(&b)==cached&&!map.data[0x1042]);
  assert(!soc_valid(&b)&&!b.last_ms);
  assert(property(&b,POWER_SUPPLY_PROP_VOLTAGE_NOW)==saved.uv);
  assert(property(&b,POWER_SUPPLY_PROP_CHARGE_COUNTER)==-ENODATA);
  channels[i]->error=0;clock_ms+=1000;
  assert(!refresh_locked(&b)&&!b.error&&!b.fault&&map.data[0x1042]&&capacity(&b)==cached);
 }
 qg_churn=1;clock_ms+=1000;assert(refresh_locked(&b)==-EAGAIN&&!b.fault);
 assert(strstr(sample_log,"qg-coherence"));qg_churn=0;
 clock_ms+=1000;assert(!refresh_locked(&b)&&!b.error);
 raw16(0x48c0,24000);clock_ms+=1000;assert(refresh_locked(&b)==-ERANGE&&!b.fault);
 assert(strstr(sample_log,"stage=range")&&strstr(sample_log,"ua=")&&strstr(sample_log,"temp_dc="));
 /* 4.50 V stock startup plus ADC headroom is observable; qualified BAT_OV
  * still stops charging rather than being rejected by the plausibility test. */
 raw16(0x48c0,23377);map.data[0x1007]=2;clock_ms+=1000;
 assert(!refresh_locked(&b)&&b.s.uv>4500000&&b.s.uv<4600000);
 assert(b.health==POWER_SUPPLY_HEALTH_OVERVOLTAGE&&!map.data[0x1042]);
 map.data[0x1007]=0;therm.value=120000;clock_ms+=1000;
 assert(!refresh_locked(&b)&&b.health==POWER_SUPPLY_HEALTH_OVERHEAT&&!map.data[0x1042]);
 /* Diagnostic input restoration must not re-latch an ADC-only failure. */
 adc_reset();b.drain_user_suspend=true;therm.error=-EIO;
 assert(drain_restore_locked(&b)==-EIO&&!b.fault&&!b.drain_restore_pending&&!map.data[0x1042]);
 therm.error=0;clock_ms+=1000;assert(!refresh_locked(&b)&&map.data[0x1042]);
 /* A real empty initial estimate stays zero. No invented capacity. */
 adc_reset();b.seeded=false;raw16(0x4870,13000);assert(!refresh_locked(&b)&&capacity(&b)==0);
 /* Failed initial OCV stays unavailable. A subsequent valid OCV can seed. */
 adc_reset();b.seeded=false;raw16(0x4870,0);assert(!refresh_locked(&b)&&capacity(&b)==-ENODATA);
 raw16(0x4870,22000);clock_ms+=1000;assert(!refresh_locked(&b)&&capacity(&b)>0);
 /* PMIC register/bulk-read, policy write and stop failures remain latched
  * even after fresh ADC values and a successful bus operation. */
 int hw_steps[]={1,20,22};
 for(unsigned i=0;i<ARRAY_SIZE(hw_steps);i++){
  adc_reset();fail_at=hw_steps[i];assert(refresh_locked(&b)==-EIO&&b.fault);
  fail_at=0;clock_ms+=1000;assert(refresh_locked(&b)==-EIO&&b.fault&&b.error==-EIO&&!map.data[0x1042]);
 }
 adc_reset();therm.error=-EIO;fail_at=22;
 assert(refresh_locked(&b)==-EIO&&b.fault); /* stop write after 21 sample reads */
 puts("startup seed, cached capacity, ERANGE/EAGAIN/IIO recovery, value logs, OV/thermal and hardware latches pass");
}
"""
        self.assertIn('hardware latches pass', self.gauge_fixture(main, actual_sample=True))

    def test_5_bark_panic_and_margin_preserve_guard(self):
        src = (self.source/'drivers/watchdog/qcom-wdt.c').read_text()
        body = piece(src, 'static irqreturn_t qcom_wdt_isr(', 'static int qcom_wdt_stop(')
        prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <setjmp.h>
#include <string.h>
typedef int irqreturn_t;
#define IRQ_HANDLED 1
#define WDIOF_PRETIMEOUT 8
#define min(a,b) ((a)<(b)?(a):(b))
#define pr_emerg(...) ((void)0)
#define QCOM_WDT_ENABLE 1
#define WDT_EN 0
#define WDT_RST 1
#define WDT_BARK_TIME 2
#define WDT_BITE_TIME 3
struct info {unsigned int options;};
struct watchdog_device {unsigned int timeout,pretimeout;struct info*info;};
struct qcom_wdt {struct watchdog_device wdd;unsigned long rate;};
static struct qcom_wdt wdt;static unsigned int regs[4];static int a9=1,a9_guard,blocked,unlocks,notifies;static jmp_buf panicked;
static int of_machine_is_compatible(const char*s){assert(!strcmp(s,"hisense,hlte556n"));return a9;}
static int watchdog_active(struct watchdog_device*w){(void)w;return 1;}
static void panic(const char*f,...){(void)f;longjmp(panicked,1);}
static void watchdog_notify_pretimeout(struct watchdog_device*w){(void)w;notifies++;}
static struct qcom_wdt*to_qcom_wdt(struct watchdog_device*w){assert(w==&wdt.wdd);return &wdt;}
static int a9_boot_wdt_block(unsigned long*f){*f=0;return blocked;}
static void a9_boot_wdt_unlock(unsigned long f){(void)f;unlocks++;}
static unsigned int*wdt_addr(struct qcom_wdt*w,int n){(void)w;return &regs[n];}
static void writel(unsigned int n,unsigned int*p){*p=n;}
'''
        main = r'''
int main(void){struct info info={.options=WDIOF_PRETIMEOUT};wdt.wdd=(struct watchdog_device){.timeout=30,.info=&info};wdt.rate=100;
qcom_wdt_start(&wdt.wdd);assert(wdt.wdd.pretimeout==5&&regs[2]==2500&&regs[3]==3000&&unlocks==1);
if(!setjmp(panicked)){qcom_wdt_isr(1,&wdt.wdd);assert(0);}assert(!notifies);
a9=0;qcom_wdt_isr(1,&wdt.wdd);assert(notifies==1);
a9=1;wdt.wdd.timeout=2;qcom_wdt_start(&wdt.wdd);assert(wdt.wdd.pretimeout==1&&regs[3]==200);
blocked=1;regs[0]=99;qcom_wdt_start(&wdt.wdd);assert(regs[0]==99);
puts("A9 bark panics before unchanged bite; short timeout and existing guard preserved");}
'''
        self.assertIn('A9 bark panics', c_run(prefix+body+main))


if __name__ == '__main__':
    unittest.main()
