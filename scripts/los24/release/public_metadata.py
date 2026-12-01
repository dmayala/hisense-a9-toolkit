# SPDX-License-Identifier: Apache-2.0
"""Portable public provenance. Acquisition paths belong in private receipts."""
import hashlib
import re


def portable(value):
    if isinstance(value,dict):
        return {k:portable(v) for k,v in value.items() if k not in ('assembly_input_paths','input_paths')}
    if isinstance(value,list): return [portable(v) for v in value]
    if isinstance(value,str):
        return re.sub(r'/(?:home|share|tmp|nix/store)/[^\s\x00"<>]+',
            lambda m:'external-input:sha256:'+hashlib.sha256(m[0].encode()).hexdigest(),value)
    return value


def restore_manifest(assembly,base_sha256,inventory_sha256,files,expected):
    return portable({'schema':2,'scope':'owner-local only; files below are absent from public payload',
        'owner_inventory_sha256':inventory_sha256,'base_sha256':base_sha256,
        'files':files,'expected_full_file_inventory':expected,
        'full_tuple_sha256':assembly['images'],'assembly_inputs':assembly['inputs'],
        'public_linux_firmware':assembly.get('public_linux_firmware')})
