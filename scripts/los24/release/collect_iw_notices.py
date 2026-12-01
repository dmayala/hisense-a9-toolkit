#!/usr/bin/env python3
"""COORDINATOR ONLY: recover fixed IW source inputs and complete licence texts.

Realises source paths, not an Android build or a phone command. The exact static
binary, derivations, patches and source archives form a reviewable attribution
bundle. No new tool version or fabricated blanket licence is selected.
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import shlex
import shutil
import subprocess as sp
import tarfile

STORE = Path('/nix/store')
IW = STORE/'x3sfpa9s31hf2chssl5fazc0gabk5xrg-iw-static-aarch64-unknown-linux-musl-6.17/bin/iw'
IW_SHA = '6a6951202b0e1120e7ba05fc57d7faec60790ede5614b5477c79fa386002703b'
DRVS = {
    'iw': ('i2lc4xzapbpcm4hmpnih1jdam02aaa4b-iw-static-aarch64-unknown-linux-musl-6.17.drv',
           '70bf6268d2a1a6e64a5ec8ff6ab70fa9ac41bef2c92f1225f3ce2c5bf919683d'),
    'libnl': ('60q0z9zgcb5l1sdqraqbwlcxazf4vz6w-libnl-static-aarch64-unknown-linux-musl-3.11.0.drv',
              'dbe540060af663365c2f7402047c2b418340fe9f6ce3a2e5bb4bd077049ffe9e'),
    'musl': ('yhjkb5kqxzjwbndhhpimz4wch96r76y4-musl-static-aarch64-unknown-linux-musl-1.2.5.drv',
             '37065090435d65d36aadd24a5e95fd19ad8a829828335e0ae139b7a7782273b7'),
    'gcc-runtime': ('60mc2s485bfvf3jm2g7m44h687c0v5ks-aarch64-unknown-linux-musl-gcc-14.3.0.drv',
                    '46745f22e80acb9c60679beb1b52f9765df666d56d99b529e98e7b05e4c9ba23'),
}


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        p.error('preserve prior evidence; use a new output directory')
    if sha(IW) != IW_SHA:
        p.error('retained iw differs from pinned output')
    a.out.mkdir(parents=True)
    texts = a.out/'texts'; texts.mkdir()
    sources = a.out/'sources'; sources.mkdir()
    rows = []
    for component, (name, pin) in DRVS.items():
        drv = STORE/name
        if sha(drv) != pin:
            raise ValueError('derivation changed: '+component)
        record = ast.literal_eval(drv.read_text()[7:-1])
        env = dict(record[-1])
        source = Path(env['src'])
        inputs = [source, *map(Path, env.get('patches', '').split())]
        for source_input in inputs:
            if not source_input.exists():
                command = ['nix-store', '--realise', str(source_input)]
                print('COORDINATOR-RUN: '+shlex.join(command), flush=True)
                sp.run(command, check=True)
        # Copy the complete exact corresponding source inputs, including musl
        # patches. Static libnl users can relink with modified library source.
        archive = sources/(component+('.tar.gz' if source.is_dir() else '-'+source.name.split('-',1)[1]))
        if source.is_dir():
            with tarfile.open(archive, 'w:gz') as dest:
                dest.add(source, arcname=component, recursive=True)
        else:
            shutil.copyfile(source, archive)
        patches = {}
        for patch in inputs[1:]:
            dest = sources/(component+'-'+patch.name)
            shutil.copyfile(patch, dest); patches[dest.name] = sha(dest)
        selected = {}
        with tarfile.open(archive, 'r:*') as src:
            for member in src:
                base = Path(member.name).name
                # Preserve full notices, not SPDX identifiers. Copyright lines
                # in other source files remain in the corresponding sources.
                if member.isfile() and (base.startswith(('COPYING', 'LICENSE', 'LICENCE', 'COPYRIGHT', 'NOTICE'))
                                        or base == 'RUNTIME.LIBRARY.EXCEPTION'):
                    relative = '/'.join(Path(member.name).parts[1:])
                    if not relative or '..' in Path(relative).parts:
                        raise ValueError('unsafe licence member')
                    dest = texts/component/relative; dest.parent.mkdir(parents=True, exist_ok=True)
                    data = src.extractfile(member).read()
                    if not data.strip():
                        continue
                    dest.write_bytes(data); selected[str(dest.relative_to(texts))] = sha(dest)
        if not selected:
            raise ValueError('no full licence text recovered: '+component)
        rows.append({'component': component, 'derivation': name, 'derivation_sha256': pin,
                     'source_store_path': str(source), 'source_archive': archive.name,
                     'source_archive_sha256': sha(archive), 'patches': patches, 'texts': selected,
                     'output_paths': record[0],
                     'build_configuration': {key:env[key] for key in (
                         'name', 'pname', 'version', 'configureFlags', 'makeFlags', 'buildPhase',
                         'postPatch', 'preConfigure', 'NIX_CFLAGS_COMPILE', 'NIX_LDFLAGS', 'stdenv',
                         'nativeBuildInputs', 'propagatedBuildInputs') if key in env}})
    (a.out/'iw-source-notices.json').write_text(json.dumps({
        'status': 'COLLECTED', 'binary_sha256': IW_SHA, 'components': rows,
        'qualification': 'exact retained Nix source/build inputs and full texts; not a newly executed rebuild or Android runtime test',
        'libnl_static_relink': 'complete library sources supplied; preserve the pinned iw/libnl build configuration and corresponding sources with public distribution'}, indent=2)+'\n')
    print('IW source and notice bundle collected; bind its hashes into release coverage before packaging.')


if __name__ == '__main__':
    main()
