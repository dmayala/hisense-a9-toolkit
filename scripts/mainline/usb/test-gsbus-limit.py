#!/usr/bin/env python3
"""GSBUSCFG1 field isolation and live configuration capture using actual patched C."""
import argparse, ast, os, re, shlex, subprocess as sp, tempfile
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--kernel-source',type=Path,required=True);a=p.parse_args()
HERE=Path(__file__).resolve().parent;K=a.kernel_source
CC=os.environ.get('CC','cc')
def function(s,name):
 m=re.search(r'^static [^\n]+\b'+name+r'\([^\n]*',s,re.M);assert m,name
 start=m.start();begin=s.index('{',start);depth=1;i=begin+1
 while depth:
  depth+=(s[i]=='{')-(s[i]=='}');i+=1
 return s[start:i]+'\n'
def compile_run(root,tag,text):
 c=root/(tag+'.c');c.write_text(text);exe=root/tag
 sp.run([CC,'-std=gnu11','-Wall','-Wextra','-Wno-unused-function','-Wno-unused-parameter',str(c),'-o',str(exe)],check=True)
 sp.run([str(exe)],check=True)
with tempfile.TemporaryDirectory(prefix='usb-gsbus-') as tmp:
 root=Path(tmp);gadget=(K/'drivers/usb/dwc3/gadget.c').read_text()
 helper=function(gadget,'dwc3_sm6115_stock_gsbuscfg1')
 definitions={};lines=(K/'drivers/usb/dwc3/core.h').read_text().splitlines();i=0
 while i<len(lines):
  line=lines[i];i+=1;m=re.match(r'#define (DWC3\w*)\b',line)
  if not m:continue
  while line.endswith('\\'):
   line+='\n'+lines[i];i+=1
  definitions[m[1]]=line
 macros='\n'.join(definitions[n] for n in ['DWC3_IP','DWC31_IP','DWC3_REVISION_ANY','DWC3_REVISION_260A','DWC3_REVISION_270A','DWC3_REVISION_330A','DWC3_IP_IS','DWC3_VER_IS_WITHIN','DWC3_GSBUSCFG1'])+'\n'
 stubs='''#include <assert.h>
#include <stdbool.h>
#include <string.h>
typedef unsigned int u32;
#define USB_DR_MODE_PERIPHERAL 2
struct node {const char *compatible;};
struct device {struct device *parent;struct node *of_node;};
struct dwc3 {int dr_mode;u32 ip,revision;struct device *dev;};
static bool of_device_is_compatible(struct node *n,const char *s){return n && !strcmp(n->compatible,s);}
static u32 current,reads,writes;
static u32 dwc3_readl(struct dwc3 *dwc,u32 reg){assert(reg==0xc104);reads++;return current;}
static void dwc3_writel(struct dwc3 *dwc,u32 reg,u32 val){assert(reg==0xc104);writes++;current=val;}
'''
 main='''int main(void){
 struct node n={"qcom,sm6115-dwc3"};struct device parent={.of_node=&n},dev={.parent=&parent};
 struct dwc3 d={.dr_mode=2,.ip=DWC3_IP,.revision=DWC3_REVISION_330A,.dev=&dev};
 u32 vectors[]={0x1700,0xa5a517a5,0,0xffffffff,0x1e00};
 for(unsigned i=0;i<sizeof(vectors)/sizeof(vectors[0]);i++){
  current=vectors[i];reads=writes=0;dwc3_sm6115_stock_gsbuscfg1(&d);
  assert(reads==1&&writes==1&&((current>>8)&15)==14);
  assert((current&~0xf00U)==(vectors[i]&~0xf00U));
  if(!i)assert(current==0x1e00);
  u32 changed=current;dwc3_sm6115_stock_gsbuscfg1(&d);assert(current==changed);
 }
 for(unsigned i=0;i<7;i++){
  d.dr_mode=2;d.ip=DWC3_IP;d.revision=DWC3_REVISION_330A;dev.parent=&parent;parent.of_node=&n;n.compatible="qcom,sm6115-dwc3";
  if(i==0)d.dr_mode=1;
  if(i==1)n.compatible="other";
  if(i==2)dev.parent=0;
  if(i==3)parent.of_node=0;
  if(i==4)d.ip=DWC31_IP;
  if(i==5)d.revision=DWC3_REVISION_260A;
  if(i==6)d.dr_mode=3;
  current=0x1700;reads=writes=0;dwc3_sm6115_stock_gsbuscfg1(&d);assert(!reads&&!writes&&current==0x1700);
 }
 return 0;}
'''
 compile_run(root,'policy',stubs+macros+helper+main)
 start=gadget.index('static int __dwc3_gadget_start(struct dwc3 *dwc)\n{')
 sub=gadget[start:gadget.index('\nstatic int dwc3_gadget_start(',start)]
 assert sub.index('dwc3_writel(dwc, DWC3_GRXTHRCFG, reg);')<sub.index('dwc3_sm6115_stock_gsbuscfg1(dwc);')<sub.index('dwc3_gadget_setup_nump(dwc);')
 assert 'dwc3_sm6115_stock_gctl' not in (K/'drivers/usb/dwc3/core.c').read_text()
 print('PASS actual GSBUSCFG1 helper changes only field11:8, preserves bit12, and excludes other roles/IPs/parents/revisions')
 # Reuse declarations from the existing diagnostic harness, without running it.
 tree=ast.parse((HERE/'test-command-link-diagnostics.py').read_text());constants={}
 for node in tree.body:
  if isinstance(node,ast.Assign) and isinstance(node.value,ast.Constant):
   for t in node.targets:
    if isinstance(t,ast.Name):constants[t.id]=node.value.value
 body=function((K/'drivers/usb/dwc3/debugfs.c').read_text(),'dwc3_hardware_state_show')
 assert 'dwc3_writel' not in body and 'pm_runtime_resume' not in body
 stubs=constants['STUBS'];read=constants['MAIN'].split('int main(void)',1)[0]
 read=read.replace('assert(reg==DWC3_DEV_IMOD(0));return 1;', '''if(reg==DWC3_DEV_IMOD(0))return 1;
 if(reg==DWC3_GCTL)return 0xa5a50000;
 if(reg==DWC3_GSBUSCFG0)return 0x2222000e;
 if(reg==DWC3_GSBUSCFG1)return 0x1e00;
 return reg;''')
 main='''int main(void){
 struct device dev={0};struct dwc3 dwc={.dev=&dev,.imod_interval=1};struct usb_endpoint_descriptor desc={2};
 struct dwc3_ep ep={.dwc=&dwc,.number=2,.flags=1,.endpoint={&desc}};struct seq_file seq={&ep};
 dwc3_hardware_state_show(&seq,0);assert(!mmio_reads&&!dev.usage&&strstr(output,"hardware_state_reason=1"));
 dev.active=1;dev.usage=7;ep.endpoint.desc=0;output[0]=0;dwc3_hardware_state_show(&seq,0);assert(!mmio_reads&&dev.usage==7);
 ep.endpoint.desc=&desc;output[0]=0;dwc3_hardware_state_show(&seq,0);assert(mmio_reads==19&&dev.usage==7&&!dwc.lock);
 assert(strstr(output,"hardware_state_version=2 hardware_state_available=1"));assert(strstr(output,"config_clock_gating_disabled=0"));assert(strstr(output,"config_grxthrcfg="));assert(strstr(output,"config_gsbuscfg0=572653582"));assert(strstr(output,"config_gsbuscfg1=7680"));
 return 0;}
'''
 defs={}
 for line in ((K/'drivers/usb/dwc3/core.h').read_text()+'\n'+(K/'drivers/usb/dwc3/debug.h').read_text()).splitlines():
  m=re.match(r'#define (DWC3_\w+)\b',line)
  if m:defs[m[1]]=line
 needed=set(re.findall(r'\bDWC3_\w+',body+read+main))
 while True:
  extra={n for key in needed for n in re.findall(r'\bDWC3_\w+',defs[key])}
  if extra<=needed:break
  needed|=extra
 compile_run(root,'registers',stubs+'\n'.join(defs[n] for n in sorted(needed))+'\n'+body+read+main)
 print('PASS register snapshot retains no-resume/lock/reference gates and reports live bus values with normal clock policy')
 # Actual Android shell parser; only numeric allowlisted configuration enters output.
 ANDROID=Path('/home/user/A9-build/mainline/sol-wifi/target-audit');QEMU='/nix/store/abpmwxx8hzfv201mjri0bxmg4jsf4gw9-qemu-10.1.0/bin/qemu-aarch64'
 shell=[QEMU,str(ANDROID/'linker64'),str(ANDROID/'system/bin/sh')];fixture=root/'fixture'
 def put(n,s):
  p=fixture/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(s);return p
 put('proc/uptime','100.00 0.00\n');put('proc/self/mountinfo','1 0 0:1 / /sys/kernel/debug rw - debugfs debugfs rw\n')
 for slot in ['ep1in','ep1out']:
  base='sys/kernel/debug/usb/4e00000.usb/'+slot+'/'
  put(base+'transfer_type','bulk\n');put(base+'software_state','software_state_version=3 active=1 started=8 head_hwo=1\n');put(base+'hardware_state','hardware_state_version=2 hardware_state_available=1 config_gctl=0 config_clock_gating_disabled=0 config_gsbuscfg0=572653582 config_gsbuscfg1=7680\n')
 for n,args in {'sh':shell,'awk':[QEMU,str(ANDROID/'linker64'),str(ANDROID/'system/bin/awk')],'getprop':['true']}.items():put('bin/'+n,'#!/bin/sh\nexec '+shlex.join(args)+' "$@"\n').chmod(0o755)
 env=dict(os.environ,USB_DIAG_ROOT=str(fixture),LD_LIBRARY_PATH=str(ANDROID/'lib64'),PATH=str(fixture/'bin')+':'+os.environ['PATH'])
 before={str(p):p.read_bytes() for p in fixture.rglob('*') if p.is_file()}
 r=sp.run(shell+[str(HERE/'collect-adb-out-queue.sh'),'--registers'],env=env,check=False,capture_output=True,text=True,timeout=30)
 assert r.returncode==0,(r.returncode,r.stderr,r.stdout[-2000:])
 assert 'hardware.before.ep1out.config_clock_gating_disabled=0' in r.stdout
 assert 'hardware.after.ep1in.config_gsbuscfg1=7680' in r.stdout
 assert 'hardware.before.ep1out.config_gsbuscfg0=572653582' in r.stdout
 assert before=={str(p):p.read_bytes() for p in fixture.rglob('*') if p.is_file()}
 print('PASS Android collector emits live GSBUSCFG0/1 and leaves fixtures unchanged')
 put('sys/kernel/debug/usb/4e00000.usb/ep1out/hardware_state','config_gctl=PRIVATE\n')
 r=sp.run(shell+[str(HERE/'collect-adb-out-queue.sh'),'--registers'],env=env,check=False,capture_output=True,text=True,timeout=30)
 assert r.returncode==0,(r.returncode,r.stderr,r.stdout[-2000:])
 assert 'PRIVATE' not in r.stdout and 'malformed=1' in r.stdout
 print('PASS malformed new register values are rejected without disclosure')
