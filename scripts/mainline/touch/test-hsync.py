#!/usr/bin/env python3
"""Exercise patched maXTouch recovery and actual battery notice code without I/O."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
MAIN = HERE.parent


def function(source, name):
    """Select these ordinary C functions, including their complete brace body."""
    end = source.index('\n}', source.index(name + '(')) + 2
    start = source.rfind('\nstatic ', 0, source.index(name + '(')) + 1
    return source[start:end] + '\n'


PREFIX = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <stddef.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32;
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define BIT(n) (1U << (n))
#define MXT_SPT_CTECONFIG_T46 46
#define MXT_T6_STATUS_RESET BIT(7)
#define MXT_T6_STATUS_OFL BIT(6)
#define MXT_T6_STATUS_SIGERR BIT(5)
#define MXT_T6_STATUS_CAL BIT(4)
#define MXT_T6_STATUS_CFGERR BIT(3)
#define MXT_T6_STATUS_COMSERR BIT(2)
struct device { int unused; };
struct i2c_client { struct device dev; };
struct mxt_object {
    u8 type; u16 start_address; u8 size_minus_one, instances_minus_one;
};
struct mxt_info { u8 object_num; };
struct mxt_data {
    struct i2c_client *client;
    struct mxt_object *object_table;
    struct mxt_info *info;
    u32 config_crc;
    int crc_completion, reset_completion;
    u8 t6_status;
};
static bool is_a9 = true;
static int attempts, fail_at, trace_calls, emitted, suppress_log;
static u16 registers[16];
static char last_log[256];
static int of_machine_is_compatible(const char *s)
{ return is_a9 && !strcmp(s, "hisense,hlte556n"); }
static void complete(int *c) { ++*c; }
static int mxt_write_reg(struct i2c_client *c, u16 reg, u8 val)
{
    (void)c;
    assert(val == 0 && attempts < 16);
    registers[attempts++] = reg;
    return attempts == fail_at ? -EIO : 0;
}
static void recovery_log(struct device *d, const char *fmt, ...)
{
    (void)d; ++trace_calls;
    if (suppress_log) return;
    ++emitted;
    va_list ap; va_start(ap, fmt);
    vsnprintf(last_log, sizeof(last_log), fmt, ap); va_end(ap);
}
#define dev_warn_ratelimited recovery_log
#define dev_warn(...) ((void)0)
#define dev_dbg(...) ((void)0)
'''

TOUCH_MAIN = r'''
static struct i2c_client client;
static struct mxt_info info = { 2 };
static struct mxt_object objects[] = { {46, 0x100, 11, 0}, {111, 0x200, 29, 2} };
static struct mxt_data data = { .client=&client, .info=&info, .object_table=objects };
static void reset(void)
{
    attempts=fail_at=trace_calls=emitted=suppress_log=0; last_log[0]=0;
    is_a9=true; info.object_num=2; objects[0].size_minus_one=11;
    objects[1].size_minus_one=29; objects[1].instances_minus_one=2;
    data.t6_status=0; data.config_crc=0;
}
static void report(u8 status)
{ u8 msg[]={1,status,0x56,0x34,0x12}; mxt_proc_t6_messages(&data,msg); }
int main(void)
{
    /* Actual T6 dispatcher: board scope, exact bit trigger, repeat not edge. */
    reset(); report(0); report(MXT_T6_STATUS_CAL); report(MXT_T6_STATUS_RESET);
    assert(!attempts && !trace_calls && data.config_crc==0x123456);
    is_a9=false; report(MXT_T6_STATUS_SIGERR); assert(!attempts && !trace_calls);
    is_a9=true; report(MXT_T6_STATUS_SIGERR); report(MXT_T6_STATUS_SIGERR);
    assert(attempts==8 && trace_calls==2 && data.t6_status==MXT_T6_STATUS_SIGERR);
    puts("1 PASS: A9-only T6 SIGERR trigger, including identical repeated reports");

    /* Original flattened offsets stay fixed for both supplied object layouts. */
    for (int size=30; size<=32; size+=2) {
        reset(); objects[1].size_minus_one=size-1; report(MXT_T6_STATUS_SIGERR);
        assert(attempts==4 && registers[0]==0x104 && registers[1]==0x219 &&
               registers[2]==0x237 && registers[3]==0x255);
        assert(strstr(last_log,"recovery=4/4 ret=0"));
    }
    reset(); suppress_log=1; report(MXT_T6_STATUS_SIGERR);
    assert(attempts==4 && trace_calls==1 && !emitted);
    puts("2 PASS: exact stock zero-write order for 30/32-byte instances; logging never gates recovery");

    for (int failure=1; failure<=4; ++failure) {
        reset(); fail_at=failure; report(MXT_T6_STATUS_SIGERR);
        assert(attempts==failure && trace_calls==1 && strstr(last_log,"ret=-5"));
        char completed[32]; snprintf(completed,sizeof(completed),"recovery=%d/4",failure-1);
        assert(strstr(last_log,completed));
    }
    reset(); info.object_num=1; report(MXT_T6_STATUS_SIGERR);
    assert(attempts==1 && strstr(last_log,"recovery=1/4 ret=-22"));
    reset(); objects[1].instances_minus_one=0; report(MXT_T6_STATUS_SIGERR);
    assert(attempts==2 && strstr(last_log,"recovery=2/4 ret=-22"));
    reset(); objects[0].size_minus_one=3; report(MXT_T6_STATUS_SIGERR);
    assert(!attempts && strstr(last_log,"recovery=0/4 ret=-22"));
    puts("3 PASS: stop at each I2C failure, missing object and flattened bounds failure");
}
'''

BATTERY_PREFIX = r'''
typedef long long s64;
#define div64_s64(a,b) ((a)/(b))
#include "pmi632-policy.h"
'''
BATTERY_STRUCT = r'''
struct battery {
    struct device *dev; struct a9_sample s;
    int status, health, fault, error, usb_type, input_ua;
    unsigned int icl_options, icl_override;
    bool seeded, usb_notified, bat_notified;
    s64 charge_uams, fcc_uah;
    struct battery_notice bat_notice;
    struct usb_notice usb_notice;
};
static bool event_debug;
static int cable_logs;
#define dev_info(...) (++cable_logs)
'''
BATTERY_MAIN = r'''
int main(void)
{
    struct device dev={0}; struct battery b={.dev=&dev,.s.temp_dc=250};
    event_debug=false;
    changed_supplies(&b); assert(!cable_logs); /* Initial sample isn't an edge. */
    changed_supplies(&b); assert(!cable_logs);
    b.s.usb=0x10; changed_supplies(&b); assert(cable_logs==1);
    b.s.powerpath=0x11; changed_supplies(&b); assert(cable_logs==1); /* ONLINE only. */
    b.s.uv++; changed_supplies(&b); assert(cable_logs==1);
    b.s.usb=0; changed_supplies(&b); assert(cable_logs==2);
    changed_supplies(&b); assert(cable_logs==2);
    event_debug=true; b.s.usb=0x10; changed_supplies(&b); assert(cable_logs==3);
    b.s.powerpath=0; changed_supplies(&b); assert(cable_logs==4);
    puts("4 PASS: plug/unplug log with event_debug=0; initial/steady/ONLINE-only samples stay quiet");
}
'''


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--source', type=Path, required=True, help='Patched atmel_mxt_ts.c')
    args = ap.parse_args()
    touch = args.source.read_text()
    battery = (MAIN/'pmic/battery/pmi632-battery.c').read_text()
    functions = '\n'.join(function(touch, name) for name in
                          ('mxt_obj_size', 'mxt_obj_instances', 'mxt_get_object',
                           'mxt_recover_hsync', 'mxt_proc_t6_messages'))
    notices = battery[battery.index('struct battery_notice {'):battery.index('struct battery {')]
    fixtures = {'touch': PREFIX + functions + TOUCH_MAIN,
                'cable': PREFIX.split('struct device {')[0] + 'struct device { int unused; };\n' +
                         BATTERY_PREFIX + notices + BATTERY_STRUCT +
                         function(battery, 'changed_supplies') + BATTERY_MAIN}
    cc = os.environ.get('CC', '/nix/store/23wxjvr0712zdrjlkg3p4533g8f8g1if-gcc-wrapper-14.3.0/bin/gcc')
    with tempfile.TemporaryDirectory(prefix='a9-touch-hsync-') as tmp:
        for name, code in fixtures.items():
            src = Path(tmp)/(name + '.c'); src.write_text(code)
            exe = Path(tmp)/name
            subprocess.run([cc, '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                            '-Wno-unused-function', '-Wno-unused-variable',
                            '-I' + str(MAIN/'pmic'), str(src), '-o', str(exe)], check=True)
            subprocess.run([str(exe)], check=True)


if __name__ == '__main__':
    main()
