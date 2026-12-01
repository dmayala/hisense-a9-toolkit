#!/usr/bin/env python3
"""Check every vendor ELF's strong dynamic imports against its linked closure.

Uses the existing HAL namespace/path resolver, actual init LD_LIBRARY_PATH,
exact SYSTEM APEXes and readelf. Never executes target code. Unresolved weak
imports are legal ELF and counted separately. ET_REL modules/static binaries
have no dynamic imports; their kernel/static link is outside this check.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import subprocess as sp
import hashlib
import struct

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('hal_needed', HERE/'check-hal-needed.py')
hal = importlib.util.module_from_spec(spec);spec.loader.exec_module(hal)
ALIASES = dict(hal.ALIASES, **{
    '/vendor/lib64/hw/android.hardware.boot@1.0-impl-1.1-qti.so': 'vendor.boot-hal-1-1',
    '/vendor/lib64/libcamera/ipa/ipa_soft_simple.so': 'vendor.camera-provider-a9',
    '/vendor/libexec/libcamera/soft_ipa_proxy': 'vendor.camera-provider-a9',
})


def split_symbol(name):
    if '@@' in name:
        base, version = name.split('@@', 1)
        return base, version, True
    if '@' in name:
        base, version = name.split('@', 1)
        return base, version, False
    return name, None, True


def symbol_rows(text):
    # GNU readelf versions print AArch64 IFUNC as the multi-token type
    # "<OS specific>: 10". Bind columns by their labels, not fixed offsets.
    pattern=re.compile(r'^\s*\d+:\s+\S+\s+\S+\s+.+?\s+'
                       r'(GLOBAL|WEAK|UNIQUE|LOCAL)\s+(DEFAULT|PROTECTED|HIDDEN|INTERNAL)\s+'
                       r'(\S+)\s+(\S+)(?:\s+\(\d+\))?\s*$')
    for line in text.splitlines():
        match=pattern.match(line)
        if match:yield match.groups()


def symbols(text):
    defined, strong, weak = set(), set(), set()
    for binding, visibility, index, decorated in symbol_rows(text):
        name, version, default = split_symbol(decorated)
        if index=='UND':
            if binding=='GLOBAL':strong.add((name, version))
            elif binding=='WEAK':weak.add((name, version))
        elif binding in ('GLOBAL','WEAK','UNIQUE') and visibility in ('DEFAULT','PROTECTED'):
            defined.add((name, version))
            if default:defined.add((name, None))
    return defined, strong, weak


class Subimage(hal.Image):
    def __init__(self, path, prefix):super().__init__(path);self.prefix=prefix.rstrip('/')
    def info(self,p):return super().info(self.prefix+'/'+p.lstrip('/'))
    def read(self,p):return super().read(self.prefix+'/'+p.lstrip('/'))
    def names(self,p):return super().names(self.prefix+'/'+p.lstrip('/'))


class Audit(hal.Audit):
    def elf(self,path):
        q=self.fs.locate(path)
        if q and q[0] not in self.cache and q[3]=='file':
            data=q[1].read(q[2])
            if data[:4]==b'\x7fELF' and len(data)>=20:
                abi=(data[4],struct.unpack_from('<H',data,18)[0])
                if abi not in ((1,40),(2,183)):
                    # DSP/modem ELF is firmware, not an Android process DSO.
                    self.cache[q[0]]=dict(path=q[0],abi=abi,needed=[],runpath=[],sha256=hashlib.sha256(data).hexdigest(),non_android=True,symbols=(set(),set(),set()))
        row=super().elf(path)
        if row is not None and 'symbols' not in row:
            temp=self.out/'symbols.elf';temp.write_bytes(self.fs.read(row['path']))
            raw=sp.check_output([str(self.readelf),'--dyn-syms','--wide',str(temp)],text=True)
            row['symbols']=symbols(raw)
            row['global_unversioned']={name for binding,visibility,index,name in symbol_rows(raw) if index!='UND' and binding in ('GLOBAL','WEAK','UNIQUE') and visibility in ('DEFAULT','PROTECTED') and '@' not in name}
            versions=sp.check_output([str(self.readelf),'--version-info','--wide',str(temp)],text=True)
            row['version_definitions']=set(re.findall(r'Name: ([^\s]+)',versions.split('Version needs section')[0]))

        return row

    def check_symbols(self,root,paths,context='vendor'):
        begin=len(self.edges);summary=self.check(root,paths,context);edges=self.edges[begin:]
        rootrow=self.elf(root);objects={rootrow['path']:context}
        for edge in edges:
            row=self.elf(edge['resolved'])
            if row is not None:objects[row['path']]=edge['namespace']
        # The dynamic linker also supplies ld-android exports implicitly.
        lib='lib64' if rootrow['abi'][0]==2 else 'lib'
        linker=self.platform('ld-android.so',lib)
        if rootrow['needed'] and linker:
            row=self.elf(linker)
            if row:objects[row['path']]='platform'
        exports={context:set() for context in ('vendor','platform','vndk')}
        for path,context in objects.items():exports[context].update(self.elf(path)['symbols'][0])
        # Vendor can see the directly linked LLNDK exports. Platform-private
        # transitive exports do not become a wildcard vendor search scope.
        visible=set(exports['vendor'])|exports['vndk']
        exposed=set()
        for edge in edges:
            parent=self.elf(edge['parent']);target=self.elf(edge['resolved'])
            if target and objects.get(parent['path'])=='vendor' and edge['namespace']=='platform':
                exposed.add(target['path']);visible.update(target['symbols'][0])
        if linker:visible.update(self.elf(linker)['symbols'][0])
        # Bionic accepts any requested version from an unversioned provider;
        # if a provider lacks the requested version, its GLOBAL definition
        # also matches. See android16-release linker_soinfo.cpp check_symbol_version.
        def unresolved(required,scope,providers):
            return {s for s in required-scope if not (s[1] is not None and any(s[0] in row.get('global_unversioned',set()) and s[1] not in row.get('version_definitions',set()) for row in providers))}
        missing=[];weak=0;imports=0
        for path,context in objects.items():
            _,strong,optional=self.elf(path)['symbols']
            scope=visible if context=='vendor' else exports['platform']|exports['vndk']
            providers=[self.elf(p) for p,c in objects.items() if (c in ('vendor','vndk') or p in exposed or p==(self.elf(linker)['path'] if linker else None))] if context=='vendor' else [self.elf(p) for p,c in objects.items() if c in ('platform','vndk')]
            imports+=len(strong);weak+=len(unresolved(optional,scope,providers))
            for name,version in sorted(unresolved(strong,scope,providers),key=lambda x:(x[0],x[1] or '')):
                missing.append(dict(root=root,object=path,symbol=name,version=version,error='unresolved_strong_symbol',namespace=context))
        self.failures+=missing
        return dict(**summary,strong_imports=imports,unresolved_weak=weak,unresolved_strong=len(missing),platform_exports=sorted(exposed))


def check_startup(audit,configs,roots,linkerconfig,ns,out):
    # Query noatsecure from actual selected binary TE rules. Mask only the
    # unsupported FunctionFS policycap in the disposable host parser copy.
    spec=importlib.util.spec_from_file_location('onb_policy',HERE.parent/'acceptance/onb.py');onb=importlib.util.module_from_spec(spec);spec.loader.exec_module(onb)
    blob=audit.fs.read('/vendor/etc/selinux/precompiled_sepolicy');host,cleared=onb.policy_for_host(blob);policy=out/'host-query.policy';policy.write_bytes(host)
    cc=next(Path('/nix/store').glob('*gcc-wrapper-14.3.0/bin/gcc'))
    inc='/nix/store/blq676h0hx4dq5hlrn6gbxa7zygkvqvz-libsepol-3.8.1-dev/include';lib='/nix/store/q97pqkiy6bc27zh80167c8w478wbvg42-libsepol-3.8.1/lib/libsepol.a'
    query=out/'init-secure';sp.run([cc,'-O2','-I'+inc,HERE/'check-init-secure.c',lib,'-o',query],check=True)
    result=[];cache={}
    for root in sorted(roots):
        data=audit.fs.read(root)
        if data is None or not ns.interpreter(data):continue
        q=audit.fs.locate(root);source,local=q[1],q[2]
        metadata=source.debug('ea_get '+local+' security.selinux').decode(errors='replace');m=re.search(r'(u:object_r:[A-Za-z0-9_]+:s0)',metadata)
        if not m:raise ValueError('executable label absent '+root)
        cfgs=[c for c in configs.values() if c['exe']==root]
        if root in ALIASES:cfgs=[configs[ALIASES[root]]]
        cfgs=cfgs or [dict(paths=[],rc=None)]
        for cfg in cfgs:
            exec_label=m[1]
            if root in ALIASES:
                q2=audit.fs.locate(cfg['exe']);meta=q2[1].debug('ea_get '+q2[2]+' security.selinux').decode(errors='replace');exec_label=re.search(r'(u:object_r:[A-Za-z0-9_]+:s0)',meta)[1]
            override='-'
            if cfg['rc']:
                text=audit.fs.read(cfg['rc']).decode();inservice=False
                for line in text.splitlines():
                    if line.startswith('service '):inservice=line.split()[2]==cfg.get('exe',root)
                    elif line and not line[0].isspace():inservice=False
                    elif inservice and line.strip().startswith('seclabel '):override=line.split()[1]
            args=exec_label+' '+override
            if args not in cache:
                raw=sp.check_output([query,policy],input=args+'\n',text=True).split();cache[args]=(raw[-2],raw[-1]=='1')
            context,secure=cache[args]
            deployed=root
            config_path=linkerconfig/'ld.config.txt'
            if deployed.startswith('/apex/'):
                candidate=linkerconfig/deployed.split('/')[2]/'ld.config.txt'
                if candidate.exists():config_path=candidate
            config=ns.Config(config_path.read_text());row=ns.check(audit,config,deployed,cfg['paths'],secure);row['source']=root;row['byte_identical_deployed_alias']=deployed!=root;row['selinux_context']=context;row['host_only_cap12_clear']=bool(cleared);result.append(row)
    return result


def run(vendor,system,out,readelf=hal.READELF,linkerconfig=None):
    out.mkdir(parents=True,exist_ok=False)
    fs=hal.Files(out);fs.mount('/vendor',hal.Image(vendor));fs.mount('/system',Subimage(system,'/system'))
    for name in ('system_ext','product'):fs.mount('/'+name,Subimage(system,'/system/'+name))
    vendor_apex=[]
    try:
        for p in fs.walk('/vendor/apex'):
            if p.endswith(('.apex','.capex')):vendor_apex.append(fs.apex(fs.read(p),p))
        for directory in ('/system/apex','/system_ext/apex','/product/apex'):
            for p in fs.walk(directory):
                if p.endswith(('.apex','.capex')):fs.apex(fs.read(p),p,platform=True)
        rcs=[p for p in fs.walk('/vendor/etc/init') if p.endswith('.rc')]
        for apex in vendor_apex:rcs += [p for p in fs.walk(apex+'/etc') if p.endswith('.rc')]
        configs=hal.services(fs,rcs)
        llndk=fs.read('/system/etc/llndk.libraries.txt')
        if llndk is None:raise ValueError('SYSTEM LLNDK list absent')
        audit=Audit(fs,out,[x.strip() for x in llndk.decode().splitlines() if x.strip() and not x.startswith('#')],readelf)
        props=dict(line.split('=',1) for line in fs.read('/vendor/build.prop').decode().splitlines() if '=' in line and not line.startswith('#'))
        version=props.get('ro.vndk.version',props.get('ro.vendor.vndk.version','')).strip()
        if version:raise ValueError('VNDK-selected vendor requires an explicit VNDK namespace model; refusing VNDK-less audit')
        # A boot-client copy is deployed as a SYSTEM file by an early-init
        # readonly bind; audit it in its deployed platform context.
        client='/vendor/lib64/a9-boot-client/libboot_control_client.so'
        bound=fs.read(client)
        if bound is not None:
            class Bound(hal.Tree):
                def info(self,p):return ('file',None) if p=='/' else (None,None)
                def read(self,p):return bound
            fs.mount('/system/lib64/libboot_control_client.so',Bound(out))
        roots=set(fs.walk('/vendor'))
        for apex in vendor_apex:roots.update(fs.walk(apex))
        private={}
        for cfg in configs.values():
            for directory in cfg['paths']:
                if directory.startswith(('/vendor/lib/','/vendor/lib64/')):
                    for p in fs.walk(directory):private.setdefault(p,[]).append(cfg)
        rows=[];scanned=0;non_android=[]
        for root in sorted(roots):
            scanned+=1
            row=audit.elf(root)
            if row is None:continue
            if root==client:continue  # Checked as SYSTEM below, where init binds it.
            if row.get('non_android'):
                non_android.append(dict(path=root,abi=row['abi'],reason='DSP/modem firmware ELF; does not link SYSTEM/vendor Android DSOs'));continue
            candidates=[c for c in configs.values() if c['exe']==root] or private.get(root,[]) or private.get(row['path'],[])
            if root in ALIASES:
                name=ALIASES[root]
                if name not in configs:raise ValueError('plugin requires missing deployed service context: '+root)
                candidates=[configs[name]]
            unique={tuple(c['paths']):c for c in candidates or [dict(paths=[])]}
            for cfg in unique.values():rows.append(audit.check_symbols(root,cfg['paths']))
        if bound is not None:
            rows.append(audit.check_symbols('/system/lib64/libboot_control_client.so',[],'platform'))
        if not rows:raise ValueError('no vendor ELF objects')
        startup=[]
        if linkerconfig is None:raise ValueError('generated --linkerconfig directory required for executable startup gate')
        ns_spec=importlib.util.spec_from_file_location('linker_ns',HERE/'linker-namespace.py');ns=importlib.util.module_from_spec(ns_spec);ns_spec.loader.exec_module(ns)
        startup=check_startup(audit,configs,roots,linkerconfig,ns,out)
        for row in startup:audit.failures+=row['failures']
        inventory={p:dict(sha256=r['sha256'],abi=r['abi'],needed=r['needed'],strong_imports=len(r['symbols'][1])) for p,r in audit.cache.items() if r and p.startswith('/vendor/')}
        result=dict(startup=startup,linkerconfig=str(linkerconfig),status='FAIL' if audit.failures else 'PASS',host_only=True,executed_target=False,files_scanned=scanned,vendor_elfs=len(inventory),non_android_elfs=non_android,roots=rows,inventory=inventory,failures=audit.failures,edges=audit.edges,weak_imports='Undefined WEAK may legally resolve to zero; not a link error.',scope='Strong dynamic imports plus every vendor executable DT_NEEDED under the exact generated namespace configuration and selected-policy noatsecure decision; no target execution in this static gate. ET_REL/static ELF have no dynamic imports; kernel module symbols are outside this check.')
        (out/'vendor-symbols.json').write_text(json.dumps(result,indent=2)+'\n')
        print('VENDOR_SYMBOLS',result['status'],'vendor_elfs='+str(len(inventory)),'failures='+str(len(audit.failures)),flush=True)
        for failure in audit.failures[:15]:print(json.dumps(failure,sort_keys=True),flush=True)
        return result
    finally:
        for source in fs.mounts.values():
            if isinstance(source,hal.Image) and source.path.parent==out:source.path.unlink()
        for name in ('inspect.elf','symbols.elf'):(out/name).unlink(missing_ok=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--vendor',type=Path,required=True);ap.add_argument('--system',type=Path,required=True)
    ap.add_argument('--linkerconfig',type=Path,required=True,help='exact generated directory from boot-control/prepare-linkerconfig.py');ap.add_argument('--out',type=Path,required=True);ap.add_argument('--readelf',type=Path,default=hal.READELF)
    a=ap.parse_args()
    raise SystemExit(int(run(a.vendor,a.system,a.out,a.readelf,a.linkerconfig)['status']!='PASS'))
