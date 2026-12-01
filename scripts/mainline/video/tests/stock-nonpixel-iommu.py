#!/usr/bin/env python3
"""Run actual patched nonpixel PT callbacks with injected host SCM/allocation.

Host only: no firmware, device nodes or privileged commands. The target kernel
build separately checks real headers/ABI. This focused test executes the exact
production callbacks, including asynchronous ownership failure paths.
"""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--source', type=Path, required=True,
                    help='patched drivers/iommu/arm/arm-smmu/arm-smmu-qcom.c')
    ap.add_argument('--cc', default=os.environ.get('CC', 'cc'))
    args = ap.parse_args()
    source = args.source.read_text()
    start = source.index('/* Private Venus nonpixel tables:')
    end = source.index('\nstatic int qcom_smmu_init_context(', start)
    callbacks = source[start:end]
    core = args.source.with_name('arm-smmu.c').read_text()
    begin = core.index('bool qcom_smmu_nonpixel_domain_ready(')
    stop = core.index('\nEXPORT_SYMBOL_GPL(qcom_smmu_nonpixel_domain_ready);', begin)
    query = core[begin:stop]
    harness = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
typedef uint64_t u64;
typedef uint32_t u32;
typedef unsigned int gfp_t;
#define PAGE_SIZE 4096UL
#define PAGE_SHIFT 12
#define PAGE_ALIGN(x) (((x) + PAGE_SIZE - 1) & ~(PAGE_SIZE - 1))
#define GFP_KERNEL 1
#define GFP_ATOMIC 2
#define __GFP_ZERO 4
#define BIT_ULL(n) (UINT64_C(1) << (n))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define container_of(p,t,m) ((t *)((char *)(p) - offsetof(t,m)))
#define QCOM_SCM_VMID_HLOS 3
#define QCOM_SCM_VMID_CP_NON_PIXEL 11
#define QCOM_SCM_PERM_RW 6
#define QCOM_SCM_PERM_READ 4
#define QCOM_SCM_PERM_RWX 7
#define THIS_MODULE NULL
#define ARM_SMMU_DOMAIN_S1 0
#define ARM_SMMU_CTX_FMT_AARCH64 1
#define ARM_64_LPAE_S1 2
#define ARM_SMMU_SMR_ID 0xffffu
#define ARM_SMMU_SMR_MASK 0xffff0000u
#define FIELD_GET(mask,x) (((x) & (mask)) / ((mask) & -(mask)))
#define EPROBE_DEFER 517
static int pins, assigns, frees, zero_checks, warned, quarantined;
static int fail_assign, fail_reclaim, fail_xa, fail_pages, atomic_context;
static u64 last_src;
static size_t last_size;
static int last_count;
static bool scm_available = true;
static bool gfpflags_allow_blocking(gfp_t g) { return g & GFP_KERNEL; }
static bool try_module_get(void *unused) { (void)unused; pins++; return true; }
static void module_put(void *unused) { (void)unused; assert(pins > 0); pins--; }
static void *kzalloc(size_t size, gfp_t g) { (void)g; return calloc(1,size); }
static void kfree(void *p) { free(p); }
static void *alloc_pages_exact(size_t size, gfp_t g) {
    void *p = NULL;
    assert(!atomic_context);
    if (fail_pages) return NULL;
    assert(!posix_memalign(&p, PAGE_SIZE, size));
    memset(p, g & __GFP_ZERO ? 0 : 0xab, size);
    return p;
}
static void free_pages_exact(void *p, size_t size) {
    (void)size; assert(!atomic_context); frees++; free(p);
}
static uintptr_t virt_to_phys(void *p) { return (uintptr_t)p; }
struct qcom_scm_vmperm { int vmid, perm; };
static int qcom_scm_assign_mem(uintptr_t phys, size_t size, u64 *src,
                               const struct qcom_scm_vmperm *dest, unsigned n) {
    assert(!atomic_context);
    assigns++; last_src=*src; last_size=size; last_count=n;
    assert(size >= PAGE_SIZE && !(size & (PAGE_SIZE-1)));
    if (n == 2) {
        assert(*src == BIT_ULL(3));
        assert(dest[0].vmid == 3 && dest[0].perm == 6);
        assert(dest[1].vmid == 11 && dest[1].perm == 4);
        for (size_t i=0; i<size; i++) assert(((unsigned char *)phys)[i] == 0);
        zero_checks++;
        if (fail_assign) return -EIO;
        *src=BIT_ULL(3)|BIT_ULL(11);
    } else {
        assert(n == 1 && *src == (BIT_ULL(3)|BIT_ULL(11)));
        assert(dest[0].vmid == 3 && dest[0].perm == 7);
        if (fail_reclaim) return -EIO;
        *src=BIT_ULL(3);
    }
    return 0;
}
struct list_head { struct list_head *next, *prev; };
#define LIST_HEAD(n) struct list_head n={&n,&n}
#define INIT_LIST_HEAD(p) ((p)->next=(p), (p)->prev=(p))
static void list_add_tail(struct list_head *n, struct list_head *h) {
    n->next=h; n->prev=h->prev; h->prev->next=n; h->prev=n; quarantined++;
}
#define DEFINE_SPINLOCK(n) int n
#define spin_lock_irqsave(lock,flags) ((void)(lock),(flags)=0)
#define spin_unlock_irqrestore(lock,flags) ((void)(lock),(void)(flags))
#define pr_err_ratelimited(...) ((void)0)
#define WARN_ON_ONCE(x) ((x) ? (warned++,1) : 0)
struct work_struct { void (*fn)(struct work_struct *); };
struct workqueue_struct { int dummy; };
static struct work_struct *pending[64];
static int nr_pending;
#define INIT_WORK(w,f) ((w)->fn=(f))
static bool queue_work(struct workqueue_struct *q, struct work_struct *w) {
    assert(q && nr_pending<64); pending[nr_pending++]=w; return true;
}
static void drain(void) {
    assert(!atomic_context);
    while (nr_pending) {
        struct work_struct *w=pending[--nr_pending]; w->fn(w);
    }
}
struct xarray { unsigned long keys[64]; void *values[64]; };
#define DEFINE_XARRAY(n) struct xarray n
#define xa_lock_irqsave(x,f) ((void)(x),(f)=0)
#define xa_unlock_irqrestore(x,f) ((void)(x),(void)(f))
static int xa_insert(struct xarray *x, unsigned long key, void *v, gfp_t g) {
    (void)g; if (fail_xa) return -ENOMEM;
    for (int i=0; i<64; i++) assert(!x->values[i] || x->keys[i]!=key);
    for (int i=0; i<64; i++) if (!x->values[i]) {
        x->keys[i]=key; x->values[i]=v; return 0;
    }
    abort();
}
static void *xa_load(struct xarray *x, unsigned long key) {
    for (int i=0; i<64; i++) if (x->values[i] && x->keys[i]==key) return x->values[i];
    return NULL;
}
static void *xa_erase(struct xarray *x, unsigned long key) {
    for (int i=0; i<64; i++) if (x->values[i] && x->keys[i]==key) {
        void *v=x->values[i]; x->values[i]=NULL; return v;
    }
    return NULL;
}
struct node { const char *compatible; u32 vmid; };
struct iommu_fwspec { int num_ids; u32 ids[1]; };
struct device { struct node *of_node; struct iommu_fwspec *fwspec; };
struct arm_smmu_device { struct device *dev; };
struct iommu_ops { int dummy; };
static const struct iommu_ops arm_smmu_ops;
struct iommu_domain { const struct iommu_ops *owner; };
struct io_pgtable_cfg {
    void *(*alloc)(void *, size_t, gfp_t);
    void (*free)(void *, void *, size_t);
    struct { u64 ttbr; } arm_lpae_s1_cfg;
};
struct io_pgtable_ops { int dummy; };
struct io_pgtable { int fmt; struct io_pgtable_cfg cfg; struct io_pgtable_ops ops; };
#define io_pgtable_ops_to_pgtable(p) container_of(p,struct io_pgtable,ops)
struct arm_smmu_domain {
    struct arm_smmu_device *smmu;
    struct io_pgtable_ops *pgtbl_ops;
    int stage;
    struct { int fmt; } cfg;
    struct iommu_domain domain;
};
static struct arm_smmu_domain *to_smmu_domain(struct iommu_domain *dom) {
    return container_of(dom,struct arm_smmu_domain,domain);
}
static struct iommu_fwspec *dev_iommu_fwspec_get(struct device *d) { return d->fwspec; }
static bool of_device_is_compatible(struct node *n, const char *s) {
    return n && !strcmp(n->compatible,s);
}
static int of_property_read_u32(struct node *n, const char *s, u32 *v) {
    assert(!strcmp(s,"qcom,secure-vmid"));
    if (!n || !n->vmid) return -EINVAL;
    *v=n->vmid; return 0;
}
static bool qcom_scm_is_available(void) { return scm_available; }
'''
    checks = r'''
int main(void) {
    struct workqueue_struct wq;
    struct node sn={"qcom,sm6115-smmu-500",0};
    struct node cn={"qcom,sm6115-venus-nonpixel",11};
    struct iommu_fwspec fw={1,{0xe00804}};
    struct device sd={&sn,NULL}, cd={&cn,&fw};
    struct arm_smmu_device smmu={&sd};
    struct arm_smmu_domain dom={.smmu=&smmu,.stage=ARM_SMMU_DOMAIN_S1,
        .cfg={ARM_SMMU_CTX_FMT_AARCH64},.domain={&arm_smmu_ops}};
    struct io_pgtable iop={.fmt=ARM_64_LPAE_S1};
    qcom_nonpixel_wq=&wq;

    /* 1: private client validation + absent backend/root fails closed. */
    assert(!qcom_smmu_nonpixel_pgtbl_ready(&dom));
    struct iommu_ops unrelated_ops={0};
    struct iommu_domain unrelated={&unrelated_ops};
    assert(!qcom_smmu_nonpixel_domain_ready(NULL));
    assert(!qcom_smmu_nonpixel_domain_ready(&unrelated));
    assert(!qcom_smmu_nonpixel_domain_ready(&dom.domain));
    assert(!qcom_nonpixel_init_context(&dom,&iop.cfg,&cd));
    assert(iop.cfg.alloc==qcom_nonpixel_pt_alloc && iop.cfg.free==qcom_nonpixel_pt_free);
    cn.vmid=10; assert(qcom_nonpixel_init_context(&dom,&iop.cfg,&cd)==-EINVAL); cn.vmid=11;
    fw.ids[0]=0x860; assert(qcom_nonpixel_init_context(&dom,&iop.cfg,&cd)==-EINVAL); fw.ids[0]=0xe00804;
    dom.stage=1; assert(qcom_nonpixel_init_context(&dom,&iop.cfg,&cd)==-EINVAL); dom.stage=0;
    scm_available=false; assert(qcom_nonpixel_init_context(&dom,&iop.cfg,&cd)==-EPROBE_DEFER); scm_available=true;
    struct io_pgtable_cfg untouched={0}; cn.compatible="ordinary-client";
    assert(!qcom_nonpixel_init_context(&dom,&untouched,&cd)); assert(!untouched.alloc && !untouched.free);
    cn.compatible="qcom,sm6115-venus-nonpixel";
    puts("PASS client selection and capability refusal");

    /* 2: real 64-byte root requires full-page share; atomic free has no SCM. */
    void *p=qcom_nonpixel_pt_alloc(&dom,64,GFP_KERNEL);
    assert(p && last_size==4096 && last_count==2 && zero_checks==1 && pins==1);
    iop.cfg.arm_lpae_s1_cfg.ttbr=virt_to_phys(p); dom.pgtbl_ops=&iop.ops;
    assert(qcom_smmu_nonpixel_pgtbl_ready(&dom));
    assert(qcom_smmu_nonpixel_domain_ready(&dom.domain));
    iop.cfg.free=NULL; assert(!qcom_smmu_nonpixel_pgtbl_ready(&dom)); iop.cfg.free=qcom_nonpixel_pt_free;
    struct arm_smmu_domain other=dom; assert(!qcom_smmu_nonpixel_pgtbl_ready(&other));
    int before=assigns; atomic_context=1;
    qcom_nonpixel_pt_free(&dom,p,64);
    assert(assigns==before && frees==0 && nr_pending==1 && pins==1);
    atomic_context=0; dom.pgtbl_ops=NULL; drain();
    assert(assigns==before+1 && frees==1 && pins==0);
    before=assigns; atomic_context=1;
    assert(!qcom_nonpixel_pt_alloc(&dom,4096,GFP_ATOMIC));
    atomic_context=0; assert(assigns==before && pins==0);
    puts("PASS root ownership, actual capability and nonblocking free");

    /* 3: a loser/unmap record survives domain lifetime; multi-page extent. */
    struct arm_smmu_domain *ephemeral=calloc(1,sizeof(*ephemeral));
    p=qcom_nonpixel_pt_alloc(ephemeral,8193,GFP_KERNEL);
    assert(p && last_size==12288);
    qcom_nonpixel_pt_free(ephemeral,p,8193);
    free(ephemeral); drain(); assert(frees==2 && pins==0);
    fail_xa=1; before=assigns;
    assert(!qcom_nonpixel_pt_alloc(&dom,4096,GFP_KERNEL));
    fail_xa=0; assert(assigns==before && frees==3 && pins==0);
    fail_pages=1; assert(!qcom_nonpixel_pt_alloc(&dom,4096,GFP_KERNEL));
    fail_pages=0; assert(pins==0);
    puts("PASS domain-independent retirement and allocation rollback");

    /* 4: assignment/reclaim errors keep pages and their module pins. */
    fail_assign=1; before=frees;
    assert(!qcom_nonpixel_pt_alloc(&dom,4096,GFP_KERNEL));
    fail_assign=0; assert(frees==before && pins==1 && quarantined==1);
    p=qcom_nonpixel_pt_alloc(&dom,4096,GFP_KERNEL); assert(p && pins==2);
    qcom_nonpixel_pt_free(&dom,p,4096); fail_reclaim=1; drain(); fail_reclaim=0;
    assert(frees==before && quarantined==2 && pins==2);
    assert(!xa_load(&qcom_nonpixel_tables,virt_to_phys(p)>>PAGE_SHIFT));
    puts("PASS fail-closed assignment and reclaim quarantine");
    return 0;
}
'''
    with tempfile.TemporaryDirectory(prefix='stock-nonpixel-iommu-') as temp:
        c = Path(temp) / 'test.c'
        binary = Path(temp) / 'test'
        c.write_text(harness + callbacks + query + checks)
        subprocess.run([args.cc, '-std=gnu11', '-O1', '-g', '-Wall', '-Wextra',
                        '-Werror', str(c), '-o', str(binary)], check=True)
        subprocess.run([str(binary)], check=True)


if __name__ == '__main__':
    main()
