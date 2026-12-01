#!/usr/bin/env python3
"""Host smoke of the production numeric history writer/reader; no device access."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[4]
driver = (root / 'scripts/mainline/eink/driver/a9_eink_drv.c').read_text()
header = (root / 'scripts/mainline/eink/driver/a9_eink.h').read_text()


def function(name):
    start = driver.rfind('\nstatic ', 0, driver.index(name)) + 1
    pos = driver.index('{', start)
    depth = 1
    end = pos + 1
    while depth:
        depth += (driver[end] == '{') - (driver[end] == '}')
        end += 1
    return driver[start:end]


record = header[header.index('#define A9_RECT_HISTORY'):header.index('#define A9_DIAG_BUCKETS')]
code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdarg.h>
#include <string.h>
typedef unsigned long long u64;
typedef uint32_t u32;
struct drm_rect { int x1, y1, x2, y2; };
struct a9e_rect { int x1, y1, x2, y2; };
#define READ_ONCE(x) (x)
#define GFP_KERNEL 0
#define ENOMEM 12
#define min_t(t,a,b) ((t)(a) < (t)(b) ? (t)(a) : (t)(b))
#define kmalloc(n,f) malloc(n)
#define kfree(p) free(p)
static void mutex_lock(int *m) { (void)m; }
static void mutex_unlock(int *m) { (void)m; }
struct seq_file { void *private; char text[131072]; size_t n; };
static void seq_printf(struct seq_file *m, const char *fmt, ...) {
    va_list ap; va_start(ap,fmt);
    int n = vsnprintf(m->text+m->n,sizeof(m->text)-m->n,fmt,ap);
    va_end(ap); assert(n>=0 && (size_t)n<sizeof(m->text)-m->n); m->n+=n;
}
'''
code += record
code += r'''
struct a9_eink {
    int shadow_lock;
    struct a9_input_rect rect_history[A9_RECT_HISTORY];
    u64 rect_seq;
};
static bool input_rectangles;
'''
code += function('a9_input_rect_save') + '\n'
code += function('a9_dbg_input_rectangles_show') + '\n'
code += r'''
int main(void) {
    struct a9_eink a9 = {0};
    struct seq_file m = {.private=&a9};
    struct a9_input_rect r = {.raw=6,.count=6,.blob=true,.pitch=3328};
    a9_input_rect_save(&a9,&r);
    assert(!a9.rect_seq);
    assert(!a9_dbg_input_rectangles_show(&m,NULL));
    assert(strstr(m.text,"last 0 capacity 128 stored_clips 4\n"));
    assert(!strstr(m.text,"seq "));
    input_rectangles=true;
    for (int i=0;i<A9_RECT_CLIPS;i++)
        r.clips[i]=(struct drm_rect){i,0,i+1,1648};
    a9_input_rect_save(&a9,&r);
    m.n=0; m.text[0]=0;
    assert(!a9_dbg_input_rectangles_show(&m,NULL));
    assert(strstr(m.text,"count 6 omitted 2"));
    assert(strstr(m.text,"clip 1 3 3,0-4,1648\n"));
    assert(!strstr(m.text,"clip 1 4 "));
    for(int i=0;i<130;i++) a9_input_rect_save(&a9,&r);
    m.n=0; m.text[0]=0;
    assert(!a9_dbg_input_rectangles_show(&m,NULL));
    assert(strstr(m.text,"last 131 capacity 128"));
    assert(!strstr(m.text,"seq 3 ms"));
    assert(strstr(m.text,"seq 4 ms") && strstr(m.text,"seq 131 ms"));
    input_rectangles=false;
    a9_input_rect_save(&a9,&r);
    assert(a9.rect_seq==131);
    input_rectangles=true;
    r=(struct a9_input_rect){.access=-5};
    a9_input_rect_save(&a9,&r);
    m.n=0; m.text[0]=0;
    assert(!a9_dbg_input_rectangles_show(&m,NULL));
    assert(strstr(m.text,"seq 132 ms 0 access -5 blob 0 raw 0"));
    puts("PASS: disabled/empty, clip truncation, wrap/freeze, access failure");
}
'''
with tempfile.TemporaryDirectory(prefix='a9-input-rectangles-') as tmp:
    src = Path(tmp) / 'test.c'
    exe = Path(tmp) / 'test'
    src.write_text(code)
    subprocess.run([os.environ.get('CC', 'cc'), '-std=c11', '-Wall', '-Wextra',
                    '-Wno-unused-parameter', '-Werror', str(src), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
