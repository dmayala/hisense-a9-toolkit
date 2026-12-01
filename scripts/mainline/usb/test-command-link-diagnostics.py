#!/usr/bin/env python3
"""Five focused groups for the actual diagnostic helpers and Android capture."""
from pathlib import Path
import os
import re
import shlex
import shutil
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
KERNEL = Path('/home/user/A9-build/mainline/linux-7.2.10-gpu')
ANDROID = Path('/home/user/A9-build/mainline/sol-wifi/target-audit')
QEMU = '/nix/store/abpmwxx8hzfv201mjri0bxmg4jsf4gw9-qemu-10.1.0/bin/qemu-aarch64'
SHELL = [QEMU, str(ANDROID/'linker64'), str(ANDROID/'system/bin/sh')]

STUBS = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
typedef unsigned int u32;
typedef uint64_t u64;
#define BIT(n) (1U<<(n))
struct device {int usage,active,disabled;};
struct usb_endpoint_descriptor {int type;};
struct dwc3 {struct device *dev;int lock;unsigned int imod_interval;};
struct dwc3_ep {struct dwc3 *dwc;unsigned int number,flags;struct {struct usb_endpoint_descriptor *desc;} endpoint;};
struct seq_file {void *private;};
struct xa {int lock;unsigned long keys[4];void *values[4];};
#define XA_FLAGS_LOCK_IRQ 0
#define DEFINE_XARRAY_FLAGS(n,f) struct xa n
#define spin_lock_irqsave(l,f) do {(f)=0;assert(*(l)==0);*(l)=1;}while(0)
#define spin_unlock_irqrestore(l,f) do {(void)(f);assert(*(l)==1);*(l)=0;}while(0)
#define xa_lock_irqsave(x,f) spin_lock_irqsave(&(x)->lock,f)
#define xa_unlock_irqrestore(x,f) spin_unlock_irqrestore(&(x)->lock,f)
static void *xa_load(struct xa *x,unsigned long key) {assert(x->lock==1);for(int i=0;i<4;i++)if(x->keys[i]==key)return x->values[i];return NULL;}
static u64 ticks;
static u64 ktime_get_boottime_ns(void) {return ++ticks;}
static char output[16384];
static void seq_printf(struct seq_file *s,const char *format,...) {(void)s;va_list a;va_start(a,format);vsnprintf(output+strlen(output),sizeof(output)-strlen(output),format,a);va_end(a);}
static bool usb_endpoint_xfer_bulk(struct usb_endpoint_descriptor *d) {return d->type==2;}
static int pm_runtime_get_if_in_use(struct device *d) {if(d->disabled)return -EINVAL;if(!d->active||!d->usage)return 0;d->usage++;return 1;}
static void pm_runtime_put_noidle(struct device *d) {assert(d->usage>0);d->usage--;}
static unsigned int mmio_reads;
static u32 dwc3_readl(struct dwc3 *d,u32 reg);
'''
MAIN = r'''
static u32 dwc3_readl(struct dwc3 *d,u32 reg) {
 assert(d->lock && d->dev->usage==8);mmio_reads++;
 if(reg==DWC3_DSTS)return (42U<<3)|DWC3_DSTS_RXFIFOEMPTY;
 if(reg==DWC3_DCTL)return DWC3_DCTL_RUN_STOP;
 if(reg==DWC3_DALEPENA)return BIT(2)|BIT(3);
 if(reg==DWC3_GUSB2PHYCFG(0))return 0;
 if(reg==DWC3_GEVNTCOUNT(0))return 16U|DWC3_GEVNTCOUNT_EHB;
 if(reg==DWC3_GEVNTSIZ(0))return 4096U|DWC3_GEVNTSIZ_INTMASK;
 if(reg==DWC3_DEPCMD(2)||reg==DWC3_DEPCMD(3))return 7U|DWC3_DEPCMD_PARAM(2);
 assert(reg==DWC3_DEV_IMOD(0));return 1;
}
int main(void) {
 struct device dev={0};struct dwc3 dwc={.dev=&dev,.imod_interval=1};
 struct usb_endpoint_descriptor desc={2};
 struct dwc3_ep ep={.dwc=&dwc,.number=2,.flags=1,.endpoint={&desc}},other={.dwc=&dwc,.number=3,.flags=1,.endpoint={&desc}};
 struct seq_file seq={&ep};struct dwc3_cmd_stats stats={.counter_epoch_ns=10},stats2={0};
 dwc3_command_state_show(&seq,NULL);assert(strstr(output,"record_available=0"));
 dwc3_debugfs_record_ep_cmd(&ep,7,0,1,0);
 dwc3_cmd_records.keys[0]=(unsigned long)&ep;dwc3_cmd_records.values[0]=&stats;
 dwc3_cmd_records.keys[1]=(unsigned long)&other;dwc3_cmd_records.values[1]=&stats2;
 output[0]=0;dwc3_command_state_show(&seq,NULL);
 assert(strstr(output,"record_available=1")&&strstr(output,"updates=0"));
 puts("PASS absent records stay unavailable and endpoint records are isolated");
 dwc3_debugfs_record_ep_cmd(&ep,7|DWC3_DEPCMD_PARAM(2)|DWC3_DEPCMD_CMDACT,0,3,7);
 dwc3_debugfs_record_ep_cmd(&ep,7,0,0,0);
 dwc3_debugfs_record_ep_cmd(&ep,7,-ETIMEDOUT,5000,DWC3_DEPCMD_CMDACT);
 dwc3_debugfs_record_ep_cmd(&ep,7|DWC3_DEPCMD_PARAM(2),-EINVAL,1,1U<<12);
 dwc3_debugfs_record_ep_cmd(&ep,6,0,1,0);dwc3_debugfs_record_ep_cmd(&ep,8,0,0,0);
 assert(stats.commands==6&&stats.updates==4&&stats.update_polled==3&&stats.update_polled_ok==1);
 assert(stats.update_unconfirmed==1&&stats.update_errors==2&&stats.update_timeouts==1&&stats.update_status_errors==1);
 assert(stats.last_update_status_valid==1&&stats.last_update_status==1&&stats.last_update_errno==EINVAL&&stats.last_update_polls==1&&stats.last_update_resource==2);
 assert(stats.starts==1&&stats.ends==1&&stats2.commands==0);
 puts("PASS polled success, unconfirmed mode, command error and timeout remain distinct");
 dwc3_debugfs_record_ep_progress(&ep,DWC3_DIAG_PREPARE,0);
 dwc3_debugfs_record_ep_progress(&ep,DWC3_DIAG_PREPARE,1);
 dwc3_debugfs_record_ep_progress(&ep,DWC3_DIAG_RECLAIM,1);
 dwc3_debugfs_record_ep_progress(&ep,DWC3_DIAG_RING_RESET,0);
 dwc3_debugfs_record_ep_progress(&ep,DWC3_DIAG_TRANSFER,4|(1U<<8));
 assert(stats.prepares==2&&stats.reclaims==1&&stats.enqueue_wraps==1&&stats.dequeue_wraps==1&&stats.ring_resets==1&&stats.transfer_events==1);
 assert(stats.last_transfer_type==4&&stats.last_transfer_status==1&&stats.last_transfer_ns>stats.last_update_ns);
 puts("PASS absolute prepare/reclaim/wrap/reset/transfer progress is recorded");
 output[0]=0;dwc3_hardware_state_show(&seq,NULL);
 assert(mmio_reads==0&&dev.usage==0&&strstr(output,"hardware_state_reason=1"));
 dev.disabled=1;output[0]=0;dwc3_hardware_state_show(&seq,NULL);
 assert(mmio_reads==0&&dev.usage==0&&strstr(output,"hardware_state_reason=3"));
 dev.disabled=0;dev.active=1;dev.usage=7;ep.endpoint.desc=NULL;
 output[0]=0;dwc3_hardware_state_show(&seq,NULL);
 assert(mmio_reads==0&&dev.usage==7&&strstr(output,"hardware_state_reason=2"));
 ep.endpoint.desc=&desc;output[0]=0;dwc3_hardware_state_show(&seq,NULL);
 assert(mmio_reads==8&&dev.usage==7&&dwc.lock==0);
 assert(strstr(output,"hardware_link_state=0 hardware_speed=0 hardware_frame=42"));
 assert(strstr(output,"hardware_event_count=16 event_irq_masked=1 event_ehb=1 hardware_event_size=4096"));
 assert(strstr(output,"hardware_cmd_type=7 hardware_cmd_active=0 hardware_cmd_status=0 hardware_cmd_resource=2"));
 puts("PASS fresh registers require an existing active/in-use device and balance the no-resume reference");
}
'''

with tempfile.TemporaryDirectory(prefix='usb-cmd-diag-') as temp:
    root = Path(temp)
    source_dir = root/'drivers/usb/dwc3'
    source_dir.mkdir(parents=True)
    for name in ['gadget.c', 'debugfs.c', 'debug.h']:
        shutil.copyfile(KERNEL/'drivers/usb/dwc3'/name, source_dir/name)
    for name in ['dwc3-sm6115-ack-out-update-trial.patch',
                 'dwc3-read-only-software-state.patch',
                 'dwc3-command-link-diagnostics.patch']:
        sp.run(['git', 'apply', str(HERE/name)], cwd=root, check=True, capture_output=True)
    source = (source_dir/'debugfs.c').read_text()
    start = source.index('/* Private diagnostic records:')
    body = source[start:source.index('static int dwc3_trb_ring_show(', start)]
    assert 'dwc3_writel' not in body and 'pm_runtime_resume' not in body
    # Use the actual cached kernel's numeric register/bit definitions.
    definitions = {}
    for line in ((KERNEL/'drivers/usb/dwc3/core.h').read_text()+'\n'+
                 (source_dir/'debug.h').read_text()).splitlines():
        match = re.match(r'#define (DWC3_\w+)\b', line)
        if match:
            definitions[match[1]] = line
    needed = set(re.findall(r'\bDWC3_\w+', body+MAIN))
    while True:
        extra = {n for key in needed for n in re.findall(r'\bDWC3_\w+', definitions[key])}
        if extra <= needed:
            break
        needed |= extra
    macros = '\n'.join(definitions[n] for n in sorted(needed))+'\n'
    c = root/'check.c'
    c.write_text(STUBS+macros+body+MAIN)
    binary = root/'check'
    sp.run([os.environ.get('CC', 'cc'), '-std=gnu11', '-Wall', '-Wextra',
            '-Wno-unused-parameter', str(c), '-o', str(binary)], check=True)
    sp.run([str(binary)], check=True)

    fixture = root/'fixture'
    def put(name, text):
        path = fixture/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path
    put('proc/uptime', '100.00 0.00\n')
    put('proc/self/mountinfo', '1 0 0:1 / /sys/kernel/debug rw - debugfs debugfs rw\n')
    (fixture/'data/local/tmp').mkdir(parents=True)
    for slot in ['ep1out', 'ep1in']:
        base = 'sys/kernel/debug/usb/4e00000.usb/'+slot+'/'
        put(base+'transfer_type', 'bulk\n')
        put(base+'software_state', 'software_state_version=2 active=1 started=8 head_hwo=1\n')
        put(base+'command_state', 'command_state_version=1 record_available=1 updates=9 update_polled=9 update_polled_ok=9 last_update_errno=0\n')
        put(base+'hardware_state', 'hardware_state_version=1 hardware_state_available=1 pm_reference_taken=1 hardware_link_state=0 hardware_event_count=16 event_irq_masked=1\n')
    for name, args in {'sh': SHELL,
                       'sleep': [QEMU, str(ANDROID/'linker64'), str(ANDROID/'system/bin/toybox'), 'sleep'],
                       'awk': [QEMU, str(ANDROID/'linker64'), str(ANDROID/'system/bin/awk')],
                       'getprop': ['true']}.items():
        put('bin/'+name, '#!/bin/sh\nexec '+shlex.join(args)+' "$@"\n').chmod(0o755)
    env = dict(os.environ, USB_DIAG_ROOT=str(fixture),
               LD_LIBRARY_PATH=str(ANDROID/'lib64'), PATH=str(fixture/'bin')+':'+os.environ['PATH'])
    before = {str(p): p.read_bytes() for p in fixture.rglob('*') if p.is_file()}
    result = sp.run(SHELL+[str(HERE/'collect-adb-out-queue.sh')], env=env,
                    check=True, capture_output=True, text=True, timeout=20)
    assert 'registers_requested=0' in result.stdout and 'hardware.before.' not in result.stdout
    assert 'command.before.ep1in.update_polled_ok=9' in result.stdout
    result = sp.run(SHELL+[str(HERE/'collect-adb-out-delayed.sh'), '0', '--registers'],
                    env=env, check=True, capture_output=True, text=True, timeout=20)
    log = fixture/'data/local/tmp/adb-out-queue-delayed.txt'
    text = log.read_text()
    assert 'registers_requested=1' in text
    assert 'hardware.before.ep1out.hardware_link_state=0' in text
    assert 'hardware.after.ep1in.hardware_event_count=16' in text
    assert 'delayed_capture_rc=0\ndelayed_capture_complete=1' in text
    assert log.stat().st_mode & 0o777 == 0o600
    assert before == {str(p): p.read_bytes() for p in fixture.rglob('*') if p.is_file() and p!=log}
    put('sys/kernel/debug/usb/4e00000.usb/ep1out/command_state', 'private_key=PRIVATE\n')
    result = sp.run(SHELL+[str(HERE/'collect-adb-out-queue.sh'), '--registers'],
                    env=env, check=True, capture_output=True, text=True, timeout=20)
    assert 'malformed=1' in result.stdout and 'PRIVATE' not in result.stdout
    print('PASS Android default/opt-in duplex capture, detached local log and allowlisted parsing')
