# SPDX-License-Identifier: Apache-2.0
"""Three focused helper-plan/ELF/process fixtures; no real native command."""
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock
sys.dont_write_bytecode=True
import assemble
import helper_compile as helper


class HelperCompile(unittest.TestCase):
    def test_real_recipes_produce_argv_without_legacy_stages_or_shell(self):
        root=Path(__file__).resolve().parents[3];recipes=assemble.load(Path(__file__).with_name('helper-recipes.json'))
        self.assertEqual(len(recipes['files']),22)
        self.assertIn('-DS1_LISTENER_ROOT="/mnt/vendor/a9-sensors/s1-listener-root"',recipes['files']['vendor/bin/s1-listener']['flags'])
        tools={row['compiler']:{'path':'/fixture/compiler'} for row in recipes['files'].values()}
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)
            for target,row in recipes['files'].items():
                command=helper.argv(row,root,out/Path(target).name,out,tools)
                self.assertEqual(command[0],'/fixture/compiler');self.assertIn('-o',command)
                for rel in row['sources']:self.assertTrue((root/rel).is_file())
                self.assertEqual('-static' in command,row['static'])
                self.assertFalse(any('A9-build/mainline' in arg or 'debugfs'==arg or 'adb'==arg for arg in command))
            xml=out/'mixer.xml';xml.write_text('<mixer><path name="speaker-main"><ctl name="Control" value="1"/></path></mixer>')
            helper.routes(xml,out/'routes.h');self.assertIn('route_speaker_main',(out/'routes.h').read_text())

    def test_static_arm64_validation_rejects_dynamic_interpreter_or_wrong_arch(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'native';data=bytearray(120);data[:6]=b'\x7fELF\x02\x01';struct.pack_into('<H',data,18,183);struct.pack_into('<Q',data,32,64);struct.pack_into('<HH',data,54,56,1);p.write_bytes(data)
            helper.check_elf(p,True)
            struct.pack_into('<I',data,64,3);p.write_bytes(data)
            with self.assertRaisesRegex(ValueError,'interpreter'):helper.check_elf(p,True)
            struct.pack_into('<H',data,18,62);p.write_bytes(data)
            with self.assertRaisesRegex(ValueError,'AArch64'):helper.check_elf(p,False)

    def test_interrupted_compiler_is_reaped_without_running_target(self):
        events=[]
        class Child:
            pid=987654321
            calls=0
            def wait(self,**kw):
                self.calls+=1;events.append('wait')
                if self.calls==1:raise KeyboardInterrupt()
                return -15
            def poll(self):return None if self.calls==1 else -15
        with tempfile.TemporaryDirectory() as d,mock.patch.object(helper.subprocess,'Popen',return_value=Child()) as spawn,mock.patch.object(helper.os,'killpg',side_effect=lambda *args:events.append('kill-owned-compiler')):
            with self.assertRaises(KeyboardInterrupt):helper.run_owned(['compiler','source.c','-o','payload'],Path(d)/'log',{})
        self.assertEqual(spawn.call_count,1);self.assertEqual(events,['wait','kill-owned-compiler','wait'])

if __name__=='__main__':unittest.main()
