"""Resolve executable DT_NEEDED using generated Android namespace configuration."""
import posixpath as pp
import re
import struct


def interpreter(data):
 if data[:4]!=b'\x7fELF' or data[5]!=1:return False
 if data[4]==2:off=struct.unpack_from('<Q',data,32)[0];size,count=struct.unpack_from('<HH',data,54)
 elif data[4]==1:off=struct.unpack_from('<I',data,28)[0];size,count=struct.unpack_from('<HH',data,42)
 else:raise ValueError('unsupported ELF class')
 return any(struct.unpack_from('<I',data,off+i*size)[0]==3 for i in range(count))


class Config:
 def __init__(self,text):
  self.dirs=[];self.sections={};section=None
  for line in text.splitlines():
   line=line.split('#',1)[0].strip()
   if not line:continue
   if line.startswith('['):section=line.strip('[]');self.sections[section]={};continue
   m=re.fullmatch(r'([\w.]+)\s*(\+?=)\s*(.*)',line)
   if not m:raise ValueError('unparsed linker configuration: '+line)
   key,op,value=m.groups()
   if section is None:
    if key.startswith('dir.'):self.dirs.append((key[4:],value))
    continue
   dest=self.sections[section]
   if op=='+=':dest[key]+=(',' if key.endswith('.links') else ':')+value
   else:dest[key]=value
 def section(self,exe):
  for name,path in self.dirs:
   if exe==path or exe.startswith(path.rstrip('/')+'/'):return name,self.sections[name]
  # Bionic init_default_namespace_no_config: exact built-in non-ASAN
  # fallback when no directory selector matches (e.g. vendor/libexec).
  return 'bionic-fallback',{'namespace.default.isolated':'false','namespace.default.search.paths':'/system/${LIB}:/odm/${LIB}:/vendor/${LIB}'}


def check(audit,config,root,envpaths=(),secure=True,executable=None,preloads=()):
 section,cfg=config.section(executable or root);first=audit.elf(root);lib='lib64' if first['abi'][0]==2 else 'lib'
 def value(ns,key):return cfg.get('namespace.'+ns+'.'+key,'')
 def paths(ns,key):return [p.replace('${LIB}',lib) for p in value(ns,key).split(':') if p]
 def accessible(ns,path):
  if value(ns,'isolated')!='true':return True
  return pp.dirname(path) in paths(ns,'search.paths') or any(path==p or path.startswith(p.rstrip('/')+'/') for p in paths(ns,'permitted.paths'))
 def local(name,ns,runpaths):
  search=(list(envpaths) if ns=='default' and not secure else [])+runpaths+paths(ns,'search.paths')
  for directory in search:
   p=pp.normpath(directory+'/'+name);q=audit.fs.locate(p)
   if q and q[3]=='file' and accessible(ns,q[0]):return p
  return None
 def resolve(name,ns,runpaths,seen=()):
  if ns in seen:return None
  target=local(name,ns,runpaths)
  if target:return target,ns
  for link in filter(None,value(ns,'links').split(',')):
   allowed=value(ns,'link.'+link+'.shared_libs').split(':')
   if name in allowed or value(ns,'link.'+link+'.allow_all_shared_libs')=='true':
    # Links are one hop: the target namespace searches its own paths. Its
    # dependencies subsequently resolve using that namespace's links.
    target=local(name,link,[])
    if target:return target,link
  return None
 loaded={};visited=set();edges=[];failures=[];queue=[(root,'default')]+[(p,'default') for p in preloads]
 for path,ns in queue:
  row=audit.elf(path)
  if row is None:failures.append(dict(root=root,parent=path,error='not_elf'));continue
  key=(row['path'],ns)
  if key in visited:continue
  visited.add(key)
  if row['abi']!=first['abi']:failures.append(dict(root=root,parent=path,error='wrong_elf_abi'));continue
  origin=pp.dirname(path);runpaths=[pp.normpath(p.replace('${ORIGIN}',origin).replace('$ORIGIN',origin).replace('${LIB}',lib)) for p in row['runpath']]
  if any('$' in p or not p.startswith('/') for p in runpaths):raise ValueError('unsupported RUNPATH '+path)
  for name in row['needed']:
   if '/' in name:raise ValueError('slashed DT_NEEDED requires explicit handling '+name)
   # The interpreter's ld-android.so is already loaded, not a filesystem
   # dependency found through namespace search paths.
   found=('/apex/com.android.runtime/bin/'+('linker64' if lib=='lib64' else 'linker'),ns) if name=='ld-android.so' else loaded.get((ns,name)) or resolve(name,ns,runpaths)
   if found is None:failures.append(dict(root=root,parent=path,needed=name,error='missing_startup_dt_needed',namespace=ns,section=section,secure=secure));continue
   loaded[(ns,name)]=found;target,targetns=found
   edges.append(dict(root=root,parent=path,needed=name,resolved=target,namespace=targetns,parent_namespace=ns));queue.append((target,targetns))
 return dict(root=root,section=section,secure=secure,environment_used=not secure,ld_library_path=list(envpaths),objects=len(visited),nodes=[dict(path=p,namespace=ns) for p,ns in sorted(visited)],edges=edges,failures=failures)


def symbol_report(audit,result):
 """Strong imports over the actual loaded namespace graph (diagnostic only).

 Symbol interposition/order and arbitrary later dlopen remain runtime questions.
 Cross-namespace dependencies expose their actual imported objects, not every
 transitive private platform library as a wildcard vendor export.
 """
 objects={(r['path'],r['namespace']):audit.elf(r['path']) for r in result['nodes']}
 exports={ns:set() for _,ns in objects}
 for (_,ns),row in objects.items():exports[ns].update(row['symbols'][0])
 exposed={ns:set() for ns in exports}
 for edge in result['edges']:
  if edge['parent_namespace']!=edge['namespace']:
   exposed[edge['parent_namespace']].add(audit.elf(edge['resolved'])['path'])
 failures=[];imports=0
 for (path,ns),row in objects.items():
  providers=[r for (p,n),r in objects.items() if n==ns or p in exposed[ns]]
  # The interpreter exports symbols irrespective of the object's namespace.
  linker='/apex/com.android.runtime/bin/'+('linker64' if row['abi'][0]==2 else 'linker')
  if audit.fs.locate(linker):providers.append(audit.elf(linker))
  scope=set().union(*(r['symbols'][0] for r in providers));required=row['symbols'][1];imports+=len(required)
  for name,version in sorted(required-scope,key=lambda x:(x[0],x[1] or '')):
   if version is not None and any(name in r.get('global_unversioned',set()) and version not in r.get('version_definitions',set()) for r in providers):continue
   failures.append(dict(object=path,namespace=ns,symbol=name,version=version,error='unresolved_strong_symbol'))
 return dict(strong_imports=imports,unresolved_strong=len(failures),symbol_failures=failures)
