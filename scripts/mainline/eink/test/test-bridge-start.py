#!/usr/bin/env python3
"""Execute the actual patched panel callbacks against ordered GPIO/rail fakes."""
import argparse
from pathlib import Path
import subprocess as sp
import tempfile

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument('--cc', default='cc')
ap.add_argument('--panel', type=Path, required=True)
a = ap.parse_args()
s = a.panel.read_text()
s = s[s.index('static int a9_eink_pre_start('):s.index('static int a9_eink_get_modes(')]
prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <stdio.h>
#define READ_ONCE(x) (x)
#define dev_warn(...) ((void)0)
#define dev_err(...) ((void)0)
#define dev_info(...) ((void)0)
struct drm_panel { int unused; };
struct a9_eink {
 struct drm_panel panel;
 void *dev, *vpanel;
 void *xon, *power, *xoe, *mode, *mux, *reset;
 bool powered, reset_active, start_staged;
};
static bool enable = true, stock_reset = true;
static int events[64], n, fault, gpio_calls, fail_gpio;
static struct a9_eink *to_a9(struct drm_panel *p) { return (void *)p; }
static void record(int v) { events[n++] = v; }
static int gpiod_direction_output(void *pin, int v) {
 if (++gpio_calls == fail_gpio) return -EIO;
 record((pin == (void *)1 ? 10 : 20) + v); return 0;
}
static void gpiod_set_value_cansleep(void *pin, int v) { gpiod_direction_output(pin,v); }
static void a9_lines(struct a9_eink *a, int v) { (void)a; record(30+v); }
static void usleep_range(int a, int b) { assert(a == 10000 && b == 10010); record(40); }
static int regulator_enable(void *v) { (void)v; record(50); return fault; }
static int regulator_disable(void *v) { (void)v; record(60); return 0; }
'''
s = s.replace('static int a9_eink_prepare(', 'static int a9_eink_prepare_after_host(', 1)
s += r'''
static int a9_eink_prepare(struct drm_panel *p) {
 int ret = a9_eink_pre_start(to_a9(p), true);
 return ret ? ret : a9_eink_prepare_after_host(p);
}
'''
suffix = r'''
static void reset_trace(void) { n = gpio_calls = fail_gpio = fault = 0; }
int main(void) {
 struct a9_eink a = { .reset=(void *)1, .mux=(void *)2 };
 struct drm_panel *p = &a.panel;
 assert(a9_eink_prepare(p) == 0 && a.powered);
 int expected[] = {10,31,21,40,11,50};
 assert(n == 6);
 for (int i=0;i<n;i++) assert(events[i] == expected[i]);
 reset_trace(); a9_eink_unprepare(p);
 assert(n == 3 && events[0] == 10 && events[1] == 60 && events[2] == 20 && !a.powered);
 reset_trace(); fault=-EIO;
 assert(a9_eink_prepare(p) == -EIO && !a.powered);
 assert(events[n-2] == 10 && events[n-1] == 20);
 reset_trace(); fail_gpio=1;
 assert(a9_eink_prepare(p) == -EIO && n == 0 && !a.powered);
 reset_trace(); fail_gpio=3; /* reset release fails */
 assert(a9_eink_prepare(p) == -EIO && !a.powered);
 for(int i=0;i<n;i++) assert(events[i] != 50);
 reset_trace(); enable=false;
 assert(a9_eink_prepare(p) == -EPERM && n == 0);
 reset_trace(); enable=true; stock_reset=false;
 assert(a9_eink_prepare(p) == 0 && a.powered);
 assert(events[0] == 11 && events[1] == 31 && events[4] == 50);
 stock_reset=true; /* policy snapshotted, no new reset while session is up */
 reset_trace(); a9_eink_unprepare(p);
 assert(n == 2 && events[0] == 60 && events[1] == 20);
 puts("PASS actual panel callbacks: stock order, gates, reset/rail failures, runtime policy snapshot");
}
'''
with tempfile.TemporaryDirectory(prefix='a9-bridge-test-') as tmp:
    p = Path(tmp)
    (p/'panel.c').write_text(prefix+s+suffix)
    sp.run([a.cc, '-std=c11', '-Wall', '-Wextra', '-Werror', str(p/'panel.c'), '-o', str(p/'panel')], check=True)
    sp.run([str(p/'panel')], check=True)
# Also execute the real transport admission function: bridge status is checked
# between initial null modeset and the second null refresh, before any drive.
t = Path(__file__).resolve().parents[1]/'driver/a9_eink_transport.c'
t = t.read_text()
t = t[t.index('int a9x_power_on('):t.index('\n/*\n * F6b', t.index('int a9x_power_on('))]
prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <stdio.h>
typedef long s64;
#define dev_err(...) ((void)0)
struct modeset { void *crtc; };
struct a9x_transport {
 int lock; bool registered, gone, on, front_null, vbl_ref;
 void *tmpl, *dev, *panel_np; struct modeset *ms;
 long off_since, on_since; unsigned long last_vbl;
};
static int commits, fills, status_calls, bridge_ret, commit_ret;
static void mutex_lock(int *x) { (void)x; }
static void mutex_unlock(int *x) { (void)x; }
static long ktime_get(void) { return 1000; }
static long ktime_ms_delta(long a,long b) { return a-b; }
static void msleep(long a) { (void)a; }
static void a9x_fill_idle(struct a9x_transport *t,int i) { (void)t;(void)i; fills++; }
static int a9x_commit_locked(struct a9x_transport *t,int i,bool null) {
 (void)t; (void)i; assert(null); commits++; return commit_ret;
}
static int a9_eink_panel_pre_start(void *p,bool session) { (void)p;(void)session;return 0; }
static int tc358767_a9_stream_status(void *p) { (void)p; status_calls++; return bridge_ret; }
static int drm_crtc_vblank_get(void *c) { (void)c; return 0; }
static unsigned long drm_crtc_vblank_count(void *c) { (void)c; return 1; }
'''
suffix = r'''
int main(void) {
 struct modeset ms={0};
 struct a9x_transport t={.registered=true,.tmpl=(void *)1,.ms=&ms};
 bridge_ret=-ENXIO;
 assert(a9x_power_on(&t) == -ENXIO && t.on && t.front_null);
 assert(fills == 2 && commits == 1 && status_calls == 1 && !t.vbl_ref);
 /* The production caller powers off on the returned error. */
 t.on=false; bridge_ret=0; commits=status_calls=0;
 assert(a9x_power_on(&t) == 0 && commits == 2 && status_calls == 1 && t.vbl_ref);
 t.on=false; t.vbl_ref=false; commits=status_calls=0; commit_ret=-EIO;
 assert(a9x_power_on(&t) == -EIO && commits == 1 && status_calls == 0);
 puts("PASS actual transport admission: failed bridge/DRM start cannot pass initial null frames");
}
'''
with tempfile.TemporaryDirectory(prefix='a9-bridge-admit-') as tmp:
    p = Path(tmp)
    (p/'transport.c').write_text(prefix+t+suffix)
    sp.run([a.cc, '-std=c11', '-Wall', '-Wextra', '-Werror', str(p/'transport.c'), '-o', str(p/'transport')], check=True)
    sp.run([str(p/'transport')], check=True)
