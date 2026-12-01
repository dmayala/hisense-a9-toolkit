#!/usr/bin/env python3
"""Replay selected production first-start paths against an explicit HS-entry fake.

The hardware fake invalidates receiver clock acquisition on reset and acquires
it at a DSI HS-entry edge after reset release. This tests the recovered stock
ordering contract, NOT analog TC358767 behavior or hardware qualification.
"""
import argparse
from pathlib import Path
import re
import subprocess as sp
import tempfile

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument('--source', type=Path, required=True)
ap.add_argument('--r1-source', type=Path, required=True)
ap.add_argument('--kernel-source', type=Path, required=True)
ap.add_argument('--cc', default='cc')
a = ap.parse_args()
repo = Path(__file__).resolve().parents[4]


def function(text, signature):
    start = text.index(signature)
    end = text.index('{', start) + 1
    depth = 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]

bridge_chain = function((a.kernel_source/'drivers/gpu/drm/drm_bridge.c').read_text(),
                        'void drm_atomic_bridge_chain_pre_enable(')
dt = (a.kernel_source/'arch/arm64/boot/dts/qcom/sm6115-hisense-hlte556n.dts').read_text()
dt = dt.split('toshiba,init-sequence =', 1)[1].split(';', 1)[0]
triples = re.findall(r'<(0x[0-9a-f]+)\s+(0x[0-9a-f]+)\s+([0-9]+)>', dt)
assert len(triples) == 25
seq = ','.join(v for triple in triples for v in triple)

prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <errno.h>
#include <string.h>
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,v) ((x)=(v))
#define smp_store_release(p,v) (*(p)=(v))
#define min_t(type,a,b) ((type)(a)<(type)(b)?(type)(a):(type)(b))
#define U32_MAX UINT32_MAX
#define dev_err(...) ((void)0)
#define dev_warn(...) ((void)0)
#define dev_info(...) ((void)0)
#define dev_dbg(...) ((void)0)
#define PLL_DBG 0xffff
#define TC_IDREG 0x500
#define NULLPTR ((void *)0)
typedef long s64;
typedef long ktime_t;
typedef uint32_t u32;
typedef uint16_t u16;
typedef uint8_t u8;
static bool enable, stock_reset=true;
static bool hs_on, receiver_clock, reset_high=true, mux_high, hv_on;
static bool forced_nak, first_nak, closing;
static int late_resets, hv_starts, resets, calls, writes, commits, drive_frames;
static int clock_entries, pre_calls, policy_flip, prep_ret;
static long now_us=1000000;
static void mutex_lock(int *m) { (void)m; }
static void mutex_unlock(int *m) { (void)m; }
static long ktime_get(void) { return now_us; }
static long ktime_us_delta(long a,long b) { return a-b; }
static long ktime_ms_delta(long a,long b) { return (a-b)/1000; }
static void msleep(long ms) { now_us+=ms*1000; }
static void usleep_range(long lo,long hi) { assert(hi>=lo);now_us+=lo; }
static void fsleep(long us) { now_us+=us; }
struct drm_panel { int unused; };
struct a9_eink {
 struct drm_panel panel; void *dev,*vpanel,*reset,*mux;
 bool powered,reset_active,start_staged;
};
static struct a9_eink panel_obj={.reset=(void *)1,.mux=(void *)2};
static struct a9_eink *to_a9(struct drm_panel *p) { return (void *)p; }
static int gpiod_direction_output(void *pin,int value) {
 if(pin==(void *)1) {
  if(!value) { resets++;receiver_clock=false;if(hs_on && !closing) late_resets++; }
  reset_high=value;
 } else { assert(pin==(void *)2);mux_high=value; }
 return 0;
}
static void gpiod_set_value_cansleep(void *p,int v) { gpiod_direction_output(p,v); }
static void a9_lines(struct a9_eink *p,int v) { (void)p;assert(v==1); }
static int regulator_enable(void *p) { (void)p;assert(hs_on);hv_on=true;hv_starts++;return 0; }
static int regulator_disable(void *p) { (void)p;hv_on=false;return 0; }
static void host_start(void) {
 assert(!hs_on);hs_on=true;clock_entries++;receiver_clock=reset_high;
}
struct list_head { struct list_head *next,*prev; };
#define container_of(p,type,member) ((type *)((char *)(p)-offsetof(type,member)))
#define list_entry(p,type,member) container_of(p,type,member)
#define list_for_each_entry_reverse(pos,head,member) \
 for(pos=list_entry((head)->prev,__typeof__(*pos),member); &(pos)->member!=(head); \
 pos=list_entry((pos)->member.prev,__typeof__(*pos),member))
#define list_for_each_entry_from_reverse(pos,head,member) \
 for(; &(pos)->member!=(head);pos=list_entry((pos)->member.prev,__typeof__(*pos),member))
#define list_for_each_entry_from(pos,head,member) \
 for(; &(pos)->member!=(head);pos=list_entry((pos)->member.next,__typeof__(*pos),member))
struct drm_atomic_commit { int unused; };
struct drm_encoder { struct list_head bridge_chain;int bridge_chain_mutex; };
struct drm_bridge {
 struct drm_encoder *encoder;struct list_head chain_node;
 bool pre_enable_prev_first;int kind;
};
static struct drm_encoder encoder;
static struct drm_bridge chain[3];
static int a9_eink_prepare(struct drm_panel *p);
static void drm_atomic_bridge_call_pre_enable(struct drm_bridge *bridge,struct drm_atomic_commit *state) {
 (void)state;
 if(bridge->kind==0) host_start();
 if(bridge->kind==2) prep_ret=a9_eink_prepare(&panel_obj.panel);
}
static void setup_chain(void) {
 encoder.bridge_chain.next=&chain[0].chain_node;encoder.bridge_chain.prev=&chain[2].chain_node;
 for(int i=0;i<3;i++) {
  chain[i].encoder=&encoder;chain[i].kind=i;chain[i].pre_enable_prev_first=i!=0;
  chain[i].chain_node.prev=i?&chain[i-1].chain_node:&encoder.bridge_chain;
  chain[i].chain_node.next=i<2?&chain[i+1].chain_node:&encoder.bridge_chain;
 }
}
struct i2c_client { unsigned addr;void *adapter; };
struct i2c_msg { unsigned addr,flags,len;u8 *buf; };
static struct i2c_client client;
struct tc_data {
 void *dev,*regmap;u32 *init_seq;int init_seq_len;
 int a9_init_status,a9_id_ret,a9_last_ret;
 u32 a9_starts,a9_failures,a9_failed_writes,a9_id,a9_init_us;
};
static struct tc_data tc;
static struct i2c_client *to_i2c_client(void *d) { (void)d;return &client; }
static int i2c_transfer(void *adapter,struct i2c_msg *m,int n) {
 (void)adapter;assert(n==1 && m->len==6);calls++;
 if(!hs_on||!receiver_clock||!reset_high||!mux_high||!hv_on||forced_nak) return -ENXIO;
 if(first_nak) { first_nak=false;return -ENXIO; }
 writes++;return 1;
}
static int regmap_read_bypassed(void *r,unsigned reg,u32 *v) {
 (void)r;assert(reg==TC_IDREG);
 if(!receiver_clock||!mux_high) return -ENXIO;
 *v=0x6601;return 0;
}
static void regcache_drop_region(void *r,unsigned lo,unsigned hi) { (void)r;(void)lo;(void)hi; }
struct modeset { void *crtc; };
struct a9x_transport {
 int lock;bool registered,gone,on,front_null,vbl_ref;
 void *tmpl,*dev,*panel_np;struct modeset *ms;
 long off_since,on_since;unsigned long last_vbl;
};
static int a9x_commit_locked(struct a9x_transport *t,int i,bool null);
static void a9x_fill_idle(struct a9x_transport *t,int i) { (void)t;(void)i; }
static int tc358767_a9_stream_status(void *p) { (void)p;return tc.a9_init_status; }
static int drm_crtc_vblank_get(void *p) { (void)p;return 0; }
static unsigned long drm_crtc_vblank_count(void *p) { (void)p;return 1; }
'''
common_tail = r'''
static int a9x_commit_locked(struct a9x_transport *t,int i,bool null) {
 (void)i;assert(null);commits++;
 if(!t->on) {
  if(policy_flip) stock_reset=!stock_reset;
  drm_atomic_bridge_chain_pre_enable(&chain[0],NULLPTR);
  tc_dpi_stream_enable_seq(&tc);
 }
 return 0; /* DRM atomic_enable cannot propagate TC's failure */
}
static void power_off(struct a9x_transport *t) {
 closing=true;a9_eink_unprepare(&panel_obj.panel);closing=false;hs_on=false;receiver_clock=false;
 t->on=false;t->vbl_ref=false;t->off_since=ktime_get();tc.a9_init_status=-ENODATA;
}
'''
r1_main = r'''
int main(void) {
 setup_chain();enable=true;tc.init_seq=table;tc.init_seq_len=25;
 struct modeset ms={0};struct a9x_transport t={.registered=true,.tmpl=(void *)1,.ms=&ms};
 int aborts=0;
 for(int i=0;i<2;i++) {
  assert(a9x_power_on(&t)==-ENXIO);aborts++;power_off(&t);
 }
 assert(aborts==2 && tc.a9_failures==2 && late_resets==2 && hv_starts==2);
 assert(writes==0 && drive_frames==0 && !hv_on);
 puts("REPRODUCED r1: DSI starts before reset; 25/25 writes fail twice; two aborts, no drive");
}
'''
r2_main = r'''
static void attempt(struct a9x_transport *t,bool expected_ok) {
 int ret=a9x_power_on(t);
 assert((ret==0)==expected_ok);
 if(!expected_ok) assert(ret==-ENXIO);
 assert(prep_ret==0 && late_resets==0);
 power_off(t);
}
int main(void) {
 setup_chain();tc.init_seq=table;tc.init_seq_len=25;
 struct modeset ms={0};struct a9x_transport t={.registered=true,.tmpl=(void *)1,.ms=&ms};
 /* Module/probe prefix with gates closed: original reset, no HV/DSI. */
 assert(a9_eink_pre_start(&panel_obj,false)==0);
 assert(resets==1 && reset_high && !hs_on && !hv_on);
 assert(a9_eink_pre_start(&panel_obj,true)==-EPERM && !hv_on && !hs_on);
 /* Direct prepare without transport staging refuses before PMIC access. */
 enable=true;assert(a9_eink_prepare(&panel_obj.panel)==-EPIPE && !hv_on);
 /* Cold first boot, including one transient I2C NAK handled by real retry. */
 first_nak=true;attempt(&t,true);
 assert(tc.a9_starts==1 && tc.a9_failures==0 && writes==25 && calls==26);
 /* A second cold start and Y->N transition both release before HS entry. */
 attempt(&t,true);stock_reset=false;attempt(&t,true);
 /* Runtime policy write after staging does not reset the active clock. */
 stock_reset=true;policy_flip=1;attempt(&t,true);policy_flip=0;
 assert(stock_reset==false && late_resets==0 && hv_starts==4);
 /* Actual all-write failure still blocks drive and shuts down. */
 forced_nak=true;attempt(&t,false);
 assert(tc.a9_failures==1 && tc.a9_failed_writes==25 && !hv_on && !hs_on);
 assert(drive_frames==0);
 puts("PASS r2 first boot: probe/gates -> pre-host reset -> DSI -> PMIC -> real init retries -> admission");
 puts("PASS r2 repeated starts, Y/N transition, snapshotted switch and all-NAK containment");
}
'''

for label, source in [('r1', a.r1_source), ('r2', a.source)]:
    p = (source/'drivers/gpu/drm/panel/panel-hisense-hlte556n-eink.c').read_text()
    tc_src = (source/'drivers/gpu/drm/bridge/tc358767.c').read_text()
    tx = (repo/'scripts/mainline/eink/driver/a9_eink_transport.c').read_text()
    if label == 'r1':
        # Exact delivered r1 transport, before the new pre-host hook.
        tx = sp.check_output(['git', 'show', '226752e:scripts/mainline/eink/driver/a9_eink_transport.c'],
                             cwd=repo, text=True)
    code = prefix + '\nstatic u32 table[]={' + seq + '};\n'
    if label == 'r2':
        code += function(p, 'static int a9_eink_pre_start(')
    code += function(p, 'static int a9_eink_prepare(')
    code += function(p, 'static int a9_eink_unprepare(')
    code += bridge_chain
    code += function(tc_src, 'static int tc_raw_write(')
    code += function(tc_src, 'static int tc_dpi_stream_enable_seq(')
    if label == 'r2':
        code += r'''
static int a9_eink_panel_pre_start(void *np,bool session) {
 (void)np;pre_calls++;return a9_eink_pre_start(&panel_obj,session);
}
'''
    code += common_tail
    code += function(tx, 'int a9x_power_on(')
    code += r1_main if label == 'r1' else r2_main
    # Only the original R1 test has no pre-host hook or policy-flip exercise.
    if label == 'r1':
        code = code.replace('clock_entries, pre_calls, policy_flip, prep_ret', 'clock_entries, policy_flip, prep_ret')
    with tempfile.TemporaryDirectory(prefix='a9-first-boot-') as tmp:
        f = Path(tmp)
        (f/'replay.c').write_text(code)
        sp.run([a.cc, '-std=gnu11', '-Wall', '-Wextra', '-Werror', str(f/'replay.c'), '-o', str(f/'replay')], check=True)
        sp.run([str(f/'replay')], check=True)
print('LIMIT: receiver clock acquisition is an explicit fake; no physical I2C/DSI or optical validation.')
