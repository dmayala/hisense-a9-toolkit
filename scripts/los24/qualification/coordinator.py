#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""COORDINATOR ONLY: RC1-K preparation and explicitly selected phone phases.

No phone phase runs implicitly. adb output containing identities is captured,
reduced to declared states and never printed or stored verbatim.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import socket
import struct
import subprocess as sp
import tempfile
import time
from contextlib import contextmanager

import space

HERE=Path(__file__).resolve().parent
KIT=HERE.parents[2]
if (HERE/'source.json').is_file():KIT=Path(json.loads((HERE/'source.json').read_text())['toolkit']['path'])
BASE=('boot','system','vendor','dtbo')


def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def save(path,value):
    Path(path).write_text(json.dumps(value,indent=2)+'\n')


def call(argv,data=None,env=None,timeout=120):
    result=sp.run(list(map(str,argv)),input=data,capture_output=True,env=env,timeout=timeout)
    if result.returncode:raise ValueError('command failed; raw output withheld')
    return result.stdout


def adb(args):
    if args.transport_id is None:raise ValueError('select coordinator-owned numeric adb --transport-id')
    return [args.adb,'-t',str(args.transport_id)]


def shell(args,command,data=None,timeout=120):
    return call([*adb(args),'shell',command],data=data,timeout=timeout)


def recovery(args):
    output=shell(args,"test \"$(id -u)\" = 0 && test -n \"$(getprop ro.twrp.version)\" && test \"$(getprop ro.product.device)\" = HLTE556N && test \"$(bootctl get-current-slot)\" = 0 && test \"$(bootctl get-active-boot-slot)\" = 0 && echo RC1K_TWRP_A")
    if output.strip()!=b'RC1K_TWRP_A':raise ValueError('coordinator must select slot-A TWRP')


def normalized_public(data):
    fields=data.decode('ascii').strip().split()
    if not fields:raise ValueError('empty public key')
    token=fields[0]
    raw=base64.b64decode(token,validate=True)
    if len(raw)!=524 or len(token)!=700 or struct.unpack_from('<I',raw)[0]!=64 or struct.unpack_from('<I',raw,520)[0]!=65537:
        raise ValueError('expected Android RSA2048 adb public-key encoding')
    return token.encode()+b'\n'


def measure(args):
    recovery(args)
    if args.out.exists():raise ValueError('use fresh evidence output')
    dumps=[shell(args,'lpdump --slot='+str(i)+' /dev/block/by-name/super').decode() for i in (0,1)]
    layouts=[space.parse(text) for text in dumps]
    if layouts[0]!=layouts[1]:raise ValueError('LP metadata slots disagree')
    info=json.loads(shell(args,'lpdump --slot=0 --json /dev/block/by-name/super'))
    value=space.budget(layouts[0],info)
    value.update(status='PASS',lpdump_sha256=[hashlib.sha256(x.encode()).hexdigest() for x in dumps],
        read_only_phone_commands=True,layout=layouts[0])
    args.out.parent.mkdir(parents=True,exist_ok=True);save(args.out,value)
    print('AVAILABLE_SUPER_BYTES='+str(value['AVAILABLE_SUPER_BYTES']))
    print('LP_EXACT_PLAN_REQUIRED=true')


def authorize(args):
    recovery(args)
    usb_address=call([*adb(args),'get-devpath']).decode().strip()
    if not re.fullmatch(r'usb:[0-9]+-[0-9.]+',usb_address):raise ValueError('selected recovery must use a USB port')
    token=normalized_public(args.public_key.read_bytes())
    script=(HERE/'authorize-key.sh').read_text()
    output=shell(args,'sh -c '+shlex.quote(script),token)
    if b'owner_key_metadata=PASS' not in output:raise ValueError('owner key metadata check failed')
    receipt={'status':'PASS','public_key_token_sha256':hashlib.sha256(token).hexdigest(),
        'host_usb_address':usb_address,
        'owner':1000,'group':2000,'mode':'0640','directory_mode':'2750',
        'selinux_context':'u:object_r:adb_keys_file:s0','location':'/data/misc/adb/adb_keys',
        'scope':'owner data only; no image or adbd authentication change','first_android_boot_proved':False}
    save(args.out,receipt);print('owner_data_key_authorization=PASS')


def parse_snapshot(data):
    rows={}
    for line in data.decode().splitlines():
        k,sep,v=line.partition('=')
        if not sep or not re.fullmatch(r'[A-Za-z0-9_.-]+',k) or not re.fullmatch(r'[A-Za-z0-9_. /:-]*',v):
            raise ValueError('unexpected verifier output; values withheld')
        rows.setdefault(k,[]).append(v)
    return rows


def assess(rows):
    required={'shell_uid':'2000','ro.debuggable':'0','ro.adb.secure':'1','ro.build.type':'user','ro.secure':'1',
        'sys.boot_completed':'1','ro.boot.slot_suffix':'_a','selinux':'Enforcing','permissive_domains':'0',
        'forbidden_readable_paths':'0','forbidden_processes':'0','magisk_app_installed':'0','unexpected_init_services':'0','init_service_errors':'0',
        'wifi_enabled':'1','wifi_connected':'1','bluetooth_on':'1','vendor.a9.sensors.ready':'1',
        'vendor.a9.audio.ready':'1','audio_nonstandby_threads':'0','audio_running_playback_pcm':'0',
        'crash_events':'0','ro.crypto.state':'encrypted','ro.crypto.type':'file','data_f2fs':'1',
        'data_dm_backed':'1','wrapped_fbe_fstab':'1','metadata_encryption_fstab':'1',
        'vendor.a9.data.ready':'1','ro.vendor.a9.data.mode':'real-wrapped'}
    failures=[k for k,v in required.items() if rows.get(k)!=[v]]
    for k in ('eink.stall_fault','eink.rail_fault','eink.commit_fail'):
        if not rows.get(k) or any(v!='0' for v in rows[k]):failures.append(k)
    if rows.get('reported_sensor_count')!=['4']:failures.append('reported_sensor_count')
    for k in ('audio_output_threads','init_services_seen','udc_count'):
        values=rows.get(k,[])
        if len(values)!=1 or not values[0].isdigit() or int(values[0])<1:failures.append(k)
    matches={k:v for k,v in rows.items() if k.startswith('file_match.')}
    if len(matches)!=5 or any(v!=['1'] for v in matches.values()):failures.append('selected_installed_file_hashes')
    unavailable=[k for k,v in rows.items() if any('UNAVAILABLE' in x or 'UNEXPECTED' in x for x in v)]
    return {'automated_status':'FAIL' if failures else 'PASS', 'failed_checks':failures,
        'unavailable_checks':unavailable,'manual_required':['optical E Ink redraw and AOD',
            'real sensor response','owner network connectivity and BT accessory','PIN locked -> manual PIN -> CE unlock',
            'host-disconnected cold-boot survival','audio silent/idle; no playback requested'],
        'hardware_qualification':'PENDING_MANUAL_AND_COLD_BOOT'}


def verify(args):
    report=parse_snapshot(shell(args,'sh -s',args.script.read_bytes(),timeout=180))
    result=assess(report);result['states']=report;result['script_sha256']=sha(args.script)
    save(args.out,result)
    print('automated_snapshot='+result['automated_status'])
    print('manual_and_cold_boot=REQUIRED')
    if result['failed_checks']:raise ValueError('snapshot checks failed; see value-free report')


@contextmanager
def isolated_server(args,key=None):
    if not re.fullmatch(r'usb:[0-9]+-[0-9.]+',args.usb_address):raise ValueError('one physical USB port is required')
    # Never stop the coordinator's existing server or somebody else's port.
    with socket.socket() as probe:probe.bind(('127.0.0.1',args.port))
    with tempfile.TemporaryDirectory(prefix='rc1k-adb-credentials-',dir=args.out.parent) as temp:
        creds=Path(temp);env=dict(os.environ)
        env.pop('ADB_VENDOR_KEYS',None);env.pop('ADB_SERVER_SOCKET',None)
        env.pop('ANDROID_SERIAL',None)
        if key:
            shutil.copyfile(key,creds/'adbkey');(creds/'adbkey').chmod(0o600)
            public=normalized_public(call([args.adb,'pubkey',key]))
            (creds/'adbkey.pub').write_bytes(public)
        prefix=[args.adb,'-H','127.0.0.1','-P',str(args.port)]
        android_dir=Path.home()/'.android'
        if not android_dir.is_dir():raise ValueError('host adb key directory must already exist')
        binary=shutil.which(args.adb);bwrap=shutil.which(args.bwrap)
        if not binary or not bwrap:raise ValueError('adb and bwrap are required for exact-key isolation')
        # The selected AOSP adb uses HOME/.android and ignores
        # ANDROID_USER_HOME. Hide that directory without changing HOME or
        # modifying the real host key store. Only credentials and USB device
        # nodes are writable inside this unprivileged mount namespace.
        command=[bwrap,'--ro-bind','/','/','--dev-bind','/dev/bus/usb','/dev/bus/usb',
            '--bind',str(creds),str(android_dir),'--setenv','ADB_VENDOR_KEYS','',
            '--setenv','ANDROID_ADB_LOG_PATH',str(android_dir/'private-adb.log'),
            '--die-with-parent',binary,'-L','tcp:127.0.0.1:'+str(args.port),
            '--one-device',args.usb_address,'nodaemon','server']
        process=sp.Popen(command,stdout=sp.DEVNULL,stderr=sp.DEVNULL,env=env)
        try:
            deadline=time.monotonic()+15
            while True:
                if process.poll() is not None:raise ValueError('isolated adb server failed; raw logs withheld')
                with socket.socket() as connection:
                    connection.settimeout(.2)
                    if connection.connect_ex(('127.0.0.1',args.port))==0:break
                if time.monotonic()>deadline:raise ValueError('isolated adb server not ready')
                time.sleep(.1)
            yield prefix,env
        finally:
            # Only this newly started isolated server; daemon on phone untouched.
            if process.poll() is None:
                sp.run([*prefix,'kill-server'],capture_output=True,env=env,timeout=15)
                try:process.wait(timeout=10)
                except sp.TimeoutExpired:process.terminate();process.wait(timeout=10)


def transport(prefix,env):
    output=call([*prefix,'devices','-l'],env=env).decode()
    rows=[line for line in output.splitlines()[1:] if line.strip()]
    if len(rows)!=1:return None
    parts=rows[0].split()
    number=re.search(r'\btransport_id:(\d+)\b',rows[0])
    usb=re.search(r'\busb:([0-9]+-[0-9.]+)\b',rows[0])
    # Discard serial/product/model fields without printing or recording them.
    return {'state':parts[1],'transport':number[1] if number else None,'usb':usb[1] if usb else None}


def prove(args):
    receipt=json.loads(args.authorization.read_text())
    args.usb_address=receipt['host_usb_address']
    public=normalized_public(call([args.adb,'pubkey',args.private_key]))
    if hashlib.sha256(public).hexdigest()!=receipt['public_key_token_sha256']:
        raise ValueError('private key does not match owner-authorized public key')
    with isolated_server(args,args.private_key) as (prefix,env):
        deadline=time.monotonic()+args.timeout
        while True:
            selected=transport(prefix,env)
            if selected and selected['state']=='device' and selected['transport']:
                try:
                    result=call([*prefix,'-t',selected['transport'],'shell',
                        'id -u; getprop ro.product.device; getprop ro.boot.slot_suffix; getprop ro.secure; getprop ro.adb.secure; getprop ro.debuggable; getprop ro.build.type'],env=env).decode().splitlines()
                except (ValueError,sp.SubprocessError):result=[]
                if result==['2000','HLTE556N','_a','1','1','0','user']:break
                # Starting the observer while TWRP is still visible is
                # allowed; it must not credit recovery's root transport.
                if len(result)>=3 and result[1:3]!=['HLTE556N','_a']:
                    raise ValueError('selected transport is not the coordinator target')
            if time.monotonic()>deadline:raise ValueError('first-boot authorized USB transport not established')
            time.sleep(2)
    # Independent untrusted key server: do not approve its Android prompt.
    with isolated_server(args) as (prefix,env):
        deadline=time.monotonic()+60
        while True:
            selected=transport(prefix,env)
            if selected and selected['state']=='unauthorized':break
            if selected and selected['state']=='device':raise ValueError('untrusted host authorized: authentication proof FAIL')
            if time.monotonic()>deadline:raise ValueError('negative authentication control unavailable')
            time.sleep(2)
    save(args.out,{'status':'PASS','authorized_key_sha256':receipt['public_key_token_sha256'],
        'single_host_key_server':True,'shell_uid':2000,'ro.adb.secure':'1','ro.debuggable':'0',
        'ro.secure':'1','ro.build.type':'user','untrusted_host':'unauthorized',
        'scope':'coordinator runs immediately on first Android boot; no reboot or adbd restart by this script'})
    print('first_boot_owner_key=PASS; untrusted_host=unauthorized; shell_uid=2000')


def cold(args):
    if args.seconds<3600:raise ValueError('RC1-K no-host qualification requires at least 3600 seconds')
    receipt=json.loads(args.authorization.read_text());args.usb_address=receipt['host_usb_address']
    public=normalized_public(call([args.adb,'pubkey',args.private_key]))
    if hashlib.sha256(public).hexdigest()!=receipt['public_key_token_sha256']:
        raise ValueError('cold observer key differs from owner authorization')
    with isolated_server(args,args.private_key) as (prefix,env):
        selected=transport(prefix,env)
        if not selected or selected['state']!='device' or not selected['usb']:raise ValueError('one authorized USB phone required')
        def boot_state():
            current=transport(prefix,env)
            if not current or current['state']!='device' or not current['transport']:raise ValueError('authorized phone unavailable')
            raw=call([*prefix,'-t',current['transport'],'shell',
                "test \"$(getprop ro.product.device)\" = HLTE556N && test \"$(getprop ro.boot.slot_suffix)\" = _a && awk '$1==\"btime\" {print $2}' /proc/stat && cut -d. -f1 /proc/uptime"],env=env)
            values=raw.decode().splitlines()
            if len(values)!=2 or any(not x.isdigit() for x in values):raise ValueError('boot continuity state unavailable')
            return tuple(map(int,values))
        before=boot_state();usb=Path('/sys/bus/usb/devices')/selected['usb']
        if not usb.exists():raise ValueError('host USB port observer unavailable')
        print('COORDINATOR: disconnect USB, power off, wait 15 seconds, cold boot without USB within 120 seconds.',flush=True)
        deadline=time.monotonic()+180
        while usb.exists():
            if time.monotonic()>deadline:raise ValueError('USB was not disconnected')
            time.sleep(1)
        begin=time.monotonic()
        while time.monotonic()-begin<args.seconds+120:
            if usb.exists():raise ValueError('USB reappeared during no-host interval')
            time.sleep(1)
        print('COORDINATOR: no-host interval complete; reconnect USB. Do not reboot.',flush=True)
        deadline=time.monotonic()+600
        while not usb.exists():
            if time.monotonic()>deadline:raise ValueError('USB not reconnected')
            time.sleep(1)
        while True:
            try:after=boot_state();break
            except ValueError:
                if time.monotonic()>deadline:raise
                time.sleep(2)
        if after[0]==before[0] or after[1]<args.seconds:raise ValueError('fresh cold-boot/survival interval not proved')
    save(args.out,{'status':'PASS','host_usb_absent_seconds':args.seconds+120,
        'fresh_boot_event':True,'surviving_boot_uptime_seconds':after[1],
        'cold_power_cycle_observation':'coordinator must attest physical power-off/on',
        'scope':'one exclusive host USB port; no-host cold boot plus uptime, not a power-consumption measurement'})
    print('no_host_cold_boot_survival=PASS; physical_cold_power_cycle_attestation=REQUIRED')


def prepare(args):
    if args.out.exists():raise ValueError('fresh kit output required')
    assembly=json.loads((args.images/'assembly.json').read_text());validation=json.loads(args.validation.read_text())
    debug=json.loads((args.validation.parent/'debug-inventory.json').read_text())
    if (validation.get('status')!='PASS' or validation.get('notices')!='PASS' or validation.get('debug_policy')!='PASS' or
        validation.get('decoded_identifier_scan')!='PASS' or validation.get('permissive_domains')!=0 or
        validation.get('images')!=assembly['images'] or validation.get('recipe_sha256')!=assembly['recipe_sha256'] or
        sha(args.validation.parent/'debug-inventory.json')!=validation['debug_inventory_sha256'] or debug.get('errors')):
        raise ValueError('require exact final native validation PASS, including integrated G/J/D2 source')
    if validation.get('signing_identity_changed') is not False:raise ValueError('existing r7 Data signer compatibility required')
    rows=[];old=[]
    for name in BASE:
        path=args.images/(name+'.img');previous=args.rollback/(name+'.img')
        if sha(path)!=assembly['images'][name]:raise ValueError('validated tuple changed')
        rows.append((sha(path),path.stat().st_size,path.name))
        old.append((sha(previous),previous.stat().st_size,previous.name))
    helper=args.lp_helper.read_bytes()
    if helper[:6]!=b'\x7fELF\x02\x01' or struct.unpack_from('<H',helper,18)[0]!=183:
        raise ValueError('accepted AArch64 recovery LP helper required')
    args.out.mkdir(parents=True);(args.out/'images').mkdir()
    for name in BASE:shutil.copyfile(args.images/(name+'.img'),args.out/'images'/(name+'.img'))
    for name in ('install-a.sh','authorize-key.sh'):
        shutil.copyfile(HERE/name,args.out/name)
    shutil.copyfile(KIT/'scripts/los24/owner-install/common.sh',args.out/'common.sh')
    shutil.copyfile(args.lp_helper,args.out/'a9-owner-lp');(args.out/'a9-owner-lp').chmod(0o700)
    (args.out/'images.tsv').write_text(''.join(f'{h} {n} {name}\n' for h,n,name in rows))
    (args.out/'original-images.tsv').write_text(''.join(f'{h} {n} {name}\n' for h,n,name in old))
    (args.out/'recovery.tsv').write_text(f'{sha(args.recovery)} {args.recovery.stat().st_size}\n')
    rules={}
    for row in debug['services']:
        name=row['name']
        if not re.fullmatch(r'[A-Za-z0-9_.-]+',name):raise ValueError('unsafe static service name')
        # Many functional HALs and authenticated adbd are disabled-on-boot
        # definitions started by their owners. Only diagnostic definitions
        # must remain stopped for this no-diagnostics qualification.
        rules[name]='disabled' if row.get('diagnostic') and 'disabled' in row['options'] else 'allowed'
    if not rules:raise ValueError('final init service inventory empty')
    rendered=(HERE/'verify.sh').read_text().replace('@SERVICE_RULES@','\n'.join('expected['+json.dumps(n)+']='+json.dumps(v) for n,v in sorted(rules.items())))
    selected={'vendor_build_prop':('vendor','build.prop','/vendor/build.prop'),
        'system_build_prop':('system','system/build.prop','/system/build.prop'),
        'notice_coverage':('vendor','etc/NOTICE.rc1-coverage.json','/vendor/etc/NOTICE.rc1-coverage.json'),
        'vendor_policy':('vendor','etc/selinux/precompiled_sepolicy','/vendor/etc/selinux/precompiled_sepolicy'),
        'wifi_manifest':('vendor','etc/a9-wifi/session/manifest.json','/vendor/etc/a9-wifi/session/manifest.json')}
    file_rules=[]
    for label,(part,name,runtime) in selected.items():
        data=call(['debugfs','-R','cat /'+name,args.images/(part+'.img')])
        if not data:raise ValueError('selected installed verification file absent')
        digest=hashlib.sha256(data).hexdigest()
        file_rules.append('hash_file '+shlex.join([label,runtime,digest]))
    rendered=rendered.replace('@FILE_RULES@','\n'.join(file_rules))
    (args.out/'verify.sh').write_text(rendered)
    save(args.out/'qualification-inputs.json',{'scope':'coordinator private hardware kit; includes full owner-local vendor',
        'images':assembly['images'],'recipe_sha256':assembly['recipe_sha256'],'validation_sha256':sha(args.validation),
        'lp_helper_sha256':sha(args.lp_helper),'recovery_sha256':sha(args.recovery),
        'services':len(rules),'public_distribution_allowed':False,'hardware_tested':False})
    hashes={str(p.relative_to(args.out)):sha(p) for p in args.out.rglob('*') if p.is_file()}
    (args.out/'SHA256SUMS').write_text(''.join(h+'  '+n+'\n' for n,h in sorted(hashes.items())))
    print('private_slot_a_hardware_kit=PREPARED; hardware_tested=false')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--adb',default='adb')
    parser.add_argument('--bwrap',default='bwrap')
    parser.add_argument('--transport-id',type=int)
    sub=parser.add_subparsers(dest='phase',required=True)
    p=sub.add_parser('measure');p.add_argument('--out',type=Path,required=True)
    p=sub.add_parser('authorize');p.add_argument('--public-key',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p=sub.add_parser('verify');p.add_argument('--script',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    for phase in ('prove-adb','cold'):
        p=sub.add_parser(phase);p.add_argument('--private-key',type=Path,required=True)
        p.add_argument('--authorization',type=Path,required=True)
        p.add_argument('--port',type=int,default=5041);p.add_argument('--out',type=Path,required=True)
        if phase=='prove-adb':p.add_argument('--timeout',type=int,default=900)
        else:p.add_argument('--seconds',type=int,default=3600)
    p=sub.add_parser('prepare')
    for name in ('images','validation','rollback','lp-helper','recovery','out'):p.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args();os.umask(0o077)
    if args.phase!='prepare':
        if args.out.exists():parser.error('preserve prior evidence; use fresh --out')
        args.out.parent.mkdir(parents=True,exist_ok=True)
    print('COORDINATOR-RUN: RC1-K '+args.phase,flush=True)
    try:{'measure':measure,'authorize':authorize,'verify':verify,'prove-adb':prove,'cold':cold,'prepare':prepare}[args.phase](args)
    except (ValueError,OSError,sp.SubprocessError,KeyError) as error:
        print('RC1-K REFUSED: '+(str(error) if isinstance(error,ValueError) else type(error).__name__),flush=True)
        raise SystemExit(1)


if __name__=='__main__':main()
