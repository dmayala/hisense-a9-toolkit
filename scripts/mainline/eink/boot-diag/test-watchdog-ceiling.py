#!/usr/bin/env python3
"""Compile the actual max_on_ms setter with mock parsing/locking, without I/O."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

ap = argparse.ArgumentParser()
ap.add_argument('--source', type=Path, required=True)
a = ap.parse_args()
s = a.source.read_text()
constant = re.search(r'^#define FP9929A_MAX_ON_CEIL[^\n]+', s, re.M).group()
initial = re.search(r'^static unsigned int max_on_ms = [^;]+;', s, re.M).group()
start = s.index('static int fp9929a_max_on_set(')
end = s.index('\n}', start) + 2
setter = s[start:end]
prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
struct kernel_param { int unused; };
struct fp9929a { bool energized; unsigned max_on_ms; };
static struct fp9929a *fp9929a_inst;
static int fp9929a_gate_lock, held, locks;
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,v) ((x)=(v))
static void mutex_lock(int *p) { (void)p; assert(!held); held=1; locks++; }
static void mutex_unlock(int *p) { (void)p; assert(held); held=0; }
static int kstrtouint(const char *s, unsigned base, unsigned *v) {
 char *end; unsigned long n;
 if (*s=='-') return -EINVAL;
 errno=0; n=strtoul(s,&end,base);
 if (errno || n>UINT_MAX) return -ERANGE;
 if (end==s || *end) return -EINVAL;
 *v=(unsigned)n; return 0;
}
'''
main = r'''
int main(void) {
 struct kernel_param kp={0};
 assert(FP9929A_MAX_ON_CEIL==600000);
 assert(max_on_ms==20000); /* Raising the ceiling MUST NOT raise the default. */
 assert(fp9929a_max_on_set("600000",&kp)==0 && max_on_ms==600000);
 assert(fp9929a_max_on_set("1",&kp)==0 && max_on_ms==1);
 assert(fp9929a_max_on_set("20000",&kp)==0 && max_on_ms==20000);
 assert(fp9929a_max_on_set("0",&kp)==-EINVAL && max_on_ms==20000);
 assert(fp9929a_max_on_set("600001",&kp)==-EINVAL && max_on_ms==20000);
 assert(fp9929a_max_on_set("bad",&kp)==-EINVAL && max_on_ms==20000);
 assert(fp9929a_max_on_set("4294967296",&kp)==-ERANGE && max_on_ms==20000);
 struct fp9929a fp={.energized=true,.max_on_ms=12345}; fp9929a_inst=&fp;
 int before=locks;
 assert(fp9929a_max_on_set("600000",&kp)==-EBUSY && max_on_ms==20000);
 assert(locks==before+1 && !held && fp.max_on_ms==12345);
 fp.energized=false;
 assert(fp9929a_max_on_set("600000",&kp)==0 && max_on_ms==600000);
 assert(fp.max_on_ms==12345 && !held); /* Only the NEXT power-up takes the new value. */
 puts("PASS: default20000; 1..600000 acceptance; zero/overlimit/parse refusal; energized lock/refusal; per-session value unchanged");
}
'''
with tempfile.TemporaryDirectory(prefix='a9-watchdog-ceil-') as tmp:
    src, exe = Path(tmp)/'fixture.c', Path(tmp)/'fixture'
    src.write_text(prefix + '\n' + constant + '\n' + initial + '\n' + setter + '\n' + main)
    subprocess.run(['gcc', '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-fsanitize=address,undefined',
                    str(src), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
