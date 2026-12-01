#!/usr/bin/env python3
"""Unplugged standby POC. Import is inert; only the existing B hook calls run.

The root logger never changes charging. Android queries/lease renewal run in
ordinary shell, detached alongside it. Both have the original owner's bound.
"""
import json
import math
import os
from pathlib import Path
import re
import secrets
import time

HERE = Path(__file__).resolve().parent
DURATION = 3600
REPLUG_AFTER = 65*60
RESERVE = DURATION+600+600
LOGGER_FAILURES = frozenset(('framework_slot', 'framework_lease_path',
    'framework_lease_touch', 'framework_ready', 'root_identity',
    'root_deadline', 'root_alarm', 'root_usb', 'root_suspend_contract', 'root_measure_arm', 'root_ready'))


def unplug_window():
    value = os.environ.get('A9_DRAIN_UNPLUG_WINDOW_S', '21000' if armed() else '600')
    if not re.fullmatch(r'[1-9][0-9]{0,4}', value) or int(value) > 21600:
        raise ValueError('unplug window must be 1..21600 seconds')
    return int(value)


def reserve():
    if armed(): return RESERVE  # Wait is clipped to the existing owner/cap, not added to it.
    return max(4500, DURATION+unplug_window()+600)


def armed():
    return os.environ.get('A9_DRAIN_ARM', '0') == '1'


def configured_mode():
    mode = os.environ.get('A9_DRAIN_MODE', os.environ.get('A9_SWEEP_DRAIN_MODE', 'unplugged'))
    if mode not in ('unplugged', 'charge_suspend', 'usb-input-suspend'):
        raise ValueError('drain mode')
    return mode


def parse(text):
    """Read a bounded numeric journal, never accept partial/USB-attached data."""
    if len(text.encode()) > 262144: raise ValueError('journal size')
    samples = []; sample = None; complete = False; failure = 0; skipped = 0
    for line in text.splitlines():
        parts = line.split()
        if parts[:1] == ['sample'] and len(parts) == 2:
            if sample is not None or len(samples) >= 64: raise ValueError('sample framing')
            if parts[1] != str(len(samples)): raise ValueError('sample order')
            sample = {}
        elif line == 'sample_end':
            if sample is None: raise ValueError('sample framing')
            samples.append(sample); sample = None
        elif parts[:1] == ['DRAIN_CLOCK'] and len(parts) == 4 and sample is not None:
            if 'boot_ns' in sample: raise ValueError('duplicate clock')
            sample.update(zip(('boot_ns', 'mono_ns', 'uncertainty_ns'), map(int, parts[1:])))
        elif len(parts) == 2 and re.fullmatch(r'[a-z_]+', parts[0]) and re.fullmatch(r'-?[0-9]{1,20}', parts[1]):
            key, value = parts[0], int(parts[1])
            if key == 'complete': complete = value == 1
            elif key == 'failure': failure = value
            elif key == 'not_run': skipped = value
            elif sample is not None:
                if key in sample: raise ValueError('duplicate field')
                sample[key] = value
            else: raise ValueError('unexpected field')
        else: raise ValueError('journal syntax')
    required = {'boot_ns', 'mono_ns', 'uncertainty_ns', 'capacity', 'charge_full_design',
                'charge_counter', 'counter_valid', 'usb_present', 'wifi', 'screen_off', 'seq'}
    if skipped and not failure:
        if skipped not in (1, 2, 3) or samples or sample is not None or complete:
            raise ValueError('skip framing')
        return dict(measured=0, not_run=skipped, samples=0)
    if sample is not None or not complete or failure or len(samples) < 2:
        reason = {1: 'unplug_timeout', 2: 'device_budget', 3: 'usb_reconnected',
                  4: 'framework_sample_timeout', 5: 'device_deadline_or_stop',
                  6: 'battery_margin', 7: 'qg_measurement', 8: 'qg_stop',
                  9: 'test_wakelock_release', 10: 'test_wakelock_restore',
                  11: 'screen_prepare'}.get(failure, 'incomplete_journal')
        return dict(measured=0, complete=int(complete), device_failure=failure,
                    samples=len(samples), failed_reason=reason)
    bad = []
    for index, d in enumerate(samples):
        if not required <= d.keys() or d['seq'] != index: raise ValueError('missing field')
        if not 0 <= d['capacity'] <= 100 or not 0 <= d['uncertainty_ns'] <= 10_000_000:
            raise ValueError('sample range')
        if d['counter_valid'] not in (0, 1): raise ValueError('counter validity')
        if (d['usb_present'] != 0 or d['wifi'] != 1 or d['screen_off'] != 1
                or d['capacity'] <= 35 or d.get('test_awake_held', 0) != 0):
            bad.append(index)
        if index and not 0 < d['boot_ns']-samples[index-1]['boot_ns'] <= 240*10**9:
            raise ValueError('sample interval')
    first, last = samples[0], samples[-1]
    elapsed = last['boot_ns']-first['boot_ns']; awake = last['mono_ns']-first['mono_ns']
    uncertainty = first['uncertainty_ns']+last['uncertainty_ns']
    if not DURATION*10**9 <= elapsed <= (DURATION+60)*10**9 or not 0 <= awake <= elapsed+uncertainty:
        raise ValueError('clock interval')
    result = dict(measured=0, complete=1, unplugged=1, samples=len(samples),
                  elapsed_ms=elapsed//10**6, awake_ms=awake//10**6,
                  suspend_ms=max(0, elapsed-awake)//10**6,
                  suspend_permille=max(0, elapsed-awake)*1000//elapsed,
                  start_capacity=first['capacity'], end_capacity=last['capacity'],
                  capacity_millipercent_per_hour=(first['capacity']-last['capacity'])*3600*1000*10**9//elapsed,
                  counter_available=int(all(d['counter_valid'] for d in samples)),
                  wakeup_samples_available=sum(d.get('wakeup_sources', 0) == 1 for d in samples),
                  test_awake_samples_available=sum('test_awake_held' in d for d in samples))
    for key in ('suspend_success', 'suspend_fail'):
        if first.get(key, -1) >= 0 and last.get(key, -1) >= first[key]:
            result[key+'_delta'] = last[key]-first[key]
    if bad:
        result.update(standby_conditions=0, first_bad_sample=bad[0],
                      invalid_screen_samples=sum(d['screen_off'] != 1 for d in samples),
                      invalid_wifi_samples=sum(d['wifi'] != 1 for d in samples),
                      test_awake_samples=sum(d.get('test_awake_held', 0) != 0 for d in samples))
        return result
    if not result['counter_available']: return result
    qg = [d.get('counter_qg', 0) for d in samples]
    if any(qg):
        if any(v != 1 for v in qg): raise ValueError('counter source changed')
        fields = {'counter_sample_ms', 'counter_elapsed_ms', 'counter_wakeups'}
        if any(not fields <= d.keys() or any(d[k] < 0 for k in fields) for d in samples):
            raise ValueError('missing QG coverage')
        for a, b in zip(samples, samples[1:]):
            span = b['counter_elapsed_ms']-a['counter_elapsed_ms']
            sampled = b['counter_sample_ms']-a['counter_sample_ms']
            wall = (b['boot_ns']-a['boot_ns'])//10**6
            if span <= 0 or b['counter_wakeups'] < a['counter_wakeups'] or abs(span-wall) > 1000:
                raise ValueError('QG counter reset or clock')
            if not 99*span <= sampled*100 <= 101*span:
                raise ValueError('QG coverage')
        span = last['counter_elapsed_ms']-first['counter_elapsed_ms']
        sampled = last['counter_sample_ms']-first['counter_sample_ms']
        result.update(counter_qg=1, counter_sample_ms=sampled, counter_elapsed_ms=span,
                      counter_coverage_permille=sampled*1000//span,
                      counter_wakeups=last['counter_wakeups']-first['counter_wakeups'])
    delta = first['charge_counter']-last['charge_counter']; design = first['charge_full_design']
    if (not 100000 <= design <= 20000000 or not 0 <= delta <= design
            or any(d['charge_full_design'] != design or abs(d['charge_counter']) > 2**31-1 for d in samples)
            or any(b['charge_counter'] > a['charge_counter'] for a,b in zip(samples, samples[1:]))):
        raise ValueError('charge counter reset or charging')
    result.update(measured=1, charge_delta_uah=delta,
                  average_current_ua=delta*3600*10**9//elapsed,
                  drain_millipercent_per_hour=delta*3600*100000*10**9//(elapsed*design))
    return result


def run(sweep, native, deadline, now=time.monotonic, sleep=time.sleep):
    result = dict(attempted=0, measured=0, unplugged=1, restored=0)
    remote = '/data/local/tmp/a9-drain-'+secrets.token_hex(8)
    created = False; prepared = False; phase = 1; reason = 'budget'
    def connected():
        rc, text = sweep.run([sweep.adb, 'get-state'], timeout=5)
        return rc == 0 and text.strip() == 'device'
    try:
        window = unplug_window()
        result['unplug_window_s'] = window
        budget = math.floor(deadline-now())
        if budget < reserve()-60:
            result['insufficient_time'] = 1
            raise ValueError('budget')
        # The kernel getter is true only after the one-way watchdog handoff.
        # USB removal cannot re-arm state 2. Never disable/write a watchdog.
        reason = 'boot_deadline_handoff'
        text = native.root('cat /proc/sys/kernel/random/boot_id\n'
                           'cat /sys/module/a9_boot_deadline/parameters/boot_completed\n'
                           'cut -d. -f1 /proc/uptime\n')
        boot, disarmed, uptime = text.strip().splitlines()
        if not re.fullmatch(r'[0-9a-f-]{36}', boot) or disarmed != '1' or not uptime.isdecimal():
            raise ValueError('boot deadline handoff')
        device_end = min(21600, int(uptime)+budget) if armed() else int(uptime)+budget
        if armed():
            # Bring collection inside both independent bounds; never invent
            # another lease after a long human wait.
            deadline = min(deadline, now()+device_end-int(uptime))
            result.update(armed=1, device_deadline_uptime_s=device_end)
        # Leave time to collect a never-unplugged result and stop the helpers
        # before the unchanged deadman bound can send B back to A.
        logger_end = device_end-120 if armed() else device_end
        reason = 'deadman_cap'
        if device_end > 21600: raise ValueError('existing deadman cap')
        native.context = dict(boot=boot)
        reason = 'ui_state'
        state = native.framework('settings get global stay_on_while_plugged_in\n'
                                 'dumpsys power | grep -q mWakefulness=Awake && echo 1 || echo 0\n').strip().splitlines()
        if len(state) != 2 or not re.fullmatch(r'(?:null|[0-9]{1,2})', state[0]) or state[1] not in ('0', '1'):
            raise ValueError('UI state')
        reason = 'clock_install'
        native.install_clock(sweep.assets, sweep)
        reason = 'logger_directory'
        native.framework('umask 077\nmkdir '+remote+'\n')
        created = True
        reason = 'logger_push'
        rc, _ = sweep.run([sweep.adb, 'push', HERE/'drain-unplugged.sh', remote+'/logger.sh'], timeout=15)
        if rc: raise RuntimeError('logger push')
        rc, _ = sweep.run([sweep.adb, 'push', HERE/'drain-suspend.sh', remote+'/suspend.sh'], timeout=15)
        if rc: raise RuntimeError('suspend helper push')
        prepared = True
        reason = 'screen_prepare'
        native.prepare_screen()
        phase = 2
        # shell cannot read vendor_file either. Discover the existing lease
        # contract in root, and pass only one of its two fixed paths to shell.
        reason = 'lease_path'
        stay = native.root("sed -n 's/^STAY=//p' /vendor/bin/a9ml-deadman.sh\n").strip()
        if stay not in ('/dev/a9-row29-hold/stay', '/data/local/tmp/a9-stay'):
            raise ValueError('lease path')
        # The enforcing policy permits this property write in a9ml_rootsh,
        # not shell. Keep framework queries and the FBE lease touch in shell.
        reason = 'lease_bound'
        native.root('setprop vendor.a9ml.maxstay '+str(device_end)+'\n'
                    '[ "$(getprop vendor.a9ml.maxstay)" = '+str(device_end)+' ]\n')
        def detached(role, ready):
            # Wait in the launching command until the new session is ready.
            # drain.command() reaps descendants still in its original group.
            return ('nohup setsid sh '+remote+'/logger.sh '+role+' '+remote+' '+str(logger_end)+' '+stay+' '+str(window)+' '+str(int(armed()))+
                    ' </dev/null >'+remote+'/'+role+'-launch.log 2>&1 &\n'
                    'for attempt in 1 2 3 4 5 6 7 8 9 10; do\n'
                    '  if [ -f '+remote+'/'+role+'-failed ]; then cat '+remote+'/'+role+'-failed; exit 0; fi\n'
                    '  [ ! -f '+remote+'/'+ready+' ] || { echo ready; exit 0; }\n'
                    '  sleep 1\ndone\necho startup_timeout\n')
        for role, ready, launch in (('framework', 'framework-ready', native.framework),
                                    ('root', 'armed', native.root)):
            reason = role+'_logger_start'
            response = launch(detached(role, ready)).strip()
            if response != 'ready':
                if response in LOGGER_FAILURES: reason = response
                raise RuntimeError('logger start')
        result.update(attempted=1, kernel_deadline_disarmed=1, device_lease_bounded=1)
        phase = 3
        reason = 'replug_deadline'
        print('A9_DRAIN_UNPLUG_NOW', flush=True)
        if armed():
            print(f'Armed: unplug whenever convenient within {window}s and the existing device deadline; reconnect after the hour whenever convenient before that deadline.', flush=True)
        else:
            print(f'Unplug USB within {window} seconds; wait for the replug prompt (65 minutes after disconnection).', flush=True)
        # Intentional absence is not stability loss. No snapshot/native/UI
        # command is sent while adb is absent; the on-device journal owns it.
        unplugged_at = None; replug_announced = False
        def announce_replug():
            nonlocal replug_announced
            if not replug_announced:
                print('A9_DRAIN_REPLUG_NOW', flush=True)
                print('Replug USB now for log collection and return to Android A.', flush=True)
                replug_announced = True
        while now() < deadline-30:
            online = connected()
            if not online and unplugged_at is None: unplugged_at = now()
            if unplugged_at is not None and now()-unplugged_at >= REPLUG_AFTER:
                announce_replug()
            if online:
                status = native.root('cat '+remote+'/status 2>/dev/null || true\n').strip()
                if status == 'done':
                    if unplugged_at is not None: announce_replug()
                    break
            sleep(10)
        else: raise TimeoutError('replug deadline')
        phase = 4
        reason = 'journal_pull'
        path = sweep.out/'drain-unplugged.log'
        rc, _ = sweep.run([sweep.adb, 'pull', remote+'/samples.log', path], timeout=15)
        if rc: raise RuntimeError('journal pull')
        path.chmod(0o600)
        reason = 'journal_validation'
        result.update(parse(path.read_text()))
        # The sparse wakeup tables stay private; they contain no app payloads.
        for index in range(min(result.get('samples', 0), 64)):
            local = sweep.out/('drain-wakeup-'+str(index)+'.txt')
            rc, _ = sweep.run([sweep.adb, 'pull', remote+'/wakeup-'+str(index)+'.txt', local], timeout=10)
            if rc == 0: local.chmod(0o600)
        if result.get('measured'):
            print('A9_DRAIN_RESULT average_ma=%.3f percent_per_hour=%.3f suspend_permille=%d' %
                  (result['average_current_ua']/1000, result['drain_millipercent_per_hour']/1000,
                   result['suspend_permille']), flush=True)
    except InterruptedError:
        result['interrupted'] = 1
        raise
    except Exception:
        # Never export arbitrary exception text: transport errors can contain
        # identifiers. These operation/receipt names are fixed source strings.
        result.update(measured=0, stage_failed=1, failed_phase=phase, failed_reason=reason)
    finally:
        # No charger/USB control was changed. End local lease requests and
        # restore only the UI setting when transport is back. Logs stay on /data.
        try:
            if created and connected():
                native.root('touch '+remote+'/stop\n')
            if prepared:
                setting = ('settings delete global stay_on_while_plugged_in' if state[0] == 'null'
                           else 'settings put global stay_on_while_plugged_in '+state[0])
                native.framework(setting+'\ninput keyevent '+('KEYCODE_WAKEUP' if state[1] == '1' else 'KEYCODE_SLEEP')+'\n')
            result['restored'] = int(result.get('device_failure') != 10)
        except Exception: result['restored'] = 0
        path = sweep.out/'drain-result.json'
        with open(path, 'w', opener=lambda p, f: os.open(p, f, 0o600)) as stream:
            json.dump(result, stream, sort_keys=True); stream.write('\n')
        path.chmod(0o600)
    return result, result['restored'] == 1
