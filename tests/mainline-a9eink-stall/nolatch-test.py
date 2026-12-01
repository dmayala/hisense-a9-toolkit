#!/usr/bin/env python3
"""Five focused host groups executing the production recovery functions.

GPIO/DRM/time/device lifetime are mocks; no phone operation is performed.
Run from any directory with python3 tests/mainline-a9eink-stall/nolatch-test.py.
"""
from pathlib import Path
import re, subprocess, tempfile, os
ROOT = Path(__file__).resolve().parents[2]
D = ROOT / 'scripts/mainline/eink/driver'

def function(s, name):
    m = re.search(r'^(?:static )?(?:int|bool|unsigned int) ' + name + r'\([^;]*?\)\s*\{', s, re.M)
    assert m, name
    i=s.index('{',m.start()); n=1; j=i+1
    while n:
        n+=(s[j]=='{')-(s[j]=='}'); j+=1
    return s[m.start():j]

drv=(D/'a9_eink_drv.c').read_text()
patch=(ROOT/'scripts/mainline/kernel/patches/0073-eink-off-only-fault-recovery.patch').read_text()
added='\n'.join(l[1:] for l in patch.splitlines() if l.startswith('+') and not l.startswith('+++'))
prod='\n'.join(function(drv,n) for n in ('a9_needs_recovery','a9_recovery_delay','a9_auto_recover'))
pmic=function(added,'fp9929a_recover')
head=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
typedef int64_t ktime_t;
typedef int atomic_t;
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,v) ((x)=(v))
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define min(a,b) ((a)<(b)?(a):(b))
#define atomic_read(p) (*(p))
#define atomic_set(p,v) (*(p)=(v))
#define dev_warn_ratelimited(...) ((void)0)
#define mutex_lock(p) ((void)(p))
#define mutex_unlock(p) ((void)(p))
#define device_lock(p) ((void)(p))
#define device_unlock(p) ((void)(p))
#define EXPORT_SYMBOL_GPL(x)
struct device_node {int n;};
struct driver {const char *name;};
struct device {struct device_node *of_node; struct driver *driver;};
struct i2c_client {struct device dev;};
struct fp9929a {int lock; bool on,energized,forced_off,expired; struct i2c_client *client; int *pwrup,*vcom_en; ktime_t off_at;};
struct fp9929a_status {bool on,energized,forced_off,emergency;};
struct a9x_transport {bool on,transport_error,unreg_hv_unknown,commit_active,stall_armed; int lock,stall,stall_kind;};
struct a9_eink {struct a9x_transport tx; bool recovery_pending,hv_fault,rjob,force_clear,clear_req,kick; unsigned int recovery_failures; ktime_t recovery_last,recovery_at; unsigned long long stall_grants; struct device_node *pmic_np; int eng_lock,shadow_lock,dev; struct {int valid;} same; int e;};
static bool enable,allow_power_on;
static atomic_t a9x_stall_fault,a9x_rail_fault,fp9929a_inflight,fp9929a_emerg_busy,fp9929a_emerg;
static int fp9929a_gate_lock;
static bool msm_fault,close_fail,bound;
static int pwr,vcom,pmic_calls,msm_clears,puts,refs;
static struct fp9929a fp,*fp9929a_inst;
static struct i2c_client client;
static struct driver driver={"fp9929a"};
static struct device_node node;
static ktime_t now;
static ktime_t ktime_get(void){return now;}
static ktime_t ktime_add_ms(ktime_t a,unsigned int b){return a+b;}
static ktime_t ktime_ms_delta(ktime_t a,ktime_t b){return a-b;}
static bool ktime_before(ktime_t a,ktime_t b){return a<b;}
static int gpiod_get_value_cansleep(int *p){return *p;}
static struct i2c_client *of_find_i2c_device_by_node(struct device_node *np){if(!bound||np!=&node)return 0;refs++;return &client;}
static void *i2c_get_clientdata(struct i2c_client *c){(void)c;return &fp;}
static void put_device(struct device *d){(void)d;puts++;}
static bool a9x_fault_latched(void){return a9x_stall_fault||a9x_rail_fault;}
static bool msm_a9_commit_faulted(void){return msm_fault;}
static void msm_a9_commit_recover(void){assert(!fp.on&&!fp.energized&&!pwr&&!vcom);msm_fault=false;msm_clears++;}
static void hrtimer_cancel(int *p){(void)p;}
static void a9e_inc_invalidate(int *p){*p=-1;}
static void a9_power_off_local(struct a9_eink *a){if(close_fail)return;a->tx.on=false;a->hv_fault=false;fp.on=fp.energized=false;pwr=vcom=0;}
static int a9_hv_sample(struct a9_eink *a,struct fp9929a_status *st){(void)a;st->on=fp.on;st->energized=fp.energized;st->forced_off=fp.forced_off;st->emergency=fp9929a_emerg;return 0;}
'''
# Count calls without replacing the production PMIC function's control flow.
pmic=pmic.replace('{\n','{\n\tpmic_calls++;\n',1)
tests=r'''
static struct a9_eink reset(void){
 struct a9_eink a={0};
 now=100; enable=allow_power_on=bound=true; close_fail=false;
 a9x_stall_fault=a9x_rail_fault=fp9929a_inflight=fp9929a_emerg_busy=fp9929a_emerg=0;
 msm_fault=false;pwr=vcom=pmic_calls=msm_clears=puts=refs=0;
 client.dev.of_node=&node;client.dev.driver=&driver;
 fp=(struct fp9929a){.client=&client,.pwrup=&pwr,.vcom_en=&vcom,.off_at=42};fp9929a_inst=&fp;
 a.pmic_np=&node;a.same.valid=1;return a;
}
static void finish(struct a9_eink *a){now=a->recovery_at;assert(a9_auto_recover(a)==0);assert(!a9_needs_recovery(a));assert(a->force_clear&&a->same.valid==0&&a->e==-1);assert(refs==puts);}
int main(void){
 struct a9_eink a=reset();
 // 1: repeated timing and rail faults never exhaust a grant budget.
 unsigned int delays[]={1000,2000,5000,10000,10000};
 for(int i=0;i<20;i++){
  a9x_stall_fault=1;a9x_rail_fault=1;msm_fault=true;a.tx.transport_error=true;a.tx.stall_armed=true;
  a.kick=a.clear_req=false;ktime_t start=now;
  assert(a9_auto_recover(&a)==-EAGAIN);assert(a.recovery_at-start==delays[i<5?i:4]);
  assert(a9x_stall_fault&&msm_fault);finish(&a);
  assert(a.kick&&a.clear_req&&enable&&allow_power_on);now++;
 }
 assert(a.stall_grants==20);now+=60001;a9x_stall_fault=1;assert(a9_auto_recover(&a)==-EAGAIN);assert(a.recovery_at-now==1000);finish(&a);
 puts("PASS 1 unlimited repeated faults, capped backoff, quiet-period reset/full Clear");
 // 2: failed off and asynchronous emergency completion cannot clear containment.
 a=reset();a9x_rail_fault=1;a.tx.on=a.hv_fault=close_fail=true;fp.on=fp.energized=true;pwr=vcom=1;
 assert(a9_auto_recover(&a)==-EAGAIN);now=a.recovery_at;assert(a9_auto_recover(&a)==-EBUSY);assert(!pmic_calls&&!msm_clears&&a9x_rail_fault);
 close_fail=false;fp9929a_emerg_busy=1;now=a.recovery_at;assert(a9_auto_recover(&a)==-EBUSY);assert(a9x_rail_fault&&!msm_clears);
 fp9929a_emerg_busy=0;finish(&a);puts("PASS 2 failed shutdown/busy PMIC defer then recover");
 // 3: actual new PMIC API refuses energized/pending/pin/read failures, clears off faults only.
 a=reset();fp.forced_off=fp.expired=true;fp9929a_emerg=1;
 fp.on=true;assert(fp9929a_recover(&node)==-EBUSY);fp.on=false;
 fp.energized=true;assert(fp9929a_recover(&node)==-EBUSY);fp.energized=false;
 fp9929a_inflight=1;assert(fp9929a_recover(&node)==-EBUSY);fp9929a_inflight=0;
 fp9929a_emerg_busy=1;assert(fp9929a_recover(&node)==-EBUSY);fp9929a_emerg_busy=0;
 pwr=-EIO;assert(fp9929a_recover(&node)==-EBUSY);pwr=0;vcom=1;assert(fp9929a_recover(&node)==-EBUSY);vcom=0;
 assert(fp.forced_off&&fp9929a_emerg&&fp.off_at==42&&allow_power_on);
 assert(fp9929a_recover(&node)==0);assert(!fp.forced_off&&!fp.expired&&!fp9929a_emerg&&fp.off_at==42&&allow_power_on);
 bound=false;assert(fp9929a_recover(&node)==-ENODEV);assert(refs==puts);puts("PASS 3 PMIC off-only acknowledgement, refs/pins/discharge timestamp");
 // 4: an explicit close is never undone or requeued by automatic recovery.
 a=reset();enable=allow_power_on=false;a9x_stall_fault=1;fp9929a_emerg=2;
 assert(a9_auto_recover(&a)==-EAGAIN);finish(&a);assert(!enable&&!allow_power_on&&!a.kick&&!a.clear_req);puts("PASS 4 explicit close retained");
 // 5: a still-borrowed producer or active commit cannot have its faults cleared.
 a=reset();a9x_stall_fault=1;msm_fault=true;a.rjob=true;
 assert(a9_auto_recover(&a)==-EAGAIN);now=a.recovery_at;assert(a9_auto_recover(&a)==-EBUSY);assert(!pmic_calls&&msm_fault);
 a.rjob=false;a.tx.commit_active=true;now=a.recovery_at;assert(a9_auto_recover(&a)==-EBUSY);assert(!pmic_calls&&msm_fault);
 a.tx.commit_active=false;finish(&a);assert(!msm_fault&&msm_clears==1);puts("PASS 5 producer/DRM join required before clearing");
 return 0;
}
'''
# name conflict with libc puts avoided for the mocked reference count.
source=(head+'\n'+pmic+'\n'+prod+'\n'+tests).replace('puts,refs','put_count,refs').replace('puts++','put_count++').replace('puts=refs','put_count=refs').replace('refs==puts','refs==put_count')
# Protected behavior is unchanged in the diff; verify the IRQ still cuts rails
# before exposing a fault and there are no remaining internal enable=false writes.
assert 'WRITE_ONCE(enable, false)' not in drv
transport=(D/'a9_eink_transport.c').read_text()
assert transport.index('fp9929a_starvation_off(t->stall_why);') < transport.index('atomic_set(&a9x_stall_fault, 1);')
assert 'if (!null && a9x_fault_latched())' in transport
assert 'auto_recovery 1 recovery_pending %d' in drv
assert 'static unsigned int hv_max_ms;' in drv
with tempfile.TemporaryDirectory(prefix='a9-nolatch-test-') as tmp:
    c=Path(tmp)/'test.c'; exe=Path(tmp)/'test';c.write_text(source)
    subprocess.run([os.environ.get('CC','cc'),'-std=gnu11','-Wall','-Wextra','-Werror','-fsanitize=undefined','-g',str(c),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
