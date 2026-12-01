#!/usr/bin/env python3
"""Five focused groups for the actual read-only callback and Android collector."""
from pathlib import Path
import os
import shutil
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
KERNEL = Path('/home/user/A9-build/mainline/linux-7.2.10-gpu')
ANDROID = Path('/home/user/A9-build/mainline/sol-wifi/target-audit')
QEMU = '/nix/store/abpmwxx8hzfv201mjri0bxmg4jsf4gw9-qemu-10.1.0/bin/qemu-aarch64'

STUBS = r'''
#include <assert.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
typedef unsigned int u32;
struct list_head { struct list_head *next, *prev; };
#define container_of(p,t,m) ((t *)((char *)(p)-offsetof(t,m)))
#define list_for_each_entry(p,h,m) for(p=container_of((h)->next,__typeof__(*p),m); &p->m!=(h); p=container_of(p->m.next,__typeof__(*p),m))
static void init(struct list_head *h) {h->next=h->prev=h;}
static void add(struct list_head *n,struct list_head *h) {n->next=h;n->prev=h->prev;h->prev->next=n;h->prev=n;}
struct usb_request { unsigned int num_mapped_sgs,length,actual; };
struct dwc3_request { struct usb_request request; struct list_head list; unsigned int num_trbs,num_pending_sgs; struct dwc3_trb *trb; };
struct dwc3_trb { u32 bpl,bph,size,ctrl; };
struct dwc3_event_buffer {unsigned int flags,count,lpos,length;};
struct dwc3 {int lock; struct dwc3_event_buffer *ev_buf; unsigned int connected,pullups_connected,suspended,link_state,pending_events;};
struct dwc3_ep { struct {void *desc;} endpoint; struct dwc3 *dwc; struct list_head pending_list,started_list,cancelled_list; unsigned int flags,number,trb_enqueue,trb_dequeue; struct dwc3_trb *trb_pool; unsigned long long trb_pool_dma; unsigned int resource_index; };
struct seq_file {void *private;};
#define DWC3_EP_ENABLED 1
#define DWC3_TRB_NUM 256
#define DWC3_TRB_CTRL_HWO 1
#define DWC3_TRB_CTRL_IOC (1U<<11)
#define DWC3_TRBCTL_TYPE(n) ((n)&(0x3fU<<4))
#define DWC3_TRB_SIZE_MASK 0x00ffffffU
#define DWC3_TRB_SIZE_TRBSTS(n) (((n)>>28)&0xf)
#define DWC3_EVENT_PENDING 1U
#define lower_32_bits(n) ((u32)(n))
#define upper_32_bits(n) ((u32)((n)>>32))
#define DWC3_TRB_CTRL_CHN 4
#define READ_ONCE(x) (x)
#define spin_lock_irqsave(lock,f) do {(void)(lock);(f)=0;}while(0)
#define spin_unlock_irqrestore(lock,f) do {(void)(lock);(void)(f);}while(0)
static char output[4096];
static void seq_puts(struct seq_file *s,const char *text) {(void)s;strcat(output,text);}
static void seq_printf(struct seq_file *s,const char *format,...) {(void)s;va_list a;va_start(a,format);vsnprintf(output+strlen(output),sizeof(output)-strlen(output),format,a);va_end(a);}
'''
MAIN = r'''
int main(void) {
 struct dwc3_event_buffer evt={.flags=1,.count=12,.lpos=44,.length=4096};
 struct dwc3 dwc={.ev_buf=&evt,.connected=1,.pullups_connected=1}; struct dwc3_trb ring[256]={0};
 struct dwc3_ep ep={.dwc=&dwc,.number=2,.trb_pool=(void *)1};
 struct seq_file s={.private=&ep};
 init(&ep.pending_list);init(&ep.started_list);init(&ep.cancelled_list);
 assert(dwc3_software_state_show(&s,NULL)==0);
 assert(strcmp(output,"software_state_version=2 active=0\n")==0);
 puts("PASS disabled endpoint avoids ring access");
 ep.flags=1;ep.endpoint.desc=&ep;ep.trb_pool=ring;
 ring[255].ctrl=1;output[0]=0;
 dwc3_software_state_show(&s,NULL);
 assert(strstr(output,"pending=0 started=0 cancelled=0 limited=0"));
 assert(strstr(output,"hwo=0 hwo_ioc=0 hwo_chain=0"));
 puts("PASS empty queue excludes the permanently owned Link TRB");
 struct dwc3_request a={.request={.num_mapped_sgs=4,.length=16384},.num_trbs=4,.num_pending_sgs=1};
 struct dwc3_request b={.num_trbs=2};struct dwc3_request p={0};struct dwc3_request c={0};
 add(&a.list,&ep.started_list);add(&b.list,&ep.started_list);
 add(&p.list,&ep.pending_list);add(&c.list,&ep.cancelled_list);
 ring[3].ctrl=1|4|16;ring[3].size=12288;ring[4].ctrl=1|DWC3_TRB_CTRL_IOC;
 ring[7].ctrl=1;ep.trb_enqueue=5;ep.trb_dequeue=3;a.trb=&ring[3];
 ep.trb_pool_dma=0x1234567887654000ULL;ep.resource_index=1;
 ring[255].ctrl=1|128;ring[255].bpl=lower_32_bits(ep.trb_pool_dma);ring[255].bph=upper_32_bits(ep.trb_pool_dma);
 output[0]=0;dwc3_software_state_show(&s,NULL);
 assert(strstr(output,"pending=1 started=2 cancelled=1 limited=0 trbs=6 pending_sgs=1"));
 assert(strstr(output,"first_trbs=4 first_sgs=1 first_mapped=4 first_length=16384 first_actual=0"));
 assert(strstr(output,"enqueue=5 dequeue=3 hwo=3 hwo_ioc=1 hwo_chain=1"));
 assert(strstr(output,"indices_valid=1 window_slots=2 window_hwo=2 outside_hwo=1"));
 assert(strstr(output,"head_present=1 head_matches_request=1 head_hwo=1 head_ioc=0 head_chain=1 head_type=1 head_remaining=12288 head_status=0"));
 assert(strstr(output,"link_hwo=1 link_type=8 link_target_valid=1"));
 assert(strstr(output,"resource_index=1 software_connected=1 software_pullups=1 software_suspended=0 software_link_state=0 pending_events=0 event_buffer_present=1 event_pending=1 event_count=12 event_lpos=44 event_length=4096"));
 assert(a.num_trbs==4 && ring[3].ctrl==21 && ring[255].ctrl==129);
 // Equal aggregate HWO counts can describe a consumed queue head and stale TRB.
 ring[3].ctrl=16;ring[7].ctrl=0;ring[9].ctrl=1;output[0]=0;
 dwc3_software_state_show(&s,NULL);
 assert(strstr(output,"window_hwo=1 outside_hwo=1"));
 assert(strstr(output,"head_present=1 head_matches_request=1 head_hwo=0"));
 // Driver index corruption is reported without indexing the Link TRB as data.
 ep.trb_dequeue=255;output[0]=0;dwc3_software_state_show(&s,NULL);
 assert(strstr(output,"indices_valid=0 window_slots=0 window_hwo=0"));
 assert(strstr(output,"head_present=0 head_matches_request=0"));
 ep.trb_dequeue=254;ep.trb_enqueue=1;a.trb=&ring[254];
 ring[4].ctrl=0;ring[9].ctrl=0;ring[0].ctrl=1;ring[254].ctrl=1;ring[3].ctrl=1;
 output[0]=0;dwc3_software_state_show(&s,NULL);
 assert(strstr(output,"window_slots=2 window_hwo=2 outside_hwo=1"));
 assert(strstr(output,"head_present=1 head_matches_request=1 head_hwo=1"));
 ep.trb_dequeue=3;ep.trb_enqueue=5;
 puts("PASS head/window/link/cached-event state distinguishes stale ownership without mutation");
 struct dwc3_request many[513]={0};init(&ep.pending_list);
 for(int i=0;i<513;i++)add(&many[i].list,&ep.pending_list);
 output[0]=0;dwc3_software_state_show(&s,NULL);
 assert(strstr(output,"pending=512 started=2 cancelled=1 limited=1"));
 puts("PASS queue walk is bounded and marks truncation");
}
'''

with tempfile.TemporaryDirectory(prefix='usb-sw-state-') as temp:
    root = Path(temp)
    target = root/'drivers/usb/dwc3/debugfs.c'
    target.parent.mkdir(parents=True)
    shutil.copyfile(KERNEL/'drivers/usb/dwc3/debugfs.c', target)
    sp.run(['git', 'apply', '--unsafe-paths', str(HERE/'dwc3-read-only-software-state.patch')],
           cwd=root, check=True, capture_output=True)
    source = target.read_text()
    start = source.index('static int dwc3_software_state_show(')
    body = source[start:source.index('\n}\n', start)+3]
    c = root/'check.c'
    c.write_text(STUBS+body+MAIN)
    binary = root/'check'
    sp.run([os.environ.get('CC', 'cc'), '-std=gnu11', '-Wall', '-Wextra', '-Wno-unused-parameter',
            str(c), '-o', str(binary)], check=True, capture_output=True)
    sp.run([str(binary)], check=True)

    # Real cached Android shell/awk, entirely against files below the fixture.
    fixture = root/'fixture'
    def put(name, text):
        path = fixture/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path
    for name, text in {
        'proc/uptime': '100.00 0.00\n',
        'proc/77/comm': 'kworker/u8:1\n',
        'proc/77/stack': '[<PRIVATE_ADDRESS>] copy_page_to_iter+0x4/0x80\n[<PRIVATE_ADDRESS>] ffs_user_copy_worker+0x4/0x80\n',
        'proc/78/comm': 'kworker/u8:2\n',
        'proc/78/stack': '[<PRIVATE_ADDRESS>] unrelated_private_symbol+0x4/0x80\n',
        'sys/kernel/debug/usb/4e00000.usb/ep1out/software_state': 'software_state_version=2 active=1 pending=2 started=0 hwo=0 head_hwo=0 window_hwo=0 event_pending=1\n',
    }.items():
        put(name, text)
    bins = fixture/'bin'
    bins.mkdir()
    for name, command in {'awk': f'{QEMU} {ANDROID}/linker64 {ANDROID}/system/bin/awk',
                          'getprop': 'true'}.items():
        put('bin/'+name, '#!/bin/sh\nexec '+command+' "$@"\n').chmod(0o755)
    env = dict(os.environ, USB_DIAG_ROOT=str(fixture),
               LD_LIBRARY_PATH=str(ANDROID/'lib64'), PATH=str(bins)+':'+os.environ['PATH'])
    before = {str(p):p.read_bytes() for p in fixture.rglob('*') if p.is_file()}
    result = sp.run([QEMU, str(ANDROID/'linker64'), str(ANDROID/'system/bin/sh'),
                     str(HERE/'collect-adb-out-queue.sh')], env=env, check=True,
                    capture_output=True, text=True, timeout=20)
    assert before == {str(p):p.read_bytes() for p in fixture.rglob('*') if p.is_file()}
    assert 'queue.before.ep1out.pending=2' in result.stdout
    assert 'queue.after.ep1out.pending=2' in result.stdout
    assert 'queue.before.ep1out.head_hwo=0' in result.stdout
    assert 'queue.after.ep1out.event_pending=1' in result.stdout
    assert 'ffs_copy_worker.1.stack=ffs_user_copy_worker' in result.stdout
    assert 'PRIVATE' not in result.stdout and 'unrelated_private_symbol' not in result.stdout
    assert 'out_queue_capture_complete=1' in result.stdout
    print('PASS Android one-shot queue/copy-worker capture is anonymous and read-only')
