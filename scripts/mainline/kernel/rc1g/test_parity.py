# SPDX-License-Identifier: GPL-2.0-only
import copy
import json
from pathlib import Path
import struct
import tempfile
import unittest
import parity

HERE=Path(__file__).resolve().parent


def power_fixture(flags,size=1504):
    data=bytearray(4096);data[:6]=b'\x7fELF\x02\x01'
    struct.pack_into('<H',data,18,183);struct.pack_into('<Q',data,40,2048)
    struct.pack_into('<HHH',data,58,64,5,0)
    names=b'\0_text\0gcc_vcodec0_gdsc\0';data[1800:1800+len(names)]=names
    rows=[(0,0,0,0,0,0,0,0,0,0),(0,1,2,0x1000,128,64,0,0,4,0),
        (0,1,3,0x1040,192,1504,0,0,8,0),(0,3,0,0,1800,len(names),0,0,1,0),
        (0,2,0,0,1900,72,3,0,8,24)]
    for i,row in enumerate(rows):struct.pack_into('<IIQQQQIIQQ',data,2048+i*64,*row)
    struct.pack_into('<IBBHQQ',data,1924,1,0,0,1,0x1000,0)
    struct.pack_into('<IBBHQQ',data,1948,7,1,0,2,0x1040,size)
    struct.pack_into('<H',data,192+1442,flags)
    raw=bytearray(2048);struct.pack_into('<H',raw,64+1442,flags)
    return data,raw


class R7Parity(unittest.TestCase):
    def test_actual_image_provider_flag_rejects_the_r6_zero_default(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);elf=root/'vmlinux';image=root/'Image'
            for flags in (0,512):
                data,raw=power_fixture(flags);elf.write_bytes(data);image.write_bytes(raw)
                if flags:self.assertEqual(parity.video_power_image(elf,image)['flags'],512)
                else:
                    with self.assertRaisesRegex(ValueError,'HW_CTRL_TRIGGER'):parity.video_power_image(elf,image)
            data,raw=power_fixture(512);elf.write_bytes(data);raw[1507]=0;image.write_bytes(raw)
            with self.assertRaisesRegex(ValueError,'vmlinux and Image'):parity.video_power_image(elf,image)
            data,raw=power_fixture(512,size=1503);elf.write_bytes(data);image.write_bytes(raw)
            with self.assertRaisesRegex(ValueError,'struct layout'):parity.video_power_image(elf,image)

    def test_all103_source_alias_sets_match_r7_and_reproduce_the_r5_venus_failure(self):
        reference=json.loads((HERE/'r7-loader-metadata.json').read_text())
        baseline=json.loads((HERE/'r5-alias-baseline.json').read_text())
        ledger=json.loads((HERE/'r7-source-parity.json').read_text())
        self.assertEqual(len(reference),103)
        self.assertEqual(parity.alias_differences(reference,baseline['aliases']),{'venus-core.ko':{
            'missing':['of:N*T*Cqcom,sm6115-venus','of:N*T*Cqcom,sm6115-venusC*'],'added':[]}})
        # Independently measured R7 ELF aliases are the expectation. The new
        # source binding contract supplies the table, not an alias allowlist.
        body=ledger['files']['drivers/media/platform/qcom/venus/core.c']['bindings_after'][0][1]
        source='static const struct of_device_id venus_dt_match[] = {'+body+'};'
        actual=dict(baseline['aliases'],**{'venus-core.ko':parity.of_aliases(source,'venus_dt_match')})
        self.assertEqual(parity.alias_differences(reference,actual),{})
        actual['venus-core.ko']=actual['venus-core.ko'][:-1]
        self.assertIn('venus-core.ko',parity.alias_differences(reference,actual))

    def test_native_loader_metadata_checks_every_module_without_waiving_audio_or_adsp(self):
        reference=json.loads((HERE/'r7-loader-metadata.json').read_text())
        self.assertEqual(parity.loader_differences(reference,reference),{})
        actual=copy.deepcopy(reference)
        actual['snd-soc-a9-audio.ko']['depends'][0]+=',snd-soc-a9-aw87519'
        actual['qcom_q6v5_pas.ko']['parm']=[]
        actual['venus-core.ko']['alias']=actual['venus-core.ko']['alias'][:-1]
        differences=parity.loader_differences(reference,actual)
        self.assertEqual(set(differences),{'snd-soc-a9-audio.ko','qcom_q6v5_pas.ko','venus-core.ko'})
        del actual['venus-enc.ko']
        self.assertEqual(parity.loader_differences(reference,actual)['venus-enc.ko'],{'module_set':'missing'})

    def test_only_explicit_source_corrections_can_change_the_baseline(self):
        manifest={'same.c':'aaa','fixed.c':'bbb'}
        self.assertEqual(parity.manifest_digest(manifest,{'fixed.c'}),
            parity.manifest_digest(dict(manifest,**{'fixed.c':'changed'}),{'fixed.c'}))
        self.assertNotEqual(parity.manifest_digest(manifest,{'fixed.c'}),
            parity.manifest_digest(dict(manifest,**{'same.c':'changed'}),{'fixed.c'}))
        for table in ('static const struct of_device_id t[] = {{.name="x",.compatible="v,d"}};',
                      'static const struct of_device_id t[] = {};'):
            with self.assertRaises(ValueError):parity.of_aliases(table,'t')


if __name__=='__main__':unittest.main()
