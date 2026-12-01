#!/usr/bin/env python3
"""Run selected actual maXTouch C error paths with a mock input core/I2C."""
import argparse
from pathlib import Path
import subprocess
import tempfile

p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);a=p.parse_args()
s=a.source.read_text()
def fn(name):
    start=s.rfind('\nstatic ',0,s.index(name+'('))+1
    end=s.index('\n}',s.index(name+'('))+2
    return s[start:end]+'\n'
prefix=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <errno.h>
#include <string.h>
typedef uint8_t u8; typedef int irqreturn_t;
#define IRQ_NONE 0
#define IRQ_HANDLED 1
#define dev_err(...) ((void)0)
#define dev_warn(...) ((void)0)
#define dev_warn_ratelimited(...) ((void)0)
struct device { int unused; };
struct i2c_client { struct device dev; };
struct slot { int active; };
struct mt { unsigned int num_slots; struct slot slots[4]; };
struct input_dev { struct mt *mt; unsigned int slot; };
struct mxt_data { struct input_dev *input_dev; struct i2c_client *client;
 int t19_num_keys, update_input, last_message_count, max_reportid;
 int T5_address, T44_address,T5_msg_size;u8 *msg_buf; };
static bool a9=true;static int err=-ETIMEDOUT,syncs,emulations,releases,processed;
static int of_machine_is_compatible(const char *s) {return a9&&!strcmp(s,"hisense,hlte556n");}
static int input_mt_is_active(const struct slot *s){return s->active;}
static void input_mt_slot(struct input_dev *d,unsigned int s){d->slot=s;}
static void input_mt_report_slot_inactive(struct input_dev *d){assert(d->mt->slots[d->slot].active);d->mt->slots[d->slot].active=0;releases++;}
static void input_mt_report_pointer_emulation(struct input_dev *d,int n){(void)d;(void)n;emulations++;}
static void input_sync(struct input_dev *d){(void)d;syncs++;}
static int __mxt_read_reg(struct i2c_client*c,int r,int len,void *buf){(void)c;(void)r;(void)len;(void)buf;return err;}
static int mxt_proc_message(struct mxt_data *d,u8 *msg){(void)d;(void)msg;processed++;return 1;}
'''
body='\n'.join(fn(n) for n in ['mxt_input_sync','mxt_release_slots_on_read_error','mxt_read_and_process_messages','mxt_process_messages_t44'])
main=r'''
int main(void){
 struct mt mt={.num_slots=4,.slots={{1},{0},{1},{1}}};
 struct input_dev input={.mt=&mt};struct i2c_client c={0};u8 msg[64]={1};
 struct mxt_data d={.input_dev=&input,.client=&c,.max_reportid=4,.T5_msg_size=8,.msg_buf=msg,.update_input=1,.last_message_count=3};
 /* No initialized input / non-A9: no release or sync. */
 a9=false;mxt_release_slots_on_read_error(&d);assert(!releases&&!syncs);a9=true;
 d.input_dev=0;mxt_release_slots_on_read_error(&d);d.input_dev=&input;input.mt=0;mxt_release_slots_on_read_error(&d);assert(!releases&&!syncs);input.mt=&mt;
 /* Actual T5 read failure publishes every active slot, preserving errno. */
 assert(mxt_read_and_process_messages(&d,1)==-ETIMEDOUT);assert(releases==3&&syncs==1&&emulations==1&&!processed&&!d.update_input&&!d.last_message_count);
 for(int i=0;i<4;i++)assert(!mt.slots[i].active);
 /* Actual T44 failure follows the same release path; success leaves slots. */
 mt.slots[2].active=1;d.update_input=1;d.last_message_count=2;err=-EIO;
 assert(mxt_process_messages_t44(&d)==IRQ_NONE);assert(releases==4&&syncs==2&&!d.update_input&&!d.last_message_count);
 mt.slots[1].active=1;err=0;assert(mxt_read_and_process_messages(&d,1)==1);assert(mt.slots[1].active&&releases==4&&syncs==2&&processed==1);
 assert(mxt_process_messages_t44(&d)==IRQ_HANDLED);assert(mt.slots[1].active&&releases==4&&syncs==2&&processed==2);
 puts("PASS: scope/null; T5 error release+errno; T44 error release; successful reads preserve contacts");
}
'''
with tempfile.TemporaryDirectory(prefix='a9-mxt-read-error-') as t:
    src=Path(t)/'fixture.c';exe=Path(t)/'fixture';src.write_text(prefix+body+main)
    subprocess.run(['gcc','-std=c11','-Wall','-Wextra','-Werror','-Wno-unused-variable','-fsanitize=address,undefined','-o',str(exe),str(src)],check=True)
    subprocess.run([str(exe)],check=True)
