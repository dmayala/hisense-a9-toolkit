#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Strict final NOTICE closure renderer from explicit coordinator claims.

No payload/source scanning, license inference, owner text access, or build occurs.
The coordinator must supply receipt-bound payload identity, full pinned license
texts, and the complete static metadata closure for every declared native root.
"""
from __future__ import annotations
import gzip
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import xml.etree.ElementTree as ET

NOTICE = 'vendor/etc/NOTICE.xml.gz'
HEX = re.compile(r'[a-f0-9]{64}')

class Pending(ValueError):
    """Coverage cannot be rendered; .missing contains explicit unmet claims."""
    def __init__(self, missing):
        self.missing = sorted(set(missing))
        super().__init__('NOTICE pending: ' + '; '.join(self.missing))

def digest(data):
    return hashlib.sha256(data).hexdigest()

def source_notice_text(data):
    """Decode a complete pinned source notice for XML display without replacement.

    Valid UTF-8 sequences are retained. Each byte rejected by the UTF-8 decoder
    is mapped to its Latin-1 codepoint, preserving legacy copyright glyphs.
    This changes only the display encoding, never the accepted source file.
    Callers must retain source_bytes_sha256 and encoding in provenance, keep
    the original file/hash descriptor, and use sha256 for rendered text links.
    No U+FFFD substitution or truncation is performed.
    """
    if not isinstance(data, bytes):
        raise ValueError('original source bytes required')
    decoded = data.decode('utf-8', errors='surrogateescape')
    legacy = any(0xdc80 <= ord(c) <= 0xdcff for c in decoded)
    text = ''.join(chr(ord(c)-0xdc00) if 0xdc80 <= ord(c) <= 0xdcff else c for c in decoded)
    return dict(text=text, sha256=digest(text.encode('utf-8')),
                source_bytes_sha256=digest(data),
                encoding='utf8-with-legacy-latin1-bytes' if legacy else 'utf8')


def canonical(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False,
                       separators=(',', ':')) + '\n').encode()

def path(value):
    if not isinstance(value, str) or not value or value.startswith('/') or any(
            p in ('', '.', '..') for p in value.split('/')) or '\\' in value or any(ord(c) < 32 for c in value):
        raise ValueError('safe relative path required')
    return value

def sha(value):
    if not isinstance(value, str) or not HEX.fullmatch(value):
        raise ValueError('full SHA256 required')
    return value

def pinned(provenance):
    if not isinstance(provenance, dict) or not provenance:
        return False
    # Provenance semantics are supplied by the coordinator's typed source loader.
    # A bare source label/path is not a pin. Keep the complete record in ledger.
    for key, value in provenance.items():
        if isinstance(value, dict) and pinned(value):
            return True
        if isinstance(value, str) and ((key.endswith('sha256') and HEX.fullmatch(value)) or
                                      (key == 'revision' and re.fullmatch('[a-f0-9]{40}', value))):
            return True
    return False

def required(catalog):
    rows = catalog.get('files')
    if not isinstance(rows, dict):
        raise ValueError('catalog.files mapping required')
    omissions = [str(PurePosixPath('vendor') / p) for p in catalog.get('omit_directories', [])]
    for value in omissions:
        path(value)
    return {path(p): row for p, row in rows.items()
            if p != NOTICE and row.get('bucket') != 'omit' and
            not any(p == d or p.startswith(d + '/') for d in omissions)}

def render(catalog, payloads, claims, out):
    """Render final NOTICE and a complete coverage ledger, or raise Pending.

    `payloads` and `claims` must have exactly the required catalog target set.
    Payload values are singular producer dicts, never duplicate lists. Native
    metadata obligations are supplied as `native_metadata` [{path,sha256}].
    A texts claim carries `metadata` nodes with the same path/hash, explicit
    `static_deps` [{path,sha256}], and notice text hashes in `notices`.
    Notice claims contain {path,sha256,package,text,provenance}; text is UTF-8.
    A special disposition never overrides a native metadata obligation.
    """
    rows = required(catalog)
    if not rows:
        raise Pending(['empty required catalog'])
    missing = []
    for name, values in [('payload', payloads), ('claim', claims)]:
        if not isinstance(values, dict):
            raise ValueError(name + ' mapping required')
        missing += [name + ':' + p for p in rows.keys() - values.keys()]
        missing += ['unexpected ' + name + ':' + p for p in values.keys() - rows.keys()]
    if missing:
        raise Pending(missing)
    contents, ledger_rows, entries = {}, {}, []
    for target in sorted(rows):
        row, payload, claim = rows[target], payloads[target], claims[target]
        if not isinstance(payload, dict) or not isinstance(claim, dict):
            missing.append(target + ': exactly one producer/claim required'); continue
        try:
            actual = sha(payload['sha256']); receipt = sha(payload['receipt_sha256'])
            if not isinstance(payload['kind'], str) or not payload['kind']:
                raise ValueError('producer kind required')
            if sha(claim['sha256']) != actual:
                raise ValueError('claim/payload hash drift')
            disposition = claim['disposition']
            notices = claim.get('notices', [])
            if not isinstance(notices, list):
                raise ValueError('notice list required')
            local = set(); texts = []
            for notice in notices:
                name = path(notice['path']); hashed = sha(notice['sha256'])
                text = notice['text']; package = notice['package']
                if not isinstance(text, str) or not text.strip() or '\x00' in text:
                    raise ValueError('nonempty full license text required')
                if text.strip() in {name, PurePosixPath(name).name} or re.fullmatch(r'https?://\S+', text.strip()):
                    raise ValueError('license pointer is not full text')
                if not isinstance(package, str) or not package.strip() or any(ord(c) < 32 for c in package) or not pinned(notice.get('provenance')):
                    raise ValueError('license package and pinned source provenance required')
                data = text.encode('utf-8')
                # XML 1.0 cannot preserve arbitrary control characters verbatim.
                if any((ord(c) < 32 and c not in '\t\n\r') or ord(c) in (0xfffe, 0xffff) for c in text):
                    raise ValueError('license contains non-XML text')
                if digest(data) != hashed:
                    raise ValueError('license source hash drift')
                key = (name, hashed, package)
                if key in local:
                    raise ValueError('duplicate license claim')
                local.add(key)
                if hashed in contents and contents[hashed] != data:
                    raise ValueError('conflicting text digest')
                contents[hashed] = data
                texts.append(dict(path=name, sha256=hashed, package=package,
                                  provenance=notice['provenance']))
            roots = payload['native_metadata']
            nodes = claim.get('metadata', [])
            if not isinstance(roots, list) or not isinstance(nodes, list):
                raise ValueError('metadata lists required')
            index = {}
            for node in nodes:
                name = path(node['path']); hashed = sha(node['sha256'])
                if name in index:
                    raise ValueError('duplicate metadata claim')
                if not pinned(node.get('provenance')):
                    raise ValueError('metadata source snapshot pin required')
                index[name] = node
            seen, queue = set(), list(roots)
            while queue:
                obligation = queue.pop()
                name = path(obligation['path']); hashed = sha(obligation['sha256'])
                if name not in index or index[name]['sha256'] != hashed:
                    raise ValueError('uncovered source/meta dependency: ' + name)
                if name in seen:
                    continue
                seen.add(name); node = index[name]
                refs = node.get('notices')
                if not isinstance(refs, list) or not refs or not set(refs) <= {t['sha256'] for t in texts}:
                    raise ValueError('metadata node has uncovered license texts: ' + name)
                deps = node.get('static_deps')
                if not isinstance(deps, list):
                    raise ValueError('explicit static dependency list required: ' + name)
                queue.extend(deps)
            if set(index) != seen:
                raise ValueError('metadata claims outside native root closure')
            if roots and disposition != 'texts':
                raise ValueError('native metadata cannot use special disposition')
            if disposition == 'texts':
                if not texts:
                    raise ValueError('nonempty full license text coverage required')
                for text in texts:
                    entries.append((target, text['sha256'], text['package']))
            elif disposition == 'owner-input':
                owner = claim.get('owner_receipt', {})
                if row.get('bucket') != 'owner' or payload['kind'] != 'owner' or notices or nodes:
                    raise ValueError('owner disposition requires catalog owner and no invented texts')
                if owner.get('kind') != 'owner' or owner.get('status') != 'PASS':
                    raise ValueError('typed passing owner receipt required')
                if sha(owner['receipt_sha256']) != receipt or sha(owner['sha256']) != actual:
                    raise ValueError('owner receipt/output hash drift')
                if sha(owner['source_lock_sha256']) != sha(payload['source_lock_sha256']):
                    raise ValueError('owner source lock drift')
            elif disposition == 'generated-no-text':
                if row.get('bucket') != 'generated-empty' or payload['kind'] != 'empty' or actual != digest(b'') or notices or nodes:
                    raise ValueError('no-text disposition only for actual generated-empty files')
            else:
                raise ValueError('unknown license disposition')
            ledger_rows[target] = dict(payload=payload, claim=claim,
                                       covered_metadata=sorted(seen), notices=texts)
        except (KeyError, TypeError, ValueError) as exc:
            missing.append(target + ': ' + str(exc))
    if missing:
        raise Pending(missing)
    if not entries:
        raise Pending(['final NOTICE would contain no full license texts'])
    # Android NOTICE contentId is the MD5 of the complete verbatim UTF-8 text.
    ids = {s: hashlib.md5(data).hexdigest() for s, data in contents.items()}
    if len(set(ids.values())) != len(ids):
        raise Pending(['NOTICE contentId collision'])
    xml = ET.Element('licenses')
    for target, hashed, package in sorted(set(entries)):
        node = ET.SubElement(xml, 'file-name', {'contentId': ids[hashed], 'lib': package})
        node.text = target
    for hashed in sorted(contents, key=lambda s: ids[s]):
        node = ET.SubElement(xml, 'file-content', {'contentId': ids[hashed]})
        node.text = contents[hashed].decode('utf-8')
    raw = ET.tostring(xml, encoding='utf-8', xml_declaration=True).replace(b'\r', b'&#13;') + b'\n'
    compressed = gzip.compress(raw, compresslevel=9, mtime=0)
    ledger = dict(schema=1, status='COMPLETE', catalog_sha256=digest(canonical(catalog)),
                  required_count=len(rows), targets=ledger_rows,
                  notice_sha256=digest(compressed))
    ledger_data = canonical(ledger)
    receipt = dict(kind='final-vendor-notice', status='PASS',
                   coverage_sha256=digest(ledger_data), required_count=len(rows),
                   targets=sorted(rows),
                   notice=dict(path=NOTICE, sha256=digest(compressed), bytes=len(compressed)),
                   ledger=dict(path='coverage.json', sha256=digest(ledger_data), bytes=len(ledger_data)))
    out = Path(out)
    if out.exists() or out.is_symlink():
        raise ValueError('fresh NOTICE output directory required')
    out.mkdir(parents=True)
    (out/'NOTICE.xml.gz').write_bytes(compressed)
    (out/'coverage.json').write_bytes(ledger_data)
    (out/'receipt.json').write_bytes(canonical(receipt))
    return receipt
