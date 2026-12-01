#!/usr/bin/env python3
"""Exercise the actual state_store with stubbed kernel wake/event operations."""
from pathlib import Path
import os
import subprocess as sp
import tempfile

source = Path(__file__).with_name('a9-usb-compat.c').read_text()
body = source[source.index('static ssize_t state_store'):source.index('static DEVICE_ATTR_RW')]
prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>
#define ARRAY_SIZE(x) ((int)(sizeof(x)/sizeof((x)[0])))
#define EINVAL 22
struct device { struct { int dummy; } kobj; };
struct device_attribute { int dummy; };
static int state_lock, usb_state, events, awake, grace, grants;
static bool event_debug;
static const char * const states[] = {"DISCONNECTED", "CONNECTED", "CONFIGURED"};
static bool sysfs_streq(const char *a,const char *b) { return strcmp(a,b)==0; }
#define mutex_lock(x) ((void)(x))
#define mutex_unlock(x) ((void)(x))
#define pr_info(...) ((void)0)
#define KOBJ_CHANGE 1
static void pm_stay_awake(struct device *d) { (void)d; awake=1; grace=0; }
static void pm_relax(struct device *d) { (void)d; awake=0; grace=0; }
static void pm_wakeup_event(struct device *d, int ms) { (void)d; assert(ms==5000); grace=ms; grants++; }
static void kobject_uevent_env(void *k,int change,char **env) { (void)k; (void)change; assert(env[0]); events++; }
'''
tests = r'''
int main(void) {
    struct device d={0};
    #define STATE(s) assert(state_store(&d,NULL,s,strlen(s))==(ssize_t)strlen(s))
    STATE("DISCONNECTED"); assert(!awake && !events);
    STATE("CONNECTED"); assert(!awake && grace==5000 && grants==1 && events==1);
    grace=0; /* Wall VBUS stays powered well beyond the enumeration grace. */
    STATE("CONNECTED"); assert(!awake && !grace && grants==1 && events==1);
    STATE("CONFIGURED_REFRESH"); assert(awake && events==2 && usb_state==2);
    STATE("CONFIGURED"); assert(awake && events==2);
    STATE("SUSPENDED"); assert(!awake && events==2 && usb_state==2);
    STATE("SUSPENDED"); assert(!awake && events==2);
    STATE("CONFIGURED"); assert(awake && events==2);
    STATE("DISCONNECTED"); assert(!awake && events==3);
    STATE("CONFIGURED"); assert(awake && events==5);
    assert(state_store(&d,NULL,"invalid",7)==-EINVAL);
    assert(awake && events==5);
    STATE("DISCONNECTED"); assert(!awake);
    STATE("CONFIGURED"); assert(awake);
    STATE("CONNECTED"); assert(!awake && grace==5000 && grants==2);
    grace=0; STATE("CONNECTED"); assert(!awake && !grace && grants==2);
    puts("PASS wall VBUS bounded once; configured ADB, reset, bus suspend, resume, reconnect/invalid");
}
'''
with tempfile.TemporaryDirectory(prefix='a9-usb-wake-') as tmp:
    root=Path(tmp); c=root/'test.c'; c.write_text(prefix+body+tests)
    sp.run([os.environ.get('CC','cc'),'-std=c11','-Wall','-Wextra','-Werror',
            '-Wno-unused-parameter',str(c),'-o',str(root/'test')],check=True)
    sp.run([str(root/'test')],check=True)
