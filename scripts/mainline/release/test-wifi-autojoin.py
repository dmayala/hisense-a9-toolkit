#!/usr/bin/env python3
"""Execute the fixed framework-flag helper on the host and Android mksh/QEMU."""
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
HELPER = (ROOT/'wifi/autojoin/a9ml-wifi-scan-config.sh').read_text()


class Autojoin(unittest.TestCase):
    def test_flag_configuration_success_and_errors_never_export_command_output(self):
        sr = Path('/home/user/A9-build/mainline/adsp/review77/manifest-sysroot/system')
        qemu = '/nix/store/va22pj11gdvzz2vzb8410f62lj53mjq2-qemu-user-10.1.0/bin/qemu-aarch64'
        targets = [[shutil.which('sh')], [qemu, '-L', '/', sr/'bin/linker64', sr/'bin/sh']]
        for target in targets:
          for mode in ['ok', 'put-failed', 'get-failed', 'wrong-value']:
           with self.subTest(target=target[0], mode=mode), tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            code = HELPER.replace('/system/bin/cmd', 'fixture_cmd').replace('/system/bin/log', 'fixture_log')
            hooks = '''
fixture_cmd() {
    printf '%s\\n' "$*" >> "$FIXTURE/calls"
    case "$*" in
        'device_config put wifi software_pno_enabled true')
            [ "$MODE" != put-failed ] || { echo COMMAND_OUTPUT; return 1; };;
        'device_config get wifi software_pno_enabled')
            [ "$MODE" != get-failed ] || return 1
            [ "$MODE" != wrong-value ] || { echo COMMAND_OUTPUT; return 0; }
            echo true;;
        *) return 99;;
    esac
}
fixture_log() { printf '%s\\n' "$*" >> "$FIXTURE/events"; }
timeout() { shift 4; "$@"; }
'''
            # Preserve set -e in the real helper; the mocks precede its body.
            code = code.replace('set -eu\n', 'set -eu\n'+hooks)
            env = dict(os.environ, FIXTURE=str(directory), MODE=mode, LD_LIBRARY_PATH=str(sr/'lib64'))
            result = sp.run([*target, '-c', code], env=env, text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode == 0, mode == 'ok', result.stderr)
            self.assertEqual(result.stdout, '')
            stderr = '\n'.join(line for line in result.stderr.splitlines()
                               if 'Warning: failed to find generated linker configuration' not in line)
            self.assertEqual(stderr, '')
            calls = (directory/'calls').read_text().splitlines()
            self.assertEqual(calls[0], 'device_config put wifi software_pno_enabled true')
            self.assertEqual(len(calls), 1 if mode == 'put-failed' else 2)
            events = (directory/'events').read_text() if (directory/'events').exists() else ''
            self.assertEqual('software PNO enabled' in events, mode == 'ok')
            self.assertNotIn('COMMAND_OUTPUT', events)

    def test_collector_emits_only_anonymous_policy_and_diag_counters(self):
        for mode in ['', '--watch']:
          with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp); (d/'trial').mkdir(); (d/'modem').mkdir()
            (d/'clock').write_text('150.50 0\n')
            (d/'modem/name').write_text('modem\n'); (d/'modem/state').write_text('running\n')
            (d/'trial/diag-router.log').write_text('A9_WIFI_READY diag-router\nA9_WIFI_DIAG command-peer-connected\nA9_WIFI_DIAG first-control cmds=1 len=24 PRIVATE_SENTINEL\n')
            store = '<WifiConfigStoreData><NetworkList><Network><WifiConfiguration><string name="SSID">PRIVATE_SENTINEL</string><string name="PreSharedKey">PRIVATE_SENTINEL</string><boolean name="AutoJoinEnabled" value="true"/><int name="MacRandomizationSetting" value="1"/></WifiConfiguration><NetworkStatus><string name="SelectionStatus">NETWORK_SELECTION_ENABLED</string><string name="DisableReason">NETWORK_SELECTION_ENABLE</string><boolean name="HasEverConnected" value="true"/></NetworkStatus></Network></NetworkList></WifiConfigStoreData>'
            (d/'store').write_text(store)
            code=(ROOT/'wifi/autojoin/collect-readonly.sh').read_text()
            for source,dest in [('/proc/uptime',str(d/'clock')),('/sys/class/remoteproc/remoteproc*',str(d/'modem')),
                                ('/mnt/a9-wifi/trial',str(d/'trial')),('/data/misc/apexdata/com.android.wifi/WifiConfigStore.xml',str(d/'store')),
                                ('/data/misc_ce/0/apexdata/com.android.wifi/WifiConfigStore.xml',str(d/'absent')),
                                ('/system/bin/cmd','fixture_cmd'),('/system/bin/dumpsys','fixture_dumpsys')]:
                code=code.replace(source,dest)
            hooks='''
getprop() { echo running; }
fixture_cmd() { case "$*" in *'device_config get'*) echo false;; *) echo '[x] com.hisense.a9.wifi.overlay';; esac; }
fixture_dumpsys() { echo 'PRIVATE_SENTINEL startConnectivityScan: screenOn=false mAutoJoinEnabled=true'; }
timeout() { shift 4; "$@"; }
sleep() { :; }
'''
            code=code.replace('set -u\n','set -u\n'+hooks)
            result=sp.run(['sh','-c',code,'fixture',*([mode] if mode else [])],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertNotIn('PRIVATE_SENTINEL',result.stdout+result.stderr)
            self.assertIn('network[1] SelectionStatus=NETWORK_SELECTION_ENABLED',result.stdout)
            self.assertIn('network[1] AutoJoinEnabled=true',result.stdout)
            self.assertIn('framework screenOn=false',result.stdout)
            self.assertIn('command_peer=1 first_control=1 handshake=0',result.stdout)
            self.assertEqual(result.stdout.count('uptime='),120 if mode else 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
