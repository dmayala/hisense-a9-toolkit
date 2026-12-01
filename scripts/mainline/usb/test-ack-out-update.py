#!/usr/bin/env python3
"""Command-mode/error fixture for the opt-in experiment, not a stall reproducer."""
from pathlib import Path
import os
import shutil
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
KERNEL = Path('/home/user/A9-build/mainline/linux-7.2.10-gpu')
STUBS = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
typedef unsigned int u32;
typedef unsigned char u8;
struct device_node {bool sm6115;};
struct device {struct device *parent;struct device_node *of_node;};
struct usb_endpoint_descriptor {int type;};
struct usb_gadget {int speed;};
struct dwc3 {struct device *dev;struct usb_gadget *gadget;};
struct dwc3_ep {struct {const struct usb_endpoint_descriptor *desc;} endpoint;struct dwc3 *dwc;u8 number;bool direction;unsigned int flags;};
struct dwc3_gadget_ep_cmd_params {u32 param0,param1,param2;};
#define USB_SPEED_FULL 2
#define USB_SPEED_HIGH 3
#define USB_SPEED_SUPER 5
#define DWC3_GUSB2PHYCFG(n) (0x10U+(n))
#define DWC3_GUSB2PHYCFG_SUSPHY (1U<<6)
#define DWC3_GUSB2PHYCFG_ENBLSLPM (1U<<8)
#define DWC3_DEPCMD(n) (0x100U+16U*(n))
#define DWC3_DEPCMDPAR0(n) (0x200U+16U*(n))
#define DWC3_DEPCMDPAR1(n) (0x204U+16U*(n))
#define DWC3_DEPCMDPAR2(n) (0x208U+16U*(n))
#define DWC3_DEPCMD_UPDATETRANSFER 7U
#define DWC3_DEPCMD_STARTTRANSFER 6U
#define DWC3_DEPCMD_ENDTRANSFER 8U
#define DWC3_DEPCMD_CMD(v) ((v)&15U)
#define DWC3_DEPCMD_CMDIOC (1U<<8)
#define DWC3_DEPCMD_CMDACT (1U<<10)
#define DWC3_DEPCMD_STATUS(v) (((v)>>12)&15U)
#define DEPEVT_TRANSFER_NO_RESOURCE 1
#define DEPEVT_TRANSFER_BUS_EXPIRY 2
#define DWC3_EP_TRANSFER_STARTED 8U
#define unlikely(x) (x)
#define trace_dwc3_gadget_ep_cmd(...) ((void)0)
#define dev_WARN(...) ((void)0)
#define mdelay(n) ((void)(n))
static unsigned int command,reads,params_written,phy,status_code;
static bool stuck;
static bool usb_endpoint_xfer_isoc(const struct usb_endpoint_descriptor *d) {return d->type==1;}
static bool usb_endpoint_xfer_bulk(const struct usb_endpoint_descriptor *d) {return d->type==2;}
static bool of_device_is_compatible(const struct device_node *n,const char *s) {assert(!strcmp(s,"qcom,sm6115-dwc3"));return n && n->sm6115;}
static u32 dwc3_readl(struct dwc3 *d,u32 reg) {(void)d;if(reg==DWC3_GUSB2PHYCFG(0))return phy;assert(reg==DWC3_DEPCMD(2));reads++;return stuck ? DWC3_DEPCMD_CMDACT : status_code<<12;}
static void dwc3_writel(struct dwc3 *d,u32 reg,u32 value) {(void)d;if(reg==DWC3_GUSB2PHYCFG(0))phy=value;else if(reg==DWC3_DEPCMD(2))command=value;else params_written++;}
static void dwc3_gadget_ep_get_transfer_index(struct dwc3_ep *ep) {(void)ep;}
static void reset(void) {command=reads=params_written=phy=status_code=0;stuck=false;}
'''
MAIN = r'''
int main(void) {
 struct device_node node={true};struct device parent={.of_node=&node},dev={.parent=&parent};
 struct usb_gadget gadget={USB_SPEED_HIGH};struct dwc3 dwc={&dev,&gadget};
 struct usb_endpoint_descriptor desc={2};struct dwc3_ep ep={.endpoint={&desc},.dwc=&dwc,.number=2};
 struct dwc3_gadget_ep_cmd_params params={0};
 reset();assert(dwc3_send_gadget_ep_cmd(&ep,7,&params)==0);
 assert((command&DWC3_DEPCMD_CMDACT) && !(command&DWC3_DEPCMD_CMDIOC));
 assert(reads==1 && params_written==0);
 puts("PASS SM6115 HS bulk OUT UPDATE is polled without writing reserved parameters or requesting an IRQ");
 reset();status_code=DEPEVT_TRANSFER_NO_RESOURCE;
 assert(dwc3_send_gadget_ep_cmd(&ep,7,&params)==-EINVAL && reads==1);
 reset();stuck=true;assert(dwc3_send_gadget_ep_cmd(&ep,7,&params)==-ETIMEDOUT && reads==5000);
 puts("PASS command error and bounded timeout return through the existing error path");
 reset();node.sm6115=false;stuck=true;
 assert(dwc3_send_gadget_ep_cmd(&ep,7,&params)==0 && reads==0 && !(command&DWC3_DEPCMD_CMDACT));
 node.sm6115=true;ep.direction=true;reset();stuck=true;
 assert(dwc3_send_gadget_ep_cmd(&ep,7,&params)==0 && reads==0);
 ep.direction=false;gadget.speed=USB_SPEED_SUPER;reset();
 assert(dwc3_send_gadget_ep_cmd(&ep,7,&params)==0 && reads==0);
 gadget.speed=USB_SPEED_FULL;reset();
 assert(dwc3_send_gadget_ep_cmd(&ep,7,&params)==0 && reads==0);
 gadget.speed=USB_SPEED_HIGH;desc.type=3;reset();
 assert(dwc3_send_gadget_ep_cmd(&ep,7,&params)==0 && reads==0);
 desc.type=2;dev.parent=NULL;reset();
 assert(dwc3_send_gadget_ep_cmd(&ep,7,&params)==0 && reads==0);
 dev.parent=&parent;
 puts("PASS other platforms, IN, speeds and interrupt endpoints retain No Response mode");
 reset();phy=DWC3_GUSB2PHYCFG_SUSPHY|DWC3_GUSB2PHYCFG_ENBLSLPM;
 assert(dwc3_send_gadget_ep_cmd(&ep,7,&params)==0 && phy==(DWC3_GUSB2PHYCFG_SUSPHY|DWC3_GUSB2PHYCFG_ENBLSLPM));
 reset();ep.flags=0;
 assert(dwc3_send_gadget_ep_cmd(&ep,6,&params)==0 && params_written==3 && (ep.flags&DWC3_EP_TRANSFER_STARTED));
 puts("PASS existing PHY restoration and START command behavior retained");
}
'''

with tempfile.TemporaryDirectory(prefix='usb-out-ack-') as temp:
    root = Path(temp)
    target = root/'drivers/usb/dwc3/gadget.c'
    target.parent.mkdir(parents=True)
    shutil.copyfile(KERNEL/'drivers/usb/dwc3/gadget.c', target)
    sp.run(['git', 'apply', str(HERE/'dwc3-sm6115-ack-out-update-trial.patch')],
           cwd=root, check=True, capture_output=True)
    source = target.read_text()
    start = source.index('int dwc3_send_gadget_ep_cmd(')
    body = source[start:source.index('\nstatic int dwc3_send_clear_stall_ep_cmd', start)]
    c = root/'check.c'
    c.write_text(STUBS+body+MAIN)
    binary = root/'check'
    sp.run([os.environ.get('CC', 'cc'), '-std=gnu11', '-Wall', '-Wextra',
            str(c), '-o', str(binary)], check=True)
    sp.run([str(binary)], check=True)
