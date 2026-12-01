# SPDX-License-Identifier: Apache-2.0
"""One source-built generic Wi-Fi HAL replacement, never the GSI fallback."""
from pathlib import Path
import assemble
import inventory
import los_outputs
TARGET='vendor/lib64/a9-wifi/hal/libwifi-hal.so'
MODULE='a9_rc1m_wifi_hal'

def resolve(profile,los,catalog):
    claim=catalog['files'].get(TARGET,{})
    if claim.get('module')!=MODULE:return {},{}
    config=profile.get('wifi_native')
    if not config:return {},{}
    records={}
    def checked(path,digest=None):
        path=Path(path)
        if not path.is_file() or path.is_symlink():raise ValueError('Wi-Fi native regular input required')
        actual=inventory.sha(path)
        if digest and actual!=digest:raise ValueError('Wi-Fi native input changed: '+str(path))
        records[str(path)]=actual;return path
    plan_path=checked(config['plan']['path'],config['plan']['sha256']);plan=assemble.load(plan_path)
    if plan.get('schema')!=1 or plan.get('kind')!='los-native-wifi-plan':raise ValueError('Wi-Fi plan differs')
    receipt=Path(config['receipt'])
    if not receipt.is_file():return {},records
    proof=assemble.load(checked(receipt,config.get('receipt_sha256')))
    if (proof.get('schema')!=1 or proof.get('kind')!='los-native-wifi' or proof.get('status')!='PASS'
            or proof.get('restored_shared_sources') is not True or proof.get('materialized') is not False
            or proof.get('plan_sha256')!=config['plan']['sha256'] or proof.get('controls')!=plan['controls']
            or proof.get('source_commit')!=plan['source_commit'] or proof.get('container_image')!=plan['container_image']
            or proof.get('module')!=MODULE or proof.get('shipped_target')!=TARGET
            or proof.get('source_manifest_sha256')!=los['inputs']['source_manifest_sha256']):
        raise ValueError('completed restored Wi-Fi producer/source identity differs')
    if claim['bucket']!='LOS' or claim['producer_kinds']!=['los']:raise ValueError('Wi-Fi native catalog differs')
    baseline=checked(plan['baseline_completion'],proof['baseline_completion_sha256'])
    if assemble.load(baseline)!=los:raise ValueError('Wi-Fi baseline completion differs')
    for path,digest in plan['controls'].items():checked(path,digest)
    if set(proof['files'])!={'payload','metadata','probe','notice'}:raise ValueError('Wi-Fi native artifact selection differs')
    files={n:checked(r['path'],r['sha256']) for n,r in proof['files'].items()}
    root=(receipt.parent/'native-outputs').resolve()
    if files['payload'].resolve()!=root/'libwifi-hal.so' or files['metadata'].resolve()!=root/'meta_lic':raise ValueError('Wi-Fi payload/metadata root differs')
    if los_outputs.metadata(files['metadata']).get('module_name')!=[MODULE]:raise ValueError('Wi-Fi producer metadata module differs')
    row={'kind':'los','producer_root':str(root),'source':'libwifi-hal.so','sha256':proof['files']['payload']['sha256'],
         'module':MODULE,'producer_metadata':str(files['metadata']),'producer_metadata_sha256':proof['files']['metadata']['sha256'],
         'native_build_receipt_sha256':records[str(receipt)],'source_trace':{'plan_sha256':config['plan']['sha256'],
             'source_commit':proof['source_commit'],'module':MODULE,'legacy_backend':'Goldfish generic Netlink/RTM_GETLINK; source-built, not fallback'}}
    return {TARGET:row},records
