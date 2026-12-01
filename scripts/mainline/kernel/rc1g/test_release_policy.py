# SPDX-License-Identifier: GPL-2.0-only
import gzip
from pathlib import Path
import struct
import tempfile
import unittest
import release_policy as policy
from common import write


def elf_fixture(default):
    data=bytearray(1024);data[:6]=b'\x7fELF\x02\x01'
    struct.pack_into('<H',data,18,183);struct.pack_into('<Q',data,40,512)
    struct.pack_into('<HH',data,58,64,5)
    names=b'\0_text\0'+policy.SYMBOL.encode()+b'\0';data[256:256+len(names)]=names
    struct.pack_into('<I',data,192,default)
    # null, text, initialized data, symbol strings, native symbol table
    rows=[(0,0,0,0,0,0,0,0,0,0),(0,1,2,0x1000,128,64,0,0,4,0),
        (0,1,3,0x1040,192,4,0,0,4,0),(0,3,0,0,256,len(names),0,0,1,0),
        (0,2,0,0,384,72,3,0,8,24)]
    for i,row in enumerate(rows):struct.pack_into('<IIQQQQIIQQ',data,512+i*64,*row)
    struct.pack_into('<IBBHQQ',data,408,1,0,0,1,0x1000,0)
    struct.pack_into('<IBBHQQ',data,432,7,1,0,2,0x1040,4)
    image=bytearray(128);struct.pack_into('<I',image,64,default)
    return data,image


class ReleasePolicy(unittest.TestCase):
    def test_exported_source_and_config_disarm_without_altering_watchdog(self):
        root=Path(__file__).resolve().parent
        source=(root.parent/'rc1/native-overlay/init/a9_boot_deadline.c').read_text()
        changed=policy.release_source(source)
        self.assertIn('CONFIG_A9_BOOT_DEADLINE_DEFAULT_SECONDS;',changed)
        self.assertIn('if (!deadline)',changed);self.assertIn('__section(".data..a9_boot_deadline")',changed)
        with self.assertRaises(ValueError):policy.release_source(changed)
        config={policy.DEFAULT:'0','CONFIG_QCOM_WDT':'y','CONFIG_CMDLINE':'""','CONFIG_BOOT_CONFIG':'n'}
        policy.check_config(config)
        for key,value in ((policy.DEFAULT,'300'),('CONFIG_QCOM_WDT','n'),('CONFIG_BOOT_CONFIG','y'),('CONFIG_CMDLINE','"a9_deadline=0"')):
            with self.assertRaises(ValueError):policy.check_config(dict(config,**{key:value}))

    def test_real_image_word_is_checked_and_nonzero_or_missing_symbols_refuse(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);vmlinux=root/'vmlinux';image=root/'Image'
            for default in (0,300):
                elf,raw=elf_fixture(default);vmlinux.write_bytes(elf);image.write_bytes(raw)
                if default:
                    with self.assertRaisesRegex(ValueError,'arms trial'):policy.image_default(vmlinux,image)
                else:self.assertEqual(policy.image_default(vmlinux,image)['Image_offset'],64)
            elf,raw=elf_fixture(0);vmlinux.write_bytes(elf);raw[64]=1;image.write_bytes(raw)
            with self.assertRaisesRegex(ValueError,'bytes differ'):policy.image_default(vmlinux,image)
            image.write_bytes(bytes(128));elf[256+7]=ord('x');vmlinux.write_bytes(elf)
            with self.assertRaisesRegex(ValueError,'symbol absent'):policy.image_default(vmlinux,image)

    def test_cmdline_disarm_and_arm_removed_qcom_watchdog_arguments_preserved(self):
        raw=bytearray(4096);raw[:8]=b'ANDROID!';struct.pack_into('<II',raw,36,4096,2)
        args=b'console=ttyMSM0 qcom_wdt.a9_guard=1 a9_deadline=300 a9_deadline=0 a9_deadline_selftest=hang'
        raw[64:64+len(args)]=args
        changed,removed=policy.clean_header(bytes(raw))
        self.assertEqual(len(removed),3);self.assertIn(b'qcom_wdt.a9_guard=1',changed)
        self.assertEqual(policy.clean_header(changed),(changed,[]))
        # Actual r7 failure: remove the arming argument AND the Android trial
        # marker, while retaining ordinary QCOM watchdog behavior verbatim.
        args=b'a9_deadline=600 androidboot.a9_deadline=r42 qcom_wdt.a9_guard=0'
        raw[64:576]=args.ljust(512,b'\0')
        changed,removed=policy.clean_header(bytes(raw))
        self.assertEqual(removed,['a9_deadline=600','androidboot.a9_deadline=r42'])
        self.assertEqual(changed[64:576].split(b'\0')[0],b'qcom_wdt.a9_guard=0')
        policy.check_arguments('qcom_wdt.a9_guard=0')
        self.assertEqual(policy.clean_header(changed),(changed,[]))
        long_args=(b'console=ttyMSM0 '+b'long='+b'x'*490+b' qcom_wdt.a9_guard=1 a9_deadline=300')
        raw[64:576]=long_args[:512].ljust(512,b'\0');raw[608:1632]=long_args[512:].ljust(1024,b'\0')
        changed,removed=policy.clean_header(bytes(raw));self.assertEqual(removed,['a9_deadline=300'])
        self.assertEqual(policy.clean_header(changed),(changed,[]));self.assertIn(b'qcom_wdt.a9_guard=1',changed)
        for value in ('a9_deadline=300','a9_deadline=0','androidboot.a9_deadline=r42',
            'androidboot.a9_deadline_selftest=hang','kernel.a9_deadline = 30','a9_boot_deadline { deadline = 300; }'):
            with self.assertRaises(ValueError):policy.check_arguments(value)

    def test_no_beacon_or_arming_bootconfig_is_accepted(self):
        policy.check_ramdisk([('init.rc',[],b'on boot\n    start ordinary-service\n')])
        for name,value in (('init.rc',b'write /sys/module/a9_boot_deadline/parameters/boot_completed 1'),
            ('bootconfig',b'kernel.a9_deadline = 300')):
            with self.assertRaises(ValueError):policy.check_ramdisk([(name,[],value)])

    def test_r9_vendor_beacon_and_duplicate_misc_removed_without_other_byte_changes(self):
        before=b'on boot\n    start ordinary-service\n\n'
        trigger=b'on property:vendor.a9.data.ready=1 && boot\n'
        children=b'    mkdir /data/misc/a9 0770 system system\n    setprop vendor.a9.children.ready 1\n'
        after=b'\non property:sys.boot_completed=1\n    setprop vendor.normal.ready 1\n'
        original=before+policy.VENDOR_BEACON+trigger+policy.VENDOR_DATA_PARENT+children+after
        expected=before+trigger+policy.PLATFORM_DATA_PARENT+children+after
        actual=policy.release_vendor_init(original)
        self.assertEqual(actual,expected)
        self.assertNotIn(policy.VENDOR_BEACON,actual)
        self.assertNotIn(policy.VENDOR_DATA_PARENT,actual)
        # Reverse just the two documented replacements: all other bytes match.
        restored=actual.replace(trigger,policy.VENDOR_BEACON+trigger,1).replace(
            policy.PLATFORM_DATA_PARENT,policy.VENDOR_DATA_PARENT,1)
        self.assertEqual(restored,original)
        for data in (before, original+policy.VENDOR_BEACON,
                     original+policy.VENDOR_DATA_PARENT,
                     original.replace(policy.VENDOR_DATA_PARENT,b''),
                     original+b'write /sys/module/a9_boot_deadline/parameters/boot_completed 1\n'):
            with self.assertRaises(ValueError):policy.release_vendor_init(data)

    def test_new_tuple_accepts_r7_abi_false_but_rejects_mixed_or_changed_image(self):
        run={'artifacts':{'Image.gz':'new','modules/test.ko':'new-module'},'tuple_compatible':True,
            'release_policy_pass':True,'functional_parity_pass':True,'video_power_policy_pass':True,'data_policy_pass':True,'gnu_build_id':'11'*20,
            'Image_build_id_notes':[{'descriptor_offset':64,'gnu_build_id':'11'*20}]}
        result={'reproducible':True,'tuple_compatible':True,'release_policy_pass':True,'module_count':103,
            'differences':{},'R7_ABI_compatible':False,'functional_parity_pass':True,'video_power_policy_pass':True,'data_policy_pass':True,
            'gnu_build_id_equal':True,'runs':[run,dict(run)]}
        policy.check_tuple_result(result)
        with self.assertRaises(ValueError):policy.check_tuple_result(dict(result,functional_parity_pass=False))
        with self.assertRaises(ValueError):policy.check_tuple_result(dict(result,video_power_policy_pass=False))
        with self.assertRaises(ValueError):policy.check_tuple_result(dict(result,data_policy_pass=False))
        with self.assertRaises(ValueError):policy.check_tuple_result(dict(result,gnu_build_id_equal=False))
        with self.assertRaises(ValueError):policy.check_tuple_result(dict(result,runs=[run,dict(run,gnu_build_id='22'*20)]))
        with self.assertRaises(ValueError):policy.check_tuple_result(dict(result,tuple_compatible=False))
        other=dict(run,artifacts={'Image.gz':'other'});
        with self.assertRaises(ValueError):policy.check_tuple_result(dict(result,runs=[run,other]))
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);elf,raw=elf_fixture(0);(root/'vmlinux').write_bytes(elf);(root/'Image').write_bytes(raw)
            (root/'Image.gz').write_bytes(gzip.compress(raw))
            write(root/'release-policy.json',policy.image_default(root/'vmlinux',root/'Image'))
            policy.verify_package(root)
            raw[64]=1;(root/'Image').write_bytes(raw)
            with self.assertRaises(ValueError):policy.verify_package(root)


if __name__=='__main__':unittest.main()
