#!/usr/bin/env python3
"""Inject gadget-start errors into the actual patched DWC3 resume function."""
import argparse
import os
from pathlib import Path
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument('--kernel', type=Path, default=Path('/home/user/A9-build/mainline/linux-7.2.10-gpu'))
a = ap.parse_args()
source = (a.kernel/'drivers/usb/dwc3/core.c').read_text()

prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
typedef unsigned int u32;
typedef int pm_message_t;
struct device { bool wake; };
struct dwc3 {
 int current_dr_role, current_otg_role, num_usb2_ports, num_usb3_ports;
 bool needs_full_reinit, dis_u2_susphy_quirk, dis_enblslpm_quirk, susphy_state;
 struct device *dev;
 void *usb2_generic_phy[2], *usb3_generic_phy[2];
};
#define DWC3_GCTL_PRTCAP_DEVICE 1
#define DWC3_GCTL_PRTCAP_HOST 2
#define DWC3_GCTL_PRTCAP_OTG 3
#define DWC3_OTG_ROLE_HOST 1
#define DWC3_OTG_ROLE_DEVICE 2
#define PMSG_IS_AUTO(x) ((x)==1)
#define DWC3_GUSB2PHYCFG(i) (i)
#define DWC3_GUSB2PHYCFG_SUSPHY 1
#define DWC3_GUSB2PHYCFG_ENBLSLPM 2
static int init_result, gadget_result, gadget_calls, susphy_calls, host_calls;
static int dwc3_core_init_for_resume(struct dwc3 *d) { (void)d; return init_result; }
static void dwc3_set_prtcap(struct dwc3 *d,int r,bool b) { (void)d;(void)r;(void)b; }
static int dwc3_gadget_resume(struct dwc3 *d) { (void)d;gadget_calls++;return gadget_result; }
static bool device_may_wakeup(struct device *d) { return d->wake; }
static u32 dwc3_readl(struct dwc3 *d,int r) { (void)d;(void)r;return 0; }
static void dwc3_writel(struct dwc3 *d,int r,u32 v) { (void)d;(void)r;(void)v; }
static void phy_pm_runtime_get_sync(void *p) { (void)p; }
static void dwc3_otg_init(struct dwc3 *d) { (void)d; }
static void dwc3_otg_host_init(struct dwc3 *d) { (void)d;host_calls++; }
static void dwc3_enable_susphy(struct dwc3 *d,bool s) { (void)d;(void)s;susphy_calls++; }
'''
tests = r'''
int main(void) {
 struct device dev={0}; struct dwc3 d={.dev=&dev,.current_dr_role=1};
 gadget_result=-5;
 assert(dwc3_resume_common(&d,0)==-5 && gadget_calls==1 && susphy_calls==0);
 assert(dwc3_resume_common(&d,1)==-5 && gadget_calls==2);
 puts("PASS device system/runtime gadget errors propagate");
 gadget_result=0;
 assert(dwc3_resume_common(&d,0)==0 && susphy_calls==1);
 assert(dwc3_resume_common(&d,1)==0 && susphy_calls==1);
 puts("PASS successful device resumes retain SUSPHY behavior");
 d.current_dr_role=3; d.current_otg_role=2; gadget_result=-110;
 assert(dwc3_resume_common(&d,0)==-110);
 int calls=gadget_calls; assert(dwc3_resume_common(&d,1)==0 && gadget_calls==calls);
 puts("PASS OTG device error propagates, runtime OTG stays unchanged");
 init_result=-12;
 assert(dwc3_resume_common(&d,0)==-12 && gadget_calls==calls);
 d.current_dr_role=1;
 assert(dwc3_resume_common(&d,0)==-12 && gadget_calls==calls);
 puts("PASS core initialization failure retains its errno");
 init_result=0; d.current_dr_role=2;
 assert(dwc3_resume_common(&d,0)==0 && gadget_calls==calls);
 assert(dwc3_resume_common(&d,1)==0 && gadget_calls==calls);
 d.current_dr_role=3;d.current_otg_role=1;
 assert(dwc3_resume_common(&d,0)==0 && host_calls==1 && gadget_calls==calls);
 puts("PASS host and OTG host paths unaffected");
}
'''


def function(text):
    start = text.index('static int dwc3_resume_common(')
    return text[start:text.index('static int dwc3_runtime_checks', start)]


with tempfile.TemporaryDirectory(prefix='dwc3-resume-') as tmp:
    root = Path(tmp)
    target = root/'drivers/usb/dwc3/core.c'
    target.parent.mkdir(parents=True)
    target.write_text(source)
    sp.run(['git', 'apply', '--unidiff-zero', '--check', str(HERE/'dwc3-propagate-gadget-resume-error.patch')], cwd=root, check=True)
    sp.run(['git', 'apply', '--unidiff-zero', str(HERE/'dwc3-propagate-gadget-resume-error.patch')], cwd=root, check=True)
    for name, text in [('old', source), ('fixed', target.read_text())]:
        c = root/(name+'.c'); c.write_text(prefix+function(text)+tests)
        binary = root/name
        sp.run([os.environ.get('CC', 'cc'), '-std=c11', '-Wall', '-Wextra', '-Werror',
                str(c), '-o', str(binary)], check=True)
        result = sp.run([str(binary)], capture_output=True, text=True)
        if name == 'old':
            assert result.returncode != 0 and 'dwc3_resume_common(&d,0)==-5' in result.stderr
            print('PASS old source reproduces swallowed gadget-start error')
        else:
            assert result.returncode == 0, result.stderr
            print(result.stdout, end='')
