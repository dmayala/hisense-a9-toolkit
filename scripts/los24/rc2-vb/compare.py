"""Host-only comparison against R171g; no image is an assembly producer."""
from pathlib import Path
import hashlib, json, stat, subprocess as sp, sys

def sha(p):
    with Path(p).open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def read(image, cmd):
    return sp.check_output(['debugfs','-R',cmd,str(image)],stderr=sp.DEVNULL)

def inspect(image):
    rows={}; todo=['/']
    while todo:
        parent=todo.pop()
        for line in read(image,'ls -p '+parent).decode().splitlines():
            if not line.startswith('/'): continue
            f=line.split('/'); mode=int(f[2],8); name=f[5]
            if name in ('.','..'): continue
            name=parent.rstrip('/')+'/'+name
            row=dict(mode=oct(mode),uid=int(f[3]),gid=int(f[4]))
            if stat.S_ISDIR(mode): todo.append(name); row['kind']='directory'
            elif stat.S_ISREG(mode):
                row.update(kind='file',size=int(f[6]),sha256=hashlib.sha256(read(image,'cat '+name)).hexdigest())
            elif stat.S_ISLNK(mode): row.update(kind='symlink',stat=read(image,'stat '+name).decode())
            rows[name.lstrip('/')]=row
    return rows

if __name__=='__main__':
    out=Path(sys.argv[1]); out.mkdir(exist_ok=True,parents=True)
    image=Path('/share/build/los24-r171g/vendor.img')
    assert sha(image)=='e095df336df23f94cad87af2c9a61ea0c240d5604e5a225552a53c79430dacb0'
    rows=inspect(image)
    (out/'r171g-inventory.json').write_text(json.dumps(rows,indent=2)+'\n')
    base=json.loads(Path('/share/build/rc1m-vendor-real-g9-boot8-r5-rro/plan/manifest.json').read_text())['files']
    changes=[]
    for name in sorted(set(base)|set(rows)):
        a=base.get(name); b=rows.get(name)
        if name=='' or (a and b and a['kind']==b['kind']=='directory'): continue
        if not a or not b or a['kind']!=b['kind'] or (a['kind']=='file' and a['sha256']!=b['sha256']):
            changes.append(dict(path=name,base=a,r171g=b))
    (out/'rc1-r171g-diff.json').write_text(json.dumps(changes,indent=2)+'\n')
    print('Changed regular/symlink paths:',len(changes))
    for row in changes: print(row['path'])
