#!/usr/bin/env python3
"""Focused R53 transform checks: service/VINTF, deadline, refusals, build integration."""
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET
import aidl_bootctl as aidl


class AidlBootControl(unittest.TestCase):
 def source(self):
  return {aidl.HW:b'on fs\n    symlink /dev/block/platform/soc@0/4804000.ufshc /dev/block/bootdevice\n    start vendor.boot-hal-1-1\n    start vendor.qseecomd\n\non property:sys.boot_completed=1\n    write /sys/module/a9_boot_deadline/parameters/boot_completed 1\n',aidl.FC:b'/(vendor|system/vendor)/bin/hw/android\\.hardware\\.boot-service.default u:object_r:hal_bootctl_default_exec:s0\n',aidl.OLD_XML:b'<manifest version="1.0" type="device"><hal format="hidl"><name>android.hardware.boot</name><version>1.1</version></hal></manifest>'}
 def test_start_order_and_deadline_preserved(self):
  source=self.source();changed,removed=aidl.changes(source.__getitem__,{aidl.EXEC:b'ELF'})
  self.assertEqual(changed[aidl.HW].replace(b'vendor.boot-qti',b'vendor.boot-hal-1-1'),source[aidl.HW])
  self.assertLess(changed[aidl.HW].index(b'/dev/block/bootdevice'),changed[aidl.HW].index(b'start vendor.boot-qti'))
  self.assertEqual(removed,{aidl.OLD_RC,aidl.OLD_XML})
 def test_aidl_default_and_service(self):
  changed,_=aidl.changes(self.source().__getitem__,{aidl.EXEC:b'ELF'})
  hal=ET.fromstring(changed[aidl.XML]).find('hal');self.assertEqual(hal.attrib['format'],'aidl')
  self.assertEqual((hal.findtext('name'),hal.findtext('version'),hal.findtext('fqname')),('android.hardware.boot','1','IBootControl/default'))
  self.assertIn(b'service vendor.boot-qti /vendor/bin/hw/android.hardware.boot-service.qti\n',changed[aidl.RC]);self.assertIn(b'    disabled\n',changed[aidl.RC])
 def test_metadata_and_no_policy_grants(self):
  changed,_=aidl.changes(self.source().__getitem__,{aidl.EXEC:b'ELF','lib64/android.hardware.boot-V1-ndk.so':b'ELF'})
  metadata=aidl.metadata(changed)
  self.assertEqual(metadata[aidl.EXEC]['label'],'u:object_r:hal_bootctl_default_exec:s0')
  self.assertEqual(metadata[aidl.EXEC]['mode'],'0755')
  for path in (aidl.XML, aidl.RC):
   self.assertEqual(metadata[path]['label'],'u:object_r:vendor_configs_file:s0')
  self.assertTrue(all('sepolicy.cil' not in name for name in changed))
 def test_refuse_wrong_parent_or_double_transform(self):
  for hw in [b'on fs\n',self.source()[aidl.HW]*2]:
   source=self.source();source[aidl.HW]=hw
   with self.assertRaises(ValueError):aidl.changes(source.__getitem__,{aidl.EXEC:b'ELF'})
  source=self.source();source[aidl.OLD_XML]=b'<manifest><hal><name>other</name></hal></manifest>'
  with self.assertRaises(ValueError):aidl.changes(source.__getitem__,{aidl.EXEC:b'ELF'})
 def test_shared_persistent_cli_requires_aidl_payload(self):
  import make_persistent as p
  args=p.argument_parser().parse_args(['/tmp/system.img','--out','/tmp/out'])
  self.assertEqual(args.aidl_bootctl_payload,aidl.DEFAULT_PAYLOAD)
  source=Path(p.__file__).read_text()
  self.assertIn('aidl.payload(a.aidl_bootctl_payload)',source)
  self.assertIn('removals.update(retired)',source)

if __name__=='__main__':unittest.main()
