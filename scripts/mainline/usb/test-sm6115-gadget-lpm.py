#!/usr/bin/env python3
"""Exercise the candidate's real policy and existing gadget consumers; no device access."""
from pathlib import Path
import os, re, shutil, subprocess as sp, tempfile
HERE=Path(__file__).resolve().parent
KERNEL=Path('/home/user/A9-build/mainline/linux-7.2.10-gpu')
with tempfile.TemporaryDirectory(prefix='usb-sm6115-lpm-') as temp:
    root=Path(temp);p=root/'drivers/usb/dwc3/core.c';p.parent.mkdir(parents=True)
    shutil.copy2(KERNEL/'drivers/usb/dwc3/core.c',p)
    sp.run(['git','apply',str(HERE/'dwc3-sm6115-disable-gadget-lpm-trial.patch')],cwd=root,check=True,capture_output=True)
    source=p.read_text();start=source.index('\tdwc->usb2_gadget_lpm_disable =')
    policy=source[start:source.index('\tdevice_property_read_u8(dev, "snps,rx-thr-num-pkt",',start)]
    gadget=(KERNEL/'drivers/usb/dwc3/gadget.c').read_text()
    start=gadget.index('\t/* Enable USB2 LPM Capability */')
    connect=gadget[start:gadget.index('\n\tdep = dwc->eps[0];',start)]
    advertisement=re.search(r'\tdwc->gadget->lpm_capable\s*=\s*!dwc->usb2_gadget_lpm_disable;',gadget)[0]
    header=(KERNEL/'drivers/usb/dwc3/core.h').read_text()
    names=['DWC3_DCFG','DWC3_DCTL','DWC3_DCFG_LPM_CAP','DWC3_DCTL_HIRD_THRES_MASK','DWC3_DCTL_L1_HIBER_EN','DWC3_DCTL_HIRD_THRES','DWC3_DCTL_NYET_THRES_MASK','DWC3_DCTL_NYET_THRES','DWC3_DSTS_SUPERSPEED','DWC3_DSTS_SUPERSPEED_PLUS']
    defs=[]
    for name in names:
        defs.append(re.search(r'^#define '+name+r'(?:\([^\n]*?\))?\s+[^\n]*(?:\\\n[^\n]*)*',header,re.M)[0])
    stubs=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
typedef unsigned int u32;
#define BIT(n) (1U<<(n))
#define GENMASK(h,l) ((~0U<<(l)) & (~0U>>(31-(h))))
#define DWC3_VER_IS_WITHIN(...) 0
#define DWC3_VER_IS_PRIOR(...) 0
#define WARN_ONCE(...) ((void)0)
struct device_node { bool sm6115; };
struct device {struct device *parent; struct device_node *of_node; bool disable;};
struct gadget {bool lpm_capable;};
struct dwc3 {struct device *dev; struct gadget *gadget; bool usb2_gadget_lpm_disable, usb2_lpm_disable, is_utmi_l1_suspend, has_lpm_erratum;u32 hird_threshold,lpm_nyet_threshold;};
static u32 dcfg,dctl;
static bool device_property_read_bool(struct device *dev,const char *name) {assert(!strcmp(name,"snps,usb2-gadget-lpm-disable"));return dev->disable;}
static bool of_device_is_compatible(const struct device_node *n,const char *s) {assert(!strcmp(s,"qcom,sm6115-dwc3"));return n && n->sm6115;}
static u32 dwc3_readl(struct dwc3 *d,u32 reg) {(void)d;assert(reg==DWC3_DCFG || reg==DWC3_DCTL);return reg==DWC3_DCFG?dcfg:dctl;}
static void dwc3_writel(struct dwc3 *d,u32 reg,u32 value) {(void)d;assert(reg==DWC3_DCFG);dcfg=value;}
static void dwc3_gadget_dctl_write_safe(struct dwc3 *d,u32 value) {(void)d;dctl=value;}
'''
    main=r'''
int main(void) {
 struct device_node node={true};struct device parent={.of_node=&node},dev={.parent=&parent};
 struct gadget gadget={true};struct dwc3 dwc={.dev=&dev,.gadget=&gadget,.hird_threshold=12,.lpm_nyet_threshold=15};
 policy(&dwc);assert(dwc.usb2_gadget_lpm_disable);advertise(&dwc);assert(!gadget.lpm_capable);
 dcfg=0x100|DWC3_DCFG_LPM_CAP;dctl=0x200|DWC3_DCTL_HIRD_THRES_MASK;
 connect_done(&dwc,0);assert(dcfg==0x100 && dctl==0x200);
 puts("PASS SM6115 disables both gadget LPM advertisement and the existing DCFG LPM capability, preserving unrelated bits");
 node.sm6115=false;dev.disable=false;policy(&dwc);assert(!dwc.usb2_gadget_lpm_disable);
 advertise(&dwc);assert(gadget.lpm_capable);dcfg=0x100;dctl=0x200;
 connect_done(&dwc,0);assert(dcfg==(0x100|DWC3_DCFG_LPM_CAP));
 assert(dctl==(0x200|DWC3_DCTL_HIRD_THRES(12)));
 dev.disable=true;policy(&dwc);assert(dwc.usb2_gadget_lpm_disable);
 dev.disable=false;dev.parent=NULL;policy(&dwc);assert(!dwc.usb2_gadget_lpm_disable);
 dev.parent=&parent;parent.of_node=NULL;policy(&dwc);assert(!dwc.usb2_gadget_lpm_disable);
 puts("PASS other platforms retain the original default/property policy; missing parent or OF node is handled");
 parent.of_node=&node;node.sm6115=true;
 dwc.usb2_lpm_disable=false;policy(&dwc);assert(!dwc.usb2_lpm_disable);
 dwc.usb2_lpm_disable=true;policy(&dwc);assert(dwc.usb2_lpm_disable);
 puts("PASS the independent USB2 host LPM policy is unchanged");
}
'''
    c=root/'check.c';c.write_text('#include <stdint.h>\n'+'\n'.join(defs)+stubs+'\nstatic void policy(struct dwc3 *dwc) {struct device *dev=dwc->dev;\n'+policy+'}\nstatic void advertise(struct dwc3 *dwc) {\n'+advertisement+'}\nstatic void connect_done(struct dwc3 *dwc,u32 speed) {u32 reg;\n'+connect+'}\n'+main)
    binary=root/'check'
    sp.run([os.environ.get('CC','cc'),'-std=gnu11','-Wall','-Wextra','-Werror',str(c),'-o',str(binary)],check=True)
    sp.run([str(binary)],check=True)
