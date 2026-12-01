# SPDX-License-Identifier: GPL-2.0-only
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import build
import reproducibility as repro


def notes_fixture(ids):
    notes=b''.join(struct.pack('<III',4,len(value),3)+b'GNU\0'+value+bytes(-len(value)%4) for value in ids)
    table=(64+len(notes)+7)&~7;data=bytearray(table+128)
    data[:6]=b'\x7fELF\x02\x01';struct.pack_into('<Q',data,40,table)
    struct.pack_into('<HH',data,58,64,2);data[64:64+len(notes)]=notes
    struct.pack_into('<IIQQQQIIQQ',data,table+64,0,7,2,0,64,len(notes),0,0,4,0)
    return data,notes


class Reproducibility(unittest.TestCase):
    def test_real_build_config_receives_identical_c_and_assembly_maps(self):
        class Captured(Exception):pass
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);work=root/'work';work.mkdir();export=root/'export'
            for name in ('docs/mainline/hlte556n-null-overlay.dts','scripts/mainline/mkdtbo.py',
                         'scripts/mainline/kernel/rc1g/build.py','scripts/mainline/kernel/rc1g/reproducibility.py',
                         *('scripts/mainline/kernel/rc1g/'+name for name in
                           ('parity.py','r5-alias-baseline.json','r7-loader-metadata.json','r7-image-coverage.json'))):
                path=export/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('source fixture')
            observed=[]
            def prepare(export,upstream,source):source.mkdir();return {'export_inputs':{}}
            def config_command(command,log,env):
                self.assertEqual(env['KCFLAGS'],env['KAFLAGS'])
                observed.append(env['KCFLAGS']);raise Captured()
            with mock.patch.object(build,'prepare',side_effect=prepare),mock.patch.object(build,'run',side_effect=config_command), \
                 mock.patch.object(build,'check_source',return_value={'scope':'path-map test fixture only'}):
                for number in (1,2):
                    args=SimpleNamespace(work_dir=work,export_root=export,upstream=root/'unused',jobs=1)
                    with self.assertRaises(Captured):build.build_one(args,number,{}, {})
            # Test the observed flags against the actual differing source,
            # object cwd, and enclosing attempt paths that enter DWARF.
            for relative in ('source/init/main.c','obj','scratch/generated.S'):
                canonical=[]
                for number,flags in enumerate(observed,1):
                    value=str(work/('run-'+str(number))/relative)
                    for prefix in ('-ffile-prefix-map=','-fdebug-prefix-map='):
                        mapped=value
                        for flag in reversed(flags.split()):
                            if flag.startswith(prefix):
                                old,new=flag[len(prefix):].split('=',1)
                                if mapped.startswith(old):mapped=new+mapped[len(old):];break
                        self.assertNotIn(str(root),mapped);canonical.append(mapped)
                self.assertEqual(len(set(canonical)),1)

    def test_note_reader_binds_both_image_copies_to_native_elf(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);native=root/'vmlinux';image=root/'Image';value=bytes(range(20))
            elf,notes=notes_fixture([value]);native.write_bytes(elf)
            image.write_bytes(b'prefix'+notes+b'between'+notes)
            result=repro.image_build_id(native,image)
            self.assertEqual(result['gnu_build_id'],value.hex())
            self.assertEqual(len(result['Image_notes']),2)
            changed=bytearray(image.read_bytes());changed[result['Image_notes'][1]['descriptor_offset']]^=1
            image.write_bytes(changed)
            self.assertNotEqual(repro.image_build_id(native,image)['Image_notes'],result['Image_notes'])
            changed[result['Image_notes'][0]['descriptor_offset']]^=1;image.write_bytes(changed)
            with self.assertRaisesRegex(ValueError,'no matching'):repro.image_build_id(native,image)

    def test_missing_ambiguous_or_truncated_notes_cannot_claim_equal_build_id(self):
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'vmlinux'
            for values in ([],[bytes(20),bytes([1])*20],[bytes(32)]):
                data,_=notes_fixture(values);path.write_bytes(data)
                with self.assertRaises(ValueError):repro.elf_build_id(path)
            data,_=notes_fixture([bytes(20)]);path.write_bytes(data[:-64])
            with self.assertRaises(ValueError):repro.elf_build_id(path)


if __name__=='__main__':unittest.main()
