#!/usr/bin/env python3
"""Retain the remote server past the old cap, without raw thread/lock IDs."""
import importlib.util
import os
from pathlib import Path
import subprocess as sp
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
HOST_PATH=os.environ['PATH']
spec=importlib.util.spec_from_file_location('integ40_fake',HERE/'selftest.py')
fake=importlib.util.module_from_spec(spec);spec.loader.exec_module(fake)
ANDROID=Path('/home/user/A9-build/mainline/sol-wifi/target-audit')
QEMU='/nix/store/abpmwxx8hzfv201mjri0bxmg4jsf4gw9-qemu-10.1.0/bin/qemu-aarch64'

class Integ40(unittest.TestCase):
    setUp=fake.Tests.setUp

    def test_remote_frames_and_anonymous_monitor_owner_survive_reader(self):
        root=Path(self.tmp.name);anr=root/'anr';anr.mkdir();tomb=root/'tomb';tomb.mkdir()
        text=('Cmd line: com.android.phone PRIVATE_ARGS\n"main" tid=12345\n'
              +'  at com.android.phone.PhoneGlobals.onCreate(PhoneGlobals.java:12345)\n'*130
              +'PRIVATE_PADDING'+'x'*300000+'\n'
              +'Cmd line: system_server PRIVATE_ARGS\n"main" tid=54321\n'
              +'  at com.android.server.SystemServer.run(SystemServer.java:12345)\n'
              +'"Binder:PRIVATE_THREAD" tid=77777\n'
              +'  at com.android.server.am.BroadcastController.registerReceiverWithFeature(Private.java:12345)\n'
              +'  - waiting to lock <0xPRIVATE_ADDRESS> (a java.lang.Object) held by thread 88888\n'
              +'"PRIVATE_OWNER_NAME" tid=88888\n'
              +'  at com.android.server.am.ActivityManagerService.someOwner(Private.java:12345)\n'
              +'  native: #00 pc 0000000000123456 /apex/PRIVATE_PATH/libbinder.so (android::IPCThreadState::waitForResponse(PRIVATE_ARGUMENT)+55)\n'
              +'pid: 99999, tid: 99999, name: PRIVATE_THREAD >>> /system/bin/netd <<<\n')
        (anr/'anr_PRIVATE_TIME').write_text(text)
        bindir=root/'bin';bindir.mkdir()
        for name in ('head','stat','awk'):
            command=str(ANDROID/'system/bin/awk') if name=='awk' else str(ANDROID/'system/bin/toybox')+' '+name
            p=bindir/name;p.write_text('#!/bin/sh\nexec '+QEMU+' '+str(ANDROID/'linker64')+' '+command+' "$@"\n');p.chmod(0o700)
        r=sp.run([QEMU,ANDROID/'linker64',ANDROID/'system/bin/sh'],
                 input=fake.sweep.ANR_TRACES.replace('/data/anr',str(anr)).replace('/data/tombstones',str(tomb)),
                 env=dict(os.environ,PATH=str(bindir)+':'+HOST_PATH,LD_LIBRARY_PATH=str(ANDROID/'lib64')),
                 text=True,capture_output=True,timeout=15)
        self.assertEqual(r.returncode,0,r.stderr)
        for private in ('PRIVATE','12345','54321','77777','88888','99999'):self.assertNotIn(private,r.stdout)
        s=fake.Fake();records=s.record_trace_details(r.stdout,0)
        server=records[0]['sections'][1]
        self.assertEqual(server['monitor_waits'],[dict(thread_index=2,owner_index=3)])
        owner=[f for f in server['frames'] if f['thread_index']==3]
        self.assertEqual(owner[0]['method'],'com.android.server.am.ActivityManagerService.someOwner')
        self.assertEqual(server['native'],[dict(library='libbinder.so',method='android::IPCThreadState::waitForResponse',thread_index=3)])
        self.assertEqual(records[0]['prefix_truncated'],0)
        self.assertEqual(records[0]['frame_limit_reached'],0)

    def test_mixed_inventory_reports_bootstrap_file_but_retains_phone_failure(self):
        s=fake.Fake()
        text=('trace_begin 1 4 119283 0\ntrace_section system_server\n'
              'trace_frame 1 com.android.server.SystemServer.startBootstrapServices\n'
              'trace_frame 1 com.android.server.SystemServer.run\n'
              'trace_frame 1 com.android.server.SystemServer.main\ntrace_end\n'
              'trace_begin 2 4 58122 0\ntrace_section com.android.phone\n'
              'trace_frame 1 android.os.BinderProxy.transactNative\ntrace_end\n'
              'trace_files 2\ntrace_errors 0\ntrace_truncated 0\n')
        with patch.object(s,'native',return_value=(0,text)),patch.object(s,'shell',return_value=(0,'')):
            s.collect_anr_evidence(force=True)
        d=dict(snapshot_ok=1,anrs=2,tombstones=0,crash_events=1,anrs_signature=1,
               tombstones_signature=1,crash_signature=1)
        with patch.object(s,'collect_anr_evidence'):
            s.observe_stability_snapshot(d)
        self.assertEqual(d['bootstrap_dump_files'],1)
        self.assertEqual(s.crashes,1)
        self.assertEqual(s.boot_diagnostic_only_observations,0)

if __name__=='__main__':unittest.main(verbosity=2)
