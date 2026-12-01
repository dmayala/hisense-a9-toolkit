# SPDX-License-Identifier: Apache-2.0
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import inventory
import private_runpaths
class PrivateRunpaths(unittest.TestCase):
    def test_transform_preserves_original_and_dependencies_and_records_distinct_hashes(self):
        tool=shutil.which('patchelf');elf=Path('/run/current-system/sw/bin/true').resolve()
        if not tool or not elf.is_file():self.skipTest('host patchelf and true required')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);raw=root/'raw';raw.mkdir();shutil.copyfile(elf,raw/'lib.so')
            target='vendor/lib64/a9-test/lib.so';rules=root/'rules.json'
            rules.write_text(json.dumps({target:{'runpath':'$ORIGIN','reason':'fixture private dependency'}}))
            row={'kind':'los','producer_root':str(raw),'source':'lib.so','sha256':inventory.sha(raw/'lib.so'),'native_build_receipt_sha256':'a'*64}
            with patch.object(private_runpaths,'RULES',rules):
                result=private_runpaths.stage({target:row},root/'out',{'path':tool,'sha256':inventory.sha(Path(tool))})[target]
                self.assertEqual(inventory.sha(raw/'lib.so'),row['sha256'])
                self.assertEqual(result['postlink_trace']['raw_sha256'],row['sha256'])
                self.assertNotEqual(result['sha256'],row['sha256'])
                (raw/'lib.so').write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError,'raw native output changed'):
                    private_runpaths.stage({target:row},root/'other',{'path':tool,'sha256':inventory.sha(Path(tool))})
if __name__=='__main__':unittest.main()
