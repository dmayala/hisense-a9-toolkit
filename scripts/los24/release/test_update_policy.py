# SPDX-License-Identifier: Apache-2.0
"""Version/rollback regressions; public metadata and synthetic image bytes only."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
import update_policy as p


def info(release='RC1',sequence=1):
    return dict(schema=1,device='HLTE556N',keys='test',gapps='none',release_id=release,sequence=sequence,
        sdk=37,sdk_full=3700000,security_patch='2026-11-05',vendor_security_patch='2022-04-05',
        platform_cert_sha256='b'*64,data_id='a'*64,data_epoch='los24-v1',
        rollback_qualified_from=['RC1'] if sequence>1 else [],
        images={n:dict(sha256='c'*64,size=4096) for n in p.BASE})


class UpdatePolicy(unittest.TestCase):
    def test_qualified_forward_and_explicit_rollback(self):
        a,b=info(),info('RC2',2)
        self.assertEqual(p.check(a,b)['status'],'PASS')
        self.assertEqual(p.check(b,a,'rollback')['status'],'PASS')
        self.assertEqual(p.check(b,a)['status'],'REFUSE')
        self.assertEqual(p.check(a,b,'rollback')['status'],'REFUSE')
        self.assertEqual(p.check(a,a)['status'],'REFUSE')

    def test_no_signing_data_epoch_or_patch_sdk_downgrade(self):
        for key,value in [('platform_cert_sha256','d'*64),('data_id','d'*64),('data_epoch','new-schema'),
                          ('security_patch','2026-10-05'),('vendor_security_patch','2022-03-05'),
                          ('sdk',36),('sdk_full',3699999)]:
            with self.subTest(key=key):
                a,b=info(),info('RC2',2);b[key]=value
                if key=='sdk':b['sdk_full']=3600000
                if key=='sdk_full':b['sdk']=36
                self.assertEqual(p.check(a,b)['status'],'REFUSE')

    def test_advances_require_migration_not_unproved_other_slot_fallback(self):
        for key,value in [('security_patch','2026-12-05'),('vendor_security_patch','2022-05-05'),('sdk_full',3700001)]:
            with self.subTest(key=key):
                a,b=info(),info('RC2',2);b[key]=value
                result=p.check(a,b);self.assertEqual(result['status'],'REFUSE')
                self.assertTrue(any('advance' in v for v in result['errors']))
                self.assertEqual(p.check(b,a,'rollback')['status'],'REFUSE')

    def test_numeric_order_and_qualified_predecessor_are_exact(self):
        a,b=info('RC9',9),info('RC10',10);b['rollback_qualified_from']=['RC9']
        self.assertEqual(p.check(a,b)['status'],'PASS')
        b['rollback_qualified_from']=['RC1'];self.assertEqual(p.check(a,b)['status'],'REFUSE')
        b['rollback_qualified_from']=['RC9'];b['sequence']=9
        self.assertEqual(p.check(a,b)['status'],'REFUSE')

    def test_missing_invalid_or_ambiguous_facts_fail_closed(self):
        for key,value in [('platform_cert_sha256',''),('security_patch','2026-02-30'),('vendor_security_patch',''),
                          ('sequence',True),('sdk_full',37),('data_id','release-keys'),('images',{}),
                          ('rollback_qualified_from',['RC1','RC1'])]:
            with self.subTest(key=key):
                value_info=info('RC2',2);value_info[key]=value
                with self.assertRaises(ValueError):p.validate(value_info)
        a=info();a.pop('security_patch')
        with self.assertRaises(ValueError):p.validate(a)

    def test_real_sdk_property_syntax_and_measured_platform_certificate(self):
        props={'effective_version':{'ro.build.version.sdk':'37','ro.build.version.sdk_full':'37.1',
             'ro.build.version.security_patch':'2026-11-05','ro.vendor.build.security_patch':'2022-04-05'}}
        signers=[{'path':'system/framework/framework-res.apk','certificates':['b'*64]}]
        self.assertEqual(p.measured_facts(props,signers)['sdk_full'],3700001)
        self.assertEqual(p.full_sdk('37'),3700000)
        for value in ('','37.x','37.100000','-1.0','3700000'):
            with self.assertRaises(ValueError):p.full_sdk(value)
        for invalid in ([],signers*2,[{'path':'framework-res.apk','certificates':['a'*64,'b'*64]}]):
            with self.assertRaises(ValueError):p.measured_facts(props,invalid)

    def test_describe_rejects_stale_validation_and_changed_images(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);images=root/'images';images.mkdir();validation=root/'validation';validation.mkdir()
            hashes={}
            for name in p.BASE:
                path=images/name;path.write_bytes(b'X'*4096);hashes[name[:-4]]=p.sha(path)
            facts={key:info()[key] for key in ('sdk','sdk_full','security_patch','vendor_security_patch','platform_cert_sha256')}
            proof={'status':'PASS','images':hashes,'update_facts':facts}
            manifest=validation/'validation.json';manifest.write_text(json.dumps(proof))
            self.assertEqual(p.describe(validation,images,'RC1',1,'los24-v1','a'*64,[])['images']['boot.img']['sha256'],hashes['boot'])
            (images/'boot.img').write_bytes(b'Y'*4096)
            with self.assertRaisesRegex(ValueError,'image differs'):p.describe(validation,images,'RC1',1,'los24-v1','a'*64,[])
            proof.pop('update_facts');manifest.write_text(json.dumps(proof))
            with self.assertRaisesRegex(ValueError,'measured'):p.describe(validation,images,'RC1',1,'los24-v1','a'*64,[])

    def test_updater_apk_directory_and_init_hook_are_absent(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);self.assertEqual(p.reject_android_updater({'system':root})['status'],'PASS')
            for name in ('system_ext/priv-app/Updater/Updater.apk','product/app/Updater/base.apk','etc/init/init.lineage-updater.rc'):
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('synthetic forbidden updater')
                with self.assertRaisesRegex(ValueError,'Updater'):p.reject_android_updater({'system':root})
                path.unlink()
                # Empty Updater directories are also forbidden in final trees.
                while path.parent!=root:
                    path=path.parent
                    if not any(path.iterdir()):path.rmdir()
                    else:break


if __name__=='__main__':unittest.main()
