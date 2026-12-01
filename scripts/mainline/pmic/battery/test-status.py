#!/usr/bin/env python3
"""Host regression of actual sampler, charging policy and reported status. No I/O."""
from pathlib import Path
import os
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
source = (HERE / 'pmi632-battery.c').read_text()


def piece(start, end):
    pos = source.index(start)
    return source[pos:source.index(end, pos)]


prefix = r'''
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdbool.h>
typedef uint8_t u8; typedef int16_t s16;
typedef int64_t s64; typedef uint64_t u64;
#define BIT(n) (1U << (n))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define min(a,b) ((a) < (b) ? (a) : (b))
#define clamp(a,b,c) ((a) < (b) ? (b) : (a) > (c) ? (c) : (a))
#define div_s64(a,b) ((a) / (b))
#define div64_s64(a,b) ((a) / (b))
#define div_u64(a,b) ((a) / (b))
#define POWER_SUPPLY_STATUS_CHARGING 1
#define POWER_SUPPLY_STATUS_DISCHARGING 2
#define POWER_SUPPLY_STATUS_NOT_CHARGING 3
#define POWER_SUPPLY_STATUS_FULL 4
#define POWER_SUPPLY_HEALTH_GOOD 1
#define POWER_SUPPLY_HEALTH_OVERHEAT 2
#define POWER_SUPPLY_HEALTH_OVERVOLTAGE 4
#define POWER_SUPPLY_HEALTH_COLD 6
#define POWER_SUPPLY_HEALTH_UNSPEC_FAILURE 7
#define POWER_SUPPLY_USB_TYPE_UNKNOWN 0
#define POWER_SUPPLY_USB_TYPE_SDP 1
#define POWER_SUPPLY_USB_TYPE_DCP 2
#define POWER_SUPPLY_USB_TYPE_CDP 3
#define dev_info(...) ((void)0)
#include "../pmi632-policy.h"
#include "policy.h"
#include "input-policy.h"
#include "status.h"
struct regmap { unsigned int data[0x5000]; unsigned int fail; };
struct battery {
 struct regmap *map;
 void *therm, *vbus, *die;
 int scale, health, fcc_uah, usb_ua, dcp_ua, float_ua, usb_type;
 int applied_ua, applied_mode, input_ua;
 int logged_ua, logged_mode;
 unsigned int logged_source;
 bool input_logged;
 bool fault, drain_user_suspend, seeded, counter_gap, usb_voted;
 s64 charge_uams;
 struct a9_sample s;
};
static int therm_uv = 372500, die_mc = 33000, vbus_uv = 5000000;
static int regmap_read(struct regmap *m, unsigned int reg, unsigned int *val) {
 if (m->fail == reg) return -EIO;
 *val = m->data[reg]; return 0;
}
static int regmap_update_bits(struct regmap *m, unsigned int reg, unsigned int mask, unsigned int val) {
 m->data[reg] = (m->data[reg] & ~mask) | val; return 0;
}
static int regmap_write(struct regmap *m, unsigned int reg, unsigned int val) {
 m->data[reg] = val; return 0;
}
static int regmap_bulk_read(struct regmap *m, unsigned int reg, u8 *raw, unsigned int len) {
 for (unsigned int i = 0; i < len; i++) raw[i] = m->data[reg+i];
 return 0;
}
static unsigned int get_unaligned_le16(const u8 *raw) { return raw[0] | (raw[1] << 8); }
static int iio_read_channel_processed(void *channel, int *val) {
 *val = channel == (void *)1 ? therm_uv : channel == (void *)2 ? vbus_uv : die_mc;
 return 0;
}
'''
functions = piece('static int update(', 'static int seed_counter(')
functions += piece('static int classify(', 'static int charge_policy(')
functions += piece('static int charge_policy(', '#include "pmi632-drain.h"')
main = r'''
int main(void) {
 struct regmap map = {0};
 struct battery b = {.map=&map, .therm=(void *)1, .vbus=(void *)2, .die=(void *)3,
                     .scale=152588};
 /* User's complete live charger snapshot. Additional battery/QG/powerpath
  * readings below are normal fixture assumptions, not claimed live evidence. */
 const unsigned int regs[] = {0x1006,0x1007,0x1009,0x100a,0x100b,0x100c,0x100d,
                             0x1042,0x1310,0x1370,0x1365,0x1366};
 const unsigned int vals[] = {0x03,0x08,0x55,0x3c,0x99,0x00,0x00,
                             0x01,0x10,0x0a,0x25,0x03};
 for (unsigned int i=0; i<ARRAY_SIZE(regs); i++) map.data[regs[i]]=vals[i];
 map.data[0x4808]=1; map.data[0x110b]=0x11;
 map.data[0x1070]=85; map.data[0x1061]=60;
 map.data[0x48c0]=0x44; map.data[0x48c1]=0x4c; /* ~3.8 V */
 map.data[0x48c2]=0x00; map.data[0x48c3]=0xfc; /* charging current */
 assert(!sample(&b,&b.s));
 assert(b.s.temp_dc==330 && b.s.status1==3 && b.s.status2==8);
 assert(b.s.status5==0x99 && b.s.status7==0 && b.s.enabled==1);
 assert(b.s.ua==156250);
 map.data[0x48c3]=0x04; /* raw +1024 -> public -156250 uA */
 assert(!sample(&b,&b.s) && b.s.ua==-156250);
 map.data[0x48c3]=0;
 assert(!sample(&b,&b.s) && b.s.ua==0);
 map.data[0x48c3]=0xfc;
 assert(!sample(&b,&b.s) && b.s.ua==156250);
 assert(a9_reported_status(&b.s,0)==POWER_SUPPLY_STATUS_CHARGING);
 assert(!charge_policy(&b) && b.health==POWER_SUPPLY_HEALTH_GOOD && map.data[0x1042]==1);
 b.s.ua=-12345; assert(a9_reported_status(&b.s,0)==POWER_SUPPLY_STATUS_CHARGING);
 /* Source classification and charger status cannot change cell-current sign.
  * A charging engine may supply less than the phone consumes on a weak SDP.
  * Exercise the actual sampler and the SOC integration helper together. */
 for (unsigned int source=1; source<=8; source*=2) {
  map.data[0x1308]=source; map.data[0x1307]=1;
  for (int attached=0; attached<=1; attached++) {
   map.data[0x1310]=attached?0x10:0;
   for (int raw=-1000; raw<=1000; raw+=1000) {
    map.data[0x48c2]=(unsigned short)raw & 255;
    map.data[0x48c3]=(unsigned short)raw >> 8;
    assert(!sample(&b,&b.s) && b.s.ua==-raw*152588/1000);
    assert(sampled_charge_delta(b.s.ua,b.s.ua,1000)==(long long)b.s.ua*1000);
    assert(a9_reported_status(&b.s,0)==(attached?POWER_SUPPLY_STATUS_CHARGING:POWER_SUPPLY_STATUS_DISCHARGING));
   }
  }
 }
 map.data[0x1310]=0x10; map.data[0x48c2]=0; map.data[0x48c3]=0xfc;
 assert(!sample(&b,&b.s));
 puts("1 PASS: CHARGING and cell current independent; QG sign + SOC delta preserved for SDP/OCP/CDP/DCP, attached/unplugged");
 for (unsigned int state=1; state<=4; state++) {
  b.s.status1=state;
  for (unsigned int mode=1; mode<=4; mode*=2) {
   b.s.status5=mode; assert(a9_reported_status(&b.s,0)==POWER_SUPPLY_STATUS_CHARGING);
  }
  b.s.status5=0xf8; assert(a9_reported_status(&b.s,0)==POWER_SUPPLY_STATUS_NOT_CHARGING);
 }
 b.s.status5=0x99;
 for (unsigned int state=0; state<=5; state+=5) {
  b.s.status1=state; b.s.status5=0; b.s.enabled=0;
  assert(a9_reported_status(&b.s,0)==POWER_SUPPLY_STATUS_FULL);
 }
 b.s.status1=6; assert(a9_reported_status(&b.s,0)==POWER_SUPPLY_STATUS_NOT_CHARGING);
 b.s.status1=7; assert(a9_reported_status(&b.s,0)==POWER_SUPPLY_STATUS_NOT_CHARGING);
 b.s.status1=3; b.s.status5=0x99;
 assert(a9_reported_status(&b.s,0)==POWER_SUPPLY_STATUS_NOT_CHARGING);
 b.s.enabled=1; assert(a9_reported_status(&b.s,1)==POWER_SUPPLY_STATUS_NOT_CHARGING);
 b.s.usb=0; assert(a9_reported_status(&b.s,0)==POWER_SUPPLY_STATUS_DISCHARGING);
 b.s.usb=0x10; b.s.powerpath=1;
 assert(a9_reported_status(&b.s,0)==POWER_SUPPLY_STATUS_DISCHARGING);
 puts("2 PASS: each STATUS_5 mode, high bits only, FULL states, disabled/fault/offline states");
 /* Preserve every existing STATUS_7 hard/AFP thermal stop. Read the actual
  * post-policy CHARGING_ENABLE value, just as poll() does before reporting. */
 b.s.powerpath=0x11;
 for (unsigned int bit=0; bit<=3; bit++) {
  map.data[0x100d]=BIT(bit); map.data[0x1042]=1;
  assert(!sample(&b,&b.s) && b.s.status5==0x99 && b.s.status7==BIT(bit));
  assert(!charge_policy(&b));
  assert(b.health==((bit==0||bit==2)?POWER_SUPPLY_HEALTH_COLD:POWER_SUPPLY_HEALTH_OVERHEAT));
  assert(!regmap_read(&map,0x1042,&b.s.enabled) && !b.s.enabled);
  assert(a9_reported_status(&b.s,0)==POWER_SUPPLY_STATUS_NOT_CHARGING);
 }
 map.data[0x100d]=0;
 assert(!sample(&b,&b.s));
 for (int hot=0; hot<=1; hot++) {
  b.s.temp_dc=hot?531:-1; map.data[0x1042]=1;
  assert(!charge_policy(&b));
  assert(b.health==(hot?POWER_SUPPLY_HEALTH_OVERHEAT:POWER_SUPPLY_HEALTH_COLD));
  assert(!regmap_read(&map,0x1042,&b.s.enabled) && !b.s.enabled);
  assert(a9_reported_status(&b.s,0)==POWER_SUPPLY_STATUS_NOT_CHARGING);
 }
 puts("3 PASS: STATUS_7 temperature flags and ADC cold/hot stops remain NOT_CHARGING");
 map.fail=0x100b; assert(sample(&b,&b.s)==-EIO);
 map.fail=0x100d; assert(sample(&b,&b.s)==-EIO);
 puts("4 PASS: STATUS_5 and STATUS_7 read failures propagate to existing poll fault handling");
 map.fail=0;
 /* Wall-charger snapshot: OCP, APSD done, 5 V QC status, 100 mA USB51
  * selector before policy. Extra 0x1309 is retained, not used to claim QC. */
 map.data[0x1308]=0x02; map.data[0x1307]=1; map.data[0x1309]=1;
 map.data[0x1310]=0x10; map.data[0x1370]=2; map.data[0x1366]=0;
 map.data[0x1365]=0; map.data[0x1340]=0; vbus_uv=5300000;
 map.data[0x48c2]=0xe8; map.data[0x48c3]=3; /* raw +1000, net discharge */
 assert(!sample(&b,&b.s) && b.s.source==2 && b.s.apsd==1 && b.s.vbus_uv==5300000);
 assert(b.s.icl_raw==2 && b.s.ua==-152588);
 b.usb_ua=500000; b.usb_voted=true; b.dcp_ua=2000000; b.float_ua=900000;
 b.applied_ua=-1; b.usb_type=classify(&b.s);
 assert(b.usb_type==POWER_SUPPLY_USB_TYPE_DCP && !input_policy(&b));
 assert(b.input_ua==2000000 && b.applied_mode==2 && map.data[0x1370]==40);
 assert((map.data[0x1366]&1)==1 && !(map.data[0x1342]&1) && (map.data[0x1365]&16));
 assert(map.data[0x1340]==0 && map.data[0x1309]==1);
 /* All recognized sources, USB votes, malformed/unfinished APSD and QC
  * bit-only reports with/without stock's separate QC_CHARGER status. */
 const unsigned int srcs[]={1,2,4,8,0x10,0x28,0x48,0x20,0x40,3,0x60,0x82};
 const int types[]={1,2,3,2,0,2,2,0,0,0,0,2};
 const int currents[]={500000,2000000,1500000,2000000,900000,100000,100000,100000,100000,100000,100000,2000000};
 for (unsigned int i=0;i<ARRAY_SIZE(srcs);i++) {
  b.s.source=srcs[i]; b.s.apsd=1; b.usb_voted=false; b.applied_ua=-1;
  assert(classify(&b.s)==types[i] && !input_policy(&b) && b.input_ua==currents[i]);
 }
 /* QC identity, including promoted SDP/FLOAT with a 900 mA USB vote,
  * cannot release the stock initial restriction before bit6. Exercise
  * clear -> set -> clear without resetting the policy cache. */
 const unsigned int qc_srcs[]={0x20,0x40,0x28,0x48,1,2,4,8,0x10};
 for (unsigned int i=0;i<ARRAY_SIZE(qc_srcs);i++) {
  b.s.source=qc_srcs[i]; b.usb_voted=true; b.usb_ua=900000; b.applied_ua=-1;
  for (unsigned int phase=0;phase<3;phase++) {
   b.s.apsd=phase==1?0x43:0x03;
   b.usb_type=classify(&b.s);
   assert(b.usb_type==POWER_SUPPLY_USB_TYPE_DCP && !input_policy(&b));
   assert(b.input_ua==(phase==1?2000000:100000));
   assert(b.applied_mode==(phase==1?2:1) && map.data[0x1370]==(phase==1?40:2));
   assert((map.data[0x1366]&1)==(phase==1?1:0));
   assert((map.data[0x1342]&1)==(phase==1?0:1));
   assert((map.data[0x1365]&16)==(phase==1?16:0) && !map.data[0x1340]);
  }
 }
 b.s.source=2; b.s.apsd=0; b.applied_ua=-1;
 assert(classify(&b.s)==POWER_SUPPLY_USB_TYPE_UNKNOWN && !input_policy(&b) && b.input_ua==100000);
 b.s.apsd=1; b.s.usb=0;
 assert(classify(&b.s)==POWER_SUPPLY_USB_TYPE_UNKNOWN && !input_policy(&b) && !b.input_ua);
 b.s.usb=0x10; b.drain_user_suspend=true;
 assert(!input_policy(&b) && !b.input_ua && map.data[0x1340]==1);
 puts("5 PASS: OCP -> DCP/2 A; QC clear/set/clear timeout gate incl promoted SDP/FLOAT; USER/offline retained");
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='a9-charge-status-') as tmp:
    c = Path(tmp) / 'test.c'
    c.write_text(prefix + functions + main)
    cc = os.environ.get('CC', '/nix/store/23wxjvr0712zdrjlkg3p4533g8f8g1if-gcc-wrapper-14.3.0/bin/gcc')
    exe = Path(tmp) / 'test'
    sp.run([cc, '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-sign-compare',
            '-I', str(HERE), str(c), '-o', str(exe)], check=True)
    sp.run([str(exe)], check=True)
