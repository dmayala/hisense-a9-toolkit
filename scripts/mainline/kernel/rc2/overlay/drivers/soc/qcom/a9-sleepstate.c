// SPDX-License-Identifier: GPL-2.0-only
/* A9 stock ADSP sleepstate protocol: awake=BIT(12), suspend=0. */
#include <linux/module.h>
#include <linux/platform_device.h>
#include <linux/of.h>
#include <linux/interrupt.h>
#include <linux/suspend.h>
#include <linux/pm_wakeup.h>
#include <linux/soc/qcom/smem_state.h>
#include <linux/soc/qcom/a9-sleep-diag.h>
struct a9_sleepstate {
 struct qcom_smem_state *state;
 struct wakeup_source *wake;
 struct notifier_block pm;
};
static int sleepstate_pm(struct notifier_block *nb, unsigned long event, void *unused)
{
 struct a9_sleepstate *s=container_of(nb,struct a9_sleepstate,pm);int ret;
 if(event!=PM_SUSPEND_PREPARE&&event!=PM_POST_SUSPEND)return NOTIFY_DONE;
 ret=qcom_smem_state_update_bits(s->state,BIT(12),event==PM_POST_SUSPEND?BIT(12):0);
 a9_sleep_event(event==PM_SUSPEND_PREPARE?A9_SLEEPSTATE_PREPARE:A9_SLEEPSTATE_RESUME);
 if(ret)a9_sleep_event(A9_SLEEPSTATE_ERROR);
 return NOTIFY_DONE;
}
static irqreturn_t sleepstate_irq(int irq, void *data)
{
 struct a9_sleepstate *s=data;
 __pm_wakeup_event(s->wake,200);
 return IRQ_HANDLED;
}
static void sleepstate_cleanup(void *data)
{
 struct a9_sleepstate *s=data;
 unregister_pm_notifier(&s->pm);
 qcom_smem_state_update_bits(s->state,BIT(12),BIT(12));
 wakeup_source_unregister(s->wake);
}
static int sleepstate_probe(struct platform_device *pdev)
{
 struct device *dev=&pdev->dev;struct a9_sleepstate *s;unsigned int bit;int irq,ret;
 s=devm_kzalloc(dev,sizeof(*s),GFP_KERNEL);if(!s)return -ENOMEM;
 s->state=devm_qcom_smem_state_get(dev,NULL,&bit);if(IS_ERR(s->state))return PTR_ERR(s->state);
 ret=qcom_smem_state_update_bits(s->state,BIT(12),BIT(12));if(ret)return ret;
 s->wake=wakeup_source_register(dev,"a9-adsp-sleepstate");if(!s->wake)return -ENOMEM;
 s->pm.notifier_call=sleepstate_pm;
 ret=register_pm_notifier(&s->pm);if(ret){wakeup_source_unregister(s->wake);return ret;}
 ret=devm_add_action_or_reset(dev,sleepstate_cleanup,s);if(ret)return ret;
 irq=platform_get_irq(pdev,0);if(irq<0)return irq;
 ret=devm_request_threaded_irq(dev,irq,NULL,sleepstate_irq,IRQF_ONESHOT|IRQF_TRIGGER_RISING,"a9-adsp-sleepstate",s);if(ret)return ret;
 /* The nested SMP2P domain has no wake control; keep the stock IRQ request. */
 a9_sleep_event(A9_SLEEPSTATE_PROBE);
 dev_info(dev,"stock ADSP sleepstate bit12 handoff ready irq=%d\n",irq);return 0;
}
static const struct of_device_id sleepstate_match[]={ { .compatible="qcom,smp2p-sleepstate" },{} };
static struct platform_driver sleepstate_driver={ .probe=sleepstate_probe,.driver={.name="a9-adsp-sleepstate",.of_match_table=sleepstate_match} };
builtin_platform_driver(sleepstate_driver);
