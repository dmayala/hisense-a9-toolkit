# SPDX-License-Identifier: Apache-2.0
"""Finite new runtime topology, producer refusal and ABI-view fixtures."""
import copy
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import assemble
import modern_cas as cas
import prepared_abi
import real_materialize


def fixture():
    directory=dict(cas.METADATA,kind='directory',mode='0755')
    reference={'image_sha256':'f'*64,'image_bytes':32*1024**2,'files':{'':directory,'lib64':copy.deepcopy(directory)}}
    catalog={'files':{}}
    for target,p in cas.RUNTIMES.items():
        reference['files'][p['old'].removeprefix('vendor/')]=dict(copy.deepcopy(cas.METADATA),sha256=p['old_sha256'],size=1)
        catalog['files'][p['old']]={'reference_sha256':p['old_sha256'],'bucket':'omit','omit':cas.REASON}
        catalog['files'][target]={'bucket':'LOS','producer_kinds':['los'],'module':p['module'],
          'native_output_aliases':[target.replace('vendor/','VENDOR/',1)],'reason':'source upgrade',
          'addition':{'kind':'modern-cas-runtime','metadata_from':p['old'],'reference_sha256':p['old_sha256']}}
    return reference,catalog


class ModernCas(unittest.TestCase):
    def test_only_exact_two_nonprivileged_metadata_additions(self):
        ref,cat=fixture();rows=cas.additions(ref,cat)
        self.assertEqual(set(rows),{t.removeprefix('vendor/') for t in cas.RUNTIMES})
        self.assertTrue(all(r==cas.METADATA and 'sha256'not in r and 'size'not in r for r in rows.values()))
        self.assertEqual(cas.additions({'files':{}},{'files':{}}),{})

    def test_partial_unknown_or_privileged_policy_refuses(self):
        ref,cat=fixture();first=next(iter(cas.RUNTIMES));old=cas.RUNTIMES[first]['old']
        variants=[]
        c=copy.deepcopy(cat);c['files'].pop(first);variants.append((ref,c))
        c=copy.deepcopy(cat);c['files'][first]['addition']['metadata_from']='vendor/owner';variants.append((ref,c))
        c=copy.deepcopy(cat);c['files'][old]['bucket']='LOS';variants.append((ref,c))
        c=copy.deepcopy(cat);c['files'][first]['producer_kinds']=['owner'];variants.append((ref,c))
        c=copy.deepcopy(cat);c['files'][first]['generated']={'kind':'empty'};variants.append((ref,c))
        r=copy.deepcopy(ref);r['files'][old.removeprefix('vendor/')]['uid']=1000;variants.append((r,cat))
        r=copy.deepcopy(ref);r['files'][old.removeprefix('vendor/')]['sha256']='a'*64;variants.append((r,cat))
        r=copy.deepcopy(ref);r['files'][first.removeprefix('vendor/')]=copy.deepcopy(cas.METADATA);variants.append((r,cat))
        for r,c in variants:
            with self.assertRaises(ValueError):cas.additions(r,c)

    def test_new_payloads_need_receipts_and_concrete_diff(self):
        ref,cat=fixture()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);bindings={'new':{'root':str(root)}};records={}
            for n,(target,p) in enumerate(cas.RUNTIMES.items()):
                path=root/(str(n)+'.so');path.write_bytes(('new platform '+str(n)).encode())
                records[target]=[{'bundle':'new','kind':'los','source':path.name,'module':p['module'],
                    'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'receipt_sha256':'c'*64}]
            with mock.patch.object(assemble,'bundle_records',return_value=records):
                before=root/'before';before.mkdir();draft=assemble.plan(ref,cat,bindings,before,{})
                self.assertEqual(draft['status'],'FAIL');self.assertEqual(draft['unexplained_paths'],[])
                changes=real_materialize.qualified_changes(ref,bindings,cat)
                self.assertTrue(all(r['before'] is None for r in changes.values()))
                changes.update(assemble.known_differences(assemble.load(before/'diff.json'),cat))
                after=root/'after';after.mkdir();result=assemble.plan(ref,cat,bindings,after,changes)
                self.assertEqual(result['status'],'PASS')
                tree=prepared_abi.VendorTree(ref,cat,bindings)
                self.assertEqual({n for n,r in tree.rows.items() if r['kind']=='file'}, {n.removeprefix('vendor/') for n in cas.RUNTIMES})
                for target,rows in records.items():
                    self.assertEqual(tree.read(target.removeprefix('vendor/')),(root/rows[0]['source']).read_bytes())
            with mock.patch.object(assemble,'bundle_records',return_value={}):
                missing=root/'missing';missing.mkdir();result=assemble.plan(ref,cat,bindings,missing,{})
                self.assertEqual(result['status'],'FAIL');self.assertEqual(len(result['missing_producers']),2)
                with self.assertRaisesRegex(ValueError,'one qualified producer'):prepared_abi.VendorTree(ref,cat,bindings)


if __name__=='__main__':unittest.main()
