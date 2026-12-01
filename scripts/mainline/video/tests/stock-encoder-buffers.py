#!/usr/bin/env python3
"""Exercise patched Venus ownership functions with inert host SCM/IOMMU stubs."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile


def block(text, signature):
    start = text.index(signature)
    pos = text.index('{', start)
    depth = 1
    end = pos + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument('--source', type=Path, required=True,
                help='Patched drivers/media/platform/qcom/venus directory')
a = ap.parse_args()
helpers = (a.source / 'helpers.c').read_text()
pm = (a.source / 'pm_helpers.c').read_text()
assert 'module_param(a9_stock_hvenc, bool, 0444);' in helpers
assert 'qcom,a9-stock-hvenc' in helpers
assert '#include <linux/arm-smmu-qcom-nonpixel.h>' in helpers
assert '#ifndef __GENKSYMS__\n#include <linux/iommu.h>\n#endif' in helpers
assert 'if (a9_stock_hvenc_active(core))' in pm
assert 'freq = max(freq, 384000000UL);' in pm
assert 'if (max_freq < 384000000UL)' in pm

c = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
typedef uint32_t u32;
typedef uint64_t u64;
typedef uintptr_t phys_addr_t;
typedef uintptr_t dma_addr_t;
#define PAGE_SIZE 4096UL
#define PAGE_SHIFT 12
#define U32_MAX UINT32_MAX
#define ALIGN(v,a) (((v)+(a)-1)&~((a)-1))
#define max_t(t,a,b) ((t)(a)>(t)(b)?(t)(a):(t)(b))
#define BIT_ULL(v) (1ULL<<(v))
#define GFP_KERNEL 1
#define __GFP_ZERO 2
#define DMA_BIDIRECTIONAL 0
#define IOMMU_READ 1
#define IOMMU_WRITE 2
#define HFI_VERSION_4XX 4
#define HFI_BUFFER_INTERNAL_PERSIST 4
#define HFI_BUFFER_INTERNAL_PERSIST_1 5
#define HFI_BUFFER_INTERNAL_SCRATCH(v) 6
#define HFI_BUFFER_INTERNAL_SCRATCH_1(v) 7
#define HFI_BUFFER_INTERNAL_SCRATCH_2(v) 8
#define VIDC_SESSION_TYPE_ENC 1
#define QCOM_SCM_VMID_HLOS 3
#define QCOM_SCM_VMID_CP_NON_PIXEL 11
#define QCOM_SCM_PERM_RW 6
#define QCOM_SCM_PERM_RWX 7
#define THIS_MODULE NULL
#define IS_V4(c) ((c)->v4)
#define IS_AR50_LITE(c) ((c)->lite)
#define module_param(...)
#define MODULE_PARM_DESC(...)
#define DEFINE_MUTEX(n) int n
#define might_sleep() ((void)0)
#define dev_err(...) (++errors)
#define dev_info(...) (++logs)
#define ERR_PTR(v) ((void *)(intptr_t)(v))
#define PTR_ERR(v) ((int)(intptr_t)(v))
#define IS_ERR(v) ((uintptr_t)(v) >= (uintptr_t)-4095)
struct list_head {struct list_head *next,*prev;};
#define LIST_HEAD(n) struct list_head n={&n,&n}
#define INIT_LIST_HEAD(h) ((h)->next=(h)->prev=(h))
#define list_empty(h) ((h)->next==(h))
static void list_add_tail(struct list_head *n,struct list_head *h)
{n->prev=h->prev;n->next=h;h->prev->next=n;h->prev=n;}
static void list_del(struct list_head *n){n->prev->next=n->next;n->next->prev=n->prev;}
#define container_of(p,t,m) ((t *)((char *)(p)-offsetof(t,m)))
#define list_for_each_entry(p,h,m) for(p=container_of((h)->next,__typeof__(*p),m);&p->m!=(h);p=container_of(p->m.next,__typeof__(*p),m))
#define list_for_each_entry_safe(p,n,h,m) for(p=container_of((h)->next,__typeof__(*p),m),n=container_of(p->m.next,__typeof__(*p),m);&p->m!=(h);p=n,n=container_of(n->m.next,__typeof__(*n),m))
struct device_node {bool compatible,optin;unsigned vmid,refs;};
struct device {struct device_node *of_node;void *driver;unsigned refs;};
struct platform_device {struct device dev;};
struct venus_core {struct device *dev;bool v4,lite;struct {unsigned major,minor,rev;}venus_ver;};
struct venus_inst {struct venus_core *core;unsigned session_type,width,height,opb_buftype;struct list_head internalbufs;};
struct intbuf {struct list_head list;u32 type;size_t size;void *va;dma_addr_t da;unsigned long attrs;struct a9_stock_buffer *stock;};
struct iommu_group {unsigned refs;bool claimed;};
struct iommu_domain {bool attached;};
struct gen_pool {unsigned long next;unsigned allocations;};
struct qcom_scm_vmperm {unsigned vmid,perm;};
static struct device_node rootnode,auxnode;
static struct platform_device client;
static struct iommu_group group;
static struct device dev;
static struct venus_core core;
static struct venus_inst inst;
static unsigned errors,logs,pins,assigns,maps,unmaps,reclaims,frees,poolfrees;
static unsigned ownership,groupsize,step;
static bool existing,child_present,ready,short_unmap;
static int setup_fail,assign_fail,map_fail,reclaim_fail,cache_fail,pages_fail;
static char events[256];
static void event(char ch){events[step++]=ch;events[step]=0;}
static void mutex_lock(int *m){assert(!*m);*m=1;}
static void mutex_unlock(int *m){assert(*m);*m=0;}
static void *kzalloc(size_t n,int f){(void)f;return calloc(1,n);}
static void kfree(void *p){free(p);}
static void __module_get(void *m){(void)m;pins++;}
static void module_put(void *m){(void)m;assert(pins);pins--;}
static struct device *get_device(struct device *d){d->refs++;return d;}
static void put_device(struct device *d){assert(d->refs);d->refs--;}
static struct device_node *first_child(struct device_node *p)
{assert(p==&rootnode);if(!child_present)return NULL;auxnode.refs++;return &auxnode;}
static struct device_node *next_child(struct device_node *p){assert(p->refs);p->refs--;return NULL;}
#define for_each_available_child_of_node(p,n) for(n=first_child(p);n;n=next_child(n))
static bool of_device_is_compatible(struct device_node *n,const char *s)
{assert(!strcmp(s,"qcom,sm6115-venus")||!strcmp(s,"qcom,sm6115-venus-nonpixel"));return n->compatible;}
static bool of_property_read_bool(struct device_node *n,const char *s)
{assert(!strcmp(s,"qcom,a9-stock-hvenc"));return n->optin;}
static int of_property_read_u32(struct device_node *n,const char *s,u32 *v)
{assert(!strcmp(s,"qcom,secure-vmid"));*v=n->vmid;return 0;}
static void of_node_put(struct device_node *n){if(n){assert(n->refs);n->refs--;}}
static struct platform_device *of_find_device_by_node(struct device_node *n)
{assert(n==&auxnode);if(!existing)return NULL;get_device(&client.dev);return &client;}
static struct platform_device *of_platform_device_create(struct device_node *n,void *s,struct device *d)
{assert(n==&auxnode&&!s&&d==&dev);client.dev.of_node=n;client.dev.refs=1;return &client;}
static void platform_device_unregister(struct platform_device *p){assert(p==&client);put_device(&p->dev);}
static int of_dma_configure(struct device *d,struct device_node *n,bool force)
{assert(d==&client.dev&&n==&auxnode&&force);return setup_fail==1?-EIO:0;}
static struct iommu_group *iommu_group_get(struct device *d)
{assert(d==&client.dev);if(setup_fail==2)return NULL;group.refs++;return &group;}
static int iommu_group_for_each_dev(struct iommu_group *g,void *data,int(*fn)(struct device*,void*))
{assert(g==&group);for(unsigned i=0;i<groupsize;i++)fn(&client.dev,data);return 0;}
static int iommu_group_claim_dma_owner(struct iommu_group *g,void *owner)
{assert(g==&group&&owner&&!g->claimed);if(setup_fail==3)return -EBUSY;g->claimed=true;return 0;}
static void iommu_group_release_dma_owner(struct iommu_group *g){assert(g->claimed);g->claimed=false;}
static void iommu_group_put(struct iommu_group *g){assert(g->refs);g->refs--;}
static struct iommu_domain *iommu_paging_domain_alloc(struct device *d)
{assert(d==&client.dev);return setup_fail==4?ERR_PTR(-ENOMEM):calloc(1,sizeof(struct iommu_domain));}
static int iommu_attach_device(struct iommu_domain *d,struct device *v)
{assert(v==&client.dev&&group.claimed);if(setup_fail==5)return -EIO;d->attached=true;return 0;}
static void iommu_detach_device(struct iommu_domain *d,struct device *v)
{assert(v==&client.dev&&d->attached);d->attached=false;}
static void iommu_domain_free(struct iommu_domain *d){assert(!d->attached);free(d);}
static bool qcom_smmu_nonpixel_domain_ready(struct iommu_domain *d){assert(d->attached);return ready;}
static struct gen_pool *gen_pool_create(int shift,int nid)
{assert(shift==12&&nid==-1);return calloc(1,sizeof(struct gen_pool));}
static int gen_pool_add(struct gen_pool *p,unsigned long start,size_t size,int nid)
{assert(start==0x01000000&&size==0x24800000&&nid==-1);p->next=start;return 0;}
static unsigned long gen_pool_alloc(struct gen_pool *p,size_t n)
{unsigned long r=p->next;p->next+=n;p->allocations++;return r;}
static void gen_pool_free(struct gen_pool *p,unsigned long a,size_t n)
{assert(a>=0x01000000&&a+n<=0x25800000&&p->allocations);p->allocations--;poolfrees++;}
static void gen_pool_destroy(struct gen_pool *p){assert(!p->allocations);free(p);}
static void *alloc_pages_exact(size_t n,int flags)
{assert(n==20480&&(flags&__GFP_ZERO));return pages_fail?NULL:calloc(1,n);}
static void free_pages_exact(void *p,size_t n)
{assert(n==20480&&ownership==3);frees++;event('F');free(p);}
#define virt_to_phys(p) ((phys_addr_t)(p))
static dma_addr_t dma_map_single(struct device *d,void *p,size_t n,int dir)
{assert(d==&dev&&p&&n==20480&&dir==0&&ownership==3);event('C');return cache_fail?0:(dma_addr_t)p;}
static bool dma_mapping_error(struct device *d,dma_addr_t a){assert(d==&dev);return !a;}
static void dma_unmap_single(struct device *d,dma_addr_t a,size_t n,int dir)
{assert(d==&dev&&a&&n==20480&&dir==0);event('c');}
static int qcom_scm_assign_mem(phys_addr_t p,size_t n,u64 *src,const struct qcom_scm_vmperm *dst,unsigned count)
{assert(p&&n==20480&&count==1);if(dst->vmid==11){assert(ownership==3&&*src==BIT_ULL(3)&&dst->perm==6);assigns++;event('A');if(assign_fail)return -EIO;ownership=11;*src=BIT_ULL(11);}else{assert(dst->vmid==3&&*src==BIT_ULL(11)&&ownership==11&&dst->perm==7);reclaims++;event('R');if(reclaim_fail)return -EIO;ownership=3;*src=BIT_ULL(3);}return 0;}
static int iommu_map(struct iommu_domain *d,unsigned long a,phys_addr_t p,size_t n,int prot,int gfp)
{assert(d->attached&&ready&&ownership==11&&p&&n==20480&&a>=0x01000000&&a+n<=0x25800000&&prot==3&&gfp==1);maps++;event('M');return map_fail?-EIO:0;}
static size_t iommu_unmap(struct iommu_domain *d,unsigned long a,size_t n)
{assert(d->attached&&a&&n==20480&&ownership==11);unmaps++;event('U');return short_unmap?n-4096:n;}
static void memzero_explicit(void *p,size_t n){assert(ownership==3);event('Z');memset(p,0,n);}
'''
start = helpers.index('/* A9_STOCK_HVENC_BEGIN')
end = helpers.index('/* A9_STOCK_HVENC_END */', start)
c += helpers[start:end] + '\n'
c += r'''
#define kzalloc_obj(v) calloc(1,sizeof(v))
#define DMA_ATTR_WRITE_COMBINE 1
#define DMA_ATTR_NO_KERNEL_MAPPING 2
#define HFI_VERSION_1XX 1
#define HFI_VERSION_6XX 6
#define IS_V6(c) false
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define list_del_init(n) do {list_del(n);INIT_LIST_HEAD(n);} while(0)
struct hfi_buffer_requirements {u32 type,size,count_actual;};
struct hfi_buffer_desc {u32 buffer_size,buffer_type,num_buffers;dma_addr_t device_addr;bool response_required;};
static int req_rc;
static unsigned req_count=1;
static int venus_helper_get_bufreq(struct venus_inst *i,u32 type,struct hfi_buffer_requirements *r)
{(void)i;if(type!=4)return -EINVAL;if(req_rc)return req_rc;*r=(struct hfi_buffer_requirements){.type=type,.size=16392,.count_actual=req_count};return 0;}
static void *dma_alloc_attrs(struct device *d,size_t n,dma_addr_t *a,int gfp,unsigned long attrs)
{(void)d;(void)gfp;(void)attrs;void *p=calloc(1,n);*a=(dma_addr_t)p;return p;}
static void dma_free_attrs(struct device *d,size_t n,void *p,dma_addr_t a,unsigned long attrs)
{(void)d;(void)n;(void)a;(void)attrs;free(p);}
static int hfi_session_set_buffers(struct venus_inst *i,struct hfi_buffer_desc *b)
{(void)i;assert(b->buffer_type==4&&b->buffer_size==20480&&b->num_buffers==1);return 0;}
static int hfi_session_unset_buffers(struct venus_inst *i,struct hfi_buffer_desc *b)
{(void)i;assert(b->response_required);event('H');return 0;}
'''
c += block(helpers, 'static int intbufs_set_buffer(') + '\n'
c += block(helpers, 'static int intbufs_unset_buffers(') + '\n'
# Keep the startup fault injection independent; run the actual full allocation
# loop separately, with the real required/optional table and presence check.
arr_start = helpers.index('static const unsigned int intbuf_types_1xx[]')
arr_end = helpers.index('int venus_helper_intbufs_alloc(', arr_start)
c += helpers[arr_start:arr_end]
c += block(helpers, 'int venus_helper_intbufs_alloc(').replace(
    'int venus_helper_intbufs_alloc(', 'int test_actual_intbufs_alloc(', 1) + '\n'
c += r'''
#define EXPORT_SYMBOL_GPL(...)
#define VIDC_SESSION_TYPE_DEC 2
#define V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE 1
#define V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE 2
#define V4L2_BUF_FLAG_LAST 1
#define HFI_BUFFER_INPUT 1
#define HFI_BUFFER_OUTPUT 2
#define HFI_BUFFERFLAG_EOS 1
#define NSEC_PER_USEC 1000
#define do_div(v,b) ((v)/=(b))
struct vb2_buffer {unsigned type,index;u64 timestamp;struct {unsigned data_offset;}planes[1];};
struct vb2_v4l2_buffer {struct vb2_buffer vb2_buf;unsigned flags;};
struct venus_buffer {struct vb2_v4l2_buffer vb;size_t size;dma_addr_t dma_addr;};
#define to_venus_buffer(v) container_of(v,struct venus_buffer,vb)
struct hfi_frame_data {size_t alloc_len,filled_len;dma_addr_t device_addr;u64 timestamp;unsigned flags,clnt_data,buffer_type,offset;};
static int scale_rc;
static unsigned loads,starts,sends,unregisters,intbuf_frees;
static unsigned vb2_get_plane_payload(struct vb2_buffer *b,unsigned p){(void)b;(void)p;return 16;}
static void put_ts_metadata(struct venus_inst *i,struct vb2_v4l2_buffer *v){(void)i;(void)v;}
static int venus_pm_load_scale(struct venus_inst *i){(void)i;return scale_rc;}
static int hfi_session_process_buf(struct venus_inst *i,struct hfi_frame_data *f){(void)i;(void)f;sends++;return 0;}
static int venus_helper_intbufs_alloc(struct venus_inst *i){(void)i;return 0;}
static int session_register_bufs(struct venus_inst *i){(void)i;return 0;}
static int hfi_session_load_res(struct venus_inst *i){(void)i;loads++;return 0;}
static int hfi_session_start(struct venus_inst *i){(void)i;starts++;return 0;}
static void hfi_session_unload_res(struct venus_inst *i){(void)i;}
static void venus_helper_unregister_bufs(struct venus_inst *i){(void)i;unregisters++;}
static void venus_helper_intbufs_free(struct venus_inst *i){(void)i;intbuf_frees++;}
'''
c += block(helpers, 'static int\nsession_process_buf(') + '\n'
c += block(helpers, 'int venus_helper_vb2_start_streaming(') + '\n'
c += r'''
static void reset(void)
{
    /* Each fault case is a fresh inert boot; quarantines are never reclaimed. */
    INIT_LIST_HEAD(&a9_stock_contexts);INIT_LIST_HEAD(&a9_stock_quarantined);
    memset(&rootnode,0,sizeof(rootnode));memset(&auxnode,0,sizeof(auxnode));
    memset(&client,0,sizeof(client));memset(&group,0,sizeof(group));
    rootnode.compatible=auxnode.compatible=true;auxnode.vmid=11;auxnode.refs=1;
    dev=(struct device){.of_node=&rootnode,.refs=1};
    client.dev=(struct device){.of_node=&auxnode,.refs=1};
    core=(struct venus_core){.dev=&dev,.v4=true,.lite=true,.venus_ver={6,0,39}};
    inst=(struct venus_inst){.core=&core,.session_type=1,.width=320,.height=240};
    INIT_LIST_HEAD(&inst.internalbufs);a9_stock_hvenc=true;
    errors=logs=pins=assigns=maps=unmaps=reclaims=frees=poolfrees=step=0;events[0]=0;
    ownership=3;groupsize=1;existing=child_present=ready=true;short_unmap=false;
    setup_fail=assign_fail=map_fail=reclaim_fail=cache_fail=pages_fail=0;
}
static struct intbuf allocbuf(void)
{struct intbuf b={.type=4,.size=20480};assert(!a9_stock_persist_alloc(&inst,&b));assert(b.stock&&b.da==b.stock->iova);b.stock->published=true;return b;}
static void releasebuf(struct intbuf *b,int unregister_rc)
{event('H');assert(a9_stock_persist_release(b->stock,unregister_rc)==(unregister_rc?unregister_rc:0));}
int main(void)
{
    size_t size;
    reset();a9_stock_hvenc=false;assert(!a9_stock_supported(&inst));
    assert(!a9_stock_buffer_size(&inst,6,1175296,&size)&&size==1175296);
    rootnode.optin=true;assert(a9_stock_supported(&inst));
    assert(!a9_stock_buffer_size(&inst,6,1175296,&size)&&size==1175552);
    assert(!a9_stock_buffer_size(&inst,7,366640,&size)&&size==385024);
    assert(!a9_stock_buffer_size(&inst,8,147712,&size)&&size==299008);
    assert(!a9_stock_buffer_size(&inst,4,16392,&size)&&size==20480);
    inst.width=640;assert(!a9_stock_buffer_size(&inst,7,366640,&size)&&size==368640);
    assert(a9_stock_buffer_size(&inst,4,U32_MAX,&size)==-EOVERFLOW);
    inst.session_type=2;assert(!a9_stock_supported(&inst));inst.session_type=1;
    core.v4=false;assert(!a9_stock_supported(&inst));core.v4=true;
    core.lite=false;assert(!a9_stock_supported(&inst));core.lite=true;
    core.venus_ver.rev=40;assert(!a9_stock_supported(&inst));core.venus_ver.rev=39;
    rootnode.compatible=false;assert(!a9_stock_supported(&inst));
    puts("1 scope/default/module-or-DT/size floors/overflow PASS");
    reset();assert(!a9_stock_hvenc_active(&core));struct intbuf b=allocbuf();
    assert(a9_stock_hvenc_active(&core)&&b.da==0x257fb000&&pins==1&&group.claimed);
    assert(!strcmp(events,"CcAM"));releasebuf(&b,0);
    assert(!strcmp(events,"CcAMHURZF")&&ownership==3&&!pins&&!group.claimed&&!group.refs&&dev.refs==1&&client.dev.refs==1&&auxnode.refs==1);
    reset();existing=false;b=allocbuf();releasebuf(&b,0);assert(!client.dev.refs&&!pins);
    puts("2 real allocation/context/cache/assign/map/unregister/unmap/reclaim/free order PASS");
    for(unsigned test=0;test<10;test++) {
        reset();struct intbuf x={.size=20480};
        if(test<5)setup_fail=test+1;
        if(test==5)ready=false;if(test==6)groupsize=2;if(test==7)auxnode.vmid=9;
        if(test==8)child_present=false;if(test==9)client.dev.driver=&client;
        assert(a9_stock_persist_alloc(&inst,&x)<0);
        assert(!assigns&&!maps&&!pins&&!group.claimed&&!group.refs&&dev.refs==1&&auxnode.refs==1);
    }
    reset();pages_fail=1;struct intbuf x={.size=20480};assert(a9_stock_persist_alloc(&inst,&x)<0&&!assigns&&!pins);
    reset();cache_fail=1;x=(struct intbuf){.size=20480};assert(a9_stock_persist_alloc(&inst,&x)<0&&!assigns&&frees==1&&!pins);
    puts("3 no-node/wrong-VMID/group/backend/API/cache failures before ownership transfer PASS");
    for(unsigned test=0;test<3;test++) {
        reset();x=(struct intbuf){.size=20480};
        if(test==0)assign_fail=1;if(test==1)map_fail=1;
        if(test<2)assert(a9_stock_persist_alloc(&inst,&x)<0);
        else {x=allocbuf();assert(a9_stock_persist_release(x.stock,-EIO)==-EIO);}
        assert(!list_empty(&a9_stock_quarantined)&&pins==1&&group.claimed&&!reclaims&&!frees&&!poolfrees);
        assert(a9_stock_hvenc_active(&core));struct intbuf y={.size=20480};
        assert(a9_stock_persist_alloc(&inst,&y)==-EIO&&assigns==1);
    }
    puts("4 assign/map/registration failures quarantine pages/domain/IOVA/pins and reject reuse PASS");
    for(unsigned test=0;test<3;test++) {
        reset();b=allocbuf();if(test==1)short_unmap=true;if(test==2)reclaim_fail=1;
        assert(a9_stock_persist_release(b.stock,test==0?-ETIMEDOUT:0)<0);
        assert(!list_empty(&a9_stock_quarantined)&&pins==1&&group.claimed&&!frees&&!poolfrees);
        assert(unmaps==(test!=0));assert(reclaims==(test==2));
    }
    puts("5 unregister/partial-unmap/reclaim failure quarantine with no premature HLOS free PASS");
    reset();scale_rc=-ERANGE;loads=starts=sends=unregisters=intbuf_frees=0;
    assert(venus_helper_vb2_start_streaming(&inst)==-ERANGE);
    assert(!loads&&!starts&&unregisters==1&&intbuf_frees==1);
    struct venus_buffer vb={.vb.vb2_buf.type=V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE};
    assert(session_process_buf(&inst,&vb.vb)==-ERANGE&&!sends);
    scale_rc=0;assert(!venus_helper_vb2_start_streaming(&inst)&&loads==1&&starts==1);
    assert(!session_process_buf(&inst,&vb.vb)&&sends==1);
    a9_stock_hvenc=false;scale_rc=-ERANGE;
    assert(!venus_helper_vb2_start_streaming(&inst)&&loads==2&&starts==2);
    assert(!session_process_buf(&inst,&vb.vb)&&sends==2);
    puts("6 actual startup/input functions stop on selected clock errors before LOAD/START/ETB; legacy unchanged PASS");
    reset();req_rc=0;req_count=1;
    assert(!test_actual_intbufs_alloc(&inst)); /* all optional types absent */
    assert(!list_empty(&inst.internalbufs)&&assigns==1&&maps==1);
    assert(!intbufs_unset_buffers(&inst)&&list_empty(&inst.internalbufs)&&frees==1&&!pins);
    reset();req_rc=-EINVAL;assert(test_actual_intbufs_alloc(&inst)==-EINVAL&&!assigns);
    reset();req_rc=-ETIMEDOUT;assert(test_actual_intbufs_alloc(&inst)==-ETIMEDOUT&&!assigns);
    reset();req_rc=0;req_count=0;assert(test_actual_intbufs_alloc(&inst)==-ENOBUFS&&!assigns);
    reset();a9_stock_hvenc=false;req_rc=-EINVAL;req_count=1;
    assert(!test_actual_intbufs_alloc(&inst)&&!assigns);
    puts("7 actual allocation loop skips absent optional PERSIST_1/scratch, requires PERSIST, rejects empty protected list PASS");
}
'''
with tempfile.TemporaryDirectory(prefix='a9-stock-buffers-') as tmp:
    src = Path(tmp) / 'test.c'
    exe = Path(tmp) / 'test'
    src.write_text(c)
    subprocess.run([os.environ.get('CC', 'cc'), '-std=gnu11', '-Wall', '-Wextra',
                    '-Werror', '-Wno-unused-parameter', '-Wno-misleading-indentation',
                    str(src), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
