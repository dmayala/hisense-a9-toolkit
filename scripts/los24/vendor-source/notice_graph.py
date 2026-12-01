#!/usr/bin/env python3
"""Coordinator-only native meta_lic snapshot; PASS means static graph captured.

Call snapshot only while the coordinator holds the LOS source/build lock. This
module neither takes that lock nor generates/qualifies a final vendor NOTICE.
source_loader must bind logical text paths to pinned source blobs/staged inputs.
"""
import hashlib
import json
import re
from pathlib import Path

STRINGS = {'package_name', 'module_name', 'module_types', 'module_classes',
           'projects', 'license_kinds', 'license_conditions', 'license_texts',
           'built', 'installed', 'sources'}
SINGLES = {'package_name', 'module_name', 'is_container'}
SCHEMA = {**{k: 'str' for k in STRINGS}, 'is_container': 'bool',
          'deps': {'file': 'str', 'annotations': 'str'},
          'install_map': {'from_path': 'str', 'container_path': 'str'}}
TOKEN = re.compile(r'''\s+|\#[^\n]*|//[^\n]*|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|[A-Za-z_][A-Za-z_0-9]*|[:{}<>\[\],;]''')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def string(token):
    """Decode protobuf text string escapes, refusing unknown escapes."""
    src, result, i = token[1:-1], [], 0
    simple = {'a': '\a', 'b': '\b', 'f': '\f', 'n': '\n', 'r': '\r',
              't': '\t', 'v': '\v', '\\': '\\', "'": "'", '"': '"', '?': '?'}
    while i < len(src):
        c = src[i]; i += 1
        if c != '\\':
            if c in '\r\n\x00': raise ValueError('unescaped control in string')
            result.append(c); continue
        if i == len(src): raise ValueError('incomplete escape')
        c = src[i]; i += 1
        if c in simple: result.append(simple[c]); continue
        if c in '01234567':
            value = c
            while i < len(src) and len(value) < 3 and src[i] in '01234567':
                value += src[i]; i += 1
            if int(value, 8) > 255: raise ValueError('invalid octal byte')
            result.append(chr(int(value, 8))); continue
        if c in 'xuU':
            size = {'x': 2, 'u': 4, 'U': 8}[c]; value = src[i:i+size]
            if len(value) != size or not re.fullmatch('[0-9a-fA-F]+', value):
                raise ValueError('invalid hexadecimal escape')
            result.append(chr(int(value, 16))); i += size; continue
        raise ValueError('unknown string escape')
    return ''.join(result)


def parse(text):
    tokens, pos = [], 0
    while pos < len(text):
        match = TOKEN.match(text, pos)
        if match is None: raise ValueError('unknown metadata syntax at offset ' + str(pos))
        token = match.group(); pos = match.end()
        if token.isspace() or token.startswith(('#', '//')): continue
        tokens.append(token)
    index = 0
    def message(schema, closing=None):
        nonlocal index
        row = {}
        while index < len(tokens) and tokens[index] != closing:
            key = tokens[index]; index += 1
            if key not in schema: raise ValueError('unknown metadata field: ' + key)
            kind = schema[key]
            if index < len(tokens) and tokens[index] == ':': index += 1
            elif not isinstance(kind, dict): raise ValueError('missing scalar colon')
            if index >= len(tokens): raise ValueError('missing metadata value')
            if isinstance(kind, dict):
                op = tokens[index]; index += 1
                if op not in ('{', '<'): raise ValueError('message required')
                value = message(kind, '}' if op == '{' else '>')
                if index >= len(tokens): raise ValueError('unterminated metadata message')
                index += 1
            elif kind == 'bool':
                token = tokens[index]; index += 1
                if token not in ('true', 'false'): raise ValueError('boolean required')
                value = token == 'true'
            else:
                parts = []
                while index < len(tokens) and tokens[index].startswith(('"', "'")):
                    parts.append(string(tokens[index])); index += 1
                if not parts: raise ValueError('quoted string required')
                value = ''.join(parts)
            row.setdefault(key, []).append(value)
            if index < len(tokens) and tokens[index] in (',', ';'): index += 1
        return row
    result = message(SCHEMA)
    if index != len(tokens): raise ValueError('unconsumed metadata syntax')
    if any(len(result.get(k, [])) > 1 for k in SINGLES):
        raise ValueError('duplicate singular metadata field')
    for dep in result.get('deps', []):
        if len(dep.get('file', [])) != 1: raise ValueError('one dependency file required')
        if any(a not in ('dynamic', 'toolchain') for a in dep.get('annotations', [])):
            raise ValueError('unknown dependency annotation')
    for mapping in result.get('install_map', []):
        if any(len(mapping.get(k, [])) > 1 for k in mapping): raise ValueError('duplicate install_map field')
    return result


def logical(value):
    if not isinstance(value, str) or not value or '\\' in value or any(ord(c) < 32 for c in value):
        raise ValueError('invalid logical path')
    p = Path(value)
    if p.is_absolute() or '..' in p.parts or str(p) != value or value == '.':
        raise ValueError('noncanonical logical path: ' + value)
    return value


def regular_bytes(path):
    path = Path(path)
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('symlink input refused: ' + str(path))
    if not path.exists(): raise FileNotFoundError(str(path))
    if not path.is_file(): raise ValueError('regular input required: ' + str(path))
    return path.read_bytes()


def snapshot(root, out, roots, source_loader):
    """Capture static license closure or return exact missing metadata/text paths.

    Hash/parse/source identity failures raise ValueError. Missing files yield
    PENDING. A caller must not treat PASS as final payload/license qualification.
    """
    root, out = Path(root).absolute(), Path(out).absolute()
    if any(p.is_symlink() for p in (root, *root.parents, out, *out.parents)):
        raise ValueError('root/output symlink refused')
    if out == root or out.is_relative_to(root): raise ValueError('snapshot output must be outside LOS source')
    selected, root_rows = {}, []
    for entry in roots:
        if set(entry) - {'original', 'path', 'sha256'}: raise ValueError('unknown root key')
        name = logical(entry['original'])
        if not name.endswith('/meta_lic'): raise ValueError('meta_lic root required')
        expected = entry.get('sha256')
        if expected is not None and not re.fullmatch('[a-f0-9]{64}', expected): raise ValueError('invalid root hash')
        row = dict(original=name, path=str(Path(entry['path']).absolute()), sha256=expected)
        root_rows.append(row)
        selected.setdefault(name, []).append(row)
    if not root_rows: raise ValueError('at least one root required')
    out.mkdir(parents=True, exist_ok=False)
    (out/'metadata').mkdir(); (out/'license-texts').mkdir()
    graph = dict(status='PENDING', roots=root_rows, nodes={}, licenses={}, missing=[],
                 qualification='PASS means static metadata graph captured only. All native license conditions are preserved and require final per-destination license disposition. Source/payload, owner, kernel and FOSS bindings remain outside this snapshot; no final vendor NOTICE or license approval is claimed.')
    missing = set()
    def absent(kind, name): missing.add((kind, name))
    queue = list(dict.fromkeys(r['original'] for r in root_rows))
    seen = set()
    while queue:
        name = queue.pop(0)
        if name in seen: continue
        seen.add(name)
        entries = selected.get(name, [dict(path=str(root/name), sha256=None)])
        captures = []
        for entry in entries:
            try: data = regular_bytes(entry['path'])
            except FileNotFoundError:
                absent('metadata', name); continue
            actual = digest(data)
            if entry['sha256'] is not None and actual != entry['sha256']:
                raise ValueError('root metadata hash differs: ' + name)
            captures.append((data, actual, entry['path']))
        if not captures: continue
        if len({r[1] for r in captures}) != 1: raise ValueError('conflicting metadata copies: ' + name)
        data, actual, path = captures[0]
        fields = parse(data.decode('utf-8'))
        if not fields: raise ValueError('empty metadata: ' + name)
        conditions = fields.get('license_conditions', [])
        if any(c in ('proprietary', 'not_allowed') for c in conditions):
            raise ValueError('forbidden license condition: ' + name)
        dst = 'metadata/' + digest(name.encode()) + '.meta_lic'
        (out/dst).write_bytes(data)
        node = dict(original=name, input_paths=[r[2] for r in captures], sha256=actual,
                    snapshot=dst, fields=fields, static_deps=[], skipped_dynamic=[], skipped_toolchain=[])
        graph['nodes'][name] = node
        for dep in fields.get('deps', []):
            target = logical(dep['file'][0])
            if not target.endswith('/meta_lic') or Path(target).parts[0] != Path(name).parts[0]:
                raise ValueError('dependency outside metadata output tree: ' + target)
            # AOSP compliance/policy_policy.go: toolchain edges are build tools,
            # not derivation dependencies. Preserve them separately from runtime edges.
            annotations = dep.get('annotations', [])
            key = ('skipped_dynamic' if 'dynamic' in annotations else
                   'skipped_toolchain' if 'toolchain' in annotations else 'static_deps')
            if target not in node[key]: node[key].append(target)
            if key == 'static_deps': queue.append(target)
        for value in fields.get('license_texts', []):
            filename, sep, attribution = value.partition(':')
            filename = logical(filename)
            key = json.dumps([filename, attribution], ensure_ascii=True)
            if key in graph['licenses']:
                graph['licenses'][key]['nodes'].append(name); continue
            try: loaded = source_loader(filename)
            except FileNotFoundError:
                absent('license_text', filename); continue
            if not isinstance(loaded, dict) or set(loaded) != {'data', 'provenance'}:
                raise ValueError('license loader must return data and provenance')
            text, provenance = loaded['data'], loaded['provenance']
            if not isinstance(text, bytes) or not text.strip(): raise ValueError('empty/nonbytes license: ' + filename)
            if not isinstance(provenance, dict) or not provenance: raise ValueError('source provenance required: ' + filename)
            json.dumps(provenance, allow_nan=False)
            text_hash = digest(text); output = 'license-texts/' + text_hash + '.txt'
            if not (out/output).exists(): (out/output).write_bytes(text)
            graph['licenses'][key] = dict(path=filename, attribution=attribution if sep else '',
                sha256=text_hash, bytes=len(text), provenance=provenance, snapshot=output, nodes=[name])
    graph['missing'] = [dict(kind=k, path=p) for k, p in sorted(missing)]
    graph['status'] = 'PENDING' if missing else 'PASS'
    (out/'graph.json').write_text(json.dumps(graph, indent=2, allow_nan=False)+'\n')
    return graph
