# SPDX-License-Identifier: Apache-2.0
"""Final-image checks for LOS24 init defaults, trust inputs and boot arguments.

Property order/fallbacks follow system/core/init/property_service.cpp. Unknown
property expansion is a qualification failure, never a silently secure default.
"""
import gzip
import json
from pathlib import Path, PurePosixPath
import re
import shlex
import stat

import artifacts as a
import plain_boot

INIT_SOURCES={
    'property_service.cpp':'5c3c53b56705328e1d482c897df6e8ab129c4998efab620595aec717464df4be',
    'second_stage_resources.h':'ee1ed27621fce236af9b96f03a6a4c35c4f496646cc96aff93dd75313cdfa2ef',
    'debug_ramdisk.h':'00a62342a08c2db420bacfaadf0f48c16bce83f227ecf76c4c2e002eb2c9a9de',
}


def require_init_sources(source):
    for name,digest in INIT_SOURCES.items():
        if a.sha(Path(source)/'system/core/init'/name)!=digest:
            raise ValueError('selected init property semantics changed; update replay')
    return INIT_SOURCES


def boot_entries(boot):
    return plain_boot.read_cpio(gzip.decompress(plain_boot.unpack(boot)[1][1]))


def boot_arguments(boot):
    _, blobs = plain_boot.unpack(boot)
    dt = a.load('h3_boot_dt', a.KIT/'scripts/mainline/boot-deadline/build-idle-c2.py').fdt_properties(blobs[4])
    sources = {'primary': boot[64:576].split(b'\0')[0].decode().split(),
               'extra': boot[608:1632].split(b'\0')[0].decode().split(),
               'dt': shlex.split(dt.get('/chosen/bootargs', b'').decode().rstrip('\0'))}
    # This tuple uses a v2 boot image: bootconfig is allowed only as an explicit
    # ramdisk file. A bootconfig trailer is unsupported and must not be ignored.
    if b'#BOOTCONFIG\n' in boot[-4096:]:
        raise ValueError('unsupported bootconfig trailer on selected v2 image')
    entries = boot_entries(boot)
    for name, (_, data) in entries.items():
        if Path(name).name == 'bootconfig':
            flags = []
            for line in data.decode().splitlines():
                line = line.strip()
                if not line or line.startswith('#'): continue
                match = re.fullmatch(r'([\w.]+)\s*=\s*"?([\w.,/_-]+)"?;?', line)
                if not match: raise ValueError('unsupported bootconfig syntax')
                flags.append(match[1]+'='+match[2])
            sources['ramdisk/'+name] = flags
    return sources


def validate_boot_arguments(boot, require_primary=True):
    sources = boot_arguments(boot)
    if require_primary and not {'a9_deadline=0','qcom_pon.beacon=0','enforcing=1'}.issubset(sources['primary']):
        raise ValueError('primary boot trial neutralizers/enforcing flag missing')
    safe = {'a9_deadline':'0', 'qcom_pon.beacon':'0', 'a9ml.deadman':'0',
            'androidboot.a9_deadline':'0', 'enforcing':'1', 'selinux':'1',
            'androidboot.selinux':'enforcing', 'selinux_force_permissive':'0',
            'androidboot.force_debuggable':'0'}
    for flags in sources.values():
        for token in flags:
            key, sep, value = token.partition('=')
            if (key in safe and (not sep or value != safe[key])) or key in ('androidboot.slot','androidboot.slot_suffix'):
                raise ValueError('conflicting/trial boot argument: '+key)
    return sources


class ImagePaths:
    """Resolve image symlinks in the runtime namespace, never in the host root."""
    def __init__(self, trees, ramdisk=None):
        self.trees = {k:Path(v) for k,v in trees.items()}
        self.ramdisk = ramdisk or {}

    def location(self, name):
        name = str(PurePosixPath('/'+name.lstrip('/')))
        for _ in range(40):
            parts = name.strip('/').split('/')
            candidates = []
            if parts[0] in self.trees and parts[0] != 'system':
                candidates.append((self.trees[parts[0]], parts[1:]))
            system = self.trees.get('system')
            if system:
                candidates.append((system, parts))
                if parts[0] != 'system': candidates.append((system/'system', parts))
            redirected = False
            for root, relative in candidates:
                p = root
                for i, part in enumerate(relative):
                    if part in ('.','..'): raise ValueError('unsafe runtime property path')
                    p = p/part
                    if p.is_symlink():
                        link = p.readlink().as_posix()
                        # Mount aliases such as /product -> /system/product are
                        # followed using runtime paths, not pathlib.resolve().
                        prefix = '/'+('/'.join(parts[:len(parts)-len(relative)+i]))
                        path = PurePosixPath(link) if link.startswith('/') else PurePosixPath(prefix)/link
                        full = str(path.joinpath(*relative[i+1:]))
                        import posixpath
                        name = posixpath.normpath(full)
                        redirected = True; break
                if redirected: break
                if p.is_file(): return p
            if not redirected: return None
        raise ValueError('runtime symlink loop')

    def read(self, name):
        ram = name.lstrip('/')
        if ram in self.ramdisk:
            fields, data = self.ramdisk[ram]
            if not stat.S_ISREG(fields[1]): raise ValueError('unsupported property ramdisk link')
            return data.decode()
        p = self.location(name)
        return p.read_text() if p else None


def property_defaults(trees, boot=None, boot_properties=None):
    paths = ImagePaths(trees, boot_entries(boot) if boot else {})
    values, trace, active = {}, [], set()
    # ExpandProps uses already-set runtime properties, NOT the local file map.
    runtime = dict(boot_properties or {})
    if boot:
        for flags in boot_arguments(boot).values():
            for token in flags:
                k, sep, v = token.partition('=')
                if sep and k.startswith('androidboot.'): runtime['ro.boot.'+k[12:]] = v

    def expand(text):
        def repl(m):
            k, _, fallback = m[1].partition(':-')
            if k not in runtime and not fallback:
                raise ValueError('unresolved active property expansion: '+k)
            return runtime.get(k, fallback)
        value = re.sub(r'\$\{([^}]+)\}', repl, text.replace('$$','\x00'))
        if '$' in value: raise ValueError('unsupported active property expansion')
        return value.replace('\x00','$')

    def load(name, target=None, filt=None, required=False):
        target = values if target is None else target
        text = paths.read(name)
        if text is None:
            trace.append({'path':name,'present':False})
            if required: raise ValueError('required property source missing: '+name)
            return False
        if name in active: raise ValueError('property import cycle')
        active.add(name)
        trace.append({'path':name,'present':True,'filter':filt})
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith('#'): continue
            if line.startswith('import ') and not filt:
                words = line.split()
                if len(words) not in (2,3): raise ValueError('invalid property import')
                load(expand(words[1]), target, words[2] if len(words)==3 else None, required=True)
                continue
            k, sep, v = line.partition('='); k = k.rstrip(); v = v.lstrip()
            if not sep: continue
            if filt and not (k.startswith(filt[:-1]) if filt.endswith('*') else k==filt): continue
            if k.startswith('ctl.') or k in ('sys.powerctl','selinux.restorecon_recursive'): continue
            target[k] = expand(v)
        active.remove(name)
        return True

    def partition(name, limit, required=False):
        if load('/'+name+'/etc/build.prop'): return
        old = {}
        found = load('/'+name+'/default.prop',old)
        found = load('/'+name+'/build.prop',old) or found
        version = old.get('ro.'+name+'.build.version.sdk')
        if version is not None and (not re.fullmatch(r'[+-]?\d+',version) or int(version)>limit):
            raise ValueError('canonical property source missing for new '+name)
        if required and not found: raise ValueError('required partition property inventory empty: '+name)
        load('/'+name+'/default.prop'); load('/'+name+'/build.prop')

    # First-stage init relocates the boot ramdisk's property resource here.
    if not load('/second_stage_resources/system/etc/ramdisk/build.prop'):
        load('/system/etc/ramdisk/build.prop')
    load('/system/build.prop', required=True)
    partition('system_ext',30,required=True)
    load('/system_dlkm/etc/build.prop')
    load('/vendor/default.prop'); load('/vendor/build.prop',required=True)
    load('/vendor_dlkm/etc/build.prop'); load('/odm_dlkm/etc/build.prop')
    partition('odm',28)
    partition('product',30,required=True)
    load('/debug_ramdisk/adb_debug.prop')
    # This is a conservative superset when SELinux rejects a vendor write.
    # Reject unsafe definitions in ANY loaded source as well as effective map.
    for k,v in values.items():
        if ((k in ('ro.debuggable','ro.force.debuggable') and v!='0') or
            (k in ('ro.secure','ro.adb.secure') and v!='1') or
            (k.endswith('.build.type') and v!='user') or
            (k.endswith('.build.tags') and v!='test-keys')):
            raise ValueError('insecure final property: '+k)
    for k,v in {'ro.secure':'1','ro.adb.secure':'1','ro.debuggable':'0',
                'ro.build.type':'user','ro.vendor.build.type':'user'}.items():
        if values.get(k)!=v: raise ValueError('required secure default differs: '+k)
    return {'status':'PASS','sources':trace,'effective_version':{k:v for k,v in values.items() if k in ('ro.build.version.sdk','ro.build.version.sdk_full','ro.build.version.security_patch','ro.vendor.build.security_patch')},'effective_security':{k:v for k,v in values.items()
            if k in ('ro.secure','ro.adb.secure','ro.debuggable','ro.force.debuggable') or k.endswith(('.build.type','.build.tags'))}}


def reject_baked_keys(trees, boot=None, extra_rc=None):
    names = {'adb_keys','adb_temp_keys','adb_temp_keys.xml','adb_keys.xml'}
    texts = list((extra_rc or {}).values())
    for tree in trees.values():
        for p in Path(tree).rglob('*'):
            if p.name in names: raise ValueError('baked ADB-key location in final image')
            if p.is_symlink():
                if any(part in names for part in p.readlink().parts):
                    raise ValueError('baked ADB-key symlink target')
            elif p.is_file() and p.suffix in ('.rc','.sh'):
                texts.append(p.read_text(errors='replace'))
    if boot:
        for name,(meta,data) in boot_entries(boot).items():
            if Path(name).name in names or (stat.S_ISLNK(meta[1]) and any(n.encode() in data for n in names)):
                raise ValueError('baked ADB-key ramdisk location')
            if name.endswith(('.rc','.sh')): texts.append(data.decode(errors='replace'))
    for text in texts:
        for line in text.splitlines():
            line=line.strip()
            if not line or line.startswith('#'): continue
            if re.search(r'(?:^|[/\s])adb_(?:temp_)?keys(?:[.\s/]|$)|ADB_VENDOR_KEYS|--(?:vendor|auth)[-_]keys',line):
                raise ValueError('baked ADB-key init/helper reference')
    return {'status':'PASS','scope':'SYSTEM-as-root/vendor/ramdisk/decoded APEX, key paths, links and init/helper references'}


def wifi_inventory(vendor):
    root=Path(vendor); prefix='etc/a9-wifi/session/'
    session=json.loads((root/(prefix+'manifest.json')).read_text())
    if (session.get('mode')!='autonomous-daily' or any(session.get(k) is not False for k in
        ('syscall_tracing','trial_lifetime','post_run_full_trace_audit'))):
        raise ValueError('Wi-Fi release session mode differs')
    tools={'iw','audit-opens.awk','coordinator-target.sh','coordinator-tools.lock.json'}
    expected={'bin/a9ml-wifi-session.sh',prefix+'tools/SHA256SUMS',prefix+'country',
              'etc/init/init.a9ml-wifi-session.rc','bin/a9-wifi-lifetime',
              'etc/init/init.a9ml-wifi.rc','bin/a9ml-wifi-firmware.sh',
              'bin/a9-owner-inputs.sh','bin/a9-owner-mount','etc/a9-identity/identity-lib.sh',
              'etc/init/init.a9-owner-inputs.rc'}|{prefix+'tools/'+n for n in tools}
    # Selected r7 manifest uses a finite, exact set: unknown members are rejected.
    files=session.get('files',{})
    if set(files)!=expected: raise ValueError('Wi-Fi required manifest inventory differs/empty')
    for name,digest in files.items():
        p=root/name
        if p.is_symlink() or not p.is_file() or a.sha(p)!=digest: raise ValueError('Wi-Fi manifest member differs')
    sums={}
    for line in (root/(prefix+'tools/SHA256SUMS')).read_text().splitlines():
        digest,name=line.split()
        if name in sums: raise ValueError('duplicate tool checksum')
        sums[name]=digest
    if set(sums)!=tools: raise ValueError('Wi-Fi required tool checksums differ/empty')
    for name,digest in sums.items():
        if a.sha(root/(prefix+'tools')/name)!=digest: raise ValueError('Wi-Fi tool hash differs')
    return {'status':'PASS','manifest_members':len(files),'tool_members':len(sums)}


def installed_apex(trees,target_files=None):
    result={}
    for part,root in trees.items():
        paths=[p for p in Path(root).rglob('*') if not p.is_symlink() and p.is_file() and p.suffix in ('.apex','.capex')]
        if not paths: raise ValueError('required installed APEX inventory empty: '+part)
        for p in paths:
            key=str(p.resolve())
            if key in result: raise ValueError('duplicate installed APEX')
            result[key]=a.sha(p)
    if target_files:
        import zipfile
        with zipfile.ZipFile(target_files) as archive:
            selected={}
            for info in archive.infolist():
                if not info.filename.startswith(('SYSTEM/','SYSTEM_EXT/','PRODUCT/')) or Path(info.filename).suffix not in ('.apex','.capex'):
                    continue
                with archive.open(info) as stream:digest=__import__('hashlib').file_digest(stream,'sha256').hexdigest()
                # Basenames identify installed package roles; compare hashes
                # as well, so omitted/replaced final containers cannot hide.
                if Path(info.filename).name in selected: raise ValueError('duplicate target-files APEX role')
                selected[Path(info.filename).name]=digest
        actual={Path(k).name:v for k,v in result.items() if Path(k).is_relative_to(Path(trees['system']).resolve())}
        if not selected or actual!=selected: raise ValueError('installed SYSTEM APEX set differs from native target-files')
    return result


def require_apex_payloads(expected, payloads):
    if not expected or not payloads: raise ValueError('required decoded APEX inventory empty')
    actual={}
    for payload in payloads:
        row=json.loads((payload.parent/'container.json').read_text())
        name=str(Path(row['path']).resolve())
        if name in actual: raise ValueError('duplicate decoded APEX')
        actual[name]=row['sha256']
    if actual!=expected: raise ValueError('decoded APEX inventory differs from installed final images')
    return len(actual)
