# SPDX-License-Identifier: Apache-2.0
"""Coordinator-only prepared vendor symbol/version model and native layout replay.

No compiler, target execution, image creation, or generated linkerconfig/SELinux
startup claim. APEX payload access uses the existing lazy Files.apex helper.
"""
import hashlib
import importlib.util
import json
from pathlib import Path, PurePosixPath
import posixpath
import stat
import struct
import zipfile

import assemble
import batch3_inputs
import inventory
import modern_cas

HERE=Path(__file__).resolve().parent
NOTICE='vendor/etc/NOTICE.xml.gz'


class Pending(Exception):
    def __init__(self,missing):
        self.missing=missing
        super().__init__('; '.join(missing))


def canonical_sha(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def load(path):
    return json.loads(Path(path).read_text())


def checked(path,digest,allow_symlink=False):
    path=Path(path)
    if (path.is_symlink() and not allow_symlink) or not path.is_file() or inventory.sha(path)!=digest:
        raise ValueError('prepared ABI pinned regular input differs: '+str(path))
    return path


def source_module(path,digest,name):
    checked(path,digest)
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def local(root,name):
    inventory.safe(name)
    root=Path(root).resolve();path=root/name
    if path.is_symlink() or not path.resolve().is_relative_to(root):
        raise ValueError('prepared ABI retained evidence escapes root')
    return path


class VendorTree:
    """Virtual prepared vendor; reference supplies topology only, never payload."""
    def __init__(self,reference,catalog,bindings):
        records=assemble.bundle_records(bindings);self.rows={};self.files={};self.exclusions={}
        additions=modern_cas.additions(reference,catalog)
        actual={'vendor/'+n for n,r in reference['files'].items() if r['kind']=='file'}
        if set(catalog['files'])!=actual|{'vendor/'+n for n in additions}:
            raise ValueError('prepared ABI catalog/reference scope differs')
        for name,row in (reference['files']|additions).items():
            inventory.safe(name)
            meta=dict(row)
            if row['kind']=='file':
                target='vendor/'+name;claim=catalog['files'][target]
                if name not in additions and claim['reference_sha256']!=row['sha256']:
                    raise ValueError('prepared ABI reference claim differs')
                if claim.get('omit') or claim.get('bucket')=='omit':continue
                if target==NOTICE:
                    self.exclusions[target]='Final NOTICE self-document is opaque text without ELF/init linkage; rendered only after this input proof.'
                    continue
                if claim.get('generated') or claim.get('bucket')=='generated-empty':
                    data=assemble.generated({'producer':claim.get('generated') or {'kind':'empty'}})
                    self.files[name]=dict(data=data,sha256=hashlib.sha256(data).hexdigest(),kind='generated')
                else:
                    candidates=[r for r in records.get(target,[]) if r['kind'] in claim['producer_kinds']]
                    if len(candidates)!=1:
                        raise ValueError('prepared ABI requires one qualified producer: '+target)
                    selected=candidates[0]
                    source=assemble.contained(bindings[selected['bundle']]['root'],selected['source'])
                    checked(source,selected['sha256'])
                    self.files[name]=dict(path=source,sha256=selected['sha256'],kind=selected['kind'])
                    if name in additions:meta.update(sha256=selected['sha256'],size=source.stat().st_size)
            self.rows[name]=meta
        for name in catalog.get('omit_directories',[]):
            if any(p.startswith(name+'/') for p in self.rows):
                raise ValueError('prepared ABI nonempty omitted directory')
            self.rows.pop(name,None)
        assemble.validate_rows(self.rows)

    def key(self,p):
        name=p.lstrip('/');inventory.safe(name);return name

    def info(self,p):
        row=self.rows.get(self.key(p))
        if row is None:return None,None
        return {'directory':'dir','symlink':'link','file':'file'}[row['kind']],row.get('target')

    def read(self,p):
        row=self.files[self.key(p)]
        if 'data' in row:return row['data']
        return checked(row['path'],row['sha256']).read_bytes()

    def names(self,p):
        name=self.key(p);prefix=name+'/' if name else ''
        return sorted({n[len(prefix):].split('/')[0] for n in self.rows if n.startswith(prefix) and n!=name})

    def identities(self):
        return {'vendor/'+name:row['sha256'] for name,row in self.files.items()}


class ZipPartition:
    """Virtual regular/symlink target-files partition, with implicit directories."""
    def __init__(self,archive,prefix):
        self.archive=archive;self.entries={'':('dir',None)};self.members={}
        prefix_parts=PurePosixPath(prefix).parts
        inventory.safe(prefix)
        for info in archive.infolist():
            parts=PurePosixPath(info.filename).parts
            if parts[:len(prefix_parts)]!=prefix_parts:continue
            if info.filename.startswith('/') or '..' in parts or '\\' in info.filename or '\0' in info.filename:
                raise ValueError('prepared ABI unsafe target-files member')
            name='/'.join(parts[len(prefix_parts):]).rstrip('/')
            if not name:continue
            mode=info.external_attr>>16;kind=stat.S_IFMT(mode)
            if kind not in (0,stat.S_IFREG,stat.S_IFDIR,stat.S_IFLNK):
                raise ValueError('prepared ABI unsupported target-files inode')
            value=('dir',None) if info.is_dir() or kind==stat.S_IFDIR else ('link',archive.read(info).decode()) if kind==stat.S_IFLNK else ('file',None)
            if name in self.members:raise ValueError('prepared ABI duplicate target-files member')
            self.members[name]=info
            if name in self.entries and self.entries[name]!=value:raise ValueError('prepared ABI conflicting target-files topology')
            self.entries[name]=value
            for parent in PurePosixPath(name).parents:
                key='' if str(parent)=='.' else str(parent)
                if key in self.entries and self.entries[key][0]!='dir':raise ValueError('prepared ABI target-files symlink/file ancestor')
                self.entries[key]=('dir',None)
        if len(self.entries)==1:raise ValueError('prepared ABI required platform partition absent: '+prefix)

    def key(self,p):return p.lstrip('/').rstrip('/')
    def info(self,p):return self.entries.get(self.key(p),(None,None))
    def read(self,p):return self.archive.read(self.members[self.key(p)])
    def names(self,p):
        name=self.key(p);prefix=name+'/' if name else ''
        return sorted({n[len(prefix):].split('/')[0] for n in self.entries if n.startswith(prefix) and n!=name})



def mount_platform(fs,archive):
    """Use exact split partitions or GSI subtrees; ambiguous/absent inputs refuse."""
    names=archive.namelist()
    fs.mount('/system',ZipPartition(archive,'SYSTEM'))
    for target,split,nested in [('/system_ext','SYSTEM_EXT','SYSTEM/system_ext'),
                                 ('/product','PRODUCT','SYSTEM/product')]:
        candidates=[p for p in (split,nested) if any(n.startswith(p+'/') for n in names)]
        if len(candidates)!=1:raise ValueError('prepared ABI unique platform partition/subtree required: '+target)
        fs.mount(target,ZipPartition(archive,candidates[0]))


def layout(profile,selected):
    cfg=profile['native_batch3'];plan=load(checked(cfg['plan']['path'],cfg['plan']['sha256']))
    receipt_path=Path(cfg['receipt']);receipt=load(receipt_path)
    if receipt.get('status')!='PASS' or receipt.get('restored_shared_sources') is not True or receipt.get('plan_sha256')!=cfg['plan']['sha256']:
        raise ValueError('prepared ABI successful restored combined native completion required')
    for path,digest in plan['controls'].items():checked(path,digest)
    spec=plan['abi']['layout_plan']
    for key in ('checker','contract','probe'):
        row=spec[key]
        if plan['controls'].get(row['path'])!=row['sha256']:raise ValueError('prepared ABI layout source not frozen control')
        checked(row['path'],row['sha256'])
    checker=source_module(spec['checker']['path'],spec['checker']['sha256'],'prepared_layout_checker')
    contract=load(spec['contract']['path'])
    if Path(spec['probe']['path']).read_bytes()!=checker.probe_source(contract):raise ValueError('prepared ABI current layout probe/contract differs')
    artifacts=receipt['abi']['layout_artifacts'];root=receipt_path.parent.resolve()
    def data(name):
        row=artifacts['layout/'+name];path=Path(row['path'])
        if not path.resolve().is_relative_to(root):raise ValueError('prepared ABI layout artifact escapes receipt')
        checked(path,row['sha256'])
        if path.stat().st_size!=row['bytes']:raise ValueError('prepared ABI layout artifact size differs')
        return path.read_bytes()
    generation=json.loads(data('native-header-generation.json'));generation_sha=hashlib.sha256(data('native-header-generation.json')).hexdigest()
    if generation.get('status')!='PASS' or generation.get('kind')!='batch3-native-layout-header-generation' or any(generation.get(k)!=plan[k] for k in ('source_plan_sha256','stage_digest','container_image')):
        raise ValueError('prepared ABI native header source generation differs')
    selection_sha=hashlib.sha256((json.dumps(receipt['selection'],indent=2)+'\n').encode()).hexdigest()
    if generation.get('selection_sha256')!=selection_sha:raise ValueError('prepared ABI headers belong to different native selection')
    sets={}
    for side in ('reference','candidate'):
        headers={}
        for item in contract['types']:
            name=item['name'];blob=data('headers/'+side+'/'+item['include']);digest=hashlib.sha256(blob).hexdigest();trace=generation['headers'][side+':'+name]
            if trace['sha256']!=digest:raise ValueError('prepared ABI copied header generation differs')
            if side=='reference':
                source=spec['reference_headers'][name]
                if trace['path']!=source['path'] or plan['controls'].get(source['path'])!=digest:raise ValueError('prepared ABI public reference source differs')
                provenance={'revision':source['revision']}
            else:
                expected=spec['candidate_headers'][name]['path']
                expected=str(Path(expected) if Path(expected).is_absolute() else Path(plan['root'])/expected)
                if trace['path']!=expected:raise ValueError('prepared ABI generated candidate header source differs')
                provenance={'native_build_receipt_sha256':generation_sha}
            headers[name]={'data':blob,'sha256':digest,'provenance':provenance}
        sets[side]=headers
    header_proof=checker.check_headers(contract,sets['reference'],sets['candidate'])
    if header_proof!=json.loads(data('layout-header-proof.json')):raise ValueError('prepared ABI native header proof differs')
    compiles={s:json.loads(data(s+'-compile.json')) for s in ('reference','candidate')}
    flags_sha=hashlib.sha256(json.dumps(spec['common_flags'],sort_keys=True,separators=(',',':')).encode()).hexdigest()
    for side,row in compiles.items():
        includes=[str(Path(value) if Path(value).is_absolute() else Path(plan['root'])/value) for value in spec[side+'_include_dirs']]
        expected_argv=[spec['compiler']['path'],*['-I'+value for value in includes],*spec['common_flags'],'-c',str(root/'source-stage/layout-probe.cpp'),'-o',str(root/'source-stage/layout'/str(side+'.o'))]
        if row.get('argv')!=expected_argv:raise ValueError('prepared ABI compile argv differs from source-pinned header search')
        if row.get('native_header_generation_sha256')!=generation_sha or row.get('toolchain_sha256')!=spec['compiler']['sha256'] or row.get('sysroot_sha256')!=spec['sysroot']['sha256'] or row.get('abi_flags_sha256')!=flags_sha:
            raise ValueError('prepared ABI native compile context differs from frozen source plan')
    result=checker.compare(contract,header_proof,data('reference.o'),data('candidate.o'),compiles['reference'],compiles['candidate'])
    if result!=receipt['abi']['native_layout_probe'] or result!=json.loads(data('layout-result.json')):raise ValueError('prepared ABI native layout replay differs')
    for target,row in receipt['outputs'].items():
        if selected.get(target)!=row['sha256']:raise ValueError('prepared ABI final binding differs from native layout generation cohort: '+target)
    return dict(result,native_receipt_sha256=inventory.sha(receipt_path),outputs={t:r['sha256'] for t,r in receipt['outputs'].items()})


def contexts(fs,hal,aliases):
    vendor_apex=[];apex_origins={}
    def mount_apex(path,platform=False):
        data=fs.read(path);prefix=fs.apex(data,path,platform=platform)
        identity=(path,hashlib.sha256(data).hexdigest())
        if prefix in apex_origins and apex_origins[prefix]!=identity:
            raise ValueError('prepared ABI ambiguous APEX namespace origin: '+prefix)
        apex_origins[prefix]=identity
        return prefix
    for path in fs.walk('/vendor/apex'):
        if path.endswith(('.apex','.capex')):vendor_apex.append(mount_apex(path))
    for directory in ('/system/apex','/system_ext/apex','/product/apex'):
        for path in fs.walk(directory):
            if path.endswith(('.apex','.capex')):mount_apex(path,platform=True)
    rcs=[p for p in fs.walk('/vendor/etc/init') if p.endswith('.rc')]
    for prefix in vendor_apex:rcs.extend(p for p in fs.walk(prefix+'/etc') if p.endswith('.rc'))
    configs=hal.services(fs,rcs);private={}
    for cfg in configs.values():
        for directory in cfg['paths']:
            for lib in ('lib','lib64'):
                value=directory.replace('${LIB}',lib)
                if '$' in value:raise ValueError('prepared ABI unknown init library path variable')
                if value.startswith(('/vendor/lib/','/vendor/lib64/')):
                    for path in fs.walk(value):private.setdefault(path,[]).append(cfg)
    return configs,private,vendor_apex


def root_contexts(root,row,configs,private,aliases,vendor_apex=()):
    if root in aliases:
        name=aliases[root]
        if name not in configs:raise ValueError('prepared ABI missing declared plugin service context: '+root)
        candidates=[configs[name]]
    else:candidates=[c for c in configs.values() if c['exe']==root] or private.get(root,[]) or private.get(row['path'],[])
    if not candidates:
        standard=('/lib','/lib64','/lib/hw','/lib64/hw','/lib/egl','/lib64/egl','/bin','/bin/hw','/xbin')
        directories={'/vendor'+suffix for suffix in standard}
        # Only exact receipt-bound vendor APEX mounts get their standard native
        # namespace. Unmounted APEX names and private plugin directories refuse.
        directories.update(prefix+suffix for prefix in vendor_apex for suffix in standard)
        if posixpath.dirname(root) not in directories:
            raise ValueError('prepared ABI unknown Android process/private library context: '+root)
        candidates=[dict(paths=[])]
    return sorted({tuple(c['paths']) for c in candidates})


def qualify(profile,catalog,bindings,out,los_record):
    """Run only from coordinator preparation, after all product bindings exist."""
    out=Path(out)
    if out.exists():raise ValueError('prepared ABI output must be fresh')
    source_files=profile['source_files'];scripts=HERE.parents[1]/'mainline/android'
    symbol_path=scripts/'check-vendor-symbols.py';hal_path=scripts/'check-hal-needed.py'
    for path in (symbol_path,hal_path):checked(path,source_files[str(path)])
    module=source_module(symbol_path,source_files[str(symbol_path)],'prepared_vendor_symbols');hal=module.hal
    tool=profile['tools']['readelf'];readelf=checked(tool['path'],tool['sha256'],allow_symlink=True)
    reference=load(checked(profile['reference_inventory'],profile['reference_inventory_sha256']))
    tree=VendorTree(reference,catalog,bindings)
    completed=load(checked(profile['los']['completion'],inventory.sha(profile['los']['completion'])))
    if completed!=los_record or los_record['inputs']!=profile['los']['expected_inputs'] or los_record['build_output_directory']!=profile['los']['build_out']:
        raise ValueError('prepared ABI platform differs from selected completed native build')
    target_files=los_record['artifacts']['target_files'];archive_path=checked(target_files['path'],target_files['sha256'])
    native_plan=load(checked(profile['native_batch3']['plan']['path'],profile['native_batch3']['plan']['sha256']))
    icu_containers=[row['accepted_target_files'] for row in native_plan['outputs'] if row['target'] in batch3_inputs.common.ICU]
    if len(icu_containers)!=2 or any(Path(row['path']).resolve()!=archive_path.resolve() or row['sha256']!=target_files['sha256'] or row['bytes']!=archive_path.stat().st_size for row in icu_containers):
        raise ValueError('prepared ABI platform is not exact completed-r5 ICU producer container')
    # Reuse the complete finite intake before relying on the compiled layout.
    native_rows,_=batch3_inputs.resolve(profile,los_record,catalog)
    if set(native_rows)!=batch3_inputs.TARGETS:raise ValueError('prepared ABI complete combined34 intake required')
    informational=profile.get('qualification_policy')=='hardware'
    layout_proof={'status':'NOT_RUN','binding_check':'hardware vendor-service linker logs'} if informational else layout(profile,tree.identities())
    out.mkdir(parents=True);fs=hal.Files(out);fs.mount('/vendor',tree)
    result={'schema':1,'kind':'prepared-vendor-symbol-model','status':'FAIL','executed_target':False,'runtime_qualified':False,'startup_linkerconfig_selinux_qualified':False,'scope':'Whole prepared vendor strong dynamic symbol/version closure under existing init LD_LIBRARY_PATH and LLNDK/VNDK namespace model; actual image linkerconfig/SELinux/startup remains later unchanged.'}
    try:
        with zipfile.ZipFile(archive_path) as archive:
            mount_platform(fs,archive)
            configs,private,vendor_apex=contexts(fs,hal,module.ALIASES)
            llndk=fs.read('/system/etc/llndk.libraries.txt')
            if llndk is None:raise ValueError('prepared ABI platform LLNDK list missing')
            props=dict(line.split('=',1) for line in (fs.read('/vendor/build.prop') or b'').decode().splitlines() if '=' in line and not line.startswith('#'))
            version=props.get('ro.vndk.version',props.get('ro.vendor.vndk.version','')).strip();vndk=None
            if version:
                if not version.isdecimal():raise ValueError('prepared ABI invalid VNDK version')
                prefix='/apex/com.android.vndk.v'+version
                if prefix not in fs.platform_apexes:raise ValueError('prepared ABI selected VNDK APEX absent')
                exports=set()
                for kind in ('vndkcore','vndksp'):
                    text=fs.read(prefix+'/etc/'+kind+'.libraries.'+version+'.txt')
                    if text is None:raise ValueError('prepared ABI VNDK export list absent')
                    exports.update(x.strip() for x in text.decode().splitlines() if x.strip() and not x.startswith('#'))
                vndk={'version':version,'prefix':prefix,'exports':exports}
            audit=module.Audit(fs,out,[x.strip() for x in llndk.decode().splitlines() if x.strip() and not x.startswith('#')],readelf,vndk)
            roots=set(fs.walk('/vendor'))
            for prefix in vendor_apex:roots.update(fs.walk(prefix))
            rows=[];outside=[];checked_roots=[]
            for root in sorted(roots):
                data=fs.read(root)
                if not data or data[:4]!=b'\x7fELF':continue
                if len(data)<64 or data[5]!=1:raise ValueError('prepared ABI truncated/unsupported vendor ELF')
                machine=struct.unpack_from('<H',data,18)[0];kind=struct.unpack_from('<H',data,16)[0]
                if machine not in (40,183) or kind==1:
                    outside.append({'path':root,'machine':machine,'elf_type':kind,'scope':'firmware/kernel/BPF object outside Android dynamic process linkage'})
                    continue
                row=audit.elf(root)
                if row is None:raise ValueError('prepared ABI ELF inspection failed')
                try:paths_set=root_contexts(root,row,configs,private,module.ALIASES,vendor_apex)
                except ValueError as error:
                    if not informational:raise
                    audit.failures.append({'root':root,'error':'unclassified_context','detail':str(error)});continue
                for paths in paths_set:rows.append(audit.check_symbols(root,list(paths)))
                checked_roots.append(root)
            if not rows:raise ValueError('prepared ABI no Android ELF consumers checked')
            for row in tree.files.values():
                if 'path' in row:checked(row['path'],row['sha256'])
            checked(archive_path,target_files['sha256'])
            result.update(roots=rows,checked_roots=checked_roots,outside_dynamic_process_scope=outside,failures=audit.failures,edges=audit.edges)
            if audit.failures and not informational:raise ValueError('prepared ABI unresolved strong symbol/version or dependency closure')
            result.update(status='REPORT_ONLY' if informational else 'PASS',catalog_sha256=canonical_sha(catalog),source_files=profile['source_files'],bindings=bindings,exclusions=tree.exclusions,reference_inventory={'path':profile['reference_inventory'],'sha256':profile['reference_inventory_sha256']},native_plan=profile['native_batch3']['plan'],native_completion={'path':profile['native_batch3']['receipt'],'sha256':inventory.sha(profile['native_batch3']['receipt'])},los_completion={'path':profile['los']['completion'],'sha256':inventory.sha(profile['los']['completion'])},platform_target_files=target_files,readelf=tool,layout=layout_proof,platform_target_files_sha256=target_files['sha256'],readelf_sha256=tool['sha256'],prepared_files=tree.identities(),roots=rows,checked_roots=checked_roots,outside_dynamic_process_scope=outside,failures=audit.failures,edges=audit.edges,model_symbol_closure=True)
    except BaseException as error:
        result.update(error=str(error))
        (out/'prepared-abi.json').write_text(json.dumps(result,indent=2)+'\n')
        raise
    finally:
        # Files.apex creates only these private lazy scratch images. Ownership is
        # this invocation; no build tree or other job cleanup is performed.
        for source in fs.mounts.values():
            if isinstance(source,hal.Image) and source.path.parent==out:source.path.unlink(missing_ok=True)
        for name in ('inspect.elf','symbols.elf'):(out/name).unlink(missing_ok=True)
    receipt=out/'prepared-abi.json';receipt.write_text(json.dumps(result,indent=2)+'\n')
    return dict(result,receipt=str(receipt),receipt_sha256=inventory.sha(receipt))


def validate(profile,catalog):
    """Readiness proof recheck only; never call readelf, Files.apex or a compiler."""
    config=profile.get('consumer_abi')
    if not isinstance(config,dict) or not config.get('receipt'):
        raise Pending(['prepared consumer ABI receipt is not configured'])
    path=Path(config['receipt'])
    if not path.is_file():raise Pending(['prepared consumer ABI receipt absent: '+str(path)])
    checked(path,config.get('sha256') or inventory.sha(path));receipt=load(path)
    if receipt.get('schema')!=1 or receipt.get('kind')!='prepared-vendor-symbol-model' or receipt.get('status')!='PASS' or receipt.get('model_symbol_closure') is not True or receipt.get('runtime_qualified') is not False or receipt.get('startup_linkerconfig_selinux_qualified') is not False or receipt.get('executed_target') is not False:
        raise ValueError('prepared ABI completed symbol-model proof required')
    if receipt.get('catalog_sha256')!=canonical_sha(catalog) or receipt.get('source_files')!=profile['source_files'] or receipt.get('native_plan')!=profile['native_batch3']['plan'] or receipt.get('reference_inventory')!={'path':profile['reference_inventory'],'sha256':profile['reference_inventory_sha256']} or receipt.get('readelf')!=profile['tools']['readelf']:
        raise ValueError('prepared ABI current source/catalog/native plan identity differs')
    for source,digest in receipt['source_files'].items():
        # The accepted helper/FOSS trace includes immutable Nix tool aliases.
        # Keep their original paths and hashes; payload/source-module paths
        # outside that store retain the regular-file requirement.
        path=Path(source)
        nix_alias=path.is_relative_to('/nix/store') and path.resolve().is_relative_to('/nix/store')
        checked(path,digest,allow_symlink=nix_alias)
    for key in ('native_plan','native_completion','los_completion','reference_inventory','readelf','platform_target_files'):
        row=receipt[key];checked(row['path'],row['sha256'],allow_symlink=(key=='readelf'))
    if receipt['native_completion']['path']!=profile['native_batch3']['receipt'] or receipt['los_completion']['path']!=profile['los']['completion']:
        raise ValueError('prepared ABI current completion path differs')
    los=load(receipt['los_completion']['path'])
    if los.get('inputs')!=profile['los']['expected_inputs'] or los.get('build_output_directory')!=profile['los']['build_out'] or los['artifacts']['target_files']!=receipt['platform_target_files']:
        raise ValueError('prepared ABI completed platform identity differs')
    tree=VendorTree(load(profile['reference_inventory']),catalog,receipt['bindings'])
    if tree.identities()!=receipt.get('prepared_files') or tree.exclusions!=receipt.get('exclusions'):
        raise ValueError('prepared ABI current binding/payload cohort differs')
    replay=layout(profile,tree.identities())
    if replay!=receipt.get('layout') or not receipt.get('roots') or receipt.get('failures') or not receipt.get('checked_roots'):
        raise ValueError('prepared ABI completed native layout/symbol closure evidence differs')
    return {'status':'PASS','receipt':str(path),'receipt_sha256':inventory.sha(path),'scope':'Existing physical proof/source/catalog/binding/native-layout identities only; no readelf or APEX extraction.'}


def report(profile,catalog,bindings,out,los_record):
    """Non-blocking host analysis; coordinator hardware logs are authoritative."""
    try:return qualify(profile,catalog,bindings,out,los_record)
    except Exception as error:
        out=Path(out);out.mkdir(parents=True,exist_ok=True)
        path=out/'prepared-abi.json'
        result=load(path) if path.is_file() else {}
        result.update(status='REPORT_ONLY',error=str(error),runtime_qualified=False,
                      binding_check='Coordinator boots assembled image and reviews every vendor service for CANNOT LINK / dlopen failed / linker errors')
        path.write_text(json.dumps(result,indent=2)+'\n')
        return dict(result,receipt=str(path),receipt_sha256=inventory.sha(path))
