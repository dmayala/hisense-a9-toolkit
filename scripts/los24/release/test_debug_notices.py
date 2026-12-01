"""Five focused RC1-H groups. No image tools/compiler/container/phone."""
import gzip
import io
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

import artifacts as a
import debug_policy as d
import notice_policy as n
import package
import plain_boot
import render_vendor

R7 = Path('/home/user/A9-build/los24-rc1/byakuya/assembly-fb2cb8c78ef9/attempts/attempt-heoctw8c')


def xml_notice():
    return gzip.compress(b'<licenses><file-name contentId="a">/system/test</file-name><file-content contentId="a">fixture licence</file-content></licenses>')


class DebugNotices(unittest.TestCase):
    def test_real_r7_removals_preserve_power_and_storage(self):
        root = R7/'final-tree'
        changed, removed = render_vendor.changes(root)
        self.assertTrue(set(d.REMOVE) <= set(removed))
        rc = changed['etc/init/init.a9ml-eink.rc'].decode()
        self.assertNotIn('a9ml_eink_watch', rc)
        self.assertNotIn('a9ml_drmdebug_off', rc)
        self.assertNotIn('debug 0x10', rc)
        old = (root/'bin/a9ml-eink.sh').read_text()
        new = changed['bin/a9ml-eink.sh'].decode()
        self.assertNotIn('msm_slow_diag', new)
        self.assertNotIn('snapshot_fault()', new)
        # The only open-path change is removal of an observer request. All
        # power/readback/latch operations within open/close remain exact.
        before_open = old.split('\nopen)\n',1)[1].split('\ndrmdebug-off)\n',1)[0]
        after_open = new.split('\nopen)\n',1)[1].split('\nclose)\n',1)[0]
        self.assertEqual(after_open, before_open.replace('; setprop vendor.a9ml.eink.watch 1; exit 0;', '; exit 0;'))
        self.assertEqual(old.split('\nclose)\n',1)[1], new.split('\nclose)\n',1)[1])
        for command in ('start vendor.qseecomd', 'start vendor.keymaster-4-1', 'exec_start a9ml_wrapped_mount'):
            self.assertIn(command, changed['etc/init/hw/init.hlte556n.rc'].decode())
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'eink.sh';p.write_text(new)
            subprocess.run(['bash','-n',str(p)], check=True)

    def test_unknown_diagnostic_services_helpers_and_bootflags_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); (root/'etc/init').mkdir(parents=True); (root/'bin').mkdir()
            p = root/'etc/init/test.rc'
            p.write_text('service unexpected_trace /vendor/bin/trace\n    disabled\n')
            self.assertEqual(d.inventory({'vendor':root})['status'], 'FAIL')
            p.write_text('service normal /system/bin/sh /vendor/bin/innocent\n    disabled\n')
            (root/'bin/innocent').write_text('#!/system/bin/sh\nlogcat -f /data/trace &\n')
            self.assertTrue(d.inventory({'vendor':root})['errors'])
            p.write_text('service vendor.a9ml_logd /vendor/bin/wrong\n    disabled\n')
            self.assertTrue(d.inventory({'vendor':root})['errors'])
            p.write_text('service vendor.a9ml_logd /system/bin/logd\n    disabled\n')
            (root/'bin/innocent').unlink()
            boot, _ = plain_boot.transform((R7/'boot-rc1a.img').read_bytes())
            self.assertEqual(d.require({'vendor':root},boot)['status'],'PASS')
            apex = {'/apex/fixture/etc/init/hidden.rc': 'service hidden_trace /apex/fixture/bin/trace\n    disabled\n'}
            self.assertTrue(d.inventory({'vendor':root},boot,extra_rc=apex)['errors'])
            bad = bytearray(boot); bad[64:576] = b'initcall_debug\0'.ljust(512,b'\0')
            self.assertTrue(d.inventory({'vendor':root},bytes(bad))['errors'])

    def test_original_notice_and_every_text_preserved_missing_coverage_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); (root/'etc').mkdir(); (root/'bin').mkdir()
            original = (R7/'final-tree/etc/NOTICE.xml.gz').read_bytes()
            (root/'etc/NOTICE.xml.gz').write_bytes(original)
            (root/'bin/component').write_bytes(b'fixture component')
            files, report = n.vendor_delta(root, {}, set())
            self.assertEqual(report['xml_presentation_formfeeds_replaced_with_newlines'],5)
            self.assertEqual(files['etc/NOTICE.original.xml.gz'], original)
            n.parse_notice(files['etc/NOTICE.xml.gz'])
            with tarfile.open(fileobj=io.BytesIO(files['etc/NOTICE.rc1.tar.gz']),mode='r:gz') as archive:
                for name,data in n.text_inputs()[1].items():
                    self.assertEqual(archive.extractfile('texts/'+name).read(),data)
            for name,data in files.items(): (root/name).write_bytes(data)
            with self.assertRaisesRegex(ValueError,'coverage incomplete'):
                n.verify_vendor(root)
            (root/'bin/component').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'artifact changed'):
                n.verify_vendor(root)

    def test_generated_system_font_and_apex_notices_are_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); _,texts = n.text_inputs()
            for path in ('system','system/system_ext','system/product'):
                dest=root/path/'etc';dest.mkdir(parents=True,exist_ok=True)
                (dest/'NOTICE.xml.gz').write_bytes(xml_notice())
            fonts=root/'system/product/etc/licenses';fonts.mkdir()
            for name in ('AtkinsonHyperlegible-OFL.txt','Literata-OFL.txt'):
                (fonts/name).write_bytes(texts['fonts/'+name])
            self.assertEqual(set(n.verify_system(root)), {'system','system_ext','product'})
            (root/'system/system_ext/etc/NOTICE.xml.gz').unlink()
            with self.assertRaisesRegex(ValueError,'missing generated'):
                n.verify_system(root)
            with patch.object(a,'image_read',return_value=None):
                with self.assertRaisesRegex(ValueError,'APEX payload NOTICE'):
                    n.verify_apex_notices([root/'fixture/apex_payload.img'])
            with patch.object(a,'image_read',side_effect=[xml_notice(),None]):
                self.assertEqual(len(n.verify_apex_notices([root/'fixture/apex_payload.img'])),1)
            # Production uses deapexer for both ext4 and EROFS, including CAPEX.
            parent=root/'fixture';parent.mkdir()
            container=root/'fixture.capex';container.write_bytes(b'container fixture')
            a.save(parent/'container.json', {'path':str(container), 'sha256':a.sha(container)})
            calls=[]
            def extract(command, log):
                calls.append(list(map(str,command)))
                target=Path(command[-1])/'etc';target.mkdir(parents=True)
                (target/'NOTICE.xml.gz').write_bytes(xml_notice())
            with patch.object(a,'run',side_effect=extract):
                self.assertEqual(len(n.verify_apex_notices([parent/'apex_payload.img'],root/'tools')),1)
            self.assertIn('--fsckerofs_path',calls[0])
            self.assertEqual(Path(calls[0][0]).name,'deapexer')

    def test_old_validation_cannot_package_without_debug_and_notice_pass(self):
        import argparse
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'rc1-target_files.zip').write_bytes(b'fixture')
            a.save(root/'prepared.json',{'images':{'system':'fixture'}})
            validation=root/'validation.json'
            a.save(validation,{'status':'PASS','images':{'system':'fixture'},'target_files_sha256':a.sha(root/'rc1-target_files.zip')})
            args=argparse.Namespace(out=root,validation=validation)
            with patch.object(a,'run',side_effect=AssertionError('must refuse before native OTA')):
                with self.assertRaisesRegex(ValueError,'exact tuple'):
                    package.inside_ota(args)


if __name__ == '__main__':
    unittest.main()
