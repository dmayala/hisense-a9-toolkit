"""Host-only review check: execute the retained kernel alarmtimer PM callback."""
from pathlib import Path
import hashlib, subprocess, tempfile

import argparse, re
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('--kernel-source',type=Path,default=Path('/home/user/A9-build/mainline/linux-7.2.10/kernel/time/alarmtimer.c'))
args=ap.parse_args()
kernel = args.kernel_source
battery = Path(__file__).with_name('pmi632-battery.c')
src = kernel.read_text()
callback = src[src.index('static int alarmtimer_suspend(struct device *dev)'):src.index('static int alarmtimer_resume(struct device *dev)')]
interval=int(re.search(r'alarm_start_timer\(&b->policy_alarm, ms_to_ktime\((\d+)\), true\);',battery.read_text()).group(1))
assert interval==5000 and interval<8000
assert '0x1651, BIT(7) | BIT(6) | BIT(1), BIT(6) | BIT(1)' in battery.read_text()
prefix = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
typedef long long ktime_t;
#define NSEC_PER_SEC 1000000000LL
#define MSEC_PER_SEC 1000
#define ALARM_NUMTYPE 2
#define spinlock_irqsave 0
#define scoped_guard(a,b) for(int once=1;once;once=0)
struct device {int dummy;}; struct rtc_device {int dummy;}; struct rtc_time {int dummy;};
struct timerqueue_node {ktime_t expires;}; struct timerqueue_head {struct timerqueue_node *node;};
struct alarm_base {int lock; struct timerqueue_head timerqueue;ktime_t (*get_ktime)(void);};
static struct alarm_base alarm_bases[2];
static struct rtc_device rtcdev;
static int freezer_alarmtype, wakes, starts, rtctimer;
static ktime_t freezer_delta, freezer_expires, wall;
static ktime_t clock_now(void) {return wall;}
static struct rtc_device *alarmtimer_get_rtcdev(void) {return &rtcdev;}
static struct timerqueue_node *timerqueue_getnext(struct timerqueue_head *h) {return h->node;}
static ktime_t ktime_sub(ktime_t a,ktime_t b) {return a-b;}
static ktime_t ktime_add(ktime_t a,ktime_t b) {return a+b;}
static ktime_t ktime_to_ns(ktime_t a) {return a;}
static void pm_wakeup_event(struct device*d,int ms) {(void)d;assert(ms==2000);wakes++;}
static void trace_alarmtimer_suspend(ktime_t e,int t) {(void)e;(void)t;}
static void rtc_timer_cancel(struct rtc_device*r,int*t) {(void)r;(void)t;}
static void rtc_read_time(struct rtc_device*r,struct rtc_time*t) {(void)r;(void)t;}
static ktime_t rtc_tm_to_ktime(struct rtc_time t) {(void)t;return 0;}
static ktime_t rtc_bound_alarmtime(struct rtc_device*r,ktime_t m) {(void)r;return m;}
static int rtc_timer_start(struct rtc_device*r,int*t,ktime_t n,int p) {(void)r;(void)t;(void)n;(void)p;starts++;return 0;}
'''
main = r'''
int main(void) {
 struct device d={0};struct timerqueue_node next={0};
 alarm_bases[0].timerqueue.node=&next;alarm_bases[0].get_ktime=clock_now;
 for(int i=0;i<6;i++) {
  const int elapsed_ms[]={0,300,0,300,2000,3001},delay_ms[]={1000,1000,INTERVAL,INTERVAL,INTERVAL,INTERVAL};
  wall=elapsed_ms[i]*1000000LL;next.expires=delay_ms[i]*1000000LL;
  wakes=starts=0;int ret=alarmtimer_suspend(&d);
  printf("delay_ms=%d elapsed_ms=%d ret=%d wake_events=%d rtc_starts=%d\n",delay_ms[i],elapsed_ms[i],ret,wakes,starts);
  if(i<2 || i==5) assert(ret==-EBUSY && wakes==1 && starts==0);
  else assert(ret==0 && wakes==0 && starts==1);
 }
}
'''
with tempfile.TemporaryDirectory(prefix='a9-r127-alarm-') as td:
    c=Path(td)/'check.c'; exe=Path(td)/'check'
    c.write_text(prefix+callback+main.replace('INTERVAL',str(interval)))
    subprocess.run(['cc','-std=gnu11','-O2','-Wall','-Wextra',str(c),'-o',str(exe)],check=True)
    r=subprocess.run([exe],capture_output=True,text=True,check=True)
    # Print only; caller owns evidence destination.
    print(r.stdout,end='')
print('kernel_sha256='+hashlib.sha256(kernel.read_bytes()).hexdigest())
print('callback_sha256='+hashlib.sha256(callback.encode()).hexdigest())
