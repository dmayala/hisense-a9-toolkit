"""Preserve real licence texts and verify notice coverage without guessing terms.

Exact inherited paths are evidence, not proof of complete provenance. A missing
component/source attribution stays unresolved and prevents final packaging.
No firmware, identifiers, private keys or native target code are copied here.
"""
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import tarfile
import stat
import xml.etree.ElementTree as ET

import artifacts as a
import plain_boot
import owner_scope
import public_metadata
import distribution_policy

ORIGINAL = '36a3fe3cd03eaa4af7765c285233508db3e286b2781dd9dfe3de6340a9ea10fe'
HERE = Path(__file__).resolve().parent
FILES = ('etc/NOTICE.xml.gz', 'etc/NOTICE.original.xml.gz', 'etc/NOTICE.rc1.tar.gz', 'etc/NOTICE.rc1-coverage.json',
         'etc/NOTICE.project-spdx.json')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def parse_notice(data):
    raw = gzip.decompress(data)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as error:
        raise ValueError('invalid generated NOTICE XML: '+str(error)) from error
    content = {}
    for row in root.findall('file-content'):
        key = row.attrib['contentId']
        if key in content or not ''.join(row.itertext()).strip():
            raise ValueError('duplicate or empty NOTICE content')
        content[key] = ''.join(row.itertext())
    records = root.findall('file-name')
    if not records or not content or any(row.attrib['contentId'] not in content for row in records):
        raise ValueError('empty NOTICE or dangling content ID')
    return root, content


def text_inputs():
    catalog = json.loads((HERE/'notices/catalog.json').read_text())
    texts = {}
    containers = {}
    supplement = os.environ.get('A9_NOTICE_SUPPLEMENT')
    bundled = {}
    if supplement:
        with tarfile.open(supplement, 'r:gz') as archive:
            for row in catalog['texts']:
                bundled[row['name']] = archive.extractfile('texts/'+row['name']).read()
    for row in catalog['texts']:
        if supplement:
            data = bundled[row['name']]
        elif 'container_path' in row:
            key = row['container_path']
            if key not in containers:
                original = Path(key).read_bytes()
                if digest(original) != row['container_sha256']:
                    raise ValueError('native public NOTICE container changed')
                xml = ET.fromstring(gzip.decompress(original).replace(b'\x0c', b'\n'))
                containers[key] = {r.attrib['contentId']:''.join(r.itertext()).encode()
                                   for r in xml.findall('file-content')}
            data = containers[key][row['content_id']]
        else:
            path = a.KIT/row['path']
            data = path.read_bytes()
        if digest(data) != row['sha256'] or not data.strip():
            raise ValueError('missing/changed licence text: '+row['name'])
        texts[row['name']] = data
    return catalog, texts


def tar_bytes(members):
    target = io.BytesIO()
    with tarfile.open(fileobj=target, mode='w', format=tarfile.PAX_FORMAT) as archive:
        for name, data in sorted(members.items()):
            info = tarfile.TarInfo(name); info.size = len(data); info.mode = 0o644
            info.uid = info.gid = info.mtime = 0
            archive.addfile(info, io.BytesIO(data))
    return gzip.compress(target.getvalue(), mtime=0)


def vendor_delta(root, changed, removed, boot=None, public=False):
    root = Path(root)
    original = (root/'etc/NOTICE.original.xml.gz' if (root/'etc/NOTICE.original.xml.gz').exists()
                else root/'etc/NOTICE.xml.gz').read_bytes()
    if digest(original) != ORIGINAL:
        raise ValueError('selected inherited vendor NOTICE differs')
    raw = gzip.decompress(original)
    # Preserve ORIGINAL bytes separately. Five form-feed page separators are
    # represented as line breaks ONLY in the XML presentation copy. No wording
    # or copyright text is discarded; the repair is recorded in the catalog.
    count = raw.count(b'\x0c')
    xml = ET.fromstring(raw.replace(b'\x0c', b'\n'))
    catalog, texts = text_inputs()
    if public: catalog=public_metadata.portable(catalog)
    members = {'inherited/NOTICE.xml.gz': original,
               'catalog.json': json.dumps(catalog, indent=2).encode()+b'\n'}
    for name in ('owner-inputs.json','owned-source-map.json'):
        data=json.loads((HERE/'notices'/name).read_text())
        members[name]=json.dumps(public_metadata.portable(data) if public else data,indent=2).encode()+b'\n'
    ids = {row.attrib['contentId'] for row in xml.findall('file-content')}
    text_formfeeds = {}
    for name, data in texts.items():
        members['texts/'+name] = data
        key = digest(data)
        ET.SubElement(xml, 'file-name', {'contentId': key, 'lib': 'RC1 licence supplement'}).text = '/vendor/etc/NOTICE.rc1.tar.gz/texts/'+name
        if key not in ids:
            if any(byte < 32 and byte not in (9, 10, 12, 13) for byte in data):
                raise ValueError('unexpected XML control in licence text: '+name)
            text_formfeeds[name] = data.count(b'\x0c')
            ET.SubElement(xml, 'file-content', {'contentId': key}).text = data.decode('utf-8').replace('\x0c', '\n')
            ids.add(key)
    # Do not retain the inherited Apache-only assertion as the module licence.
    for row in list(xml.findall('file-name')):
        if (row.text or '').rstrip('/') == '/vendor/lib/modules':
            xml.remove(row)
    inherited = {row.text for row in xml.findall('file-name')}
    proof = json.loads((HERE/'notices/coverage.json').read_text())
    reviewed = proof.get('vendor', {})
    rows = []
    unresolved = []
    pending = []
    names = {str(p.relative_to(root)) for p in root.rglob('*') if p.is_file() and not p.is_symlink()} | set(changed)
    for name in sorted(names):
        if name in removed or name in FILES:
            continue
        data = changed[name] if name in changed else (root/name).read_bytes()
        key = '/vendor/'+name
        row = {'path': key, 'sha256': digest(data),
               'inherited_exact_path_record': key in inherited, 'status': 'unresolved'}
        owner = owner_scope.owner_record(key.removeprefix('/'), row['sha256'])
        if owner:
            row.update(owner)
            rows.append(row)
            continue
        prior = reviewed.get(key)
        claim = distribution_policy.claim(key, row['sha256'], prior) or prior
        if not data:
            claim = {'sha256':row['sha256'], 'status':'covered', 'component':'empty non-owner placeholder',
                     'source':{'kind':'empty-file','notice_required':False},
                     'copyright_evidence':{'kind':'no payload content'}, 'texts':[]}
        if claim and claim.get('sha256') == row['sha256'] and claim.get('source') and claim.get('copyright_evidence'):
            selected = claim.get('texts', [])
            if (selected or not data or claim.get('status','').startswith('covered-pending-')) and all(n in texts for n in selected):
                row.update(status=claim.get('status','covered'), source=claim['source'],
                           copyright_evidence=claim['copyright_evidence'], texts=selected,
                           component=claim.get('component','RC1'), spdx=claim.get('spdx'))
                for n in selected:
                    ET.SubElement(xml, 'file-name', {'contentId': digest(texts[n]), 'lib': claim.get('component', 'RC1')}).text = key
        if row['status'].startswith('covered-pending-'):
            pending.append({'path':key,'status':row['status'],'source':row['source']})
        elif row['status'] != 'covered':
            row['reason'] = 'exact source/copyright/licence-text mapping not established; inherited path alone is insufficient'
            unresolved.append(key)
        rows.append(row)
    boot_rows = []
    if boot is not None:
        _, blobs = plain_boot.unpack(boot)
        values = {'kernel': blobs[0], 'dtbo': blobs[3], 'dtb': blobs[4]}
        for name, (fields, data) in plain_boot.read_cpio(gzip.decompress(blobs[1])).items():
            if stat.S_ISREG(fields[1]):
                values['ramdisk/'+name] = data
        for name, data in values.items():
            prior = proof.get('boot', {}).get(name, {})
            claim = distribution_policy.claim('/boot/'+name,digest(data),prior) or prior
            good = (claim.get('sha256') == digest(data) and claim.get('source') and
                    claim.get('copyright_evidence') and claim.get('texts') and
                    all(n in texts for n in claim['texts']))
            status = claim.get('status','covered') if good else 'unresolved'
            boot_rows.append({'path': name, 'sha256': digest(data), 'status': status,
                              'evidence': claim if good else {}})
            if status.startswith('covered-pending-'):
                pending.append({'path':'/boot/'+name,'status':status,'source':claim['source']})
            elif not good:
                unresolved.append('/boot/'+name)
    report = {'status': 'INCOMPLETE' if unresolved else 'PENDING' if pending else 'PASS', 'files': rows,
              'scope': 'redistributed public files; listed owner inputs are acquired locally and excluded from public packaging',
              'owner_inventory_sha256': a.sha(HERE/'notices/owner-inputs.json'),
              'unresolved': unresolved, 'pending_dependencies':pending,
              'distribution_policy_sha256':a.sha(distribution_policy.POLICY),
              'inherited_original_sha256': digest(original),
              'boot_files': boot_rows, 'component_gaps': catalog['unresolved_components'] if unresolved else [],
              'xml_presentation_formfeeds_replaced_with_newlines': count,
              'supplement_xml_presentation_formfeeds': {n:c for n,c in text_formfeeds.items() if c},
              'text_catalog_sha256': digest(members['catalog.json']),
              'corresponding_source_qualified': False}
    report['public_metadata']=public
    if public: report=public_metadata.portable(report)
    members['coverage.json'] = json.dumps(report, indent=2).encode()+b'\n'
    policy=json.loads(distribution_policy.POLICY.read_text())
    members['distribution-policy.json'] = json.dumps(public_metadata.portable(policy) if public else policy,indent=2).encode()+b'\n'
    project = {'spdx_license_identifier':'Apache-2.0','project':'A9 release integration',
               'authorization':'RC1-H3 project-owner licence grant; existing upstream terms retained',
               'files':[{'path':r['path'],'sha256':r['sha256'],'spdx_license_identifier':'Apache-2.0'}
                        for r in rows if r.get('spdx')=='Apache-2.0']}
    project_bytes=json.dumps(project,indent=2).encode()+b'\n'
    members['NOTICE.project-spdx.json']=project_bytes
    xml_bytes = gzip.compress(ET.tostring(xml, encoding='utf-8', xml_declaration=True), mtime=0)
    parse_notice(xml_bytes)
    return {FILES[0]: xml_bytes, FILES[1]: original,
            FILES[2]: tar_bytes(members), FILES[3]: members['coverage.json'], FILES[4]:project_bytes}, report


def verify_system(root, native_target_files=None):
    root = Path(root)
    notices = {}
    for partition, base in [('system', root/'system'), ('system_ext', root/'system/system_ext'),
                            ('product', root/'system/product')]:
        path = base/'etc/NOTICE.xml.gz'
        if not path.is_file():
            raise ValueError('missing generated user-build NOTICE: '+partition)
        _, contents = parse_notice(path.read_bytes())
        notices[partition] = {'sha256': a.sha(path), 'texts': len(contents)}
    # Full OFL texts are installed independently of generated XML aggregation.
    expected = {'AtkinsonHyperlegible-OFL.txt': 'fonts/AtkinsonHyperlegible-OFL.txt',
                'Literata-OFL.txt': 'fonts/Literata-OFL.txt'}
    _, texts = text_inputs()
    for name, selected in expected.items():
        path = root/'system/product/etc/licenses'/name
        if not path.is_file() or path.read_bytes() != texts[selected]:
            raise ValueError('missing/changed installed font licence: '+name)
    if native_target_files is not None:
        import zipfile
        with zipfile.ZipFile(native_target_files) as archive:
            for partition, prefix in [('system', 'SYSTEM'), ('system_ext', 'SYSTEM_EXT'), ('product', 'PRODUCT')]:
                candidates = [prefix+'/etc/NOTICE.xml.gz']
                if partition != 'system':
                    candidates.append('SYSTEM/'+partition+'/etc/NOTICE.xml.gz')
                found = [archive.read(n) for n in candidates if n in archive.namelist()]
                if not found or any(digest(data) != notices[partition]['sha256'] for data in found):
                    raise ValueError('target-files generated NOTICE mismatch: '+partition)
    return notices


def verify_vendor(root):
    root = Path(root)
    for name in FILES:
        if not (root/name).is_file():
            raise ValueError('missing vendor notice artifact: '+name)
    if a.sha(root/FILES[1]) != ORIGINAL:
        raise ValueError('original vendor NOTICE was not preserved')
    parse_notice((root/FILES[0]).read_bytes())
    report = json.loads((root/FILES[3]).read_text())
    archive_bytes = (root/FILES[2]).read_bytes()
    catalog, texts = text_inputs()
    proof = json.loads((HERE/'notices/coverage.json').read_text())
    if report['component_gaps'] != (catalog['unresolved_components'] if report['unresolved'] else []):
        raise ValueError('notice component gap inventory changed')
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode='r:gz') as archive:
        for name in ('owner-inputs.json', 'owned-source-map.json'):
            expected=json.loads((HERE/'notices'/name).read_text())
            if report.get('public_metadata'): expected=public_metadata.portable(expected)
            if json.loads(archive.extractfile(name).read()) != expected:
                raise ValueError('notice provenance map differs: '+name)
        if archive.extractfile('inherited/NOTICE.xml.gz').read() != (root/FILES[1]).read_bytes():
            raise ValueError('archived inherited NOTICE differs')
        if archive.extractfile('coverage.json').read() != (root/FILES[3]).read_bytes():
            raise ValueError('archived notice coverage differs')
        if digest(archive.extractfile('catalog.json').read()) != report['text_catalog_sha256']:
            raise ValueError('archived notice catalog differs')
        if archive.extractfile('NOTICE.project-spdx.json').read() != (root/FILES[4]).read_bytes():
            raise ValueError('project SPDX manifest differs')
        policy=json.loads(distribution_policy.POLICY.read_text())
        if report.get('public_metadata'): policy=public_metadata.portable(policy)
        if json.loads(archive.extractfile('distribution-policy.json').read())!=policy:
            raise ValueError('distribution policy differs')
        for name, data in texts.items():
            if archive.extractfile('texts/'+name).read() != data:
                raise ValueError('licence supplement differs: '+name)
    for row in report['files']:
        path = root/row['path'].removeprefix('/vendor/')
        if not path.is_file() or a.sha(path) != row['sha256']:
            raise ValueError('notice coverage artifact changed: '+row['path'])
        owner = owner_scope.owner_record(row['path'].removeprefix('/'), row['sha256'])
        if owner:
            if any(row.get(k) != v for k,v in owner.items()):
                raise ValueError('owner provenance scope differs: '+row['path'])
        elif row['status'] == 'owner-supplied':
            raise ValueError('public file incorrectly treated as owner-supplied: '+row['path'])
        if row['status'] == 'covered':
            prior = proof.get('vendor', {}).get(row['path'], {})
            claim = distribution_policy.claim(row['path'],row['sha256'],prior) or prior
            if report.get('public_metadata'): claim=public_metadata.portable(claim)
            if path.stat().st_size==0:
                continue  # no content licence obligation; owner paths already checked above
            if (claim.get('sha256') != row['sha256'] or not claim.get('source') or
                not claim.get('copyright_evidence') or not claim.get('texts') or
                any(n not in texts for n in claim['texts']) or
                any(row.get(k) != claim.get(k) for k in ('source', 'copyright_evidence', 'texts'))):
                raise ValueError('notice claim lacks source evidence: '+row['path'])
    actual = {'/vendor/'+str(p.relative_to(root)) for p in root.rglob('*')
              if p.is_file() and not p.is_symlink() and str(p.relative_to(root)) not in FILES}
    if actual != {row['path'] for row in report['files']}:
        raise ValueError('notice coverage file inventory incomplete')
    if report['status'] != 'PASS' or report['unresolved'] or report.get('pending_dependencies') or report['component_gaps'] or any(row['status'] not in ('covered', 'owner-supplied') for row in report['files']):
        raise ValueError('vendor notice source/copyright coverage incomplete: '+str(len(report['unresolved']))+' files; see NOTICE.rc1-coverage.json')
    return {'status': 'PASS', 'files': len(actual), 'supplement_sha256': digest(archive_bytes),
            'scope': report['scope'], 'owner_supplied_files': sum(r['status']=='owner-supplied' for r in report['files'])}


def verify_boot(boot, vendor):
    report = json.loads((Path(vendor)/FILES[3]).read_text())
    _, blobs = plain_boot.unpack(boot)
    actual = {'kernel': digest(blobs[0]), 'dtbo': digest(blobs[3]), 'dtb': digest(blobs[4])}
    for name, (fields, data) in plain_boot.read_cpio(gzip.decompress(blobs[1])).items():
        if stat.S_ISREG(fields[1]):
            actual['ramdisk/'+name] = digest(data)
    if not report['boot_files'] or actual != {r['path']:r['sha256'] for r in report['boot_files']}:
        raise ValueError('boot notice inventory differs from final kernel/DT/ramdisk')
    if any(r['status'] != 'covered' for r in report['boot_files']):
        raise ValueError('boot source/copyright NOTICE coverage incomplete')
    proof = json.loads((HERE/'notices/coverage.json').read_text()).get('boot', {})
    for row in report['boot_files']:
        if row.get('evidence') != proof.get(row['path']) or row['sha256'] != proof.get(row['path'], {}).get('sha256'):
            raise ValueError('boot notice source evidence changed')
    return {'status': 'PASS', 'files': len(actual)}


def verify_apex_notices(payloads, tools=None):
    if not payloads: raise ValueError('required APEX payload inventory empty')
    rows = []
    for payload in payloads:
        if tools is None:  # Small ext4 fixtures; production always selects r4 tools.
            choices = [(name, a.image_read(payload, name)) for name in ('etc/NOTICE.xml.gz', 'etc/NOTICE.html.gz')]
        else:
            container = json.loads((payload.parent/'container.json').read_text())
            if a.sha(container['path']) != container['sha256']:
                raise ValueError('APEX container changed before NOTICE inspection')
            dest = payload.parent/'notice-tree'
            if dest.exists():
                raise ValueError('stale APEX notice extraction; use fresh validation output')
            a.run([tools/'deapexer', '--debugfs_path', tools/'debugfs_static',
                   '--fsckerofs_path', tools/'fsck.erofs', 'extract', container['path'], dest],
                  payload.parent/'notice-extraction.log')
            choices = [(name, (dest/name).read_bytes() if (dest/name).is_file() else None)
                       for name in ('etc/NOTICE.xml.gz', 'etc/NOTICE.html.gz')]
        present = [(name, data) for name,data in choices if data]
        if not present:
            raise ValueError('missing installed APEX payload NOTICE: '+str(payload.parent.name))
        for name, data in present:
            if name.endswith('.xml.gz'):
                parse_notice(data)
            elif not gzip.decompress(data).strip():
                raise ValueError('empty APEX payload NOTICE')
        rows.append({'package': payload.parent.name, 'notices': {n:digest(d) for n,d in present}})
    return rows
