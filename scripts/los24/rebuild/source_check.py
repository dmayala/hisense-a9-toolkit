#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Verify prepared source trees without touching their Git indexes or objects."""
import json
import os
import re
from pathlib import Path
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent


def api_contract(aidl, sources):
    def clean(text):
        return re.sub(r'//[^\n]*|/\*.*?\*/', '', text, flags=re.S)
    required = set()
    for text in sources:
        for match in re.finditer(r'\.((?:eink[A-Z]|getEink|requestEink)[A-Za-z0-9_]*)\b', clean(text)):
            name = match[1]
            required.add('get'+name[0].upper()+name[1:] if name.startswith('eink') else name)
    if not required:
        raise ValueError('required A9Parts API inventory is empty')
    declarations = {m[2]:(m[1], m[3].strip()) for m in
                    re.finditer(r'\b(\w+)\s+(\w+)\s*\(([^;{}]*)\)\s*;', clean(aidl))}
    for name in sorted(required):
        if name not in declarations:
            raise ValueError('missing IWindowManager.'+name)
        if name == 'getEinkRefreshFocusedUid' and declarations[name] != ('int', ''):
            raise ValueError('getEinkRefreshFocusedUid must return int without arguments')
    return sorted(required)


def check_api(android, device):
    aidl = (Path(android)/'frameworks/base/core/java/android/view/IWindowManager.aidl').read_text()
    sources = [p.read_text() for p in (Path(device)/'parts/src').rglob('*')
               if p.suffix in ('.kt', '.java')]
    return api_contract(aidl, sources)


def prepared_tree(project):
    project = Path(project).resolve()
    def git(*args, env=None):
        return sp.check_output(['git', '-C', str(project), *args], env=env).decode().strip()
    objects = Path(git('rev-parse', '--git-path', 'objects'))
    if not objects.is_absolute():
        objects = project/objects
    with tempfile.TemporaryDirectory(prefix='rc1-source-check-') as temp:
        temp = Path(temp)
        (temp/'objects').mkdir()
        env = dict(os.environ, GIT_INDEX_FILE=str(temp/'index'),
                   GIT_OBJECT_DIRECTORY=str(temp/'objects'),
                   GIT_ALTERNATE_OBJECT_DIRECTORIES=str(objects.resolve()))
        git('read-tree', 'HEAD', env=env)
        git('add', '--all', env=env)
        return git('write-tree', env=env)


def check(android, rows=None):
    if rows is None:
        rows = json.loads((HERE/'local-projects.json').read_text())
    result = {}
    for row in rows:
        if row.get('expected_tree'):
            actual = prepared_tree(Path(android)/row['path'])
            if actual != row['expected_tree']:
                raise ValueError('prepared source tree differs: '+row['path'])
            result[row['path']] = actual
    if not result:
        raise ValueError('required prepared source inventory is empty')
    return result
