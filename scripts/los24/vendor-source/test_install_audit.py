# SPDX-License-Identifier: Apache-2.0
"""Five source-only Kati-rule fixture groups; never invoke Make/build commands."""
import copy
import unittest
import install_audit as audit

PLAN={'out_dir':'out','device_relative':'device/example'}
OWN='out/soong/.intermediates/device/example/rc1m-batch3/legacy-source/libexif/custom/android_vendor_arm64_shared/libexif.so'
PLATFORM='out/soong/.intermediates/external/libexif/libexif/android_vendor_arm64_shared/libexif.so'


def rule(target,source):return target+': '+source+' | out/order-dependency\n\t@echo "Install: $@"\n\tcp $< $@\n\n'


class InstallAudit(unittest.TestCase):
    def test_owned_vendor_collision_includes_platform_peer(self):
        target='out/target/product/device/vendor/lib64/libexif.so'
        result=audit.audit(PLAN,rule(target,OWN)+rule(target,PLATFORM))
        self.assertEqual(result['status'],'FAIL');self.assertEqual(result['counts']['owned_collisions'],1)
        self.assertEqual(set(result['collisions'][0]['native_producers']),{OWN,PLATFORM})
        self.assertEqual(audit.audit(PLAN,rule(target,OWN)*2)['counts']['owned_collisions'],0)

    def test_system_collision_is_not_hidden_by_vendor_scope(self):
        target='out/target/product/device/system/lib64/libexif.so'
        result=audit.audit(PLAN,rule(target,OWN)+rule(target,PLATFORM))
        self.assertEqual(result['counts']['owned_collisions'],1);self.assertEqual(result['counts']['unexpected_nonvendor_rules'],1)
        self.assertEqual(result['collisions'][0]['classification'],'system')

    def test_host_unexpected_and_legacy_cannot_gain_configstore_exception(self):
        target='out/host/linux-x86/lib64/libexif.so'
        self.assertEqual(audit.audit(PLAN,rule(target,OWN))['status'],'FAIL')
        plan=copy.deepcopy(PLAN);plan['install_audit']={'allowed_nonvendor':[{'target':target,'source':OWN,'reason':'arbitrary host output'}]}
        with self.assertRaises(ValueError):audit.audit(plan,rule(target,OWN))

    def test_legitimate_vendor_private_and_continued_rule(self):
        self.assertEqual(audit.audit(PLAN,'# no install rules\n')['status'],'FAIL')
        target='out/target/product/device/vendor/lib64/a9-legacy/libexif.so'
        text=rule(target,OWN).replace(': '+OWN,': \\\n '+OWN)
        result=audit.audit(PLAN,text)
        self.assertEqual(result['status'],'PASS');self.assertEqual(result['counts']['owned_rules'],1)
        self.assertEqual(result['owned_rules'][0]['source'],OWN)

    def test_only_exact_storage_staging_and_exact_configstore_counterpart(self):
        target='out/target/product/device/apex/com.google.cf.health.storage/bin/hw/service'
        source='out/soong/.intermediates/device/example/rc1m-batch3/health-source/storage/service/android_vendor_arm64/service'
        self.assertEqual(audit.audit(PLAN,rule(target,source))['status'],'PASS')
        self.assertEqual(audit.audit(PLAN,rule(target.replace('storage/','storage.other/'),source))['status'],'FAIL')
        self.assertEqual(audit.audit(PLAN,rule(target,OWN))['status'],'FAIL')
        host='out/host/linux-x86/lib64/android.hardware.configstore@1.0.so'
        generated='out/soong/.intermediates/hardware/interfaces/configstore/1.0/android.hardware.configstore@1.0/linux_glibc_x86_64_shared/android.hardware.configstore@1.0.so'
        plan=copy.deepcopy(PLAN);plan['install_audit']={'allowed_nonvendor':[{'target':host,'source':generated,'reason':'exact public HIDL-generated host64 counterpart'}]}
        self.assertEqual(audit.audit(plan,rule(host,generated))['status'],'PASS')
        self.assertEqual(audit.audit(plan,rule(host.replace('lib64/','lib/'),generated))['status'],'FAIL')
        plan['install_audit']['allowed_nonvendor'][0]['target']='out/host/*/lib64/anything'
        with self.assertRaises(ValueError):audit.audit(plan,rule(host,generated))

if __name__=='__main__':unittest.main(verbosity=2)
