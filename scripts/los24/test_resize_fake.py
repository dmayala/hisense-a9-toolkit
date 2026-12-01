#!/usr/bin/env python3
"""Exercise actual growth orchestration in a temporary repo with failing phone fakes.
Stops at the existing post-growth fit boundary; never runs real a9-env/tools.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

HERE=Path(__file__).resolve().parent
GOLDEN=Path('/home/user/A9-build/mainline/android/golden/super-lpdump.txt')
FAKE=r'''#!/usr/bin/env python3
import json,os,re,sys
from pathlib import Path
root=Path(os.environ['ARAM_FAKE_ROOT']);a=sys.argv[1:];tool=Path(sys.argv[0]).name
with (root/'calls').open('a') as f:f.write(tool+' '+json.dumps(a)+'\n')
s=json.loads((root/'state').read_text());text=(root/'lp').read_text()
if tool=='adb':
 if a[0]=='shell':
  cmd=" ".join(a[1:])
  if cmd.startswith('lpdump '): print(text)
  elif cmd=='getprop ro.boot.slot_suffix':print(s['slot'])
  elif cmd=='snapshotctl dump':print('Update state: '+s['snapshot'])
  elif cmd.startswith('dmctl table '):
   from actual_plan import parse_lp
   for lo,hi,at in parse_lp(text)['parts'][cmd.split()[-1]]['extents']: print(f'{lo}-{hi+1}: linear, 8:0 {at}')
  elif cmd.startswith("stat -Lc '%t:%T'"):print('8:0')
  elif cmd=='basename $(readlink -f /dev/block/by-name/super)':print('sda1')
  elif cmd.startswith('for d in /sys/block/dm-*;'):
   part=re.search(r' = (system_a|vendor_a) ]',cmd).group(1)
   print('/sys/block/dm-'+('0' if part=='system_a' else '1'))
  elif re.fullmatch(r'ls /sys/block/dm-[01]/slaves',cmd):print('sda1')
  elif re.fullmatch(r'cat /sys/block/dm-[01]/size',cmd):
   from actual_plan import parse_lp
   part='system_a' if '/dm-0/' in cmd else 'vendor_a'
   print(parse_lp(text)['parts'][part]['size']//512)
  elif cmd.startswith(('test -z ','test -f /metadata/ota/state ','mount -t ext4 -o ro,noload ','umount /metadata')):pass
  else:sys.exit('unexpected adb shell: '+cmd)
 elif a==['exec-out','dd if=/dev/block/by-name/super bs=1048576 count=1 2>/dev/null']:
  sys.stdout.buffer.write(bytes(1048576))
 elif a!=['reboot','fastboot']:sys.exit('unexpected adb args')
elif tool=='lpdump':
 assert len(a)==2 and re.fullmatch(r'--slot=\d+',a[0])
 assert Path(a[1]).stat().st_size==1048576
 print(text)
elif tool=='fastboot':
 if a[0]=='delete-logical-partition' and a[1] in ('product_a','system_ext_a'):
  text=re.sub(r'  Name: '+a[1]+r'\n.*?(?=------------------------)', '',text,flags=re.S)
  if s['move_b']:text=text.replace('linear super 6146048','linear super 6146049',1)
 elif a[:2]==['resize-logical-partition','system_a']:
  from actual_plan import parse_lp
  p=parse_lp(text)['parts']['system_a'];lo,hi,at=p['extents'][-1]
  text=text.replace(f'{lo} .. {hi} linear super {at}',f'{lo} .. {hi+(int(a[2])-p["size"])//512} linear super {at}',1)
 elif a!=['reboot','recovery']:sys.exit('unexpected fastboot args')
else:sys.exit('unexpected tool')
(root/'lp').write_text(text)
'''


class GrowthFake(unittest.TestCase):
    def test_growth_snapshot_and_b_movement_paths(self):
        for snapshot,move_b,slot,expected in [('none',False,'_b',3),('merging',False,'_b',0),('none',True,'_b',1),('none',False,'_a',0),
                                               ('none\nRead state file failed: Input/output error',False,'_b',0)]:
            with self.subTest(snapshot=snapshot,move_b=move_b,slot=slot),tempfile.TemporaryDirectory(prefix='aram-script-fake-',dir='/tmp') as td:
                td=Path(td);scripts=td/'scripts';scripts.mkdir();dest=scripts/'los24';dest.mkdir()
                for name in ('install-a-ram.sh','aram_resize.py'):shutil.copyfile(HERE/name,dest/name)
                shutil.copyfile(HERE/'aram_plan.py',dest/'actual_plan.py')
                (td/'lp').write_text(GOLDEN.read_text());(td/'state').write_text(json.dumps({'snapshot':snapshot,'move_b':move_b,'slot':slot}))
                (scripts/'a9-env.sh').write_text('''ADB="$ARAM_FAKE_ROOT/scripts/los24/adb"
FB="$ARAM_FAKE_ROOT/scripts/los24/fastboot"
a9_usb_lock() { :; }
a9_wait_stable() { :; }
a9_wait_fastboot() { :; }
a9_fbvar() { case "$1" in is-userspace) echo yes;; snapshot-update-status) echo none;; current-slot) echo b;; *) return 99;; esac; }
''')
                for name in ('adb','fastboot','lpdump'):
                    p=dest/name;p.write_text(FAKE);p.chmod(0o755)
                (dest/'aram_plan.py').write_text('''from actual_plan import *
import sys
if __name__=='__main__':
 if sys.argv[1]=='bundle':
  if '--shell' in sys.argv:
   for name in ('SYSTEM','VENDOR','BOOT','DTBO'):
    size=3586498560 if name=='SYSTEM' else 1
    print(f'{name}\\t/fake/{name}\\thash\\t{size}')
  else: print('fixture ready')
 elif sys.argv[1]=='fit':sys.exit(42) # stop before existing write path
 else:sys.exit(99)
''')
                env={**os.environ,'ARAM_FAKE_ROOT':str(td),'PYTHONDONTWRITEBYTECODE':'1',
                     'PATH':str(dest)+os.pathsep+os.environ['PATH']}
                r=subprocess.run(['bash',str(dest/'install-a-ram.sh'),'--write','--grow-system-a'],env=env,capture_output=True,text=True)
                import re
                m=re.search(r'Owner evidence: (/tmp/a9-aram-install\.[A-Za-z0-9]+)',r.stdout)
                if m:shutil.rmtree(m[1])
                self.assertNotEqual(r.returncode,0)
                calls=(td/'calls').read_text()
                edits=[l for l in calls.splitlines() if 'logical-partition' in l]
                self.assertEqual(len(edits),expected,r.stdout+r.stderr+calls)
                if expected==3:
                    self.assertEqual(r.returncode,42,r.stderr)
                    self.assertIn('"product_a"',edits[0]);self.assertIn('"system_ext_a"',edits[1]);self.assertIn('"system_a"',edits[2])
                self.assertFalse(any('"flash"' in l for l in calls.splitlines()))


if __name__=='__main__':unittest.main()
