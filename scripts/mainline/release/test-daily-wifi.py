#!/usr/bin/env python3
"""Host-only execution of the production daily lifecycle; no device interfaces."""
import importlib.util
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess as sp
import tempfile
import unittest

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod

retain=load('retain_daily_test',HERE/'retaining.py')
daily=load('daily_test',HERE/'daily-wifi.py')
ORIGINAL=(ROOT/'wifi/coordinator-target.sh').read_text()
CONTROL=daily.controller(retain.wifi_controller(ORIGINAL))

class Daily(unittest.TestCase):
    def test_no_trial_or_review_entrypoints_and_unchanged_confinement(self):
        for token in ['active_end()', 'activation_end()', 'total_load()', '+ 300',
                      '    run)\n','    android)\n','    session)\n','stores() {',
                      'scan_if_reviewed() {','cmd wifi set-wifi-enabled disabled']:
            self.assertNotIn(token,CONTROL)
        for name,next_name in [('firmware_gate','admission_file'),('release_prepare','release_check'),
                               ('release_check','release_watch'),('observe','')]:
            begin=ORIGINAL.index(name+'()')
            end=ORIGINAL.index(next_name+'()',begin) if next_name else ORIGINAL.index('case "${1:-}"',begin)
            self.assertIn(ORIGINAL[begin:end],CONTROL,name)
        self.assertIn('timeout --foreground -s KILL 10 /system/bin/sh -c',CONTROL)
        self.assertIn("start_budget() { monitors; }",CONTROL)
        self.assertNotIn('/dev/block/by-name/modemst',CONTROL)
        self.assertNotIn('sys.powerctl reboot',CONTROL)

    def fixture(self,d):
        ctl=d/'controller.sh';(d/'modem').mkdir();(d/'modem/state').write_text('offline\n')
        (d/'modem/recovery').write_text('disabled\n');(d/'state').mkdir();(d/'phy').mkdir()
        (d/'clock').write_text('90000.0 0\n');(d/'generation').write_text('0')
        target_sh=shutil.which('sh')
        if os.environ.get('A9_DAILY_TEST_ANDROID')=='1':
            target_sh=str(d/'android-shell')
            sr=Path('/home/user/A9-build/mainline/adsp/review77/manifest-sysroot/system')
            qemu='/nix/store/va22pj11gdvzz2vzb8410f62lj53mjq2-qemu-user-10.1.0/bin/qemu-aarch64'
            driver=Path(target_sh)
            driver.write_text('#!'+shutil.which('sh')+'\nexec env LD_LIBRARY_PATH='+str(sr/'lib64')+' '+qemu+' -L / '+str(sr/'bin/linker64')+' '+str(sr/'bin/sh')+' "$@"\n')
            driver.chmod(0o700)
        code=CONTROL.replace('D=/mnt/a9-wifi/trial' ,'D="$FIXTURE/trial"')
        code=code.replace('TOOLS=/mnt/a9-wifi/tools','TOOLS="$FIXTURE/tools"')
        code=code.replace('SELF=/mnt/a9-wifi/tools/coordinator-target.sh','SELF="$FIXTURE/controller.sh"')
        a=code.index('[ "$(id -u)"'); b=code.index('role_ok()',a)
        code=code[:a]+code[b:]
        code=code.replace('/proc/uptime',str(d/'clock'))
        code=code.replace('/sys/class/net/wlan0',str(d/'phy'))
        code=code.replace('/sys/module/ath10k_snoc',str(d/'wlan-module'))
        code=code.replace('/vendor/etc/a9-wifi/android-bundle.json',str(d/'bundle'))
        code=code.replace('/system/bin/sh',target_sh)
        code=code.replace('umount "$D"','fixture_umount "$D"')
        code=code.replace('/proc/self/mountinfo',str(d/'mountinfo'))
        # Hardware preparation is a test double; the subsequent production
        # activation, serve, stop and rearm cases are executed unchanged.
        code=daily.stage(code,'prepare','''        mkdir -m 700 "$D"
        mkdir -p "$FIXTURE/wlan-module"
        echo prepared > "$D/stage"
        echo finished > "$D/prepare-finished"
        echo 'A9RMTFS1:0:0' > "$D/rmtfs.admission"
        echo 1 > "$D/audit-cost"
        echo A9_WIFI_DIAG_HANDSHAKE > "$D/diag-router.log"
        g=$(cat "$FIXTURE/generation"); echo "$((g+1))" > "$FIXTURE/generation"
        printf 'prepare %s\\n' "$((g+1))" >> "$FIXTURE/events"
''')
        # Test doubles replace hardware and native audits, not lifecycle logic.
        stub=r'''
ROLES=
getprop() {
    case "$1" in
        ro.a9ml.vendor|ro.a9ml.wifi|ro.vendor.a9ml.retain) echo 1;;
        ro.boot.slot_suffix) echo _b;; ro.a9ml.wifi.pd_mapper) echo kernel;;
        init.svc.vendor.a9ml_wifi_hal) echo running;;
        init.svc.wpa_supplicant|init.svc.hostapd) echo stopped;;
        vendor.a9ml.wifi.session.stop) [ ! -e "$FIXTURE/stop" ] || echo 1;;
        *) :;;
    esac
}
setprop() {
    echo "property $1 $2" >> "$FIXTURE/events"
    if [ "$1:$2" = vendor.a9ml.wifi.session.state:serving ]; then
        echo serving > "$FIXTURE/served"
        echo 1 > "$FIXTURE/stop"
    fi
}
uname() { echo 7.2-fixture; }
modem() { echo "$FIXTURE/modem"; }
offline() { [ "$(cat "$FIXTURE/modem/state")" = offline ]; }
monitors() { [ ! -e "$D/fault" ]; }
mutable_gate() {
    count=$(cat "$FIXTURE/gate-count" 2>/dev/null || echo 0)
    count=$((count+1)); echo "$count" > "$FIXTURE/gate-count"
    # Every expensive proof consumes 106 virtual seconds, as in dev3.
    read -r now ignored < "$FIXTURE/clock"
    echo "$((${now%%.*}+106)).0 0" > "$FIXTURE/clock"
    g=$(cat "$FIXTURE/generation")
    if [ "$g" -le 2 ]; then return 1; fi
    return 0
}
firmware_gate() { return 0; }
observe() { return 0; }
audit() { return 0; }
topology() { return 0; }
diag_lookup() { return 0; }
admission_file() { return 0; }
release_prepare() { exec 9> "$FIXTURE/release-token"; }
release_watch() { printf 1; echo released > "$D/release-watch.status"; : > "$D/release-stamps"; }
release_revoke() { :; }
release_abort() { :; }
services() { return 0; }
stream_evidence() { :; }
kmsg_note() { :; }
ramcopy_evidence() { :; }
teardown_signal() { :; }
wlan_link_down() { echo down >> "$FIXTURE/events"; }
stop_helpers() { echo helpers-stopped >> "$FIXTURE/events"; }
stop_modem() { echo offline > "$FIXTURE/modem/state"; echo offline >> "$FIXTURE/events"; }
kernel_evidence() { :; }
wlan_factory_mac() { return 0; }
capture_identity() { printf '%064d\n' 0 > "$D/identity.sha256"; }
session_regulatory() { echo country-checked >> "$FIXTURE/events"; }
timeout() {
    # The MPSS write remains a bounded hardware operation in production.
    case "$*" in
        *'echo start >'*)
            echo running > "$FIXTURE/modem/state"
            echo returned > "$D/start-write-returned"
            echo mpss-start >> "$FIXTURE/events";;
        *'ip link set wlan0 up'*) echo wlan-up >> "$FIXTURE/events";;
        *)
            while [ "$#" -gt 0 ]; do case "$1" in --foreground|-s|KILL|[0-9]*) shift;; *) break;; esac; done
            "$@";;
    esac
}
sleep() {
    # Separate QEMU processes need more scheduling time than native fixtures.
    if [ "${A9_DAILY_TEST_ANDROID:-0}" = 1 ]; then command sleep 0.1
    else command sleep 0.02; fi
}
rmmod() {
    [ "$1" = ath10k_snoc ] && [ "$(cat "$FIXTURE/modem/state")" = offline ] || return 1
    [ "${FIXTURE_WLAN_BUSY:-0}" != 1 ] || return 1
    rmdir "$FIXTURE/wlan-module" || return 1
    echo wlan-driver-retired >> "$FIXTURE/events"
}
stat() { case "$*" in '-c %u:%a '*) echo '0:700';; '-f -c %T '*) echo tmpfs;; '-f -c %f %S '*) echo '16384 4096';; *) command stat "$@";; esac; }
fixture_umount() {
    [ "$(cat "$FIXTURE/modem/state")" = offline ] || exit 91
    echo fresh-ram >> "$FIXTURE/events"
    rm -rf "$D"; mkdir -m 700 "$D"
}
'''
        at=code.index('case "${1:-}" in\n');code=code[:at]+stub+code[at:]
        ctl.write_text('#!'+shutil.which('sh')+'\n'+code);ctl.chmod(0o700)
        (d/'bundle').write_text('{}')
        (d/'mountinfo').write_text('1 0 0:1 / '+str(d/'trial')+' rw - tmpfs a9-trial rw\n')
        return ctl

    def test_full_owner_two_failures_then_serving_after_slow_proofs(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);ctl=self.fixture(d)
            prefix='''set -u
STATE="$FIXTURE/state"; SELF_CTL="$FIXTURE/controller.sh"
strace_sha=x; iw_sha=x; awk_sha=x
identity=0000000000000000000000000000000000000000000000000000000000000000
note() { :; }
state() { echo "state $1" >> "$FIXTURE/events"; }
getprop() { [ ! -e "$FIXTURE/stop" ] || echo 1; }
setprop() { echo 1 > "$FIXTURE/stop"; }
sleep() {
    if [ "${A9_DAILY_TEST_ANDROID:-0}" = 1 ]; then command sleep 0.1
    else command sleep 0.02; fi
}
'''
            target_sh=str(d/'android-shell') if (d/'android-shell').exists() else shutil.which('sh')
            owner=(HERE/'daily-wifi-owner.sh.inc').read_text().replace('/system/bin/sh',target_sh)
            proc=sp.Popen([target_sh,'-c',prefix+owner],env=dict(os.environ,FIXTURE=str(d)),stdout=sp.PIPE,stderr=sp.PIPE,text=True,start_new_session=True)
            try:
                stdout,stderr=proc.communicate(timeout=45)
            except sp.TimeoutExpired:
                recovery=(d/'state/recovery.out').read_text() if (d/'state/recovery.out').exists() else ''
                runlog=(d/'state/run.out').read_text() if (d/'state/run.out').exists() else ''
                self.fail('lifecycle fixture timeout: '+recovery[-1200:]+runlog[-2000:])
            finally:
                try:os.killpg(proc.pid,signal.SIGKILL)
                except ProcessLookupError:pass
                proc.wait()
            self.assertEqual(proc.returncode,0,stderr)
            if not (d/'served').exists():
                self.fail('did not serve; private fixture logs: '+str(d))
            self.assertEqual((d/'generation').read_text().strip(),'3')
            events=(d/'events').read_text().splitlines()
            self.assertEqual(events.count('mpss-start'),1)
            self.assertGreaterEqual(events.count('fresh-ram'),2)
            self.assertEqual(events.count('wlan-driver-retired'),2)
            self.assertLess(events.index('country-checked'),events.index('wlan-up'))
            self.assertLess(events.index('wlan-up'),events.index('property vendor.a9ml.wifi.android.ready 1'))
            for i,event in enumerate(events):
                if event=='fresh-ram':self.assertIn('offline',events[:i])
            # Startup at uptime >25h, and >300 seconds of proofs, still serves.
            self.assertGreater(float((d/'clock').read_text().split()[0]),90300)

    def test_busy_wlan_driver_prevents_new_generation(self):
        for busy in ['0','1']:
          with self.subTest(busy=busy), tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);ctl=self.fixture(d);trial=d/'trial';trial.mkdir(mode=0o700)
            (trial/'complete').touch();(trial/'cleanup-finished').touch()
            (trial/'preserve').write_text('synthetic RAM evidence')
            (d/'wlan-module').mkdir()
            target=str(d/'android-shell') if (d/'android-shell').exists() else 'sh'
            run=sp.run([target,str(ctl),'daily-rearm'],
                env=dict(os.environ,FIXTURE=str(d),FIXTURE_WLAN_BUSY=busy),
                capture_output=True,text=True,timeout=10)
            self.assertEqual(run.returncode==0,busy=='0',run.stderr)
            self.assertEqual((trial/'preserve').exists(),busy=='1')
            self.assertEqual((d/'wlan-module').exists(),busy=='1')
            events=(d/'events').read_text()
            self.assertEqual('fresh-ram' in events,busy=='0')
            self.assertNotIn('mpss-start',events)

    def test_daily_post_start_accepts_wlan_services_without_diag_handshake(self):
        for mode in ['absent','present','services','exit','fault','monitor','offline']:
          with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);ctl=self.fixture(d);trial=d/'trial';trial.mkdir(mode=0o700)
            (trial/'daily-mode').touch()
            (trial/'diag-router.log').write_text(
                'A9_WIFI_DIAG_HANDSHAKE\n' if mode=='present' else
                'A9_WIFI_FAULT diag-router invalid-streak\n' if mode=='fault' else
                'A9_WIFI_READY diag-router\n')
            if mode=='exit':(trial/'diag-router.exit').write_text('1\n')
            (d/'modem/state').write_text('offline\n' if mode=='offline' else 'running\n')
            code=ctl.read_text();at=code.index('case "${1:-}" in\n')
            hooks='''
sleep() {
    read -r now ignored < "$FIXTURE/clock"
    echo "$((${now%%.*}+10)).0 0" > "$FIXTURE/clock"
}
'''
            if mode=='services':hooks+='services() { return 1; }\n'
            if mode=='monitor':hooks+='monitors() { return 1; }\n'
            ctl.write_text(code[:at]+hooks+code[at:])
            target=str(d/'android-shell') if (d/'android-shell').exists() else 'sh'
            run=sp.run([target,str(ctl),'--post-start'],env=dict(os.environ,FIXTURE=str(d)),
                       capture_output=True,text=True,timeout=10)
            self.assertEqual(run.returncode==0,mode in ['absent','present'],run.stderr)
            self.assertEqual((trial/'services-ready').exists(),mode in ['absent','present'])
            self.assertEqual((trial/'diag-handshake-absent').exists(),mode=='absent')
            if mode=='absent':self.assertIn('daily WLAN',run.stdout)

    def test_recorded_dev3_activation_budget_failure(self):
        old=retain.wifi_controller(ORIGINAL)
        funcs=old[old.index('total_load() {'):old.index('cleanup_limits() {')]
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);(d/'guard-armed.uptime').write_text('129\n')
            (d/'session-total').write_text('0\n');(d/'cleanup-budget-verified').touch()
            prefix='D="$1"; clock_now() { clock_value=242; }\n'
            run=sp.run(['sh','-c',prefix+funcs+'\nstart_budget','fixture',str(d)])
            self.assertNotEqual(run.returncode,0)
            new=CONTROL[CONTROL.index('start_budget() {'):CONTROL.index('cleanup_limits() {')]
            run=sp.run(['sh','-c','monitors() { return 0; }\n'+new+'\nstart_budget'])
            self.assertEqual(run.returncode,0)

    def test_rearm_keeps_ram_when_writer_uncertain_or_worker_alive(self):
        for fault in ['writer','worker','identity','monitor']:
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as tmp:
                d=Path(tmp);ctl=self.fixture(d);trial=d/'trial';trial.mkdir(mode=0o700)
                (trial/'complete').touch();(trial/'cleanup-finished').touch()
                (trial/'preserve').write_text('private synthetic RAM data')
                if fault=='writer':(trial/'start-write-pending').touch()
                elif fault=='monitor':
                    (trial/'guardian.pid').write_text(str(os.getpid())+'\n')
                else:
                    record=Path('/proc/self/stat').read_text().rsplit(') ',1)[1].split()
                    marker='prepare-owner' if fault=='identity' else 'rmtfs.worker-owner'
                    (trial/marker).write_text(str(os.getpid())+' '+record[19]+'\n')
                    if fault=='identity':
                        code=ctl.read_text(); at=code.index('case "${1:-}" in\n')
                        ctl.write_text(code[:at]+'process_record() { return 1; }\n'+code[at:])
                run=sp.run(['sh',str(ctl),'daily-rearm'],env=dict(os.environ,FIXTURE=str(d)),capture_output=True,text=True,timeout=10)
                self.assertNotEqual(run.returncode,0)
                self.assertTrue((trial/'preserve').exists())
                events=(d/'events').read_text() if (d/'events').exists() else ''
                self.assertNotIn('fresh-ram',events)
                self.assertNotIn('mpss-start',events)

    def test_hal_no_elapsed_budget_and_supplicant_on_demand(self):
        text=daily.android_starter((ROOT/'wifi/android/a9ml-wifi-android-start.sh').read_text())
        self.assertNotIn('300',text)
        rc=daily.android_rc(retain.init_rc((ROOT/'wifi/android/a9-wifi-android.rc').read_text()))
        self.assertNotIn('start wpa_supplicant',rc)
        self.assertIn('restart vendor.a9ml_wifi_hal',rc)
        self.assertIn('stop vendor.a9ml_wifi_hal',rc)
        self.assertIn('ISupplicant/default',rc)
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            code=text.replace('/system/bin/getprop','getprop').replace('/system/bin/sleep','sleep')
            code=code.replace('/sys/class/net/wlan0/phy80211',str(d))
            code=code.replace('exec /vendor/bin/hw/android.hardware.wifi-service','echo HAL_EXEC')
            code=code.replace('exec /vendor/bin/hw/wpa_supplicant','echo SUPPLICANT_EXEC')
            prefix='''n=0
getprop() { case "$1" in ro.a9ml.wifi.android) echo 1;; vendor.a9ml.wifi.android.ready) [ "$n" -ge 401 ] && echo 1 || echo 0;; esac; }
sleep() { n=$((n+1)); }
'''
            for role,ok in [('hal',True),('supplicant',False)]:
                run=sp.run(['sh','-c',prefix+code,'fixture',role],capture_output=True,text=True)
                self.assertEqual(run.returncode==0,ok,run.stderr)
            sr=Path('/home/user/A9-build/mainline/adsp/review77/manifest-sysroot/system')
            qemu='/nix/store/va22pj11gdvzz2vzb8410f62lj53mjq2-qemu-user-10.1.0/bin/qemu-aarch64'
            run=sp.run([qemu,'-L','/',str(sr/'bin/linker64'),str(sr/'bin/sh'),'-c',prefix+code,'fixture','hal'],env=dict(os.environ,LD_LIBRARY_PATH=str(sr/'lib64')),capture_output=True,text=True,timeout=10)
            self.assertEqual(run.returncode,0,run.stderr)
            self.assertIn('HAL_EXEC',run.stdout)

if __name__=='__main__':unittest.main(verbosity=2)
