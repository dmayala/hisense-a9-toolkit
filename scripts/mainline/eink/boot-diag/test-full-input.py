#!/usr/bin/env python3
"""Run the production plane callback with host DRM/lock shims and real converters."""
from pathlib import Path
import os
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[4]
MAIN = ROOT / 'scripts/mainline'
drv = (MAIN / 'eink/driver/a9_eink_drv.c').read_text()
hdr = (MAIN / 'eink/driver/a9_eink.h').read_text()


def function(name):
    start = drv.rfind('\nstatic ', 0, drv.index(name)) + 1
    end = drv.index('{', start) + 1
    depth = 1
    while depth:
        depth += (drv[end] == '{') - (drv[end] == '}')
        end += 1
    return drv[start:end]


code = r'''
#include "a9_eink_engine.h"
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint8_t u8;
typedef uint32_t u32;
typedef uint64_t u64;
typedef int atomic_t;
#define READ_ONCE(x) (x)
#define DMA_FROM_DEVICE 0
#define DRM_FORMAT_R8 1
#define DRM_FORMAT_XRGB8888 2
#define DRM_FORMAT_ARGB8888 3
#define min(a,b) ((a)<(b)?(a):(b))
#define max(a,b) ((a)>(b)?(a):(b))
#define clamp(v,a,b) min(max(v,a),b)
struct drm_rect {int x1,y1,x2,y2;};
struct drm_device {int unused;};
struct format {u32 format; int cpp[1];};
struct drm_framebuffer {struct format *format; u32 pitches[1];};
struct drm_plane_state {
    struct drm_framebuffer *fb;
    bool visible,ignore_damage_clips;
    struct drm_rect src;
    struct drm_rect *fb_damage_clips;
    unsigned int count;
};
struct drm_plane {struct drm_device *dev;struct drm_plane_state *state;};
struct drm_atomic_commit {struct drm_plane_state *old;};
struct drm_shadow_plane_state {struct {bool is_iomem;void *vaddr;} data[1];};
struct crtc_state {bool active;};
struct drm_crtc {struct crtc_state *state;};
struct drm_atomic_helper_damage_iter {
    bool full_update;
    unsigned int pos,n;
    struct drm_rect *clips,src;
};
'''
code += hdr[hdr.index('#define A9_INPUT_SAMPLES'):hdr.index('#define A9_DIAG_BUCKETS')]
code += r'''
struct a9_eink {
    struct drm_device drm;
    struct a9e_engine e;
    struct drm_crtc crtc;
    int shadow_lock,wq;
    bool tm_lost,test_pattern,kick;
    u8 *shadow,*convert_scratch;
    struct a9e_rect dirty;
    u8 dirty_tm[A9E_NTILES];
    atomic_t input_reserved;
    struct a9_input_stats input;
    struct a9_input_rect rect_history[A9_RECT_HISTORY];
    u64 rect_seq;
};
static bool full_input=true,input_rectangles=true,input_diagnostics=true;
static bool damage_prep,convert_bounce=true;
static int access_rc,ends;
static struct drm_shadow_plane_state shadow_state;
static struct a9_eink *to_a9(struct drm_device *d) {return (struct a9_eink *)d;}
static struct drm_plane_state *drm_atomic_get_old_plane_state(struct drm_atomic_commit *s,struct drm_plane *p) {return s->old;}
static struct drm_shadow_plane_state *to_drm_shadow_plane_state(struct drm_plane_state *p) {return &shadow_state;}
static bool drm_dev_enter(struct drm_device *d,int *idx) {*idx=0;return true;}
static void drm_dev_exit(int i) {}
static void drm_warn_once(struct drm_device *d,const char *s) {assert(0);}
static unsigned int drm_plane_get_damage_clips_count(struct drm_plane_state *p) {return p->count;}
static struct drm_rect drm_plane_state_src(struct drm_plane_state *p) {return p->src;}
static bool a9_input_sample(atomic_t *n) {return input_diagnostics;}
static u64 ktime_get_ns(void) {static u64 n;return ++n;}
static u64 ktime_get(void) {return ktime_get_ns();}
static u64 ktime_to_ms(u64 n) {return n/1000000;}
static int drm_gem_fb_begin_cpu_access(struct drm_framebuffer *fb,int dir) {return access_rc;}
static void drm_gem_fb_end_cpu_access(struct drm_framebuffer *fb,int dir) {ends++;}
static void mutex_lock(int *m) {}
static void mutex_unlock(int *m) {}
static void wake_up(int *q) {}
static void drm_atomic_helper_damage_iter_init(struct drm_atomic_helper_damage_iter *i,
        struct drm_plane_state *old,struct drm_plane_state *p) {
    *i=(struct drm_atomic_helper_damage_iter){.clips=p->fb_damage_clips,.n=p->count,
        .src={p->src.x1>>16,p->src.y1>>16,p->src.x2>>16,p->src.y2>>16}};
    i->full_update=!i->clips||p->ignore_damage_clips||memcmp(&p->src,&old->src,sizeof(p->src));
}
static bool next_clip(struct drm_atomic_helper_damage_iter *i,struct drm_rect *r) {
    if(i->full_update) {*r=i->src;i->full_update=false;return true;}
    while(i->pos<i->n) {
        *r=i->clips[i->pos++];
        r->x1=max(r->x1,i->src.x1); r->x2=min(r->x2,i->src.x2);
        r->y1=max(r->y1,i->src.y1); r->y2=min(r->y2,i->src.y2);
        if(r->x1<r->x2&&r->y1<r->y2)return true;
    }
    return false;
}
#define drm_atomic_for_each_plane_damage(i,r) while(next_clip(i,r))
'''
code += function('a9_fmt') + '\n' + function('a9_input_rect_save') + '\n'
code += function('a9_plane_atomic_update') + '\n'
policy_start = drv.index('\t\tif (job->full_input)\n')
policy_end = drv.index('\t\tsteps = a9e_prepare', policy_start)
code += 'struct a9_job { bool full_input, tm_ok; u8 tm[A9E_NTILES]; };\n'
code += 'static void prepare_policy(struct a9_eink *a9, const struct a9_job *job) {\n'
code += drv[policy_start:policy_end] + '}\n'
code += r'''
int main(void) {
    struct a9_eink a={0};
    struct crtc_state cs={.active=true};a.crtc.state=&cs;
    struct format fmt={.format=DRM_FORMAT_R8,.cpp={1}};
    /* Nonzero source origin and poisoned pitch padding catch whole-FB mistakes. */
    enum {SX=3,SY=2,PITCH=837};
    u8 *src=malloc(PITCH*(A9E_FB_H+SY));assert(src);memset(src,0xa5,PITCH*(A9E_FB_H+SY));
    for(int y=0;y<A9E_FB_H;y++)memset(src+(y+SY)*PITCH+SX,255,A9E_FB_W);
    for(int y=0;y<A9E_FB_H;y++)src[(y+SY)*PITCH+SX+511]=0;
    shadow_state.data[0].vaddr=src;
    a.shadow=malloc(A9T_N);assert(a.shadow);
    a.convert_scratch=malloc(a9e_fb_scratch_bytes());assert(a.convert_scratch);
    struct drm_framebuffer fb={.format=&fmt,.pitches={PITCH}};
    struct drm_rect clip={SX,SY,SX+100,SY+A9E_FB_H};
    struct drm_plane_state ps={.fb=&fb,.visible=true,.src={SX<<16,SY<<16,(SX+A9E_FB_W)<<16,(SY+A9E_FB_H)<<16},.fb_damage_clips=&clip,.count=1};
    struct drm_plane_state old=ps;
    struct drm_atomic_commit st={.old=&old};
    struct drm_plane plane={.dev=&a.drm,.state=&ps};
    for(int path=0;path<2;path++) {
        full_input=path;
        memset(a.shadow,255,A9T_N);a.kick=false;a.dirty=(struct a9e_rect){0};
        a9_plane_atomic_update(&plane,&st);
        for(int y=0;y<A9T_H;y++)for(int x=0;x<A9T_W;x++)
            assert(a.shadow[y*A9T_W+x]==(path&&y==312?0:255));
        assert(a.kick==(bool)path);
        struct a9_input_rect *r=&a.rect_history[a.rect_seq-1];
        assert(r->full_input==(bool)path&&r->count==1&&r->clips[0].x2==SX+100);
    }
    /* A nonempty blob whose clip is empty must still cause a complete read. */
    clip.x2=clip.x1;memset(a.shadow,255,A9T_N);a.kick=false;
    a9_plane_atomic_update(&plane,&st);assert(a.kick&&a.shadow[312*A9T_W]==0);
    assert(a.rect_history[a.rect_seq-1].count==0);
    /* The full scan is identical with the bounce fallback and tile option. */
    convert_bounce=false;damage_prep=true;memset(a.shadow,255,A9T_N);a.tm_lost=false;
    a9_plane_atomic_update(&plane,&st);assert(a.tm_lost&&a.shadow[312*A9T_W]==0);
    /* OFF restores clipping, then an absent blob still falls back to full. */
    full_input=false;clip.x2=SX+100;memset(a.shadow,255,A9T_N);a.kick=false;
    a9_plane_atomic_update(&plane,&st);assert(!a.kick&&a.shadow[312*A9T_W]==255);
    ps.fb_damage_clips=NULL;ps.count=0;
    a9_plane_atomic_update(&plane,&st);assert(a.kick&&a.shadow[312*A9T_W]==0);
    /* Failed CPU access does not touch the shadow or call end_cpu_access. */
    full_input=true;access_rc=-5;memset(a.shadow,255,A9T_N);int before=ends;
    a9_plane_atomic_update(&plane,&st);assert(ends==before&&a.shadow[312*A9T_W]==255);
    assert(a.rect_history[a.rect_seq-1].access==-5);
    int16_t error=0;a.e.ee=&error;a.e.inc_valid=1;damage_prep=true;
    struct a9_job job={.full_input=true,.tm_ok=true};
    prepare_policy(&a,&job);assert(!a.e.inc_enable&&!a.e.inc_valid);
    job.full_input=false;
    prepare_policy(&a,&job);assert(a.e.inc_enable&&!a.e.inc_valid&&a.e.dmg==job.tm);
    puts("PASS: omitted clip, empty clip, converter/tile fallback, OFF/absent clip, CPU-access error");
    free(src);free(a.shadow);free(a.convert_scratch);
}
'''
assert 'static bool full_input = true;' in drv
assert 'a9->e.inc_enable = !job->full_input && READ_ONCE(damage_prep) && a9->e.ee;' in drv
assert 'job->full_input = READ_ONCE(full_input);' in drv
assert 'if (job->full_input)\n\t\t\ta9e_inc_invalidate(&a9->e);' in drv
with tempfile.TemporaryDirectory(prefix='a9-full-input-') as tmp:
    c = Path(tmp)/'test.c'; exe = Path(tmp)/'test'; c.write_text(code)
    subprocess.run([os.environ.get('CC','cc'), '-O2', '-std=c11', '-Wall', '-Wextra',
                    '-Wno-unused-parameter', '-Werror', '-I'+str(MAIN/'eink/driver'),
                    '-I'+str(MAIN/'tcon'), str(c), str(MAIN/'eink/driver/a9_eink_engine.c'),
                    str(MAIN/'eink/driver/a9_eink_damage.c'), str(MAIN/'tcon/a9tcon.c'),
                    '-o', str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
