#!/usr/bin/env python3
"""Focused geometry/accounting/Android checks; no hardware or stall qualification."""
from pathlib import Path
import ast,os,re,shlex,shutil,subprocess as sp,tempfile
HERE=Path(__file__).resolve().parent
KERNEL=Path('/home/user/A9-build/mainline/linux-7.2.10-gpu')
ANDROID=Path('/home/user/A9-build/mainline/sol-wifi/target-audit')
QEMU='/nix/store/abpmwxx8hzfv201mjri0bxmg4jsf4gw9-qemu-10.1.0/bin/qemu-aarch64'
SHELL=[QEMU,str(ANDROID/'linker64'),str(ANDROID/'system/bin/sh')]
# Reuse only the earlier fixture's declarations, not its execution/tests.
old={n.targets[0].id:ast.literal_eval(n.value) for n in ast.parse((HERE/'test-command-link-diagnostics.py').read_text()).body if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and n.targets[0].id in ['STUBS','MAIN']}
stubs=old['STUBS'].replace('typedef uint64_t u64;', 'typedef uint64_t u64;\ntypedef unsigned char u8;\nstruct dwc3_trb {u32 bpl,bph,size,ctrl;};\nstruct list_head {int unused;};\nstruct dwc3_request {struct dwc3_trb *trb;int num_trbs;};')
stubs=stubs.replace('struct {struct usb_endpoint_descriptor *desc;} endpoint;};','struct {struct usb_endpoint_descriptor *desc;} endpoint;bool direction;u8 trb_enqueue,trb_dequeue;struct dwc3_trb *trb_pool;struct list_head started_list;};')
main=r'''
static bool busy;
static struct dwc3_request first;
static struct dwc3_request *next_request(struct list_head *l) {(void)l;return busy?&first:NULL;}
HELPERS
int main(void) {
 struct device dev={0};struct dwc3 dwc={.dev=&dev};struct usb_endpoint_descriptor desc={2};
 struct dwc3_trb pool[DWC3_TRB_NUM]={0};
 struct dwc3_ep ep={.dwc=&dwc,.number=2,.flags=1,.endpoint={&desc},.trb_pool=pool};
 struct dwc3_cmd_stats stats={0};struct seq_file seq={&ep};
 dwc3_cmd_records.keys[0]=(unsigned long)&ep;dwc3_cmd_records.values[0]=&stats;
 assert(DWC3_TRB_NUM==256 && DWC3_TRB_OUT_NUM==128 && sizeof(pool)==4096 && dwc3_ring_trb_count(&ep)==128);
 u8 index=0;for(int i=1;i<=127*4;i++){dwc3_ep_inc_trb(&ep,&index);assert(index==(i%127));}
 ep.direction=true;assert(dwc3_ring_trb_count(&ep)==256);
 for(int i=1;i<=255*2;i++){dwc3_ep_inc_trb(&ep,&index);assert(index==(i%255));}
 ep.direction=false;
 for(int e=0;e<127;e++)for(int d=0;d<127;d++) {
  ep.trb_enqueue=e;ep.trb_dequeue=d;busy=false;
  unsigned int used=(e+127-d)%127;
  assert(dwc3_calc_trbs_left(&ep)==127-used);
 }
 ep.trb_enqueue=ep.trb_dequeue=5;busy=true;first.num_trbs=1;
 assert(dwc3_calc_trbs_left(&ep)==0);busy=false;
 puts("PASS OUT ring wraps/capacity are correct at127 data slots, IN stays255, allocation stays4096 bytes");
 ep.trb_dequeue=125;for(int i=0;i<256;i++)pool[i].ctrl=DWC3_TRB_CTRL_HWO;
 struct dwc3_request req={.trb=pool+125,.num_trbs=4};
 dwc3_gadget_ep_skip_trbs(&ep,&req);
 assert(ep.trb_dequeue==2 && req.num_trbs==0 && stats.skipped==4 && stats.dequeue_wraps==1 && stats.reclaims==0);
 assert(!(pool[125].ctrl&DWC3_TRB_CTRL_HWO) && !(pool[126].ctrl&DWC3_TRB_CTRL_HWO));
 assert(!(pool[0].ctrl&DWC3_TRB_CTRL_HWO) && !(pool[1].ctrl&DWC3_TRB_CTRL_HWO));
 assert(pool[127].ctrl&DWC3_TRB_CTRL_HWO);
 req.trb=NULL;req.num_trbs=8;dwc3_gadget_ep_skip_trbs(&ep,&req);assert(stats.skipped==4 && ep.trb_dequeue==2);
 puts("PASS actual cancellation skip path records dequeue advances/wraps separately and never modifies the Link TRB");
 stats.reclaims=510;stats.skipped=8;stats.dequeue_wraps=2;ep.trb_dequeue=8;
 dwc3_debugfs_record_ep_cmd(&ep,6,0,1,6|DWC3_DEPCMD_PARAM(2));
 assert(stats.successful_starts==1 && stats.last_start_dequeue==8 && stats.last_start_resource==2);
 assert(stats.start_reclaims==510 && stats.start_skips==8 && stats.start_dequeue_wraps==2);
 u64 when=stats.last_start_ns;
 dwc3_debugfs_record_ep_progress(&ep,DWC3_DIAG_RECLAIM,1);
 dwc3_debugfs_record_ep_progress(&ep,DWC3_DIAG_SKIP,0);
 dwc3_debugfs_record_ep_cmd(&ep,6,-ETIMEDOUT,5000,DWC3_DEPCMD_CMDACT);
 assert(stats.successful_starts==1 && stats.last_start_ns==when && stats.start_reclaims==510 && stats.start_skips==8);
 output[0]=0;dwc3_command_state_show(&seq,NULL);
 assert(strstr(output,"command_state_version=2") && strstr(output,"skipped=9") && strstr(output,"last_start_dequeue=8"));
 assert(stats.reclaims-stats.start_reclaims==1 && stats.skipped-stats.start_skips==1);
 puts("PASS successful START baselines distinguish transfer generations, prior skips and failed START commands");
}
'''
with tempfile.TemporaryDirectory(prefix='dwc3-ring-fetch-') as temp:
 root=Path(temp);src=root/'drivers/usb/dwc3';src.mkdir(parents=True)
 for n in ['core.c','core.h','gadget.c','debugfs.c','debug.h']:shutil.copy2(KERNEL/'drivers/usb/dwc3'/n,src/n)
 for n in ['dwc3-propagate-gadget-resume-error.patch','dwc3-read-only-software-state.patch','dwc3-sm6115-ack-out-update-trial.patch','dwc3-command-link-diagnostics.patch','dwc3-sm6115-disable-gadget-lpm-trial.patch','dwc3-ring-fetch-discriminator.patch']:
  sp.run(['git','apply','--unidiff-zero',str(HERE/n)],cwd=root,check=True,capture_output=True)
 debug=(src/'debugfs.c').read_text();gadget=(src/'gadget.c').read_text()
 a=debug.index('/* Private diagnostic records:');body=debug[a:debug.index('static int dwc3_trb_ring_show(',a)]
 assert 'dwc3_writel' not in body and 'pm_runtime_resume' not in body
 assert gadget.count('sizeof(struct dwc3_trb) * DWC3_TRB_NUM')==3
 def function(text,prefix):
  a=text.index(prefix);b=text.index('\n}',a)+2;return text[a:b]+'\n'
 helpers=function((src/'core.h').read_text(),'static inline unsigned int dwc3_ring_trb_count(')+function(gadget,'static void dwc3_ep_inc_trb(')+function(gadget,'static void dwc3_ep_inc_deq(')+function(gadget,'static u32 dwc3_calc_trbs_left(')+function(gadget,'static void dwc3_gadget_ep_skip_trbs(')
 program=old['MAIN'].split('int main(void)',1)[0]+main.replace('HELPERS',helpers)
 definitions={}
 for line in ((src/'core.h').read_text()+'\n'+(src/'debug.h').read_text()).splitlines():
  m=re.match(r'#define (DWC3_\w+)\b',line)
  if m:definitions[m[1]]=line
 needed=set(re.findall(r'\bDWC3_\w+',body+program))
 while True:
  extra={n for k in needed for n in re.findall(r'\bDWC3_\w+',definitions[k])}
  if extra<=needed:break
  needed|=extra
 c=root/'check.c';c.write_text(stubs+'\n'.join(definitions[n] for n in sorted(needed))+'\n'+body+program)
 binary=root/'check';sp.run([os.environ.get('CC','cc'),'-std=gnu11','-Wall','-Wextra','-Wno-unused-parameter','-Wno-unused-function',str(c),'-o',str(binary)],check=True);sp.run([str(binary)],check=True)
 fixture=root/'fixture'
 def put(name,text):
  p=fixture/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text);return p
 put('proc/uptime','100.00 0.00\n');put('proc/self/mountinfo','1 0 0:1 / /sys/kernel/debug rw - debugfs debugfs rw\n')
 for name,args in {'sh':SHELL,'awk':[QEMU,str(ANDROID/'linker64'),str(ANDROID/'system/bin/awk')],'getprop':['true']}.items():put('bin/'+name,'#!/bin/sh\nexec '+shlex.join(args)+' "$@"\n').chmod(0o755)
 env=dict(os.environ,USB_DIAG_ROOT=str(fixture),LD_LIBRARY_PATH=str(ANDROID/'lib64'),PATH=str(fixture/'bin')+':'+os.environ['PATH'])
 base='sys/kernel/debug/usb/4e00000.usb/ep1out/'
 put(base+'transfer_type','bulk\n')
 put(base+'software_state','software_state_version=3 active=1 ring_data_slots=127 ring_alloc_slots=256\n')
 put(base+'command_state','command_state_version=2 record_available=1 skipped=8 successful_starts=2 last_start_dequeue=8 start_reclaims=0 start_skips=8 start_dequeue_wraps=0\n')
 before={str(p):p.read_bytes() for p in fixture.rglob('*') if p.is_file()}
 result=sp.run(SHELL+[str(HERE/'collect-adb-out-queue.sh')],env=env,check=True,capture_output=True,text=True,timeout=20)
 assert 'out_queue_capture_version=5' in result.stdout and 'queue.before.ep1out.ring_data_slots=127' in result.stdout
 assert 'command.after.ep1out.skipped=8' in result.stdout and 'command.after.ep1out.start_skips=8' in result.stdout and 'malformed' not in result.stdout
 assert before=={str(p):p.read_bytes() for p in fixture.rglob('*') if p.is_file()}
 put(base+'software_state','software_state_version=2 active=1 head_hwo=1\n');put(base+'command_state','command_state_version=1 record_available=1 reclaims=510\n')
 result=sp.run(SHELL+[str(HERE/'collect-adb-out-queue.sh')],env=env,check=True,capture_output=True,text=True,timeout=20)
 assert 'command.after.ep1out.reclaims=510' in result.stdout and 'malformed' not in result.stdout
 put(base+'command_state','command_state_version=2 skipped=SECRET\n')
 result=sp.run(SHELL+[str(HERE/'collect-adb-out-queue.sh')],env=env,check=True,capture_output=True,text=True,timeout=20)
 assert 'malformed=1' in result.stdout and 'SECRET' not in result.stdout
 print('PASS Android collector accepts new/old numeric versions, rejects malformed fields and preserves read-only fixtures')
