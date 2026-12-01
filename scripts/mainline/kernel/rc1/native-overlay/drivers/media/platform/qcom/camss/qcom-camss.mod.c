#include <linux/module.h>
#include <linux/export-internal.h>
#include <linux/compiler.h>

MODULE_INFO(name, KBUILD_MODNAME);

__visible struct module __this_module
__section(".gnu.linkonce.this_module") = {
	.name = KBUILD_MODNAME,
	.init = init_module,
#ifdef CONFIG_MODULE_UNLOAD
	.exit = cleanup_module,
#endif
	.arch = MODULE_ARCH_INIT,
};



static const struct modversion_info ____versions[]
__used __section("__versions") = {
	{ 0xb70fc962, "vb2_queue_init" },
	{ 0x52a45724, "dev_pm_domain_attach_by_id" },
	{ 0x9b68e70b, "vb2_dma_sg_memops" },
	{ 0xb4005e6d, "video_device_pipeline_alloc_start" },
	{ 0x9e7d6bd0, "__udelay" },
	{ 0xc66b8a30, "video_ioctl2" },
	{ 0x0d5ab9ee, "media_device_unregister" },
	{ 0xb7a7f577, "__list_add_valid_or_report" },
	{ 0xdc384a93, "devm_request_threaded_irq" },
	{ 0xb35012b0, "wait_for_completion_timeout" },
	{ 0x60c1d43e, "devm_kmalloc" },
	{ 0xf4de9f27, "v4l2_get_link_freq" },
	{ 0x7577e644, "vb2_ioctl_streamoff" },
	{ 0x509faae1, "video_device_pipeline_stop" },
	{ 0xd214ae9a, "platform_driver_unregister" },
	{ 0x4c494890, "vb2_ioctl_expbuf" },
	{ 0x3869c8f2, "media_device_init" },
	{ 0x656e4a6e, "snprintf" },
	{ 0x2e29d1d8, "complete" },
	{ 0x587683cd, "v4l2_async_nf_register" },
	{ 0x3578dc53, "devm_regulator_bulk_get_const" },
	{ 0x30c8bc8d, "__init_swait_queue_head" },
	{ 0xc1d9d8b7, "v4l2_ctrl_handler_init_class" },
	{ 0x42a8af8c, "fwnode_graph_get_next_endpoint" },
	{ 0x4829a47e, "memcpy" },
	{ 0xfcec0987, "enable_irq" },
	{ 0xdfb4b6aa, "__media_device_register" },
	{ 0x20032b35, "vb2_ioctl_querybuf" },
	{ 0xa2032f90, "icc_set_bw" },
	{ 0x4c788e57, "v4l2_subdev_init" },
	{ 0xc3055d20, "usleep_range_state" },
	{ 0x03da4842, "__v4l2_subdev_state_get_crop" },
	{ 0x59d208f8, "v4l2_fh_open" },
	{ 0x00148653, "vsnprintf" },
	{ 0x19110f5a, "v4l2_event_subdev_unsubscribe" },
	{ 0x76d9b876, "clk_set_rate" },
	{ 0xc67e1059, "_raw_spin_lock_irqsave" },
	{ 0x804306b7, "devm_clk_get" },
	{ 0x719fd6a4, "vb2_video_unregister_device" },
	{ 0xa8199ae3, "media_create_pad_link" },
	{ 0x254309e7, "dev_pm_domain_attach_by_name" },
	{ 0xb7a1a6bd, "dev_driver_string" },
	{ 0x7c9a7371, "clk_prepare" },
	{ 0x92997ed8, "_printk" },
	{ 0x488c520e, "___ratelimit" },
	{ 0xaa79f7ca, "v4l2_ctrl_handler_setup" },
	{ 0xcf0fa243, "platform_get_irq_byname" },
	{ 0xf0fdf6cb, "__stack_chk_fail" },
	{ 0xff6ba8b3, "video_devdata" },
	{ 0x66a1c5bf, "pm_runtime_enable" },
	{ 0xb1fc3ca8, "vb2_fop_release" },
	{ 0xb9e1cc12, "regulator_bulk_disable" },
	{ 0xcbea5699, "v4l2_ctrl_find" },
	{ 0xfc3f5065, "dev_pm_domain_detach" },
	{ 0x43f81957, "clk_round_rate" },
	{ 0x06e0e107, "v4l2_async_nf_init" },
	{ 0x476b165a, "sized_strscpy" },
	{ 0x90c5508e, "__v4l2_subdev_state_get_compose" },
	{ 0x1f842faf, "vb2_plane_cookie" },
	{ 0xe80d5919, "media_device_cleanup" },
	{ 0x978c9a0e, "v4l2_device_unregister_subdev" },
	{ 0xa8098e42, "__v4l2_async_nf_add_fwnode_remote" },
	{ 0x65622c81, "v4l2_subdev_link_validate" },
	{ 0x1a5a5a74, "__v4l2_subdev_state_get_format" },
	{ 0x6dda1161, "vb2_ioctl_dqbuf" },
	{ 0x90909835, "_dev_err" },
	{ 0x8d7f808a, "vb2_ioctl_create_bufs" },
	{ 0x66d05375, "vb2_ioctl_prepare_buf" },
	{ 0x2c006456, "mutex_lock" },
	{ 0xaaefd7c4, "media_pad_remote_pad_first" },
	{ 0x09586b0b, "vb2_buffer_done" },
	{ 0x9049d4a6, "__list_del_entry_valid_or_report" },
	{ 0xe2747f5a, "media_entity_pads_init" },
	{ 0xadd36a4e, "v4l2_ctrl_subdev_subscribe_event" },
	{ 0xf4c9d0d4, "vb2_ioctl_qbuf" },
	{ 0xeb08f544, "vb2_fop_mmap" },
	{ 0x52e94aa9, "_raw_spin_unlock_irqrestore" },
	{ 0xa1e2a504, "devm_of_icc_get" },
	{ 0xcd9ee22c, "v4l2_pipeline_pm_put" },
	{ 0xdcb764ad, "memset" },
	{ 0x7cc08da8, "_dev_warn" },
	{ 0x6c726e14, "device_link_del" },
	{ 0xa693e43e, "devm_platform_ioremap_resource_byname" },
	{ 0xf28fb3a9, "v4l2_ctrl_g_ctrl_int64" },
	{ 0xa8b66a0c, "vb2_fop_read" },
	{ 0x0e1c7b62, "regulator_bulk_enable" },
	{ 0x5ecafac7, "__v4l2_device_register_subdev" },
	{ 0xcafc9e4c, "v4l2_device_register" },
	{ 0xe2d5255a, "strcmp" },
	{ 0x3a3c5c9b, "__platform_driver_register" },
	{ 0x3e5b86ed, "dma_set_coherent_mask" },
	{ 0x556e4390, "clk_get_rate" },
	{ 0x637084b3, "v4l2_pipeline_link_notify" },
	{ 0x7fe42c8e, "lcm_not_zero" },
	{ 0x743387a0, "v4l2_async_nf_cleanup" },
	{ 0x77cbe4bb, "__pm_runtime_resume" },
	{ 0x5c5db74d, "mutex_unlock" },
	{ 0x9e83b5ff, "__video_register_device" },
	{ 0xc2dde3fa, "pm_runtime_force_resume" },
	{ 0x70d44a86, "v4l2_async_nf_unregister" },
	{ 0xb43f9365, "ktime_get" },
	{ 0x56470118, "__warn_printk" },
	{ 0x8f92cb59, "vb2_ioctl_streamon" },
	{ 0x2ed9e99a, "__v4l2_device_register_subdev_nodes" },
	{ 0xc2727744, "vb2_fop_poll" },
	{ 0xe33abc87, "v4l2_pipeline_pm_get" },
	{ 0xf5a8e79b, "v4l2_ctrl_handler_free" },
	{ 0xb6e6d99d, "clk_disable" },
	{ 0x1f17407e, "v4l2_device_unregister" },
	{ 0xa65c6def, "alt_cb_patch_nops" },
	{ 0x95713b60, "dma_set_mask" },
	{ 0x07a40cf4, "of_count_phandle_with_args" },
	{ 0xaad369ab, "v4l2_subdev_call_wrappers" },
	{ 0xacdd3eb2, "v4l2_fwnode_endpoint_parse" },
	{ 0xf91578e2, "of_device_get_match_data" },
	{ 0x5fa1ed62, "__pm_runtime_disable" },
	{ 0xe003ef66, "device_link_add" },
	{ 0x815588a6, "clk_enable" },
	{ 0xb7673f97, "pm_runtime_force_suspend" },
	{ 0xe72919fb, "v4l2_ctrl_new_std_menu_items" },
	{ 0xeb71baf4, "__pm_runtime_idle" },
	{ 0x3a8015d4, "__dev_fwnode" },
	{ 0x19c64adc, "mutex_init_generic" },
	{ 0x3ce4ca6f, "disable_irq" },
	{ 0x62ccab11, "vb2_ioctl_reqbufs" },
	{ 0xb077e70a, "clk_unprepare" },
	{ 0xe935ba17, "module_layout" },
};

MODULE_INFO(depends, "videobuf2-v4l2,videobuf2-dma-sg,videodev,mc,v4l2-async,videobuf2-common,v4l2-fwnode");

MODULE_ALIAS("of:N*T*Cqcom,msm8916-camss");
MODULE_ALIAS("of:N*T*Cqcom,msm8916-camssC*");
MODULE_ALIAS("of:N*T*Cqcom,msm8939-camss");
MODULE_ALIAS("of:N*T*Cqcom,msm8939-camssC*");
MODULE_ALIAS("of:N*T*Cqcom,msm8953-camss");
MODULE_ALIAS("of:N*T*Cqcom,msm8953-camssC*");
MODULE_ALIAS("of:N*T*Cqcom,msm8996-camss");
MODULE_ALIAS("of:N*T*Cqcom,msm8996-camssC*");
MODULE_ALIAS("of:N*T*Cqcom,qcm2290-camss");
MODULE_ALIAS("of:N*T*Cqcom,qcm2290-camssC*");
MODULE_ALIAS("of:N*T*Cqcom,sm6115-camss");
MODULE_ALIAS("of:N*T*Cqcom,sm6115-camssC*");
MODULE_ALIAS("of:N*T*Cqcom,qcs8300-camss");
MODULE_ALIAS("of:N*T*Cqcom,qcs8300-camssC*");
MODULE_ALIAS("of:N*T*Cqcom,sa8775p-camss");
MODULE_ALIAS("of:N*T*Cqcom,sa8775p-camssC*");
MODULE_ALIAS("of:N*T*Cqcom,sc7280-camss");
MODULE_ALIAS("of:N*T*Cqcom,sc7280-camssC*");
MODULE_ALIAS("of:N*T*Cqcom,sc8280xp-camss");
MODULE_ALIAS("of:N*T*Cqcom,sc8280xp-camssC*");
MODULE_ALIAS("of:N*T*Cqcom,sdm660-camss");
MODULE_ALIAS("of:N*T*Cqcom,sdm660-camssC*");
MODULE_ALIAS("of:N*T*Cqcom,sdm670-camss");
MODULE_ALIAS("of:N*T*Cqcom,sdm670-camssC*");
MODULE_ALIAS("of:N*T*Cqcom,sdm845-camss");
MODULE_ALIAS("of:N*T*Cqcom,sdm845-camssC*");
MODULE_ALIAS("of:N*T*Cqcom,sm6150-camss");
MODULE_ALIAS("of:N*T*Cqcom,sm6150-camssC*");
MODULE_ALIAS("of:N*T*Cqcom,sm6350-camss");
MODULE_ALIAS("of:N*T*Cqcom,sm6350-camssC*");
MODULE_ALIAS("of:N*T*Cqcom,sm8250-camss");
MODULE_ALIAS("of:N*T*Cqcom,sm8250-camssC*");
MODULE_ALIAS("of:N*T*Cqcom,sm8550-camss");
MODULE_ALIAS("of:N*T*Cqcom,sm8550-camssC*");
MODULE_ALIAS("of:N*T*Cqcom,sm8650-camss");
MODULE_ALIAS("of:N*T*Cqcom,sm8650-camssC*");
MODULE_ALIAS("of:N*T*Cqcom,x1e80100-camss");
MODULE_ALIAS("of:N*T*Cqcom,x1e80100-camssC*");
