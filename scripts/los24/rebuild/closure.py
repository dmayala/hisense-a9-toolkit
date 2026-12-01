#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Conservative RC1 input closure audit. Unknown reads are failures, never proof.

Static source walking inventories read sites and local imports. It cannot prove
arbitrary dynamic Python/shell inputs. A full build additionally requires a
complete filesystem-access trace for every manifest stage and verified upstream
materialization receipts. Current donor/prebuilt recipes intentionally fail.
"""
import sys
sys.dont_write_bytecode = True
import ast
import hashlib
import json
from pathlib import Path
import re

EXTERNAL = re.compile(r'(?:/home/[^/\s]+/(?:A9|\.cache)|/share/build|/nix/store|/tmp/)[^\s\"\x27]*')
READ = {'read_text','read_bytes','open','ZipFile','copyfile','copy2','copytree','check_output','Popen','run','call','mmap','iterdir','rglob','glob','stat','lstat','readlink','exec','eval'}


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def tree_identity(root):
    rows = {}
    for path in sorted(Path(root).rglob('*')):
        name = path.relative_to(root).as_posix()
        if path.is_symlink(): rows[name] = 'symlink:'+str(path.readlink())
        elif path.is_file(): rows[name] = sha(path)
    return hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(',',':')).encode()).hexdigest(), len(rows)


def resolve(source, roots):
    space, name = source.split(':',1)
    if space not in roots or Path(name).is_absolute() or '..' in Path(name).parts:
        raise ValueError('undeclared/unsafe source namespace: '+source)
    path = (roots[space]/name).resolve()
    if not path.is_relative_to(roots[space].resolve()):
        raise ValueError('source symlink escapes declared tree: '+source)
    return path


def walk_sources(entries, roots):
    todo = list(entries); seen = set(); files = []; references = []; unresolved = []; missing = []
    while todo:
        source = todo.pop()
        if source in seen: continue
        seen.add(source)
        try: path = resolve(source,roots)
        except ValueError as error:
            missing.append({'source':source,'reason':str(error)});continue
        if not path.is_file():
            missing.append({'source':source,'reason':'recipe absent from selected public tree'});continue
        files.append({'source':source,'sha256':sha(path)})
        if path.suffix != '.py':
            # Shell expansion/sourced files require the runtime trace. Do not
            # pretend a regex scan proves all shell inputs.
            unresolved.append({'source':source,'line':1,'reason':'non-Python recipe requires complete traced file reads'})
            continue
        text = path.read_text()
        try: tree = ast.parse(text)
        except SyntaxError:
            unresolved.append({'source':source,'line':1,'reason':'recipe parse failed'});continue
        namespace = source.split(':',1)[0]
        for node in ast.walk(tree):
            if isinstance(node,(ast.Import,ast.ImportFrom)):
                names = [n.name for n in node.names] if isinstance(node,ast.Import) else [node.module or '']
                for name in names:
                    candidate = path.parent/(name.replace('.','/')+'.py')
                    if candidate.is_file() and candidate.is_relative_to(roots[namespace]):
                        todo.append(namespace+':'+candidate.relative_to(roots[namespace]).as_posix())
            if isinstance(node,ast.Constant) and isinstance(node.value,str):
                # Literal host dependencies are definite closure hazards;
                # retain only fingerprints in public-ready reports. This
                # includes output defaults: they cannot silently escape work/.
                for match in EXTERNAL.finditer(node.value):
                    value = match.group()
                    references.append({'source':source,'line':node.lineno,
                        'kind':'external host path literal; may be input or output',
                        'path_class':'private-cache' if '/A9-build/' in value or '/.cache/' in value else 'host-absolute',
                        'value_sha256':hashlib.sha256(value.encode()).hexdigest()})
                # Subprocess commands often name local scripts through a
                # command table, rather than Python imports. Walk those too.
                if node.value.endswith(('.py','.sh','.cpp','.c','.json')) and not Path(node.value).is_absolute():
                    candidate=(path.parent/node.value).resolve()
                    if candidate.is_file() and candidate.is_relative_to(roots[namespace].resolve()):
                        todo.append(namespace+':'+candidate.relative_to(roots[namespace].resolve()).as_posix())
                # Walk explicit repo-relative dynamic-load targets as well.
                if node.value.startswith('scripts/') and node.value.endswith(('.py','.sh')):
                    target = 'toolkit:'+node.value
                    if target not in seen:todo.append(target)
            if isinstance(node,ast.Call):
                name = node.func.attr if isinstance(node.func,ast.Attribute) else node.func.id if isinstance(node.func,ast.Name) else ''
                if name in READ:
                    unresolved.append({'source':source,'line':node.lineno,'reason':'read/process site requires full stage trace','operation':name})
    return {'files':sorted(files,key=lambda r:r['source']),'external_literals':references,
            'dynamic_read_sites':unresolved,'missing_recipes':missing,
            'static_is_complete_runtime_proof':False}


def audit(roots, manifest, component):
    reference = json.loads((component/manifest['reference_exports']).read_text())
    violations = []; identities = {}
    for name, expected in reference.items():
        if name not in roots or not roots[name].is_dir():
            violations.append({'code':'MISSING_EXPORT','component':name});continue
        digest, count = tree_identity(roots[name]);identities[name]={'tree_sha256':digest,'files':count}
        if digest != expected['tree_sha256']:
            violations.append({'code':'EXPORT_IDENTITY_CHANGED','component':name,'expected':expected['tree_sha256'],'actual':digest})
        for p in roots[name].rglob('*'):
            if p.is_symlink() and not p.resolve().is_relative_to(roots[name].resolve()):
                violations.append({'code':'EXPORT_SYMLINK_ESCAPE','component':name,'path':p.relative_to(roots[name]).as_posix()})
    walked = walk_sources(manifest['audit_entries'],roots)
    for row in walked['external_literals']:violations.append(dict(code='LEGACY_HOST_PATH',**row))
    for row in walked['missing_recipes']:violations.append(dict(code='MISSING_RECIPE',**row))
    for namespace, field in (('toolkit','required_source_updates'),('device','required_device_updates')):
        root = roots.get(namespace)
        if root:
            for name, expected in manifest.get(field,{}).items():
                p = root/name
                if not p.is_file() or sha(p) != expected:
                    violations.append({'code':'STALE_PUBLIC_RECIPE','source':namespace+':'+name,
                        'fix':'merge the committed RC1-G/D2/public-source changes and freeze fresh exports'})
    for stage in manifest['stages']:
        if stage.get('blocker'):
            violations.append({'code':'MISSING_PRODUCER','stage':stage['id'],'reason':stage['blocker']})
    for issue in json.loads((component/'violations.json').read_text()):
        if issue['status']=='OPEN': violations.append(dict(code=issue['id'],reason=issue['fact'],fix=issue['fix']))
    violations.append({'code':'NO_FULL_REBUILD_PROOF','reason':'no complete traced clean tuple build, producer receipts or final tuple validation supplied'})
    return {'schema':1,'status':'FAIL','REL2_R3':'OPEN','REL2_R17':'OPEN','scope':'selected public RC1 recipes; conservative source walk plus known producer graph',
        'export_identities':identities,'source_walk':walked,'violations':violations,
        'qualification':'Static walking cannot prove every runtime read; unknown sites and absent complete stage traces block PASS.'}


def check_accesses(events, roots, fresh_work):
    """Check normalized complete file-access evidence, including symlink targets.

    Host collector must report canonical paths and failed/unresolved events.
    Work is a previously empty owned output, never a cache/input allowance.
    """
    allowed = [p.resolve() for p in roots.values()]
    work = Path(fresh_work).resolve(); violations=[];count=0
    for event in events:
        count += 1
        if event.get('unresolved') or event.get('truncated') or not event.get('path'):
            violations.append({'event':count,'reason':'unresolved/truncated file access'});continue
        path = Path(event['path'])
        if not path.is_absolute():
            violations.append({'event':count,'reason':'noncanonical file access'});continue
        actual = path.resolve()
        if not any(actual.is_relative_to(root) for root in allowed) and not actual.is_relative_to(work):
            violations.append({'event':count,'reason':'input outside approved trees/upstream/owner/fresh outputs',
                'path_sha256':hashlib.sha256(str(actual).encode()).hexdigest()})
    if not count:violations.append({'reason':'empty access inventory'})
    return {'status':'FAIL' if violations else 'PASS','events':count,'violations':violations,
        'scope':'path-boundary check only; does not assert collector completeness, upstream provenance, clean build or final validation'}
