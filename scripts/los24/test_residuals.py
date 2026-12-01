#!/usr/bin/env python3
"""Five focused R20 host groups, using an executable fake adb; no real devices/builds."""
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import signal
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location('residuals', HERE / 'accept_residuals.py')
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)
BUILD_SPEC = importlib.util.spec_from_file_location('residual_build', HERE / 'build_residual_probe.py')
BUILD = importlib.util.module_from_spec(BUILD_SPEC)
BUILD_SPEC.loader.exec_module(BUILD)


def row(i, title, x, y):
    return dict(_id=i, title=title, container=-100, screen=0, cellX=x, cellY=y, spanX=1, spanY=1, itemType=0)


def initial(scenario):
    rows = [row(1, 'Clock', 0, 0), row(2, 'Settings', 1, 0), row(3, 'Files', 0, 1), row(4, 'Calendar', 1, 1)]
    result = dict(scenario=scenario, commands=[], logs=[], settings={'secure/a9_eink_look': '1',
        'system/a9_eink_dynamic_refresh': '0', 'system/a9_eink_default_mode': '2',
        'system/a9_eink_app_modes': 'org.example=3', 'system/a9_eink_clear_every': '4',
        'system/screen_brightness_float': '0.35', 'system/screen_brightness_mode': '1',
        'secure/eink_frontlight_enabled': '1', 'secure/night_display_color_temperature': '3339'}, layouts={'1': rows, '0': json.loads(json.dumps(rows))},
        look='1', overlay='1', mode='518', power='Awake', sheet=False, down=False, preview=False,
        level=.35, volumes={}, ringer='SILENT', files={}, count=0, dynamic_steps=0, remote=None,
        probe_modes=[], r17=False, page=0, active_db='launcher_eink_home.db',
        native_db='launcher_4_by_5.db', systemui=False, woke=False, dismissed=False,
        restarts=0, db_pending=0, light=(0, 700), light_dumps=0,
        light_counts=dict(warm_writes=1, cool_writes=1, warm_skips=0, cool_skips=0))
    if scenario.startswith('r26_') and scenario != 'r26_null':
        result['settings'].update({'system/a9_eink_volume_page_keys': '0',
                                   'secure/eink_reader_keys': '0',
                                   'system/a9_eink_volume_key_shortcuts': '1'})
    if scenario == 'full_home':
        full = [row(y*4+x+1, f'App{y*4+x+1}', x, y) for y in range(4) for x in range(4)]
        header = row(17, 'Widget', 0, 0); header.update(screen=1, spanX=4, itemType=4)
        result['layouts']['1'] = full + [header]
    return result


def fake_adb(argv):
    file = Path(os.environ['FAKE_STATE'])
    s = json.loads(file.read_text())
    assert argv[:2] == ['-s', 'test-device']
    args = argv[2:]
    cmd = args[1] if args[0] == 'shell' else ''
    words = shlex.split(cmd)
    result, handled, rc, stderr = '', True, 0, ''
    s['commands'].append(args)

    def publish_light():
        desired = (0, 700) if s['settings'].get('secure/eink_frontlight_enabled', '1') != '0' else (0, 0)
        for index, channel in enumerate(('warm', 'cool')):
            changed = desired[index] != s['light'][index]
            if changed or s['scenario'] == 'duplicate_publish':
                s['light_counts'][channel + '_writes'] += 1
            elif s['scenario'] != 'no_skips':
                s['light_counts'][channel + '_skips'] += 1
        s['light'] = desired
    if args[0] == 'install':
        assert args[1:4] == ['--user', '0', '-t']
        assert not s.get('reader_installed')
        s['reader_installed'] = True
        result = 'Success'
        if s['scenario'] == 'r26_install_fail':
            rc, result = 1, 'Failure'
    elif args[0] == 'uninstall':
        assert args[1:] == [M.READER_PACKAGE]
        s['reader_installed'] = False
        result = 'Success'
    elif cmd == 'pm list packages -u ' + M.READER_PACKAGE:
        result = 'package:' + M.READER_PACKAGE if s.get('reader_installed') or s['scenario'] == 'r26_existing' else ''
    elif cmd.startswith('am force-stop --user 0 ' + M.READER_PACKAGE):
        s['reader_focused'] = False
    elif cmd.startswith('am start -W -n ' + M.READER_COMPONENT):
        assert words[5:7] == ['--es', 'token']
        token = words[7]
        s['reader_focused'] = s['scenario'] != 'r26_unfocused'
        s['parts'] = False
        s['reader_token'] = token
        locked = int(s['scenario'] == 'r26_locked')
        s['reader_events'] = f'ready={token} locked={locked} awake=1\nfocus=1'
        result = 'Status: ok'
    elif cmd == 'run-as ' + M.READER_PACKAGE + ' cat files/events.txt':
        result = s['reader_events']
    elif cmd == M.READER_PRESS:
        assert s.get('reader_focused') and s.get('reader_installed')
        assert s['settings']['system/a9_eink_volume_key_shortcuts'] == '0'
        page = s['settings']['system/a9_eink_volume_page_keys']
        reader = s['settings']['secure/eink_reader_keys']
        off = s['power'] != 'Awake'
        assert not off or (page, reader) == ('1', '1')
        s.setdefault('raw_stages', []).append([page, reader, off])
        key = 93 if page == '1' else 25
        s['reader_down'] = False
        if off:
            s['power'] = 'Awake' if s['scenario'] in ('r26_no_sleep', 'r26_late_sleep') else 'Dozing'
            s['reader_lock'] = s['scenario'] == 'r26_lock'
            s['reader_history'] = True
            s['reader_off_polls'] = 0
        if off and s['scenario'] == 'r26_transport':
            s['reader_down'] = True
            rc = 1
        elif off and s['scenario'] == 'r26_term':
            s['reader_down'] = True
            s['signal_ready'] = True
        else:
            if off and s['scenario'] == 'r26_wrong_key':
                key = 25
            s['reader_events'] += f'\nkey={key} action=0 repeat=0 canceled=0'
            if not (off and s['scenario'] == 'r26_missing_up'):
                s['reader_events'] += f'\nkey={key} action=1 repeat=0 canceled=0'
            if off and s['scenario'] == 'r26_stale':
                s['reader_events'] = s['reader_events'].replace(s['reader_token'], '0'*24)
            if off and s['scenario'] == 'r26_canceled':
                s['reader_events'] = s['reader_events'].replace('canceled=0', 'canceled=1')
    elif cmd == 'set -e; ' + M.READER_RELEASE:
        s['reader_down'] = False
        s['reader_release'] = True
    elif cmd == M.READER_LEDS:
        # Model the real DT: required center channels only, no edge ICs.
        assert 'a9:warm:edge' not in cmd and 'a9:white:edge' not in cmd
        result = '0\n' + ('1' if s['scenario'] == 'r26_led' else '0')
    elif cmd == 'input keyevent KEYCODE_SLEEP' and s['scenario'].startswith('r26_'):
        s['power'] = 'Dozing'
    elif cmd == 'input keyevent KEYCODE_WAKEUP' and s['scenario'].startswith('r26_'):
        s['power'] = 'Awake'
        s['reader_lock'] = False
        s.pop('reader_off_polls', None)
    elif cmd == 'dumpsys power' and s['scenario'].startswith('r26_'):
        if 'reader_off_polls' in s:
            s['reader_off_polls'] += 1
            if s['scenario'] == 'r26_late_sleep' and s['reader_off_polls'] >= 13:
                s['power'] = 'Dozing'
        result = 'mWakefulness=' + s['power']
        result += '\nEinkReader: diagnostic session state\nDO_NOT_LEAK_NETWORK unrelated power data'
        if s.get('reader_lock'):
            result += "\nWake Locks: size=1\n  PARTIAL_WAKE_LOCK 'EinkReaderKeyHandler'"
        else:
            result += '\nWake Locks: size=0'
        result += '\n\nSuspend Blockers: size=0\n'
        if s.get('reader_history'):
            result += ("\nNotifier:\n  Partial Wakelock Log:\n  Wake Lock Log\n"
                       "    10-31 12:00:00.000 - 1000 - ACQ EinkReaderKeyHandler (partial)\n"
                       "    10-31 12:00:00.560 - 1000 - REL EinkReaderKeyHandler\n")
    elif cmd == "logcat -d -s 'EinkReaderKeyHandler:*' 'WindowManager:*' | tail -n 40":
        result = 'I/EinkReaderKeyHandler: session finished for test-device\nI/WindowManager: sleep transition'
    elif cmd == 'dumpsys window' and s['scenario'].startswith('r26_'):
        result = ('mCurrentFocus=Window{abc u0 ' + M.READER_COMPONENT + '}'
                  if s.get('reader_focused') else 'mCurrentFocus=Window{home}')
    elif args[0] == 'pull' and '/databases/' in args[1]:
        on = '1' if 'eink_home' in args[1] else '0'
        with sqlite3.connect(args[2]) as conn:
            cols = list(s['layouts'][on][0])
            conn.execute('CREATE TABLE favorites (' + ','.join(c + (' TEXT' if c == 'title' else ' INTEGER') for c in cols) + ')')
            conn.executemany('INSERT INTO favorites VALUES (' + ','.join('?' for c in cols) + ')', [tuple(r[c] for c in cols) for r in s['layouts'][on]])
    elif args[0] == 'push' and '/a9-r20-' in args[2]:
        assert s['remote'] and args[2].startswith(s['remote'] + '/')
        if s['scenario'] == 'push_fail' and args[1].endswith('probe.jar') and not s.get('failed_once'):
            s['failed_once'] = True
            rc, stderr = 1, "adb: error: device 'test-device' failed push to " + args[2]
    elif cmd.startswith('settings '):
        action, ns, key = words[3:6]
        if action == 'get':
            result = s['settings'].get(ns + '/' + key, 'null')
        elif action == 'put':
            previous = s['settings'].get(ns + '/' + key)
            s['settings'][ns + '/' + key] = words[6]
            if key in ('eink_frontlight_enabled', 'night_display_color_temperature') and previous != words[6]:
                publish_light()
            if key == 'a9_eink_default_mode':
                s['mode'] = '515' if words[6] == '0' else '518'
        elif action == 'delete':
            s['settings'].pop(ns + '/' + key, None)
    elif cmd.startswith('log -t A9Accept '):
        s['logs'].append('I/A9Accept: ' + words[-1])
    elif cmd == 'logcat -d -v brief -s A9Accept:I AndroidRuntime:E':
        result = '\n'.join(s['logs'])
    elif cmd.startswith('cmd package resolve-activity '):
        result = 'com.android.launcher3/.uioverrides.QuickstepLauncher'
    elif cmd.startswith('am start -W -n '):
        s['parts'] = words[-1].startswith('org.a9.parts')
        s['reader_focused'] = False
        s['native_scroll'] = 'AccessibilitySettingsActivity' in words[-1]
        if s['scenario'] == 'restart_retry' and s['parts'] and s['restarts']:
            # A late SystemUI restart can cover a successful am start reply.
            if not s.get('late_restart_seen'):
                s['late_restart_seen'] = True
                s['systemui'] = True
        if 'DisplaySettingsActivity' in cmd and s['settings'].get('system/a9_eink_dynamic_refresh') == '1':
            s['count'] += int(s['scenario'] != 'no_clear')
    elif cmd == 'cmd overlay list --user 0':
        result = '\n'.join(('[' + ('x' if s['overlay'] == '1' else ' ') + '] ' + p) for p in M.OVERLAYS)
    elif cmd.startswith('uiautomator dump '):
        if s['systemui']:
            result = '<hierarchy><node package="com.android.systemui" text="Charged"/></hierarchy>'
        elif s.get('native_scroll'):
            result = '<hierarchy><node package="com.android.settings" class="androidx.recyclerview.widget.RecyclerView" scrollable="true" enabled="true" bounds="[24,180][800,1580]"/></hierarchy>'
        elif s.get('parts') and s['scenario'].startswith('r26_'):
            if s['scenario'] == 'r26_missing_title' or not s.get('reader_scrolled'):
                result = '<hierarchy><node package="org.a9.parts" text="Reader keys"/></hierarchy>'
            else:
                result = ('<hierarchy><node package="org.a9.parts" class="android.widget.Switch" '
                          'checkable="true" enabled="true" content-desc="' + M.READER_TITLE + '" '
                          'checked="false" bounds="[100,200][700,300]"/></hierarchy>')
        elif s.get('parts'):
            result = '<hierarchy><node package="org.a9.parts" class="android.widget.Switch" checkable="true" enabled="true" clickable="true" content-desc="E Ink look" checked="' + ('true' if s['look'] == '1' else 'false') + '" bounds="[600,100][800,200]"/></hierarchy>'
            if s['scenario'] == 'bad_bounds':
                result = result.replace('bounds="[600,100][800,200]"', 'bounds="bad"')
            if s['scenario'] == 'no_switch':
                result = '<hierarchy><node package="org.a9.parts"/></hierarchy>'
        else:
            box = '[100,100][900,900]' if s['scenario'] == 'full_home' and s['look'] == '1' else '[0,0][800,1200]'
            nodes = '<node package="com.android.launcher3" resource-id="com.android.launcher3:id/workspace" bounds="' + box + '">'
            for r in s['layouts'][s['look']]:
                if r['screen'] != s['page'] or r['itemType'] == 4:
                    continue
                x, y = 200+r['cellX']*200, 200+r['cellY']*200
                nodes += f'<node package="com.android.launcher3" long-clickable="true" text="{r["title"]}" bounds="[{x-50},{y-50}][{x+50},{y+50}]"/>'
            result = '<hierarchy>' + nodes + '</node></hierarchy>'
    elif words[:2] == ['input', 'tap']:
        assert words[2:] == ['700', '150']
        s['look'] = '0' if s['look'] == '1' else '1'
        s['settings']['secure/a9_eink_look'] = s['look']
        s['overlay'] = s['look']
        s['restarts'] += 1
        if s['scenario'] in ('restart_retry', 'restore_lost_reply'):
            s['systemui'] = True
            s['woke'] = s['dismissed'] = False
            s['db_pending'] = 1
        else:
            s['active_db'] = 'launcher_eink_home.db' if s['look'] == '1' else s['native_db']
        if s['scenario'] == 'launcher_fatal' and s['look'] == '0':
            s['logs'].append('E/AndroidRuntime: FATAL EXCEPTION: main\nE/AndroidRuntime: Process: com.android.launcher3')
    elif cmd.startswith('input motionevent DOWN '):
        m = re.fullmatch(r'input motionevent DOWN (\d+) (\d+); sleep 0.8; input motionevent MOVE (\d+) (\d+); sleep 1.5; input motionevent MOVE (\d+) (\d+); sleep 0.3; input motionevent UP (\d+) (\d+)', cmd)
        assert m, cmd
        x,y,edge,edgey,xx,yy,upx,upy = map(int,m.groups())
        assert (xx,yy) == (upx,upy)
        matches = [r for r in s['layouts'][s['look']] if r['screen'] == s['page'] and (200+r['cellX']*200,200+r['cellY']*200) == (x,y)]
        assert len(matches) == 1
        screen = 0 if edge < 500 else 1
        matches[0].update(screen=screen,cellX=(xx-200)//200,cellY=(yy-200)//200)
        s['page'] = screen
    elif words[:2] == ['input', 'swipe']:
        s['page'] = 1
        s['reader_scrolled'] = True
    elif words[:2] == ['input', 'motionevent'] and words[2] == 'UP':
        pass
    elif words[:2] == ['input', 'draganddrop']:
        x, y, xx, yy, dur = map(int, words[2:])
        assert dur == 800
        matches = [r for r in s['layouts'][s['look']] if (200+r['cellX']*200, 200+r['cellY']*200) == (x, y)]
        assert len(matches) == 1
        if s['scenario'] != 'drag_noop':
            matches[0]['cellX'], matches[0]['cellY'] = (xx-200)//200, (yy-200)//200
        if s['scenario'] == 'restore_lost_reply' and (xx, yy) == (200, 200) and not s.get('reverse_lost'):
            s['reverse_lost'] = True
            rc, stderr = 1, 'reply lost after reverse drag'
        if s['scenario'] == 'term' and not s.get('signalled'):
            s['signal_ready'] = True
    elif cmd.startswith('ls /data/user/0/'):
        result = 'launcher_eink_home.db\nlauncher.db\nlauncher_4_by_5.db'
    elif cmd.startswith('cat /data/user/0/') and cmd.endswith('/shared_prefs/com.android.launcher3.prefs.xml'):
        # Stale launcher.db has the same icons as the stock grid DB. Selection
        # must use ModelDbController's preference, not a visible-title heuristic.
        result = '<map><string name="migration_src_db_file">' + s['active_db'] + '</string></map>'
        if s['db_pending']:
            s['db_pending'] -= 1
        else:
            s['active_db'] = 'launcher_eink_home.db' if s['look'] == '1' else s['native_db']
            result = '<map><string name="migration_src_db_file">' + s['active_db'] + '</string></map>'
    elif cmd.startswith('if test -f /data/user/0/'):
        result = 'absent'
    elif cmd == 'dumpsys color_display':
        s['light_dumps'] += 1
        epoch = 2 if s['scenario'] == 'publisher_restart' and s['light_dumps'] >= 4 else 1
        result = 'EinkFrontlight: epoch=' + str(epoch) + ''.join(' ' + k + '=' + str(v) for k, v in s['light_counts'].items())
        if s['scenario'] == 'observer_absent':
            result = 'COLOR DISPLAY MANAGER dumpsys (color_display)'
    elif cmd in ('getprop sys.linevibrator_open', 'getprop sys.linevibrator_short'):
        result = str(s['light'][0 if cmd.endswith('_open') else 1])
    elif cmd.startswith('getprop ro.vendor.a9ml.eink.'):
        suffix = cmd.rsplit('.', 1)[-1]
        result = ('0' if s['scenario'] == 'absent' else '1') if suffix in ('dyn_refresh', 'activity_clear') else '0'
    elif cmd == M.MODE:
        result = s['mode']
    elif cmd == M.STATUS:
        session, count = 1, s['count']
        if s['scenario'] in ('power_cycle', 'no_clear'):
            # HV-off before scroll, then fresh power-up; another power-up at
            # activity resets an older clear count. A new ID alone is no clear.
            snapshots = ((8, 7), (9, 0), (9, 3), (10, s['count']))
            session, count = snapshots[s.get('status_reads', 0)]
            s['status_reads'] = s.get('status_reads', 0) + 1
        result = f"session id {session} clear_started {count} clear_done {count} transition_done {s['dynamic_steps']}\nrail_session id 2 clear_done 999"
    elif cmd.startswith('sample_mode()'):
        assert s.get('native_scroll')
        assert cmd.count('input swipe ') == 3
        assert 'input swipe 412 1300 412 460 1800' in cmd
        assert 'input swipe 412 460 412 1300 1800' in cmd
        assert 'while kill -0 "$gesture"' in cmd and 'wait "$gesture"; gesture_rc=$?' in cmd
        # Fast starts after the old two-second sampling limit.
        result = '10.00 515\n12.40 513\n16.00 515' if s['scenario'] != 'no_fast' else '10.00 515\n16.00 515'
        s['dynamic_steps'] += 1
    elif cmd.startswith('umask 077; mkdir /data/local/tmp/a9-r20-'):
        assert not s['remote']
        s['remote'] = words[-1]
    elif cmd.startswith('test -s /data/local/tmp/a9-r20-'):
        assert ' && test -r ' in cmd
        if s['scenario'] == 'missing_remote' and cmd.endswith('/encrypted.mp4') and not s.get('failed_once'):
            s['failed_once'] = True
            rc, stderr = 1, 'fixture unreadable'
    elif cmd.startswith('chown 1000:1000 ') and '/probe.jar && chmod 400 ' in cmd:
        assert s['remote'] in cmd
    elif cmd == 'cmd location is-location-enabled --user 0':
        result = s.get('location', 'false')
    elif cmd == 'if command -v su >/dev/null 2>&1; then echo su; else echo root-adbd; fi':
        result = 'root-adbd' if s['scenario'].startswith('r24_') else 'su'
    elif cmd.startswith('cmd location set-location-enabled '):
        s['location'] = words[3]
    elif cmd == 'dumpsys media.camera':
        result = ('Active Camera Clients:\n[(Camera ID: 0, PID: 10)]\nAllowed user IDs: 0' if s['scenario'] == 'r23_active'
                  else 'Active Camera Clients:\n[]\nAllowed user IDs: 0')
    elif cmd.startswith('if test -s ') and '/owner.pid' in cmd:
        assert s['remote'] in cmd and 'org.a9.r20.ResidualProbe' in cmd
        assert 'kill -TERM "$p"' in cmd and 'kill -KILL "$p"' in cmd
        s['cancelled'] = True
    elif cmd.startswith('CLASSPATH=') and 'owner.pid' in cmd:
        assert 'timeout -k 2 ' in cmd
        inner = shlex.split(cmd)[-1]
        mode = shlex.split(inner)[-3]
        assert mode in ('gnss', 'camera')
        s['probe_modes'].append(mode)
        data = dict(mode=mode, ok=True, closed=True, uid=1000, gid=1000)
        shell = 'sh -c ' if s['scenario'].startswith('r24_') else 'su 1000 sh -c '
        if s['scenario'].startswith('r24_'):
            assert ' su ' not in cmd
        if mode == 'gnss':
            assert 'timeout -k 2 930 ' + shell in cmd and inner.endswith('900')
            data.update(fix=True, fresh=True, foreground=True, elapsed_ms=462000, satellites=18, used_in_fix=8,
                        hal_ttff_ms=461000, accuracy_m=7.25, ttff_ms=462000, satellites_max=18, status_callbacks=460, cn0_max_dbhz=36.5)
            if s['scenario'] == 'r23_no_fix':
                data.update(ok=False, fix=False, error=1, error_text='stage=gnss.awaitFreshFix timeout')
                data.update(fresh=False, ttff_ms=-1)
                rc = 1
            if s['scenario'] in ('r25_no_fix', 'r25_deadline'):
                data.update(ok=False, fix=False, fresh=False, ttff_ms=-1, hal_ttff_ms=-1,
                            elapsed_ms=890050, satellites=0, satellites_max=4, used_in_fix=0,
                            status_callbacks=25, cn0_max_dbhz=19.5, error=1,
                            error_text='stage=gnss.awaitFreshFix no fresh GPS fix within observation budget')
                data.pop('accuracy_m')
                rc = 1
                if s['scenario'] == 'r25_deadline':
                    data.update(closed=False, deadline=True, elapsed_ms=899000,
                                error_text='stage=gnss.cleanup GNSS deadline; cleanup unconfirmed')
            if s['scenario'] == 'r23_stale':
                data['fresh'] = False
        else:
            assert 'timeout -k 2 38 ' + shell in cmd and inner.endswith('30')
            data.update(torch_on=True, torch_off=True, preview_frames=7, af_before=0,
                        af_after=3, af_changed=True, camera_inactive=True, session_closed=True, device_closed=True,
                        session_cleanup=True, device_cleanup=True, reader_closed=True, torch_cleanup=True,
                        worker_stopped=True, callbacks_removed=True)
            if s['scenario'] == 'r23_no_af':
                data.update(af_after=0, af_changed=False)
            if s['scenario'] == 'r23_open':
                data['closed'] = False
        if s['scenario'] == 'r23_malformed':
            data['latitude'] = 'DO_NOT_LEAK_NETWORK'
        if s['scenario'] == 'r24_bad_uid':
            data['uid'] = 0
        if s['scenario'] == 'r24_drop_failed':
            data = dict(mode=mode, ok=False, closed=False, error=1,
                        error_text='stage=hardware.systemIdentity setuid failed')
            rc = 1
        result = 'discard raw location/service/codec data DO_NOT_LEAK_NETWORK\nR23_RESULT ' + json.dumps(data)
        if s['scenario'] == 'r23_term' and mode == 'gnss':
            # Real host signal during the launched fake transport; restoration
            # must finish the cancellation call before starting the next section.
            file.write_text(json.dumps(s))
            os.kill(os.getppid(), signal.SIGTERM)
            time.sleep(.2)
            return 0
    elif cmd.startswith('CLASSPATH='):
        assert 'timeout -k 2 18 app_process /system/bin org.a9.r20.ResidualProbe' in cmd
        assert s['remote']
        mode = words[-3]
        s['probe_modes'].append(mode)
        expected = words[-1]
        data = dict(mode=mode, ok=True, frames=12, eos=True, named=True, closed=True)
        if mode == 'decrypt':
            data.update(session=True, crypto=True, encrypted_samples=12, sha256=expected, expected_sha256=expected)
            if s['scenario'] == 'bad_hash':
                data['sha256'] = 'f'*64
            elif s['scenario'] == 'no_session':
                data['session'] = False
        if s['scenario'] == 'no_eos' and mode == 'decode':
            data['eos'] = False
        if s['scenario'] == 'no_frames' and mode == 'decode':
            data['frames'] = 0
        if s['scenario'] == 'open_codec' and mode == 'decode':
            data['closed'] = False
        if s['scenario'] == 'probe_nonzero' and mode == 'decrypt':
            data.update(ok=False, frames=0, error=1)
            rc, stderr = 1, 'MediaDrm session failed'
        if s['scenario'].startswith('r22_') and mode == 'decrypt':
            stage = {'r22_configure': 'codec.configure',
                     'r22_metadata': 'extractor.getSampleCryptoInfo[0]',
                     'r22_queue': 'codec.queueSecureInputBuffer[0]',
                     'r22_cleanup': 'codec.stop'}[s['scenario']]
            top = ('org.a9.r20.ResidualProbe.require(ResidualProbe.java:49)' if s['scenario'] == 'r22_metadata'
                   else 'android.media.MediaCodec.native_configure(Native Method)')
            data.update(ok=False, frames=0, error=1, closed=s['scenario'] != 'r22_cleanup',
                        error_text='stage=' + stage + ' top=' + top + ' probe=decode:148 java.lang.IllegalStateException' + '!'*300)
            rc = 1
        result = 'private suppressed codec log\nR20_RESULT ' + json.dumps(data)
        if s['scenario'] == 'app_fail' and mode == 'decrypt':
            result = ''
            rc, stderr = 1, 'Error: could not find class org.a9.r20.ResidualProbe'
    elif cmd in ("service list | grep -iE 'clearkey|android.hardware.drm'",
                  "lshal --interface | grep -iE 'clearkey|android.hardware.drm'",
                  "dumpsys media.drm | grep -iE 'clearkey|ICryptoFactory|IDrmFactory'"):
        result = 'android.hardware.drm.IDrmFactory/clearkey'
    elif cmd.startswith("logcat -d -v brief | grep -iE 'avc:"):
        result = 'avc: denied { read } comm="app_process" name="' + (s['remote'] or '') + '/probe.jar"'
    elif cmd.startswith('rm -f /data/local/tmp/a9-r20-'):
        assert s['remote'] and cmd == f"rm -f {s['remote']}/probe.jar {s['remote']}/avc.mp4 {s['remote']}/encrypted.mp4 {s['remote']}/owner.pid && rmdir {s['remote']}"
        s['remote'] = None
    elif cmd == 'wm dismiss-keyguard':
        assert s['woke']
        s['dismissed'] = True
    elif cmd == 'cmd statusbar collapse':
        assert s['dismissed']
        s['systemui'] = False
    elif cmd == 'input keyevent KEYCODE_WAKEUP':
        s['woke'] = True
    elif words[:2] == ['input', 'keyevent'] and words[2] in ('KEYCODE_HOME', 'KEYCODE_BACK'):
        s['parts'] = False
        if words[2] == 'KEYCODE_HOME':
            s['page'] = 0
    else:
        handled = False
    if not handled:
        # Reuse the established fake for the runner's unchanged mute/preflight.
        spec = importlib.util.spec_from_file_location('oldfake', HERE/'test_accept.py')
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        sys.argv = [sys.argv[0], *argv]
        return mod.fake()
    file.write_text(json.dumps(s))
    print(result)
    if stderr:
        print(stderr, file=sys.stderr)
    if s.get('signal_ready') and not s.get('signalled'):
        s['signalled'] = True
        file.write_text(json.dumps(s))
        os.kill(os.getppid(), signal.SIGTERM)
    return rc


class R20(unittest.TestCase):
    def case(self, scenario='ok', sections='workspace,dynamic_refresh,frontlight_dedupe,clearkey_decrypt,decode_frames', off=False, signal_case=False):
        with tempfile.TemporaryDirectory(prefix='r20-fake-') as tmp:
            root = Path(tmp)
            state = initial(scenario)
            if off:
                state['look'] = state['overlay'] = state['settings']['secure/a9_eink_look'] = '0'
                state['active_db'] = state['native_db']
            original_settings = state['settings'].copy()
            original_layouts = json.loads(json.dumps(state['layouts']))
            state_path = root / 'state.json'; state_path.write_text(json.dumps(state))
            bundle = root / 'bundle'; bundle.mkdir()
            for name in ('probe.jar', 'avc.mp4', 'encrypted.mp4'):
                (bundle/name).write_bytes(b'host fake fixture ' + name.encode())
            manifest = dict(frames=12, clear_yuv_sha256='a'*64, source_sha256=M.digest(HERE/'ResidualProbe.java'),
                files={name: M.digest(bundle/name) for name in ('probe.jar', 'avc.mp4', 'encrypted.mp4')})
            (bundle/'manifest.json').write_text(json.dumps(manifest))
            if scenario == 'bundle_mismatch':
                (bundle/'probe.jar').write_bytes(b'bad')
            reader_manifest = dict(files={'reader-fixture.apk': M.digest(bundle/'probe.jar')},
                sources={name: M.digest(HERE/'reader_fixture'/name)
                         for name in ('AndroidManifest.xml', 'KeyCapture.java')})
            (bundle/'reader-fixture.apk').write_bytes((bundle/'probe.jar').read_bytes())
            if scenario == 'r26_bad_bundle':
                reader_manifest['sources']['KeyCapture.java'] = '0'*64
            reader_bundle = root/'reader-bundle'; reader_bundle.mkdir()
            (reader_bundle/'reader-fixture.apk').write_bytes((bundle/'reader-fixture.apk').read_bytes())
            (reader_bundle/'manifest.json').write_text(json.dumps(reader_manifest))
            for name, mode in (('adb', 'fake-adb'), ('python3', 'python'), ('sleep', 'sleep')):
                path = root / name
                path.write_text('#!/bin/sh\nexec ' + shlex.quote(sys.executable) + ' ' + shlex.quote(str(Path(__file__).resolve())) + ' ' + mode + ' "$@"\n')
                path.chmod(0o700)
            env = dict(os.environ, PATH=str(root)+':'+os.environ['PATH'], FAKE_STATE=str(state_path),
                       A9_SERIAL='test-device', ACCEPT_RESIDUAL_BUNDLE=str(bundle), ACCEPT_READER_BUNDLE=str(reader_bundle))
            # Allow the complete fake case and restoration on a busy build host;
            # production per-command limits and fake-clock E10 bounds stay exact.
            proc = subprocess.run(['bash', str(HERE/'accept-phone.sh'), '--only', sections, str(root/'out')], env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120, text=True)
            after = json.loads(state_path.read_text())
            summary = (root/'out/summary.tsv').read_text()
            evidence = '\n'.join(p.read_text() for p in (root/'out').glob('*.txt')) + summary
            self.section_text = {p.stem: p.read_text() for p in (root/'out').glob('*.txt')}
            for p in (root/'out').glob('clearkey_decrypt.txt'):
                self.assertEqual(p.stat().st_mode & 0o777, 0o600)
            self.assertEqual(after['settings'], original_settings, (proc.stderr, summary))
            self.assertEqual(after['layouts'], original_layouts, summary)
            self.assertEqual(after['look'], '0' if off else '1', summary)
            self.assertEqual(after['overlay'], after['look'])
            self.assertIsNone(after['remote'], summary)
            self.assertEqual(after['volumes'], {'1': 0, '3': 0, '5': 0})
            self.assertEqual(after['ringer'], 'SILENT')
            if 'gnss_fix' in sections:
                self.assertEqual(after.get('location', 'false'), 'false')
            self.assertNotIn('private suppressed codec log', evidence + proc.stdout + proc.stderr)
            self.assertNotIn('DO_NOT_LEAK_NETWORK', evidence + proc.stdout + proc.stderr)
            commands = '\n'.join(' '.join(c) for c in after['commands'])
            for forbidden in ('screenrecord', 'encoder', 'setprop ro.', 'set-functions', 'AudioTrack', 'playback'):
                self.assertNotIn(forbidden, commands)
            misses = list((root/'out').glob('*ui-miss-*.xml'))
            for miss in misses:
                self.assertEqual(miss.stat().st_mode & 0o777, 0o600)
                self.assertIn(miss.name, evidence)
            return proc.returncode, summary, after, bool(misses)

    def test_workspace(self):
        for off in (False, True):
            rc, summary, after, miss = self.case(sections='workspace', off=off)
            self.assertEqual(rc, 0, summary)
            self.assertIn('both workspace shortcut edits retained', summary)
        rc, summary, after, miss = self.case('full_home', 'workspace')
        self.assertEqual(rc, 0, summary)
        self.assertTrue(any('input motionevent DOWN' in ' '.join(c) for c in after['commands']))
        for scenario in ('no_switch', 'bad_bounds', 'drag_noop', 'launcher_fatal'):
            rc, summary, after, miss = self.case(scenario, 'workspace,frontlight_dedupe')
            self.assertEqual(rc, 1, summary)
            self.assertEqual(miss, scenario != 'launcher_fatal')
            self.assertIn('frontlight_dedupe\tPASS', summary)

    def test_r21_workspace_recovery(self):
        for scenario in ('restart_retry', 'restore_lost_reply'):
            rc, summary, after, miss = self.case(scenario, 'workspace')
            self.assertEqual(rc, 0, summary)
            self.assertIn('workspace\tPASS', summary)
            self.assertIn('owned state restored', summary)
            pulls = [c[1] for c in after['commands'] if c[0] == 'pull']
            self.assertTrue(any(p.endswith('/launcher_4_by_5.db') for p in pulls))
            self.assertFalse(any(p.endswith('/launcher.db') for p in pulls))
            text = self.section_text['workspace']
            self.assertIn('launcher DB/UI settle retry=', text)
            if scenario == 'restart_retry':
                self.assertTrue(after['late_restart_seen'])
                self.assertIn('look foreground/readback retry=', text)
                self.assertTrue(miss)
            else:
                self.assertTrue(after['reverse_lost'])
                self.assertIn('workspace shortcut restoration retry=', text)

    def test_r21_clearkey_diagnostics(self):
        for scenario in ('ok', 'push_fail', 'missing_remote', 'app_fail', 'probe_nonzero'):
            rc, summary, after, miss = self.case(scenario, 'clearkey_decrypt,decode_frames')
            self.assertEqual(rc, 0 if scenario == 'ok' else 1, summary)
            self.assertIn('decode_frames\tPASS', summary)
            text = self.section_text['clearkey_decrypt']
            self.assertIn('push probe.jar', text)
            self.assertIn('stderr_tail=', text)
            self.assertIn('ClearKey binder HAL names rc=0', text)
            self.assertIn('android.hardware.drm.IDrmFactory/clearkey', text)
            self.assertIn('probe SELinux AVCs rc=0', text)
            self.assertIn('avc: denied', text)
            self.assertIn('remove owned probe fixtures and directory rc=0', text)
            self.assertNotIn('test-device', text)
            self.assertNotRegex(text, r'/data/local/tmp/a9-r20-[0-9a-f]+')
            if scenario == 'push_fail':
                self.assertIn('push probe.jar to <probe_dir> rc=1', text)
                self.assertIn('failed push', text)
            if scenario == 'missing_remote':
                self.assertIn('verify readable nonempty encrypted.mp4 rc=1', text)
            if scenario == 'app_fail':
                self.assertIn('could not find class org.a9.r20.ResidualProbe', text)
            if scenario in ('ok', 'probe_nonzero'):
                self.assertIn('probe_rc=' + ('0' if scenario == 'ok' else '1'), text)
            if scenario not in ('push_fail', 'missing_remote'):
                self.assertIn('CLASSPATH=<probe_dir>/probe.jar timeout -k 2 18 app_process /system/bin org.a9.r20.ResidualProbe decrypt rc=', text)
        with tempfile.TemporaryDirectory(prefix='r21-transport-') as tmp:
            probe = M.Residual('clearkey_decrypt', tmp)
            for error, rc in ((subprocess.TimeoutExpired('adb', 25, stderr=b'bounded timeout detail'), 'timeout'),
                              (OSError('adb executable unavailable'), 'unavailable')):
                with patch.object(M.subprocess, 'run', side_effect=error), patch.dict(os.environ, A9_SERIAL='test-device'):
                    with self.assertRaises(M.Miss):
                        probe.adb('shell', 'test', label='transport check')
                text = (Path(tmp)/'clearkey_decrypt.txt').read_text()
                self.assertIn('transport check rc=' + rc, text)

    def test_r22_error_locations(self):
        for scenario, stage in (('r22_configure', 'codec.configure'),
                                ('r22_metadata', 'extractor.getSampleCryptoInfo[0]'),
                                ('r22_queue', 'codec.queueSecureInputBuffer[0]'),
                                ('r22_cleanup', 'codec.stop')):
            rc, summary, after, _ = self.case(scenario, 'clearkey_decrypt,decode_frames')
            self.assertEqual(rc, 1, summary)
            self.assertIn('clearkey_decrypt\tFAIL', summary)
            self.assertIn('decode_frames\tPASS', summary)
            text = self.section_text['clearkey_decrypt']
            error = next(line for line in text.splitlines() if line.startswith('probe_error='))
            self.assertIn('stage=' + stage, error)
            self.assertIn('top=', error)
            self.assertIn('probe=decode:148', error)
            self.assertLessEqual(len(error), len('probe_error=') + 240)
            if scenario == 'r22_metadata':
                self.assertIn('ResidualProbe.require(ResidualProbe.java:49)', error)
            if scenario == 'r22_cleanup':
                self.assertIn('closed=False', text)

    def test_r22_java_stack_text(self):
        # Compile the actual probe, exercise its diagnostic helper on the host.
        # android.jar supplies types only; no codec, DRM, extractor or encoder runs.
        if not (BUILD.JAVA / 'bin/javac').is_file() or not BUILD.SDK.is_file():
            self.skipTest('probe preparation JDK/SDK unavailable')
        with tempfile.TemporaryDirectory(prefix='r22-stack-') as tmp:
            tmp = Path(tmp)
            harness = tmp / 'ProbeStackTest.java'
            harness.write_text('''
import java.lang.reflect.*;
import java.security.MessageDigest;
public class ProbeStackTest {
    public static void main(String[] args) throws Exception {
        Class<?> probe = Class.forName("org.a9.r20.ResidualProbe");
        Method text = probe.getDeclaredMethod("errorText", Throwable.class, String.class);
        text.setAccessible(true);
        Method hash = probe.getDeclaredMethod("hashImage", android.media.Image.class, MessageDigest.class);
        hash.setAccessible(true);
        Throwable assertion;
        try { hash.invoke(null, null, MessageDigest.getInstance("SHA-256"));
              throw new AssertionError("missing assertion"); }
        catch (InvocationTargetException error) { assertion = error.getCause(); }
        String actual = (String)text.invoke(null, assertion, "output.hashImage");
        if (!actual.matches("stage=output.hashImage top=org.a9.r20.ResidualProbe.require\\\\(ResidualProbe.java:[0-9]+\\\\) probe=hashImage:[0-9]+ .*"))
            throw new AssertionError(actual);
        Throwable nativeError = new IllegalStateException();
        nativeError.setStackTrace(new StackTraceElement[] {
            new StackTraceElement("android.media.MediaCodec", "native_configure", "MediaCodec.java", -2),
            new StackTraceElement("org.a9.r20.ResidualProbe", "decode", "ResidualProbe.java", 137) });
        actual = (String)text.invoke(null, nativeError, "codec.configure");
        if (!actual.contains("top=android.media.MediaCodec.native_configure(Native Method) probe=decode:137"))
            throw new AssertionError(actual);
        System.out.println("actual probe assertion and native-call stack locations PASS");
    }
}
''')
            subprocess.run([str(BUILD.JAVA/'bin/javac'), '--release', '8', '-g:source,lines',
                            '-classpath', str(BUILD.SDK), '-d', str(tmp), str(HERE/'ResidualProbe.java'), str(harness)],
                           check=True, capture_output=True, text=True, timeout=30)
            result = subprocess.run([str(BUILD.JAVA/'bin/java'), '-cp', str(tmp)+os.pathsep+str(BUILD.SDK),
                                     'ProbeStackTest'], check=True, capture_output=True, text=True, timeout=15)
            self.assertIn('stack locations PASS', result.stdout)

    def test_r22_fragmented_cenc(self):
        # Reuse the coordinator's generated clear fixture; this test only remuxes
        # and decodes, so it never creates an encoder or touches a device.
        clip = os.environ.get('RESIDUAL_TEST_AVC')
        if not clip or not BUILD.FFMPEG.is_file():
            self.skipTest('set RESIDUAL_TEST_AVC to the existing generated avc.mp4')
        with tempfile.TemporaryDirectory(prefix='r22-cenc-') as tmp:
            encrypted = Path(tmp)/'encrypted.mp4'
            subprocess.run(list(map(str, BUILD.encrypt_command(clip, encrypted))), check=True,
                           capture_output=True, timeout=15)
            data = encrypted.read_bytes()
            def boxes(start, end):
                result = {}
                while start < end:
                    size, kind = struct.unpack_from('>I4s', data, start)
                    self.assertGreaterEqual(size, 8)
                    self.assertLessEqual(start+size, end)
                    result.setdefault(kind, []).append((start+8, start+size))
                    start += size
                self.assertEqual(start, end)
                return result
            top = boxes(0, len(data))
            self.assertIn(b'moov', top)
            self.assertIn(b'moof', top)
            samples = 0
            for moof in top[b'moof']:
                for traf in boxes(*moof)[b'traf']:
                    children = boxes(*traf)
                    self.assertTrue({b'trun', b'senc', b'saio', b'saiz'} <= children.keys())
                    trun, end = children[b'trun'][0]
                    flags, count = struct.unpack_from('>II', data, trun)
                    cursor = trun+8 + (4 if flags & 1 else 0) + (4 if flags & 4 else 0)
                    # FFmpeg's trun carries sizes; durations/flags/CTS are optional.
                    self.assertTrue(flags & 0x200)
                    sizes = []
                    for _ in range(count):
                        if flags & 0x100: cursor += 4
                        sizes.append(struct.unpack_from('>I', data, cursor)[0]); cursor += 4
                        if flags & 0x400: cursor += 4
                        if flags & 0x800: cursor += 4
                    self.assertEqual(cursor, end)
                    senc, end = children[b'senc'][0]
                    senc_flags, senc_count = struct.unpack_from('>II', data, senc)
                    self.assertEqual(senc_count, count)
                    self.assertEqual(senc_flags, 2)  # CENC subsample encryption.
                    cursor = senc+8
                    for size in sizes:
                        cursor += 8  # tenc default IV size=8; Android zero-extends to16.
                        subsamples = struct.unpack_from('>H', data, cursor)[0]; cursor += 2
                        covered = secret = 0
                        for _ in range(subsamples):
                            clear, crypt = struct.unpack_from('>HI', data, cursor); cursor += 6
                            covered += clear + crypt; secret += crypt
                        self.assertGreater(secret, 0)
                        self.assertEqual(covered, size)
                    self.assertEqual(cursor, end)
                    samples += count
            self.assertEqual(samples, 12)
            def decoded(path, decrypt=False):
                cmd = [str(BUILD.FFMPEG), '-nostdin', '-v', 'error']
                if decrypt: cmd += ['-decryption_key', BUILD.KEY]
                cmd += ['-i', str(path), '-map', '0:v:0', '-an', '-pix_fmt', 'yuv420p', '-f', 'rawvideo', '-']
                return subprocess.run(cmd, check=True, capture_output=True, timeout=15).stdout
            clear = decoded(clip)
            self.assertEqual(len(clear), 160*120*3//2*12)
            self.assertEqual(hashlib.sha256(clear).digest(), hashlib.sha256(decoded(encrypted, True)).digest())

    def test_r23_gnss(self):
        for scenario, expected in (('ok', 0), ('r23_no_fix', 1), ('r23_stale', 1), ('r23_malformed', 1)):
            rc, summary, after, _ = self.case(scenario, 'gnss_fix,reader_keys')
            self.assertEqual(rc, expected, summary)
            self.assertIn('gnss_fix\t' + ('PASS' if expected == 0 else 'FAIL'), summary)
            self.assertIn('reader_keys\tBLOCKED', summary)
            self.assertTrue(after['cancelled'])
            self.assertEqual(after['probe_modes'], ['gnss'])
            if scenario == 'ok':
                self.assertIn('462000', self.section_text['gnss_fix'])
                self.assertIn('7.25', self.section_text['gnss_fix'])

    def test_r25_gnss(self):
        for scenario in ('ok', 'r25_no_fix', 'r25_deadline'):
            rc, summary, after, _ = self.case(scenario, 'gnss_fix')
            self.assertEqual(rc, 0 if scenario == 'ok' else 1, summary)
            self.assertTrue(after['cancelled'])
            text = self.section_text['gnss_fix']
            self.assertIn('"cn0_max_dbhz":', text)
            self.assertIn('"ttff_ms":', text)
            if scenario != 'ok':
                self.assertIn('gnss_fix\tFAIL\tH06 no fresh GPS fix; satellites_max=4 cn0_max_dbhz=19.5 ttff_ms=-1', summary)
                self.assertNotIn('missing terminal result', summary)
                self.assertIn('closed=' + ('false' if scenario == 'r25_deadline' else 'true'), summary)
            if scenario == 'r25_deadline':
                self.assertIn('internal deadline, cleanup unconfirmed', summary)

    def test_r24_no_su(self):
        for scenario, expected in (('r24_no_su', 0), ('r24_bad_uid', 1), ('r24_drop_failed', 1)):
            rc, summary, after, _ = self.case(scenario, 'gnss_fix,torch_af')
            self.assertEqual(rc, expected, summary)
            self.assertEqual(after['probe_modes'], ['gnss', 'camera'])
            self.assertTrue(after['cancelled'])
            for section in ('gnss_fix', 'torch_af'):
                self.assertIn(section + '\t' + ('PASS' if expected == 0 else 'FAIL'), summary)
                self.assertIn('launch=root-adbd; framework requests require UID/GID 1000', self.section_text[section])
                if not expected:
                    self.assertIn('"uid": 1000', self.section_text[section])
                    self.assertIn('"gid": 1000', self.section_text[section])
                elif scenario == 'r24_drop_failed':
                    self.assertIn('stage=hardware.systemIdentity setuid failed', self.section_text[section])

    def test_r25_java_callbacks(self):
        # Actual probe helpers, SDK types, and small host stubs for time/JSON/
        # GNSS values. No Android service, decoder, encoder or phone is started.
        with tempfile.TemporaryDirectory(prefix='r25-callbacks-') as temp:
            tmp = Path(temp)
            stubs = {
                'android/os/SystemClock.java': '''
package android.os;
public class SystemClock {
    public static long elapsedRealtime() { return System.nanoTime()/1000000; }
    public static long elapsedRealtimeNanos() { return System.nanoTime(); }
    public static void sleep(long ms) { try { Thread.sleep(ms); } catch (InterruptedException e) {} }
}''',
                'org/json/JSONObject.java': r'''
package org.json;
public class JSONObject {
    public final java.util.Map<String,Object> values = new java.util.LinkedHashMap<>();
    public JSONObject put(String k, Object v) { values.put(k,v); return this; }
    public JSONObject put(String k, boolean v) { return put(k, (Object)v); }
    public JSONObject put(String k, int v) { return put(k, (Object)v); }
    public JSONObject put(String k, long v) { return put(k, (Object)v); }
    public JSONObject put(String k, double v) { return put(k, (Object)v); }
    public boolean has(String k) { return values.containsKey(k); }
    public boolean optBoolean(String k) { return Boolean.TRUE.equals(values.get(k)); }
    public String toString() {
        java.util.StringJoiner j = new java.util.StringJoiner(",", "{", "}");
        for (java.util.Map.Entry<String,Object> e : values.entrySet()) {
            Object v = e.getValue();
            j.add("\"" + e.getKey() + "\":" + (v instanceof String ? "\"" + v + "\"" : v));
        }
        return j.toString();
    }
}''',
                'android/location/GnssStatus.java': '''
package android.location;
public class GnssStatus {
    public final float[] cn0;
    public GnssStatus(float... v) { cn0=v; }
    public int getSatelliteCount() { return cn0.length; }
    public boolean usedInFix(int i) { return i==0; }
    public float getCn0DbHz(int i) { return cn0[i]; }
}''',
                'android/location/Location.java': '''
package android.location;
public class Location {
    public long nanos;
    public boolean mock;
    public String provider = "gps";
    public float accuracy = 8.5f;
    public long getElapsedRealtimeNanos() { return nanos; }
    public boolean isMock() { return mock; }
    public String getProvider() { return provider; }
    public boolean hasAccuracy() { return true; }
    public float getAccuracy() { return accuracy; }
}''',
            }
            paths = []
            for name, body in stubs.items():
                path = tmp/name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(body)
                paths.append(str(path))
            harness = tmp/'ProbeCallbacksTest.java'
            harness.write_text('''
import java.lang.reflect.*;
import java.util.concurrent.atomic.AtomicBoolean;
import org.json.JSONObject;
public class ProbeCallbacksTest {
    static Class<?> probe, progressType;
    static Method method(Class<?> owner, String name, Class<?>... types) throws Exception {
        Method m = owner.getDeclaredMethod(name, types); m.setAccessible(true); return m;
    }
    static Object progress() throws Exception {
        Constructor<?> c = progressType.getDeclaredConstructor(int.class); c.setAccessible(true); return c.newInstance(1);
    }
    static void check(boolean ok) { if (!ok) throw new AssertionError(); }
    public static void main(String[] args) throws Exception {
        probe = Class.forName("org.a9.r20.ResidualProbe");
        progressType = Class.forName("org.a9.r20.ResidualProbe$GnssProgress");
        Object progress = progress();
        method(progressType,"identity").invoke(progress);
        method(progressType,"foreground").invoke(progress);
        method(progressType,"satellites",android.location.GnssStatus.class).invoke(progress,
                new android.location.GnssStatus(12f, 31.25f, Float.NaN));
        method(progressType,"satellites",android.location.GnssStatus.class).invoke(progress,
                new android.location.GnssStatus());
        Method snapshot = method(progressType,"snapshot",JSONObject.class);
        JSONObject out = new JSONObject(); snapshot.invoke(progress,out);
        check(out.values.get("satellites_max").equals(3) && out.values.get("satellites").equals(0));
        check(out.values.get("cn0_max_dbhz").equals(31.25) && out.values.get("ttff_ms").equals(-1L));
        check(!out.optBoolean("fix") && !out.has("accuracy_m"));
        AtomicBoolean terminal = new AtomicBoolean();
        Method emit = method(probe,"emitHardwareResult",JSONObject.class,AtomicBoolean.class);
        if (args[0].equals("deadline")) {
            method(probe,"gnssDeadline",progressType,AtomicBoolean.class).invoke(null,progress,terminal);
            // Simulates a registration/cleanup binder call which never returns.
            Thread.sleep(5000); throw new AssertionError("deadline did not terminate");
        }
        Method location = method(progressType,"location",android.location.Location.class);
        android.location.Location value = new android.location.Location();
        value.nanos = System.nanoTime(); check(!(Boolean)location.invoke(progress,value)); // Not yet requested.
        method(progressType,"requestStart").invoke(progress);
        value.nanos = 0; check(!(Boolean)location.invoke(progress,value));
        value.nanos = System.nanoTime(); value.mock = true; check(!(Boolean)location.invoke(progress,value));
        value.mock = false; check((Boolean)location.invoke(progress,value));
        check(!(Boolean)location.invoke(progress,value)); // First fresh fix only.
        snapshot.invoke(progress,out); check(out.optBoolean("fix") && out.has("accuracy_m"));
        Class<?> closeType = Class.forName("org.a9.r20.ResidualProbe$Close");
        Class<?> readyType = Class.forName("org.a9.r20.ResidualProbe$Ready");
        Method close = method(probe,"closeAndAwait",closeType,readyType,long.class);
        AtomicBoolean session = new AtomicBoolean(), device = new AtomicBoolean();
        Object sessionClose = Proxy.newProxyInstance(probe.getClassLoader(), new Class[]{closeType}, (p,m,a) -> {
            new Thread(() -> { android.os.SystemClock.sleep(40); if (!device.get()) session.set(true); }).start(); return null;
        });
        Object sessionReady = Proxy.newProxyInstance(probe.getClassLoader(), new Class[]{readyType}, (p,m,a) -> session.get());
        check((Boolean)close.invoke(null,sessionClose,sessionReady,500L));
        Object deviceClose = Proxy.newProxyInstance(probe.getClassLoader(), new Class[]{closeType}, (p,m,a) -> {
            check(session.get()); device.set(true); return null;
        });
        Object deviceReady = Proxy.newProxyInstance(probe.getClassLoader(), new Class[]{readyType}, (p,m,a) -> device.get());
        check((Boolean)close.invoke(null,deviceClose,deviceReady,100L));
        // A missing callback or close exception remains a failure.
        session.set(false);
        Object noCallback = Proxy.newProxyInstance(probe.getClassLoader(), new Class[]{closeType}, (p,m,a) -> null);
        check(!(Boolean)close.invoke(null,noCallback,sessionReady,40L));
        Object throwsClose = Proxy.newProxyInstance(probe.getClassLoader(), new Class[]{closeType}, (p,m,a) -> { throw new IllegalStateException(); });
        check(!(Boolean)close.invoke(null,throwsClose,deviceReady,40L));
        check((Boolean)emit.invoke(null,out,terminal));
        check(!(Boolean)emit.invoke(null,out,terminal));
        Thread timer = (Thread)method(probe,"gnssDeadline",progressType,AtomicBoolean.class).invoke(null,progress,terminal);
        timer.join(1500); check(!timer.isAlive()); // Terminal emission already won.
        System.out.println("snapshot, fresh fix, ordered closes, missing callback, single terminal PASS");
    }
}''')
            subprocess.run([str(BUILD.JAVA/'bin/javac'), '--release', '8', '-g:source,lines',
                            '-classpath', str(BUILD.SDK), '-d', str(tmp), str(HERE/'ResidualProbe.java')],
                           check=True, capture_output=True, text=True, timeout=30)
            subprocess.run([str(BUILD.JAVA/'bin/javac'), '--release', '8', '-classpath', str(tmp)+os.pathsep+str(BUILD.SDK),
                            '-d', str(tmp), *paths, str(harness)], check=True, capture_output=True, text=True, timeout=30)
            argv = [str(BUILD.JAVA/'bin/java'), '-cp', str(tmp)+os.pathsep+str(BUILD.SDK), 'ProbeCallbacksTest']
            normal = subprocess.run(argv+['normal'], capture_output=True, text=True, timeout=5)
            self.assertEqual(normal.returncode, 0, normal.stderr)
            self.assertEqual(normal.stdout.count('R23_RESULT '), 1)
            self.assertIn('single terminal PASS', normal.stdout)
            deadline = subprocess.run(argv+['deadline'], capture_output=True, text=True, timeout=5)
            self.assertEqual(deadline.returncode, 1, deadline.stderr)
            lines = [x.removeprefix('R23_RESULT ') for x in deadline.stdout.splitlines() if x.startswith('R23_RESULT ')]
            self.assertEqual(len(lines), 1, deadline.stdout+deadline.stderr)
            result = json.loads(lines[0])
            self.assertFalse(result['fix'])
            self.assertFalse(result['closed'])
            self.assertFalse(result['ok'])
            self.assertTrue(result['deadline'])
            self.assertLess(result['elapsed_ms'], 1000)
            self.assertEqual(result['cn0_max_dbhz'], 31.25)
            self.assertEqual(result['satellites_max'], 3)
        source = (HERE/'ResidualProbe.java').read_text()
        cleanup = source[source.index('            // Session close drains'):source.index('            boolean readerClosed')]
        self.assertLess(cleanup.index('boolean sessionClean'), cleanup.index('boolean deviceClean'))

    def test_r24_java_identity(self):
        # Compile the actual helper and probe against the SDK. A tiny Os stub
        # exercises ordering/failure without changing any host process identity.
        if not (BUILD.JAVA / 'bin/javac').is_file() or not BUILD.SDK.is_file():
            self.skipTest('probe preparation JDK/SDK unavailable')
        source = (HERE/'ResidualProbe.java').read_text()
        main = source[source.index('    private static void hardwareMain'):source.index('    public static void main')]
        self.assertLess(main.index('systemIdentity();'), main.index('systemContext();'))
        with tempfile.TemporaryDirectory(prefix='r24-identity-') as tmp:
            tmp = Path(tmp)
            stub = tmp/'android/system/Os.java'
            stub.parent.mkdir(parents=True)
            stub.write_text('''
package android.system;
public class Os {
    public static int uid, gid;
    public static boolean fail, ignore;
    public static String calls = "";
    public static int getuid() { return uid; }
    public static int geteuid() { return uid; }
    public static int getgid() { return gid; }
    public static int getegid() { return gid; }
    public static void setgid(int value) { calls += "gid;"; if (!ignore) gid = value; }
    public static void setuid(int value) {
        calls += "uid;";
        if (fail) throw new SecurityException("setuid refused");
        if (!ignore) uid = value;
    }
}
''')
            harness = tmp/'ProbeIdentityTest.java'
            harness.write_text('''
import java.lang.reflect.*;
import android.system.Os;
public class ProbeIdentityTest {
    public static void main(String[] args) throws Exception {
        Method identity = Class.forName("org.a9.r20.ResidualProbe").getDeclaredMethod("systemIdentity");
        identity.setAccessible(true);
        for (int scenario = 0; scenario < 5; scenario++) {
            Os.uid = scenario == 1 ? 1000 : scenario == 2 ? 2000 : 0;
            Os.gid = scenario == 1 ? 1000 : 0;
            Os.calls = ""; Os.fail = scenario == 3; Os.ignore = scenario == 4;
            boolean passed = false;
            try { identity.invoke(null); passed = true; }
            catch (InvocationTargetException error) {
                if (!(error.getCause() instanceof IllegalStateException)
                        && !(error.getCause() instanceof SecurityException)) throw error;
            }
            if (passed != (scenario < 2)) throw new AssertionError("scenario " + scenario);
            if (!Os.calls.equals(scenario == 1 || scenario == 2 ? "" : "gid;uid;"))
                throw new AssertionError("setgid must precede setuid: " + Os.calls);
            if (passed && (Os.uid != 1000 || Os.gid != 1000)) throw new AssertionError("identity");
        }
        System.out.println("root drop, existing system, nonroot, refused and ineffective drop PASS");
    }
}
''')
            subprocess.run([str(BUILD.JAVA/'bin/javac'), '--release', '8', '-g:source,lines',
                            '-classpath', str(BUILD.SDK), '-d', str(tmp), str(HERE/'ResidualProbe.java')],
                           check=True, capture_output=True, text=True, timeout=30)
            subprocess.run([str(BUILD.JAVA/'bin/javac'), '--release', '8', '-classpath', str(tmp),
                            '-d', str(tmp), str(stub), str(harness)],
                           check=True, capture_output=True, text=True, timeout=30)
            result = subprocess.run([str(BUILD.JAVA/'bin/java'), '-cp', str(tmp)+os.pathsep+str(BUILD.SDK),
                                     'ProbeIdentityTest'], check=True, capture_output=True, text=True, timeout=15)
            self.assertIn('ineffective drop PASS', result.stdout)

    def test_r23_camera(self):
        for scenario, expected in (('ok', 0), ('r23_no_af', 1), ('r23_open', 1), ('r23_active', 0)):
            rc, summary, after, _ = self.case(scenario, 'torch_af,reader_keys')
            self.assertEqual(rc, expected, summary)
            if scenario == 'r23_active':
                self.assertIn('torch_af\tBLOCKED', summary)
                self.assertFalse(after['probe_modes'])
            else:
                self.assertIn('torch_af\t' + ('PASS' if not expected else 'FAIL'), summary)
                self.assertTrue(after['cancelled'])
            commands = '\n'.join(' '.join(c) for c in after['commands'])
            self.assertNotIn('am force-stop', commands)
            self.assertIn('reader_keys\tBLOCKED', summary)

    def test_r23_signal(self):
        rc, summary, after, _ = self.case('r23_term', 'gnss_fix,torch_af')
        self.assertEqual(rc, 1, summary)
        self.assertIn('interrupted or exceeded timeout', summary)
        self.assertIn('torch_af\tPASS', summary)
        self.assertEqual(after['probe_modes'], ['gnss', 'camera'])
        self.assertTrue(after['cancelled'])
        # A host deadline must cancel the exact remote probe and reap adb.
        with tempfile.TemporaryDirectory() as tmp:
            r = M.Residual('gnss_fix', tmp)
            proc = unittest.mock.Mock()
            proc.communicate.side_effect = [subprocess.TimeoutExpired('fake adb', 2), (b'', b'')]
            with patch.dict(M.os.environ, A9_SERIAL='test-device'), patch.object(M.subprocess, 'Popen', return_value=proc), patch.object(r, 'stop_hardware') as stop, patch.object(M.signal, 'signal'):
                with self.assertRaises(M.Miss):
                    r.hardware_launch('fixed fake command', 2)
                stop.assert_called_once()
                self.assertEqual(proc.communicate.call_count, 2)
        # Run the actual generated cancellation shell against synthetic proc
        # files: a positively extant unreadable record must not imply cleanup.
        with tempfile.TemporaryDirectory() as tmp:
            r = M.Residual('gnss_fix', tmp)
            r.remote, r.hardware_mode = tmp, 'gnss'
            (Path(tmp)/'owner.pid').write_text('99999999')
            with patch.object(r, 'r') as transport:
                r.stop_hardware()
            command = transport.call_args[0][0].replace('/proc/', tmp + '/proc/')
            entry = Path(tmp)/'proc/99999999'
            entry.mkdir(parents=True)
            (entry/'cmdline').mkdir()  # tr read fails, even for a root test host.
            fail = subprocess.run(['bash', '-c', command], capture_output=True, timeout=5)
            self.assertNotEqual(fail.returncode, 0)
            (entry/'cmdline').rmdir()
            (entry/'cmdline').write_bytes(b'unrelated process\0')
            stale = subprocess.run(['bash', '-c', command], capture_output=True, timeout=5)
            self.assertEqual(stale.returncode, 0)
            (entry/'cmdline').unlink(); entry.rmdir()
            gone = subprocess.run(['bash', '-c', command], capture_output=True, timeout=5)
            self.assertEqual(gone.returncode, 0)

    def test_reader_power_current_locks_only(self):
        reader = M.Residual.__new__(M.Residual)
        reader.remote = None
        reader.note = lambda text: None
        history = ('\nNotifier:\n  Partial Wakelock Log:\n  Wake Lock Log\n'
                   '    ACQ EinkReaderKeyHandler\n    REL EinkReaderKeyHandler\n')
        for current, held in (("", False),
                              ("  PARTIAL_WAKE_LOCK 'another'\n", False),
                              ("  PARTIAL_WAKE_LOCK 'EinkReaderKeyHandler'\n", True)):
            with self.subTest(current=current):
                raw = ('mWakefulness=Dozing\nWake Locks: size=' + str(int(bool(current)))
                       + '\n' + current + '\nSuspend Blockers: size=0\n' + history)
                reader.r = lambda *args, **kwargs: raw
                self.assertEqual(reader.reader_power(), ('Dozing', held))
        reader.r = lambda *args, **kwargs: 'mWakefulness=Dozing\n' + history
        with self.assertRaisesRegex(M.Miss, 'current wake lock list unavailable'):
            reader.reader_power()

    def test_r26_reader_success(self):
        for scenario in ('r26_null', 'r26_zero'):
            rc, summary, after, miss = self.case(scenario, 'reader_keys')
            self.assertEqual(rc, 0, summary)
            self.assertIn('E10 page=1 reader=1 holds=0', summary)
            self.assertIn('screen-on page=0: normal VOLUME_DOWN', summary)
            self.assertEqual(after['raw_stages'], [['1', '0', False], ['0', '0', False], ['1', '1', True]])
            self.assertFalse(after['reader_installed'])
            self.assertEqual(after['power'], 'Awake')
            self.assertTrue(after['reader_history'])
            text = self.section_text['reader_keys']
            self.assertIn(M.READER_TITLE, text)
            self.assertIn('helper_wakelock=false center_leds=0,0', text)
            self.assertIn('reader_resleep_verdict=PASS', text)
            self.assertRegex(text, r'reader_poll t_ms=\d+ wakefulness=Dozing held=false')
            self.assertIn('power_eink_reader="EinkReader: diagnostic session state', text)
            self.assertIn('reader_logcat_tail=', text)
            self.assertIn('fixture_focus_events=', text)
            self.assertIn('session finished for <device>', text)
            commands = '\n'.join(' '.join(c) for c in after['commands'])
            for forbidden in ('event5', '1 115', 'KEYCODE_VOLUME', 'dismiss-keyguard'):
                self.assertNotIn(forbidden, commands)
            # An absent option is deleted; a saved explicit zero is put back.
            action = 'delete' if scenario == 'r26_null' else 'put'
            for ns, key in M.READER_SETTINGS:
                self.assertIn(f'settings --user 0 {action} {ns} {key}', commands)

    def test_r26_reader_prerequisites(self):
        for scenario in ('r26_missing_title', 'r26_bad_bundle', 'r26_existing',
                         'r26_locked', 'r26_unfocused', 'r26_install_fail'):
            rc, summary, after, _ = self.case(scenario, 'reader_keys')
            self.assertEqual(rc, int(scenario != 'r26_missing_title'), summary)
            self.assertFalse(after.get('raw_stages'), summary)
            if scenario != 'r26_existing':
                self.assertFalse(after.get('reader_installed', False), summary)
            commands = '\n'.join(' '.join(c) for c in after['commands'])
            self.assertNotIn('dismiss-keyguard', commands)
        rc, summary, after, _ = self.case(sections='reader_keys')
        self.assertEqual(rc, 0, summary)
        self.assertIn('reader_keys\tBLOCKED', summary)
        commands = '\n'.join(' '.join(c) for c in after['commands'])
        for forbidden in ('sendevent', 'put secure eink_reader_keys', 'KEYCODE_SLEEP'):
            self.assertNotIn(forbidden, commands)

    def test_r26_reader_evidence_and_cleanup(self):
        for scenario in ('r26_missing_up', 'r26_wrong_key', 'r26_stale', 'r26_canceled',
                         'r26_no_sleep', 'r26_lock', 'r26_led', 'r26_transport', 'r26_term'):
            rc, summary, after, _ = self.case(scenario, 'reader_keys')
            self.assertEqual(rc, 1, summary)
            self.assertIn('reader_keys\tFAIL', summary)
            self.assertNotIn('reader_keys\tPASS\tE10 page=', summary)
            self.assertFalse(after['reader_installed'])
            self.assertFalse(after.get('reader_down', False))
            self.assertEqual(after['power'], 'Awake')
            if scenario in ('r26_transport', 'r26_term'):
                self.assertTrue(after['reader_release'])
            if scenario in ('r26_no_sleep', 'r26_lock'):
                text = self.section_text['reader_keys']
                polls = re.findall(r'reader_poll t_ms=(\d+) wakefulness=(\w+) held=(\w+)', text)
                self.assertEqual(polls[-1][0], '15000', text)
                self.assertIn('reader_resleep_verdict=FAIL t_ms=5000 deadline_ms=5000', text)
                expected = ('Awake', 'false') if scenario == 'r26_no_sleep' else ('Dozing', 'true')
                self.assertTrue(all(p[1:] == expected for p in polls), text)
                self.assertEqual(text.count('fixture_key_events='), 3, text)
                self.assertIn('reader_logcat_tail=', text)
                if scenario == 'r26_lock':
                    self.assertIn("PARTIAL_WAKE_LOCK 'EinkReaderKeyHandler'", text)

    def test_r27_reader_late_resleep(self):
        rc, summary, after, _ = self.case('r26_late_sleep', 'reader_keys')
        self.assertEqual(rc, 1, summary)
        self.assertIn('E10 bounded resleep/helper lock release failed', summary)
        self.assertNotIn('reader_keys\tPASS\tE10 page=', summary)
        text = self.section_text['reader_keys']
        self.assertIn('reader_poll t_ms=5000 wakefulness=Awake held=false', text)
        self.assertIn('reader_poll t_ms=6000 wakefulness=Dozing held=false', text)
        self.assertIn('reader_poll t_ms=15000 wakefulness=Dozing held=false', text)
        self.assertEqual(text.count('reader_resleep_verdict=FAIL'), 1)
        self.assertNotIn('reader_resleep_verdict=PASS', text)
        self.assertEqual(text.count('fixture_key_events='), 3)
        commands = [c[1] for c in after['commands'] if c[0] == 'shell']
        log_index = next(i for i, c in enumerate(commands) if c.startswith('logcat -d -s'))
        wake_index = next(i for i, c in enumerate(commands) if c == 'input keyevent KEYCODE_WAKEUP')
        self.assertLess(log_index, wake_index)  # Observe before cleanup wakes the phone.
        self.assertEqual(commands.count('input keyevent KEYCODE_SLEEP'), 1)
        self.assertEqual(after['power'], 'Awake')
        self.assertFalse(after['reader_installed'])

    def test_r26_raw_shell_release(self):
        # Execute the actual one-shell trap path locally with a fake sendevent;
        # prove balanced scan114 and SYN even after a command failure.
        with tempfile.TemporaryDirectory(prefix='r26-shell-') as td:
            tmp = Path(td)
            sender = tmp/'sendevent'
            sender.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$EVENT_LOG"\n'
                              'if [ "$4" = 1 ] && [ "$FAIL_DOWN" = 1 ]; then exit 1; fi\n')
            sender.chmod(0o700)
            env = dict(os.environ, PATH=td+':'+os.environ['PATH'], EVENT_LOG=str(tmp/'events'))
            for fail in ('0', '1'):
                log = tmp/'events'
                log.write_text('')
                result = subprocess.run(['bash', '-c', M.READER_PRESS], env=dict(env, FAIL_DOWN=fail),
                                        capture_output=True, timeout=5)
                lines = log.read_text().splitlines()
                self.assertEqual(result.returncode, int(fail))
                self.assertEqual(lines[-2:], ['/dev/input/event1 1 114 0', '/dev/input/event1 0 0 0'])
                self.assertEqual(lines.count('/dev/input/event1 1 114 1'), 1)

    def test_r26_fixture_build(self):
        # Actual Android SDK javac/D8/resource link/signature verification.
        # No emulator, device, playback, encoder or permission grant.
        with tempfile.TemporaryDirectory(prefix='r26-apk-') as td:
            out = Path(td)/'bundle'
            subprocess.run([sys.executable, str(HERE/'build_reader_fixture.py'), '--out', str(out)],
                           check=True, capture_output=True, timeout=90)
            manifest = json.loads((out/'manifest.json').read_text())
            self.assertEqual(manifest['files']['reader-fixture.apk'], M.digest(out/'reader-fixture.apk'))
            for name, expected in manifest['sources'].items():
                self.assertEqual(M.digest(HERE/'reader_fixture'/name), expected)
            with __import__('zipfile').ZipFile(out/'reader-fixture.apk') as apk:
                self.assertIn('classes.dex', apk.namelist())
            source = (HERE/'reader_fixture/KeyCapture.java').read_text()
            self.assertIn('adjustVolume(AudioManager.ADJUST_LOWER, 0)', source)
            self.assertNotIn('ADJUST_RAISE', source)
            self.assertNotIn('uses-permission', (HERE/'reader_fixture/AndroidManifest.xml').read_text())

    def test_r23_source_contract(self):
        source = (HERE/'ResidualProbe.java').read_text()
        hardware = source[source.index('    private static android.content.Context systemContext'):source.index('    public static void main')]
        self.assertIn('seconds <= 900', hardware)
        self.assertIn('getElapsedRealtimeNanos() < startNanos', source)
        self.assertIn('value.isMock()', source)
        self.assertIn('removeUpdates(listener)', hardware)
        self.assertIn('unregisterGnssStatusCallback(status)', hardware)
        self.assertIn('TEMPLATE_PREVIEW', hardware)
        self.assertIn('setTorchMode(id, false)', hardware)
        self.assertIn('onClosed(', hardware)
        self.assertNotIn('TEMPLATE_STILL', hardware)
        self.assertNotIn('TEMPLATE_RECORD', hardware)
        self.assertNotIn('getLatitude(', hardware)
        self.assertNotIn('getLongitude(', hardware)
        self.assertNotIn('MediaRecorder', hardware)

    def test_dynamic(self):
        r = M.Residual('dynamic_refresh', '.')
        with patch.object(r, 'r', return_value='') as transport, patch.object(M.time, 'sleep'):
            r.start('com.android.settings/.Settings$DisplaySettingsActivity')
            command = transport.call_args[0][0]
            parsed = subprocess.check_output(['bash', '-c', 'am() { printf \"%s\\n\" \"$@\"; }; ' + command], text=True)
            self.assertIn('com.android.settings/.Settings$DisplaySettingsActivity', parsed)
        for scenario, expected in (('ok', 0), ('power_cycle', 0), ('absent', 0), ('no_fast', 1), ('no_clear', 1)):
            rc, summary, after, miss = self.case(scenario, 'dynamic_refresh')
            self.assertEqual(rc, expected, summary)
            self.assertIn('dynamic_refresh\t' + ('BLOCKED' if scenario == 'absent' else 'PASS' if expected == 0 else 'FAIL'), summary)
            if scenario == 'power_cycle':
                self.assertIn('power_session_scroll=8->9', self.section_text['dynamic_refresh'])
                self.assertIn('power_session_activity=9->10; new_clear_done=1', self.section_text['dynamic_refresh'])
                self.assertIn('scroll_sample_count=3; span_ms=6000', self.section_text['dynamic_refresh'])
                self.assertIn('12.40 513', self.section_text['dynamic_refresh'])
            if scenario == 'no_fast':
                self.assertIn('real scroll sequence produced no sampled fast mode', summary)
            if scenario == 'no_clear':
                self.assertIn('E06 activity produced no completed clear', summary)
            if scenario == 'absent':
                self.assertFalse(any('settings --user 0 put' in ' '.join(c) for c in after['commands']))

    def test_dedupe(self):
        for scenario, status in (('ok', 'PASS'), ('observer_absent', 'BLOCKED'),
                                 ('duplicate_publish', 'FAIL'), ('no_skips', 'FAIL'), ('publisher_restart', 'FAIL')):
            with self.subTest(scenario=scenario):
                rc, summary, after, miss = self.case(scenario, 'frontlight_dedupe')
                self.assertEqual(rc, int(status == 'FAIL'), summary)
                self.assertIn('frontlight_dedupe\t' + status, summary)
                if scenario == 'observer_absent':
                    self.assertFalse(any('settings --user 0 put' in ' '.join(c) for c in after['commands']))
                elif scenario == 'ok':
                    evidence = self.section_text['frontlight_dedupe']
                    self.assertIn('warm_skips=', evidence)
                    self.assertIn('not downstream sysfs/HW proof', summary)
                    self.assertEqual(after['light'], [0, 700])

    def test_media(self):
        for scenario, expected in (('ok', 0), ('bad_hash', 1), ('no_session', 1), ('no_eos', 1), ('no_frames', 1), ('open_codec', 1), ('bundle_mismatch', 1)):
            rc, summary, after, miss = self.case(scenario, 'clearkey_decrypt,decode_frames')
            self.assertEqual(rc, expected, summary)
            if scenario in ('bad_hash', 'no_session'):
                self.assertIn('clearkey_decrypt\tFAIL', summary)
                self.assertIn('decode_frames\tPASS', summary)
            if scenario == 'ok':
                self.assertEqual(after['probe_modes'], ['decrypt', 'decode'])
                self.assertIn('host; session closed', summary)

    def test_signal_and_all_sections(self):
        rc, summary, after, miss = self.case()
        self.assertEqual(rc, 0, summary)
        for name in ('workspace', 'dynamic_refresh', 'clearkey_decrypt', 'decode_frames'):
            self.assertIn(name + '\tPASS', summary)
        rc, summary, after, miss = self.case('term', 'workspace,decode_frames')
        self.assertEqual(rc, 1, summary)
        # Python handles this injected child signal, restores, then parent runs
        # the independent next section (a parent signal stops new sections).
        self.assertIn('section interrupted', summary)
        self.assertIn('decode_frames\tPASS', summary)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == 'fake-adb':
        return fake_adb(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == 'sleep':
        return 0
    if len(sys.argv) > 1 and sys.argv[1] == 'python':
        if Path(sys.argv[2]).name == 'accept_residuals.py':
            sys.argv = sys.argv[2:]
            if json.loads(Path(os.environ['FAKE_STATE']).read_text())['scenario'].startswith('r26_'):
                # Advance only the reader's observer clock; executable fake adb
                # still exercises the full runner, evidence and restore path.
                clock = [0.0]
                def advance(seconds):
                    clock[0] += seconds
                # Do not patch Python's shared time module: subprocess uses its
                # sleep while reaping children, which must not advance this clock.
                with patch.object(M, 'time', SimpleNamespace(sleep=advance, monotonic=lambda: clock[0])):
                    return M.main()
            with patch.object(M.time, 'sleep', lambda seconds: None):
                return M.main()
        os.execv(sys.executable, [sys.executable, *sys.argv[2:]])
    unittest.main()


if __name__ == '__main__':
    sys.exit(main())
