#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Coordinator-container host APK verification using the freshly built apksigner."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess


def verify(plan,selection,tool,runner=subprocess.run):
    records={}
    for row in plan['outputs']:
        if not row['target'].endswith('.apk'):continue
        source=selection['records'][row['module']]['source']
        result=runner([str(tool),'verify','--verbose','--print-certs',source],text=True,capture_output=True)
        certs={value.lower() for value in re.findall(r'^(?:Signer #[0-9]+|V[0-9]+\.[0-9]+ Signer:) certificate SHA-256 digest: ([a-fA-F0-9]{64})$',result.stdout,re.M)}
        if result.returncode or certs!={plan['public_certificate_sha256']}:raise ValueError('signed APK verification/public certificate differs: '+row['target'])
        records[row['target']]={'status':'PASS','source':source,'sha256':hashlib.sha256(Path(source).read_bytes()).hexdigest(),'certificate_sha256':next(iter(certs)),'verifier_stdout':result.stdout}
    if len(records)!=2:raise ValueError('exact two RRO signatures required')
    return {'status':'PASS','tool_sha256':hashlib.sha256(tool.read_bytes()).hexdigest(),'outputs':records}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--plan',type=Path,required=True);p.add_argument('--selection',type=Path,required=True);p.add_argument('--tool',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    result=verify(json.loads(a.plan.read_text()),json.loads(a.selection.read_text()),a.tool)
    a.out.write_text(json.dumps(result,indent=2)+'\n')
if __name__=='__main__':main()
