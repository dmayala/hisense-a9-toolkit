#!/usr/bin/env python3
"""Five focused host groups for the opt-in EVT diagnostic; no phone access."""
from pathlib import Path
import argparse,os,re,shlex,subprocess as sp,tempfile
P=argparse.ArgumentParser();P.add_argument('--kernel-source',type=Path,required=True);a=P.parse_args();K=a.kernel_source;HERE=Path(__file__).resolve().parent

def function(text,prefix):
 start=text.index(prefix);end=text.index('\n}',start)+2;return text[start:end]+'\n'
header=(K/'drivers/usb/dwc3/a9-evt.h').read_text().replace('#include <linux/types.h>','')
debug=(K/'drivers/usb/dwc3/debugfs.c').read_text();start=debug.index('/* A9 event diagnostics:');end=debug.index('DEFINE_SHOW_ATTRIBUTE(a9_event_accounting);',start);body=debug[start:end]
maptext=(K/'drivers/usb/gadget/udc/core.c').read_text();iommu=(K/'drivers/iommu/dma-iommu.c').read_text()
assert 'A9_iommu_iova_rollback' not in iommu[:iommu.index('static int a9_iommu_dma_map_sg_impl(')]
stubs=r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
typedef uint64_t u64;typedef uint32_t u32;typedef unsigned long dma_addr_t;typedef _Bool bool;
#define true 1
#define false 0
#define ENOMEM 12
#define EFAULT 14
#define GFP_KERNEL 0
#define FUNCTIONFS_MAGIC 0xa647361
#define DEFINE_SPINLOCK(n) int n
#define spin_lock_irqsave(l,f) do{(void)(l);(f)=0;}while(0)
#define spin_unlock_irqrestore(l,f) do{(void)(l);(void)(f);}while(0)
#define max(a,b) ((a)>(b)?(a):(b))
#define kmalloc(n,f) malloc(n)
#define kfree(p) free(p)
struct usb_endpoint_descriptor {int bulk;};
struct usb_ep {struct usb_endpoint_descriptor *desc;};
struct scatterlist {int unused;};
struct usb_request {struct usb_ep *ep;unsigned length,num_sgs,num_mapped_sgs;int sg_was_mapped,dma_mapped;struct scatterlist *sg;void *buf;dma_addr_t dma;};
struct node {int match;};
struct device {struct device *parent;struct node *of_node;int iommu;};
struct super_block {unsigned long s_magic;};struct inode {struct super_block *i_sb;};struct file {struct inode *inode;};
struct task {struct task *group_leader;char comm[16];};static struct task task;static struct task *current=&task;
static bool usb_endpoint_xfer_bulk(struct usb_endpoint_descriptor *d){return d->bulk;}
static bool of_device_is_compatible(struct node *n,const char *s){(void)s;return n&&n->match;}
static struct inode *file_inode(struct file *f){return f->inode;}
static u64 tick;static u64 ktime_get_boottime_ns(void){return ++tick;}
struct seq_file {int unused;};static char output[65536];
static void seq_printf(struct seq_file *s,const char *fmt,...){(void)s;va_list ap;va_start(ap,fmt);size_t n=strlen(output);vsnprintf(output+n,sizeof(output)-n,fmt,ap);va_end(ap);}
enum dma_data_direction {DMA_TO_DEVICE,DMA_FROM_DEVICE};
static int mock_mapped=1,mock_single_error,mock_invalid,map_ops,unmap_ops,low_ret=1;
static int dma_map_sg(struct device *d,struct scatterlist *s,int n,enum dma_data_direction dir){(void)d;(void)s;(void)n;(void)dir;map_ops++;return mock_mapped;}
static dma_addr_t dma_map_single(struct device *d,void *b,unsigned n,enum dma_data_direction dir){(void)d;(void)b;(void)n;(void)dir;map_ops++;return 1;}
static void dma_unmap_sg(struct device *d,struct scatterlist *s,int n,enum dma_data_direction dir){(void)d;(void)s;(void)n;(void)dir;unmap_ops++;}
static void dma_unmap_single(struct device *d,dma_addr_t x,unsigned n,enum dma_data_direction dir){(void)d;(void)x;(void)n;(void)dir;unmap_ops++;}
static int dma_mapping_error(struct device *d,dma_addr_t a){(void)d;(void)a;return mock_single_error;}
static int is_vmalloc_addr(void *p){(void)p;return mock_invalid;}
static int object_is_on_stack(void *p){(void)p;return 0;}
static int device_iommu_mapped(struct device *d){return d->iommu;}
#define dev_err(...) do{}while(0)
static int a9_iommu_dma_map_sg_impl(struct device *d,struct scatterlist *s,int n,enum dma_data_direction x,unsigned long attrs){(void)d;(void)s;(void)n;(void)x;(void)attrs;return low_ret;}
static void a9_iommu_dma_unmap_sg_impl(struct device *d,struct scatterlist *s,int n,enum dma_data_direction x,unsigned long attrs){(void)d;(void)s;(void)n;(void)x;(void)attrs;}
'''
main=r'''
int main(void){
 struct usb_endpoint_descriptor desc={1};struct usb_ep ep={&desc};struct node node={1};struct device dev={.of_node=&node,.iommu=1};struct usb_request req[65]={0};
 for(int i=0;i<65;i++){req[i].ep=&ep;req[i].length=16384;req[i].num_sgs=4;}
 for(int i=0;i<8;i++)assert(!usb_gadget_map_request_by_dev(&dev,&req[i],0));
 for(int i=0;i<1024;i++){usb_gadget_unmap_request_by_dev(&dev,&req[i%8],0);assert(!usb_gadget_map_request_by_dev(&dev,&req[i%8],0));}
 assert(a9_evt.count[A9_map_ok]==1032 && a9_evt.count[A9_unmap_tracked]==1024 && a9_evt.count[A9_map_outstanding]==8 && a9_evt.count[A9_map_highwater]==8);
 for(int i=0;i<8;i++)usb_gadget_unmap_request_by_dev(&dev,&req[i],0);
 assert(!a9_evt.count[A9_map_outstanding] && map_ops==unmap_ops);
 mock_mapped=0;assert(usb_gadget_map_request_by_dev(&dev,&req[0],0)==-EFAULT);assert(a9_evt.count[A9_map_sg_fail]==1);mock_mapped=1;
 req[0].num_sgs=0;mock_single_error=1;assert(usb_gadget_map_request_by_dev(&dev,&req[0],0)==-EFAULT);assert(a9_evt.count[A9_map_single_fail]==1);mock_single_error=0;
 assert(!usb_gadget_map_request_by_dev(&dev,&req[0],0));usb_gadget_unmap_request_by_dev(&dev,&req[0],0);assert(a9_evt.count[A9_unmap_single]==1);
 int maps=map_ops;req[0].length=0;assert(!usb_gadget_map_request_by_dev(&dev,&req[0],0));usb_gadget_unmap_request_by_dev(&dev,&req[0],0);req[0].length=16384;req[0].sg_was_mapped=1;assert(!usb_gadget_map_request_by_dev(&dev,&req[0],0));usb_gadget_unmap_request_by_dev(&dev,&req[0],0);assert(map_ops==maps && !a9_evt.count[A9_map_outstanding]);req[0].sg_was_mapped=0;
 puts("1 PASS actual gadget map/unmap hooks pair >512 requests; SG/single failures, zero/premapped no-ops retain behavior");
 memset(&a9_evt,0,sizeof(a9_evt));
 for(int i=0;i<65;i++)a9_evt_dma(&req[i],0,true,true);
 a9_evt_dma(&req[0],0,true,true);a9_evt_dma(&req[64],0,false,false);
 assert(a9_evt.count[A9_map_outstanding]==64 && a9_evt.count[A9_map_ledger_overflow]==1 && a9_evt.count[A9_map_duplicate]==1 && a9_evt.count[A9_unmap_unmatched]==1);
 for(int i=0;i<64;i++)a9_evt_dma(&req[i],0,false,false);
 assert(!a9_evt.count[A9_map_outstanding]);
 a9_evt_add(A9_out_givebacks,510);a9_evt_add(A9_out_completed_bytes,123);a9_evt_add(A9_event_acked_bytes,2040);a9_evt_add(A9_event_parsed_bytes,2040);a9_evt_start(8,2);a9_evt_add(A9_out_givebacks,1);
 assert(a9_evt.count[A9_start_out_givebacks]==510 && a9_evt.count[A9_start_out_completed_bytes]==123 && a9_evt.count[A9_start_event_acked_bytes]==a9_evt.count[A9_start_event_parsed_bytes]);
 struct seq_file seq;output[0]=0;a9_event_accounting_show(&seq,NULL);assert(strstr(output,"event_accounting_version=1") && !strstr(output,"0x") && !strstr(output," req="));assert(a9_evt.history_seq>64);
 puts("2 PASS bounded ledger overflow/duplicate/unmatched guards, START baselines and address-free history output");
 low_ret=-12;assert(iommu_dma_map_sg(&dev,NULL,4,DMA_FROM_DEVICE,0)==-12);assert(a9_evt.count[A9_iommu_map_sg_fail]==1 && a9_evt.count[A9_iommu_last_map_errno]==12);
 low_ret=2;assert(iommu_dma_map_sg(&dev,NULL,4,DMA_FROM_DEVICE,0)==2);iommu_dma_unmap_sg(&dev,NULL,4,DMA_FROM_DEVICE,0);assert(a9_evt.count[A9_iommu_map_sg_ok]==1 && a9_evt.count[A9_iommu_unmap_sg_calls]==1);
 assert(iommu_dma_map_sg(&dev,NULL,4,DMA_TO_DEVICE,0)==2);assert(a9_evt.count[A9_iommu_map_sg_calls]==2);
 task.group_leader=&task;strcpy(task.comm,"adbd");assert(a9_evt_is_adbd());strcpy(task.comm,"other");assert(!a9_evt_is_adbd());
 a9_evt_aio_snapshot(&dev,1,126,8,0,4,17,130,5);assert(a9_evt.aio[1].head==4 && a9_evt.aio[1].cached==4 && a9_evt.aio[1].nr==126);
 puts("3 PASS IOMMU wrappers preserve exact returns/direction scope; AIO role and bounded numeric snapshot");
}
'''
program=stubs+header+body+function(maptext,'int usb_gadget_map_request_by_dev(')+function(maptext,'void usb_gadget_unmap_request_by_dev(')+function(iommu,'int iommu_dma_map_sg(')+function(iommu,'void iommu_dma_unmap_sg(')+main
with tempfile.TemporaryDirectory(prefix='a9-evt-test-') as t:
 root=Path(t);c=root/'check.c';c.write_text(program);binary=root/'check'
 sp.run([os.environ.get('CC','cc'),'-std=gnu11','-Wall','-Wextra','-Wno-unused-parameter',str(c),'-o',str(binary)],check=True);sp.run([str(binary)],check=True)
 gadget=(K/'drivers/usb/dwc3/gadget.c').read_text();aio=(K/'fs/aio.c').read_text();ffs=(K/'drivers/usb/gadget/function/f_fs.c').read_text();touch=(K/'drivers/input/touchscreen/atmel_mxt_ts.c').read_text()
 assert 'a9_evt_add(A9_event_acked_bytes, count)' in gadget and 'a9_evt_add(A9_event_parsed_bytes, 4)' in gadget
 assert aio.index('A9_aio_adbd_slots_fail')>aio.index('if (unlikely(!get_reqs_available(ctx)))')
 assert 'A9_aio_adbd_alloc_fail' in aio and 'a9_aio_snapshot(ctx, iocb.aio_lio_opcode)' in aio
 assert 'A9_ffs_queue_errors' in ffs and 'A9_ffs_aio_complete' in ffs and 'A9_ffs_worker_exit' in ffs and 'A9_ffs_req_frees' in ffs
 recovery=function(touch,'static void mxt_recover_hsync(');assert recovery.index('a9_evt_add(A9_touch_hsync_calls')>recovery.index('mxt_write_reg(')
 assert 'a9_evt_set(A9_touch_input_live, 1)' in touch and 'a9_evt_set(A9_touch_input_live, 0)' in touch
 assert all(x not in body for x in ['dwc3_writel','pm_runtime','dma_map_sg','trace_','pr_info'])
 print('4 PASS event/FFS/AIO/error/touch hook placement and read-only memory-only accounting checks')
 android=Path('/home/user/A9-build/mainline/sol-wifi/target-audit');qemu='/nix/store/abpmwxx8hzfv201mjri0bxmg4jsf4gw9-qemu-10.1.0/bin/qemu-aarch64';shell=[qemu,str(android/'linker64'),str(android/'system/bin/sh')]
 fixture=root/'fixture'
 def put(p,text):
  p=fixture/p;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text);return p
 for name,args in {'sh':shell,'awk':[qemu,str(android/'linker64'),str(android/'system/bin/awk')],'getprop':['true']}.items():put('bin/'+name,'#!/bin/sh\nexec '+shlex.join(args)+' "$@"\n').chmod(0o755)
 env=dict(os.environ,USB_DIAG_ROOT=str(fixture),LD_LIBRARY_PATH=str(android/'lib64'),PATH=str(fixture/'bin')+':'+os.environ['PATH'])
 put('proc/uptime','100.00 0.00\n');put('proc/self/mountinfo','1 0 0:1 / /sys/kernel/debug rw - debugfs debugfs rw\n');put('data/local/tmp/.keep','')
 base='sys/kernel/debug/usb/4e00000.usb/'
 put(base+'ep1out/software_state','software_state_version=3 active=1 ring_data_slots=127 ring_alloc_slots=256\n');put(base+'ep1out/transfer_type','bulk\n')
 put(base+'event_accounting','event_accounting_version=1 map_ok=518 unmap_tracked=510 map_outstanding=8\nhistory_slot=63 sequence=510 ns=42 kind=1 a=8 b=16384 c=1\ndma_slot=0 request_sequence=519 ns=43 length=16384 original_nents=4 mapped_nents=1 iommu_backed=1\naio_slot=1 samples=3 switches=0 ns=44 nr_events=126 max_reqs=8 global_available=0 cached_available=4 completed_events=8 head=9 tail=17\n')
 put('proc/a9-diag-dmesg','[ 1.25] PRIVATE_SENTINEL A9_MXT_DIAG probe_errno=0\n[ 1.26] A9_MXT_DIAG input_registered=1\n[ 2.00] A9_MXT_HSYNC_LOST T6=0x20 recovery=4/4 ret=0\nA9_MXT_DIAG probe_errno=0 PRIVATE_SENTINEL\n')
 before={str(p):(p.read_bytes(),p.stat().st_mode) for p in fixture.rglob('*') if p.is_file()}
 r=sp.run(shell+[str(HERE/'collect-adb-out-queue.sh')],env=env,check=True,capture_output=True,text=True,timeout=20)
 assert 'event.after.map_outstanding=8' in r.stdout and 'event.before.history.63.sequence=510' in r.stdout and 'touch.dmesg_matches=3' in r.stdout and 'PRIVATE_SENTINEL' not in r.stdout
 assert before=={str(p):(p.read_bytes(),p.stat().st_mode) for p in fixture.rglob('*') if p.is_file()}
 put(base+'event_accounting','map_ok=PRIVATE_SENTINEL\naddress=123\nhistory_slot=64 sequence=1\n')
 r=sp.run(shell+[str(HERE/'collect-adb-out-queue.sh'),'--events-only'],env=env,check=True,capture_output=True,text=True,timeout=20);assert 'malformed=1' in r.stdout and 'PRIVATE_SENTINEL' not in r.stdout and 'address=' not in r.stdout
 put(base+'event_accounting','event_accounting_version=1 map_ok=1\n')
 r=sp.run(shell+[str(HERE/'collect-adb-out-delayed.sh'),'0'],env=env,check=True,capture_output=True,text=True,timeout=20)
 log=fixture/'data/local/tmp/adb-out-queue-delayed.txt';assert log.stat().st_mode&0o777==0o600 and 'event.pre_delay.map_ok=1' in log.read_text() and 'delayed_capture_rc=0' in log.read_text()
 saved=log.read_bytes();r=sp.run(shell+[str(HERE/'collect-adb-out-delayed.sh'),'0'],env=env,capture_output=True);assert r.returncode and log.read_bytes()==saved
 print('5 PASS Android collector schemas/privacy/read-only fixture and delayed local0600 baseline/capture/refusal')
