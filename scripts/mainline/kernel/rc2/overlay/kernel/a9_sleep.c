// SPDX-License-Identifier: GPL-2.0-only
/* A9 diagnostic-only telemetry. No MMIO writes, resets, or debugfs dependency. */
#include <linux/init.h>
#include <linux/cpu.h>
#include <linux/device.h>
#include <linux/kernel.h>
#include <linux/kobject.h>
#include <linux/sysfs.h>
#include <linux/slab.h>
#include <linux/vmalloc.h>
#include <linux/fs.h>
#include <linux/io.h>
#include <linux/interrupt.h>
#include <linux/irq.h>
#include <linux/pm_domain.h>
#include <linux/suspend.h>
#include <linux/soc/qcom/smd-rpm.h>
#include <linux/unaligned.h>
#include <linux/spinlock.h>
#include <linux/soc/qcom/a9-sleep-diag.h>
#include <trace/events/irq.h>

#define A9_IRQS 1024
static DEFINE_RAW_SPINLOCK(diag_lock);
static u64 total[A9_EVENT_COUNT], cycle_counts[A9_EVENT_COUNT], last[A9_EVENT_COUNT];
static const char * const event_names[] = {
 "mpm_attempt", "context_rejected", "deadline_read", "deadline_finite",
 "rpm_unready", "writer_busy", "prior_ack_timeout", "rpm_already_owned",
 "ack_unready", "ack_pending", "ack_rx_pending", "ack_state_error", "ack_affinity",
 "wake_affinity", "status_readback", "mailbox", "publish_context",
 "cci_published", "mpm_success", "mpm_resumed", "sleepstate_probed",
 "sleepstate_prepare", "sleepstate_resume", "sleepstate_error",
 "s2idle_enter", "s2idle_cpu_pm_reject", "context_runtime", "context_irqs_on", "context_not_frozen", "mpm_state_missing", "mpm_pd_visit", "mpm_pd_not_on", "mpm_pd_always_on", "mpm_pd_devices_busy", "mpm_pd_child_on", "mpm_pd_child_shallow", "mpm_pd_governor_reject", "mpm_pd_allowed"
};
static u64 cycle_id, cycles_finished;
static bool collecting;
static int observed_irq = -1;
static u64 irq_overflow;
struct irq_row { u64 count, wakeups; char name[40]; };
static struct irq_row irqs[A9_IRQS];
static struct generic_pm_domain *domains[3];
/* State x [all,s2idle] x [0,-1..-9,other negative,positive]. */
static u64 psci_returns[2][2][12], psci_raw[2][12];
static const char * const pd_names[] = { "cluster0", "cluster1", "mpm" };
static void __iomem *stats, *masters;
static u32 stats_offset;
static int stats_error, masters_error;


/* Only the registered MPM domain contributes generic-domain gate counters. */
void a9_sleep_mpm_pd_event(struct generic_pm_domain *pd, enum a9_sleep_event event)
{
 if (pd == READ_ONCE(domains[2]))
  a9_sleep_event(event);
}

#define A9_VOTE_ROWS 256
struct a9_vote { u32 type, id, key, value; u64 updates; };
struct a9_vote_bank {
 const char *name;
 struct a9_vote votes[A9_VOTE_ROWS];
 unsigned int rows;
 u64 messages, errors, malformed, overflow, wide;
};
static struct a9_vote_bank vote_banks[2] = {
 [QCOM_SMD_RPM_ACTIVE_STATE] = { .name = "active" },
 [QCOM_SMD_RPM_SLEEP_STATE] = { .name = "sleep" },
};
/* Numeric RPM KVPs only: no payload strings or unsolicited resource reads. */
void a9_sleep_rpm_vote(int state, u32 type, u32 id, const void *buf, size_t count, int ret)
{
 struct a9_vote_bank *bank;
 const u8 *p = buf;
 unsigned long flags;
 size_t offset = 0;
 unsigned int i;
 if (state != QCOM_SMD_RPM_SLEEP_STATE &&
     state != QCOM_SMD_RPM_ACTIVE_STATE)
  return;
 bank = &vote_banks[state];
 raw_spin_lock_irqsave(&diag_lock, flags);
 if (ret) {
  bank->errors++;
  goto out;
 }
 bank->messages++;
 /* Validate the complete frame before recording any value. */
 while (offset < count) {
  u32 size;
  if (count - offset < 8) { bank->malformed++; goto out; }
  size = get_unaligned_le32(p + offset + 4);
  if (!size || size > count - offset - 8 || (size & 3)) {
   bank->malformed++; goto out;
  }
  offset += 8 + size;
 }
 for (offset = 0; offset < count; ) {
  u32 key = get_unaligned_le32(p + offset);
  u32 size = get_unaligned_le32(p + offset + 4);
  u32 value;
  if (size != 4) { bank->wide++; offset += 8 + size; continue; }
  value = get_unaligned_le32(p + offset + 8);
  for (i = 0; i < bank->rows; i++)
   if (bank->votes[i].type == type && bank->votes[i].id == id && bank->votes[i].key == key)
    break;
  if (i == A9_VOTE_ROWS) { bank->overflow++; offset += 12; continue; }
  if (i == bank->rows) {
   bank->votes[i].type = type; bank->votes[i].id = id; bank->votes[i].key = key;
   bank->rows++;
  }
  bank->votes[i].value = value; bank->votes[i].updates++;
  offset += 12;
 }
out:
 raw_spin_unlock_irqrestore(&diag_lock, flags);
}
/* R161: non-zero sleep-set bus rows acknowledged so far (rows to replay as 0). */
unsigned int a9_sleep_rpm_bus0_rows(struct a9_bus0_row *out, unsigned int max)
{
 const struct a9_vote_bank *bank = &vote_banks[QCOM_SMD_RPM_SLEEP_STATE];
 unsigned long flags;
 unsigned int i, n = 0;
 raw_spin_lock_irqsave(&diag_lock, flags);
 for (i = 0; i < bank->rows && n < max; i++) {
  const struct a9_vote *v = &bank->votes[i];
  if (a9_bus0_class(v->type, v->key) && v->value) {
   out[n].type = v->type; out[n].id = v->id;
   out[n].key = v->key; out[n].value = v->value; n++;
  }
 }
 raw_spin_unlock_irqrestore(&diag_lock, flags);
 return n;
}
/* R162: acknowledged sleep-set level rows selected by @sel (to be replayed at the mode's level). */
unsigned int a9_sleep_rpm_corner_rows(struct a9_bus0_row *out, unsigned int max, unsigned int sel)
{
 const struct a9_vote_bank *bank = &vote_banks[QCOM_SMD_RPM_SLEEP_STATE];
 unsigned long flags;
 unsigned int i, n = 0;
 raw_spin_lock_irqsave(&diag_lock, flags);
 for (i = 0; i < bank->rows && n < max; i++) {
  const struct a9_vote *v = &bank->votes[i];
  if (a9_corner_class(v->type, v->key, sel)) {
   out[n].type = v->type; out[n].id = v->id;
   out[n].key = v->key; out[n].value = v->value; n++;
  }
 }
 raw_spin_unlock_irqrestore(&diag_lock, flags);
 return n;
}
/* R161: compact sleep-set bus summary, no allocation (suspend path). */
void a9_sleep_rpm_bus0_summary(struct a9_bus0_sum *sum)
{
 const struct a9_vote_bank *bank = &vote_banks[QCOM_SMD_RPM_SLEEP_STATE];
 unsigned long flags;
 unsigned int i, c;
 memset(sum, 0, sizeof(*sum));
 sum->bimc = sum->cnoc = sum->snoc = sum->mmnrt = -1;
 raw_spin_lock_irqsave(&diag_lock, flags);
 for (i = 0; i < bank->rows; i++) {
  const struct a9_vote *v = &bank->votes[i];
  c = a9_bus0_class(v->type, v->key);
  if (c == A9_BUS0_CLK) { sum->clk_rows++; sum->clk_nz += !!v->value; }
  else if (c == A9_BUS0_ICC) { sum->icc_rows++; sum->icc_nz += !!v->value; }
  else continue;
  if (v->type == QCOM_SMD_RPM_MEM_CLK && v->id == 0) sum->bimc = v->value;
  else if (v->type == QCOM_SMD_RPM_BUS_CLK && v->id == 1) sum->cnoc = v->value;
  else if (v->type == QCOM_SMD_RPM_BUS_CLK && v->id == 2) sum->snoc = v->value;
  else if (v->type == QCOM_SMD_RPM_MMAXI_CLK && v->id == 0) sum->mmnrt = v->value;
 }
 raw_spin_unlock_irqrestore(&diag_lock, flags);
}
static ssize_t rpm_votes_read(struct file *f, struct kobject *k,
 const struct bin_attribute *a, char *buf, loff_t pos, size_t count)
{
 const struct a9_vote_bank *bank = a->private;
 struct a9_vote *copy;
 char *text;
 unsigned long flags;
 unsigned int rows, i;
 u64 messages, errors, malformed, overflow, wide;
 size_t n = 0;
 ssize_t ret;
 copy = kvmalloc(sizeof(bank->votes), GFP_KERNEL);
 text = kvmalloc(32768, GFP_KERNEL);
 if (!copy || !text) { ret = -ENOMEM; goto out; }
 raw_spin_lock_irqsave(&diag_lock, flags);
 memcpy(copy, bank->votes, sizeof(bank->votes)); rows = bank->rows;
 messages = bank->messages; errors = bank->errors; malformed = bank->malformed;
 overflow = bank->overflow; wide = bank->wide;
 raw_spin_unlock_irqrestore(&diag_lock, flags);
 n += scnprintf(text + n, 32768 - n,
  "acknowledged_APSS_%s_set_only rows=%u capacity=%u messages=%llu errors=%llu malformed=%llu overflow=%llu skipped_non_u32=%llu\n"
  "no_row_means_unobserved_not_zero; latest_success_not_RPM_aggregate_or_boot_firmware_votes\n"
  "type id key value updates\n", bank->name, rows, A9_VOTE_ROWS, messages, errors, malformed, overflow, wide);
 for (i = 0; i < rows; i++)
  n += scnprintf(text + n, 32768 - n, "0x%08x %u 0x%08x %u %llu\n",
   copy[i].type, copy[i].id, copy[i].key, copy[i].value, copy[i].updates);
 ret = memory_read_from_buffer(buf, count, &pos, text, n);
out:
 kvfree(copy); kvfree(text); return ret;
}
static struct bin_attribute rpm_votes_attr = {
 .attr = { .name = "rpm_votes", .mode = 0444 }, .read = rpm_votes_read,
 .private = &vote_banks[QCOM_SMD_RPM_SLEEP_STATE]
};

static struct bin_attribute rpm_active_votes_attr = {
 .attr = { .name = "rpm_active_votes", .mode = 0444 }, .read = rpm_votes_read,
 .private = &vote_banks[QCOM_SMD_RPM_ACTIVE_STATE]
};

void a9_sleep_event(enum a9_sleep_event event)
{
 unsigned long flags;
 if (event >= A9_EVENT_COUNT) return;
 raw_spin_lock_irqsave(&diag_lock, flags);
 total[event]++;
 if (collecting) cycle_counts[event]++;
 raw_spin_unlock_irqrestore(&diag_lock, flags);
}
void a9_sleep_psci(u32 state, int ret, bool s2idle)
{
 unsigned long flags;
 unsigned int index, bucket;
 if (state != 0x42000343 && state != 0x41000043) return;
 index = state == 0x42000343;
 bucket = ret == 0 ? 0 : ret > 0 ? 11 : ret >= -9 ? -ret : 10;
 raw_spin_lock_irqsave(&diag_lock, flags);
 psci_returns[index][0][bucket]++;
 if (s2idle) psci_returns[index][1][bucket]++;
 raw_spin_unlock_irqrestore(&diag_lock, flags);
}
void a9_sleep_psci_raw(u32 state, int ret)
{
 unsigned long flags;unsigned int i,b;
 if(state!=0x41000043&&state!=0x42000343)return;
 i=state==0x42000343;b=ret==0?0:ret>0?11:ret>=-9?-ret:10;
 raw_spin_lock_irqsave(&diag_lock,flags);psci_raw[i][b]++;raw_spin_unlock_irqrestore(&diag_lock,flags);
}
void a9_sleep_irq_wakeup(unsigned int irq, const char *name)
{
 unsigned long flags;
 raw_spin_lock_irqsave(&diag_lock,flags);
 if(collecting){
  if(irq<A9_IRQS){irqs[irq].wakeups++;strscpy(irqs[irq].name,name,sizeof(irqs[irq].name));}
  else irq_overflow++;
 }
 raw_spin_unlock_irqrestore(&diag_lock,flags);
}
void a9_sleep_pd_add(unsigned int id, struct generic_pm_domain *pd)
{
 unsigned long flags;
 if (id >= 3) return;
 raw_spin_lock_irqsave(&diag_lock, flags); domains[id] = pd;
 raw_spin_unlock_irqrestore(&diag_lock, flags);
}
void a9_sleep_pd_del(struct generic_pm_domain *pd)
{
 unsigned long flags; int i;
 raw_spin_lock_irqsave(&diag_lock, flags);
 for (i = 0; i < 3; i++) if (domains[i] == pd) domains[i] = NULL;
 raw_spin_unlock_irqrestore(&diag_lock, flags);
}
static void irq_entry(void *unused, int irq, struct irqaction *action)
{
 unsigned long flags;
 if (!READ_ONCE(collecting) || READ_ONCE(s2idle_state) != S2IDLE_STATE_ENTER) return;
 raw_spin_lock_irqsave(&diag_lock, flags);
 if (irq >= 0 && irq < A9_IRQS) {
  irqs[irq].count++;
  strscpy(irqs[irq].name, action->name ?: "unnamed", sizeof(irqs[irq].name));
  if (observed_irq < 0) observed_irq = irq;
 } else irq_overflow++;
 raw_spin_unlock_irqrestore(&diag_lock, flags);
}
static int diag_pm(struct notifier_block *nb, unsigned long event, void *unused)
{
 unsigned long flags;
 raw_spin_lock_irqsave(&diag_lock, flags);
 if (event == PM_SUSPEND_PREPARE) {
  cycle_id++; memset(cycle_counts, 0, sizeof(cycle_counts)); observed_irq = -1; collecting = true;
 } else if (event == PM_POST_SUSPEND) {
  collecting = false; memcpy(last, cycle_counts, sizeof(last)); cycles_finished++;
 }
 raw_spin_unlock_irqrestore(&diag_lock, flags);
 return NOTIFY_DONE;
}
static struct notifier_block diag_nb = { .notifier_call = diag_pm, .priority = INT_MAX };
static ssize_t cycles_show(struct kobject *k, struct kobj_attribute *a, char *buf)
{
 unsigned long flags; u64 id, done, overflow; int irq; bool active;
 raw_spin_lock_irqsave(&diag_lock, flags);
 id=cycle_id; done=cycles_finished; irq=observed_irq; active=collecting; overflow=irq_overflow;
 raw_spin_unlock_irqrestore(&diag_lock, flags);
 return sysfs_emit(buf,"cycles_started=%llu cycles_finished=%llu active=%u first_observed_irq=%d confirmed_pm_wakeup_irq=%u irq_overflow=%llu\nirq_counts_are_handler_entries_while_s2idle_ENTER_not_unique_physical_edges\n",id,done,active,irq,pm_wakeup_irq(),overflow);
}
static ssize_t mpm_show(struct kobject *k, struct kobj_attribute *a, char *buf)
{
 u64 t[A9_EVENT_COUNT],c[A9_EVENT_COUNT],l[A9_EVENT_COUNT]; unsigned long flags; int i,n=0;
 raw_spin_lock_irqsave(&diag_lock, flags); memcpy(t,total,sizeof(t));memcpy(c,cycle_counts,sizeof(c));memcpy(l,last,sizeof(l)); raw_spin_unlock_irqrestore(&diag_lock, flags);
 n+=sysfs_emit_at(buf,n,"event total current_cycle last_finished_cycle\n");
 for(i=0;i<A9_EVENT_COUNT;i++)n+=sysfs_emit_at(buf,n,"%s %llu %llu %llu\n",event_names[i],t[i],c[i],l[i]);
 return n;
}
static ssize_t psci_show(struct kobject *k, struct kobj_attribute *a, char *buf)
{
 u64 data[2][2][12],raw[2][12]; unsigned long flags; int i,j,b,n=0;
 raw_spin_lock_irqsave(&diag_lock, flags);memcpy(data,psci_returns,sizeof(data));memcpy(raw,psci_raw,sizeof(raw));raw_spin_unlock_irqrestore(&diag_lock,flags);
 n+=sysfs_emit_at(buf,n,"state scope return count (cpu_suspend result before cpuidle normalization; not raw SMCCC code)\n");
 for(i=0;i<2;i++)for(j=0;j<2;j++)for(b=0;b<12;b++){
  if(b<10)n+=sysfs_emit_at(buf,n,"0x%08x %s %d %llu\n",i?0x42000343:0x41000043,j?"s2idle":"all",-b,data[i][j][b]);
  else n+=sysfs_emit_at(buf,n,"0x%08x %s %s %llu\n",i?0x42000343:0x41000043,j?"s2idle":"all",b==10?"other_negative":"positive",data[i][j][b]);
 }
 n+=sysfs_emit_at(buf,n,"raw_SMCCC_return failures_only_for_context_losing_states_success_resumes_via_trampoline\n");
 for(i=0;i<2;i++)for(b=0;b<12;b++){
  if(b<10)n+=sysfs_emit_at(buf,n,"raw 0x%08x %d %llu\n",i?0x42000343:0x41000043,-b,raw[i][b]);
  else n+=sysfs_emit_at(buf,n,"raw 0x%08x %s %llu\n",i?0x42000343:0x41000043,b==10?"other_negative":"positive",raw[i][b]);
 }
 return n;
}
static ssize_t genpd_show(struct kobject *k, struct kobj_attribute *a, char *buf)
{
 unsigned long flags; unsigned int d,i; int n=0;
 raw_spin_lock_irqsave(&diag_lock,flags);
 for(d=0;d<3;d++){
  struct generic_pm_domain *pd=domains[d];
  if(!pd){n+=sysfs_emit_at(buf,n,"%s unavailable\n",pd_names[d]);continue;}
  n+=sysfs_emit_at(buf,n,"%s snapshot status=%u flags=0x%x devices=%u suspended=%u children_on=%d prepared=%u state_idx=%u stay_on=%u\n",pd_names[d],READ_ONCE(pd->status),READ_ONCE(pd->flags),READ_ONCE(pd->device_count),READ_ONCE(pd->suspended_count),atomic_read(&pd->sd_count),READ_ONCE(pd->prepared_count),READ_ONCE(pd->state_idx),READ_ONCE(pd->stay_on));
  for(i=0;i<pd->state_count;i++){
   struct genpd_power_state *s=&pd->states[i];
   n+=sysfs_emit_at(buf,n,"%s state=%u usage=%llu rejected=%llu s2idle=%llu residency_ns=%llu off_latency_ns=%lld on_latency_ns=%lld\n",pd_names[d],i,READ_ONCE(s->usage),READ_ONCE(s->rejected),READ_ONCE(s->usage_s2idle),s->residency_ns,s->power_off_latency_ns,s->power_on_latency_ns);
  }
 }
 raw_spin_unlock_irqrestore(&diag_lock,flags);return n;
}
/* Stock v2 mode records: 0x30 stride; raw times are 19.2MHz ticks. */
struct mode_stat { u32 type,count; u64 entered,exited,accumulated; u32 votes,reserved[3]; };
struct master_stat { u32 active,shutdowns; u64 shutdown_req,wakeup_ind,bringup_req,bringup_ack; u32 reason,sleep_dur,wake_dur,xo_count; u64 xo_enter,xo_exit,xo_total; } __packed;
static bool stable_copy(void *dest, void __iomem *base, size_t size)
{
 u8 other[80];int i;
 for(i=0;i<3;i++){memcpy_fromio(dest,base,size);rmb();memcpy_fromio(other,base,size);if(!memcmp(dest,other,size))return true;}
 return false;
}
static ssize_t rpm_stats_show(struct kobject *k, struct kobj_attribute *a, char *buf)
{
 int i,n=0;bool aosd=false;
 if(!stats)return sysfs_emit(buf,"unavailable error=%d\n",stats_error);
 n+=sysfs_emit_at(buf,n,"base=0x04600000 offset=0x%x counter_hz=19200000 raw_ticks_not_adjusted vlow_client_history_layout=golden_u64_at_0x20 newest_history_byte=LSB raw_history_not_current_vote_mask\n",stats_offset);
 for(i=0;i<2;i++){
  struct mode_stat s;bool stable=stable_copy(&s,stats+i*0x30,sizeof(s));char name[5];int j;
  for(j=0;j<4;j++){u8 c=s.type>>(8*j);name[j]=(c>=32&&c<=126)?c:'?';}name[4]=0;
  if(!memcmp(name,"aosd",4))aosd=true;
  if(!memcmp(name,"vlow",4))
  n+=sysfs_emit_at(buf,n,"record=%d type=0x%08x name=%s stable=%u count=%u last_entered=%llu last_exited=%llu accumulated=%llu client_votes_raw=0x%x client_history_raw64=0x%016llx\n",i,s.type,name,stable,s.count,s.entered,s.exited,s.accumulated,s.votes,((u64)s.reserved[0]<<32)|s.votes);
  else
  n+=sysfs_emit_at(buf,n,"record=%d type=0x%08x name=%s stable=%u count=%u last_entered=%llu last_exited=%llu accumulated=%llu client_votes_raw=0x%x\n",i,s.type,name,stable,s.count,s.entered,s.exited,s.accumulated,s.votes);
 }
 if(!aosd)n+=sysfs_emit_at(buf,n,"aosd unavailable_if_not_advertised_by_this_RPM_firmware\n");
 return n;
}
static ssize_t rpm_masters_show(struct kobject *k, struct kobj_attribute *a, char *buf)
{
 const char * const names[]={"APSS","MPSS","ADSP","CDSP","TZ"};int i,n=0;
 if(!masters)return sysfs_emit(buf,"unavailable error=%d\n",masters_error);
 n+=sysfs_emit_at(buf,n,"stock_master_v2 base=0x045f0150 stride=0x1000 counter_hz=19200000 raw_ticks transition_fields=latest_duration_ticks_not_counts\n");
 for(i=0;i<5;i++){
  struct master_stat s;bool stable=stable_copy(&s,masters+i*0x1000,sizeof(s));
  n+=sysfs_emit_at(buf,n,"%s stable=%u active_cores=0x%x shutdowns=%u shutdown_req=%llu wakeup_ind=%llu bringup_req=%llu bringup_ack=%llu wakeup_reason=%u sleep_transition=%u wake_transition=%u xo_count=%u xo_enter=%llu xo_exit=%llu xo_accumulated=%llu\n",names[i],stable,s.active,s.shutdowns,s.shutdown_req,s.wakeup_ind,s.bringup_req,s.bringup_ack,s.reason,s.sleep_dur,s.wake_dur,s.xo_count,s.xo_enter,s.xo_exit,s.xo_total);
 }
 n+=sysfs_emit_at(buf,n,"WCNSS unavailable=no_dedicated_stock_master_record\n");return n;
}
static ssize_t wake_irqs_read(struct file *f, struct kobject *k, const struct bin_attribute *a, char *buf, loff_t pos, size_t count)
{
 struct irq_row *copy;char *text;unsigned long flags;size_t n=0;int i;ssize_t ret;
 copy=kvmalloc(sizeof(irqs),GFP_KERNEL);text=kvmalloc(128*1024,GFP_KERNEL);
 if(!copy||!text){ret=-ENOMEM;goto out;}
 raw_spin_lock_irqsave(&diag_lock,flags);memcpy(copy,irqs,sizeof(irqs));raw_spin_unlock_irqrestore(&diag_lock,flags);
 n+=scnprintf(text+n,128*1024-n,"irq s2idle_handler_entries confirmed_wakeup_events name (shared handlers may count separately)\n");
 for(i=0;i<A9_IRQS;i++)if(copy[i].count||copy[i].wakeups)n+=scnprintf(text+n,128*1024-n,"%d %llu %llu %s\n",i,copy[i].count,copy[i].wakeups,copy[i].name);
 ret=memory_read_from_buffer(buf,count,&pos,text,n);
out:kvfree(copy);kvfree(text);return ret;
}
static struct bin_attribute wake_irqs_attr={.attr={.name="wake_irqs",.mode=0444},.read=wake_irqs_read};
static struct kobj_attribute cycles_attr=__ATTR_RO(cycles),mpm_attr=__ATTR_RO(mpm),psci_attr=__ATTR_RO(psci),genpd_attr=__ATTR_RO(genpd),rpm_stats_attr=__ATTR_RO(rpm_stats),rpm_masters_attr=__ATTR_RO(rpm_masters);
static struct attribute *attrs[]={&cycles_attr.attr,&mpm_attr.attr,&psci_attr.attr,&genpd_attr.attr,&rpm_stats_attr.attr,&rpm_masters_attr.attr,NULL};
static const struct attribute_group group={.attrs=attrs};
static int __init a9_sleep_init(void)
{
 struct kobject *k;struct device *cpu_root;void __iomem *offset;int ret;
 static_assert(sizeof(struct mode_stat)==48);static_assert(sizeof(struct master_stat)==80);
 offset=ioremap(0x04690014,4);
 if(offset){stats_offset=readl(offset);iounmap(offset);if(!(stats_offset&3)&&stats_offset<=0xff000)stats=ioremap(0x04600000+stats_offset,0x1000);else stats_error=-ERANGE;}else stats_error=-ENOMEM;
 if(!stats&&!stats_error)stats_error=-ENOMEM;
 masters=ioremap(0x045f0150,0x5000);if(!masters)masters_error=-ENOMEM;
 cpu_root=bus_get_dev_root(&cpu_subsys);if(!cpu_root)return -ENODEV;
 k=kobject_create_and_add("a9_sleep",&cpu_root->kobj);put_device(cpu_root);if(!k)return -ENOMEM;
 ret=sysfs_create_group(k,&group);if(ret)goto fail;
 ret=sysfs_create_bin_file(k,&wake_irqs_attr);if(ret)goto fail;
 ret=sysfs_create_bin_file(k,&rpm_votes_attr);if(ret)goto fail;
 ret=sysfs_create_bin_file(k,&rpm_active_votes_attr);if(ret)goto fail;
 ret=register_pm_notifier(&diag_nb);if(ret)goto fail;
 ret=register_trace_irq_handler_entry(irq_entry,NULL);if(ret){unregister_pm_notifier(&diag_nb);goto fail;}
 /* Files inherit the platform sysfs_devices_system_cpu label, readable by shell. */
 ret=sysfs_create_link(kernel_kobj,k,"a9_sleep");
 if(ret)pr_info("A9 sleep telemetry: use canonical CPU sysfs path\n");
 pr_info("A9 sleep telemetry: read-only sysfs ready\n");return 0;
fail:kobject_put(k);return ret;
}
late_initcall(a9_sleep_init);
