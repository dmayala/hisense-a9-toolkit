# SPDX-License-Identifier: Apache-2.0
"""Read-only, file-specific qualification of inputs from the pinned LOS manifest."""
import hashlib
from pathlib import Path, PurePosixPath
import re
import subprocess
import xml.etree.ElementTree as ET
import inventory


class ManifestInputs:
    def __init__(self,source,manifest,digest):
        self.source=Path(source).resolve();self.manifest=Path(manifest);self.digest=digest
        if inventory.sha(self.manifest)!=digest:raise ValueError('pinned LOS manifest changed')
        self.projects={};self.used={};self.heads={}
        for row in ET.parse(self.manifest).getroot().findall('project'):
            name=row.get('path',row.get('name',''));parts=PurePosixPath(name).parts
            if not name or name.startswith('/') or any(p in ('..','.') for p in parts) or '\\' in name:
                raise ValueError('unsafe pinned project path')
            revision=row.get('revision','')
            if not re.fullmatch('[0-9a-f]{40}',revision) or name in self.projects:
                raise ValueError('duplicate/unpinned manifest project')
            root=(self.source/name).resolve()
            if not root.is_relative_to(self.source) or root==self.source:raise ValueError('manifest project escapes LOS source')
            self.projects[name]=(root,revision)

    def git(self,root,*arguments):
        return subprocess.check_output(['git','--no-optional-locks','-C',str(root),*arguments])

    def describe(self,path):
        path=Path(path).resolve()
        if path in self.used:return self.used[path]
        candidates=[(name,root,rev) for name,(root,rev) in self.projects.items() if path.is_relative_to(root)]
        if not candidates:raise ValueError('input outside completed output and pinned manifest projects')
        name,root,revision=max(candidates,key=lambda row:len(row[1].parts))
        if root not in self.heads:
            if Path(self.git(root,'rev-parse','--show-toplevel').decode().strip()).resolve()!=root:
                raise ValueError('manifest project is not its own Git checkout: '+name)
            head=self.git(root,'rev-parse','HEAD^{commit}').decode().strip()
            if head!=revision:raise ValueError('manifest project revision differs: '+name)
            self.heads[root]=revision
        relative=path.relative_to(root).as_posix()
        rows=self.git(root,'ls-tree','-z',revision,'--',relative).split(b'\0');rows=[r for r in rows if r]
        if len(rows)!=1:raise ValueError('manifest input is not one tracked pinned file: '+relative)
        entry,filename=rows[0].split(b'\t',1);mode,kind,oid=entry.split()
        if filename.decode()!=relative or kind!=b'blob' or mode not in (b'100644',b'100755'):
            raise ValueError('manifest input is not a pinned regular blob')
        if not path.is_file():raise ValueError('manifest input absent')
        original=self.git(root,'cat-file','blob',oid.decode());actual=inventory.sha(path)
        lfs=re.fullmatch(rb'version https://git-lfs.github.com/spec/v1\noid sha256:([0-9a-f]{64})\nsize ([0-9]+)\n?',original)
        if lfs:
            if actual!=lfs[1].decode() or path.stat().st_size!=int(lfs[2]):raise ValueError('pinned LFS payload changed')
        elif actual!=hashlib.sha256(original).hexdigest():raise ValueError('manifest file differs from pinned Git blob')
        result={'root':str(root),'relative':relative,'project_path':name,'project_revision':revision,
            'git_blob':oid.decode(),'file_sha256':actual,'manifest_sha256':self.digest,
            'payload':'verified Git LFS object' if lfs else 'pinned Git blob'}
        self.used[path]=result;return result

    def verify(self):
        if inventory.sha(self.manifest)!=self.digest:raise ValueError('pinned LOS manifest changed')
        for root,revision in self.heads.items():
            if self.git(root,'rev-parse','HEAD^{commit}').decode().strip()!=revision:raise ValueError('selected manifest project changed')
        for path,row in self.used.items():
            if inventory.sha(path)!=row['file_sha256']:raise ValueError('qualified manifest input changed')
