#!/usr/bin/env python3
"""Render the explicitly requested retaining dogfood variant; test images unchanged."""
import re
import struct


def replace(text, before, after, count=1):
    if text.count(before) != count:
        raise ValueError('retaining renderer input changed: '+before[:90])
    return text.replace(before, after)


def commandline(raw):
    if raw[:8] != b'ANDROID!' or struct.unpack_from('<I', raw, 40)[0] != 2:
        raise ValueError('Android v2 boot required')
    tokens = (raw[64:576].split(b'\0')[0]+b' '+raw[608:1632].split(b'\0')[0]).decode().split()
    drop = ('a9_deadline=', 'a9_deadline_selftest=', 'qcom_pon.beacon=',
            'a9ml.deadman=', 'a9ml.hold=', 'a9ml.maxstay=', 'androidboot.init_fatal_reboot_target=')
    tokens = ['a9_deadline=0', 'qcom_pon.beacon=0', 'androidboot.init_fatal_reboot_target=normal']+[
        t for t in tokens if not t.startswith(drop)]
    primary = []
    while tokens and len(' '.join(primary+[tokens[0]])) < 511:
        primary.append(tokens.pop(0))
    # Preserve a delimiter between the header's primary and overflow fields.
    one = (' '.join(primary)+' ').encode(); two = ' '.join(tokens).encode()
    if len(two) >= 1024 or b'enforcing=1' not in one.split():
        raise ValueError('retaining command line cannot fit enforcing in primary')
    result = bytearray(raw)
    result[64:576] = one.ljust(512, b'\0')
    result[608:1632] = two.ljust(1024, b'\0')
    assert result[:64] == raw[:64] and result[1632:] == raw[1632:]
    return bytes(result)


def init_rc(text):
    """Keep adb/key-copy/PHH debug setup and functional mount/logger services."""
    result = []
    drop_services = {'a9ml_deadman', 'a9ml_rootsh', 'phh-remotectl'}
    for block in re.split(r'(?=^(?:service|on|import)\s)', text, flags=re.M):
        lines = block.splitlines(True)
        if not lines:
            continue
        head = lines[0].strip()
        if head.startswith('service ') and head.split()[1] in drop_services:
            continue
        if head.startswith('on ') and any(t in head for t in (
                'vendor.a9ml.rootsh=', 'persist.sys.phh.remote=', 'persist.sys.phh.debuggable=')):
            continue
        kept = []
        for line in lines:
            cmd = line.strip()
            if cmd.startswith('#'):
                continue
            if any(t in cmd for t in ('a9ml_test_awake', 'stay_on_while_plugged_in',
                    '/acm.gs9', '/ncm.gs8', '/sys/module/qcom_pon/parameters/beacon',
                    '/sys/module/a9_boot_deadline/parameters/boot_completed',
                    'a9ml_deadman', 'dead-man started', 'beacon re-asserted')):
                continue
            if re.match(r'(?:start|stop) (?:a9ml_rootsh|phh-remotectl)$', cmd):
                continue
            kept.append(line)
        if head.startswith('on ') and not any(l.strip() for l in kept[1:]):
            continue
        result.extend(kept)
    return ''.join(result)


def wifi_boot_rc(text):
    # The daily owner starts after the real-data/APEX boot sequence. Firmware
    # preparation remains in post-fs-data for display/BT and is idempotently
    # repeated here before the owner; no harness property or credentials.
    preparation = text.split('on post-fs-data && property:ro.a9ml.wifi=1\n', 1)[1].split('\non ', 1)[0]
    preparation = '\n'.join(l for l in preparation.splitlines() if not l.lstrip().startswith('#')).rstrip()+'\n'
    text = replace(text,
        'on post-fs-data && property:ro.a9ml.wifi=1 && property:ro.a9ml.wifi.session=1\n'
        '    setprop vendor.a9ml.wifi.session.state armed\n'
        '    start a9ml_wifi_session\n',
        'on boot && property:ro.vendor.a9ml.retain=1 && property:vendor.a9.data.ready=1\n'
        + preparation +
        '    setprop vendor.a9ml.wifi.session.state armed\n'
        '    start a9ml_wifi_session\n')
    return text


def wifi_android_rc(text):
    # Android requests ISupplicant when needed; Wi-Fi disabled at boot is valid.
    return replace(text, '    start wpa_supplicant\n', '')


def wifi_android_starter(text):
    # A lazy HAL request can precede root coordinator admission. Wait without
    # opening the gate ourselves; faults still close it, and startup is bounded.
    return replace(text,
        '[ "$(/system/bin/getprop vendor.a9ml.wifi.android.ready)" = 1 ] || exit 1',
        '''waited=0
while [ "$(/system/bin/getprop vendor.a9ml.wifi.android.ready)" != 1 ]; do
    if [ "$waited" -ge 300 ]; then
        /system/bin/log -p e -t a9wifi-android "radio-not-ready role=$1" || :
        exit 1
    fi
    /system/bin/sleep 1
    waited=$((waited + 1))
done''')


def wifi_starter(text):
    text = replace(text,
        '[ "$seconds" -ge 600 ] && [ "$seconds" -le 14400 ] || fail \'session length out of range\'',
        '[ "$seconds" = 0 ] || fail \'retaining image requires seconds=0\'')
    return '# Retaining dogfood: seconds=0, no elapsed test lifetime/reset.\n'+text


def wifi_controller(text):
    """Remove elapsed trial lifetime/reset in the daily image's PRIVATE copy.

    Keep the original admission, RAM-only capabilities, native sandbox, firmware,
    identity/regulatory gates and fault monitor. Startup/stop operations remain
    bounded; no elapsed-time owner surrounds the serving session. Continuous
    traces use append mode, permitting bounded diagnostic truncation after the
    complete startup audit. This mode makes no complete post-run trace claim.
    """
    # The always-on HAL registers once the coordinator opens admission. The
    # framework may legitimately leave supplicant stopped while Wi-Fi is off.
    text = replace(text,
        'while [ "$(getprop init.svc.vendor.a9ml_wifi_hal)" != running ] || [ "$(getprop init.svc.wpa_supplicant)" != running ]; do',
        'while [ "$(getprop init.svc.vendor.a9ml_wifi_hal)" != running ]; do', count=2)
    text = replace(text, '[ "$session_seconds" -ge 600 ] && [ "$session_seconds" -le 14400 ]',
                   '[ "$session_seconds" = 0 ]')
    text = replace(text, '[ "$TOTAL" -ge 240 ] && [ "$TOTAL" -le 14400 ]', '[ "$TOTAL" = 0 ]')
    # active_end is now a startup-operation budget, never a serving lifetime.
    text = replace(text, 'active_stop=$((guard_start + TOTAL - 5 - 20))',
                   'active_stop=$((guard_start + 300))')
    text = replace(text, 'active_evidence=$((guard_start + TOTAL + 30 - 5 - 35))',
                   'active_evidence=$((guard_start + 300))')
    start = text.index('    --guardian)\n'); end = text.index('    --guardian-stop)\n', start)
    text = text[:start]+'''    --guardian)
        echo ready > "$D/guardian-ready"
        while [ ! -e "$D/complete" ]; do sleep 2; done
        ;;
'''+text[end:]
    text = replace(text,
        '            [ "$(cut -d. -f1 /proc/uptime)" -lt "$end" ] || why=total-trial-240s-deadline\n', '')
    text = replace(text, '        end=$((guard_origin + TOTAL))\n', '')
    text = replace(text, 'serving: Android Wi-Fi stack released; monitors and deadlines unchanged.',
                   'serving: Android Wi-Fi stack released; fault monitors active, no trial lifetime/reset timer.')
    text = replace(text,
        '        end=$(active_end) || die \'active deadline unavailable\'\n        bounded_until "$end" --session-body || die \'bounded session failed; stop required\'',
        '        /system/bin/sh "$SELF" --session-body || die \'retaining session failed; stop required\'')
    text = replace(text, '        session_stop_at=$(active_end) || die \'active deadline unavailable\'\n', '')
    text = replace(text,
        '            [ "$clock_value" -lt "$((session_stop_at - 16))" ] || { echo session-length > "$D/session-end"; break; }\n', '')
    # A startup/fault failure stops Wi-Fi, never requests a whole-phone test reset.
    reset = '''    timeout --foreground -s KILL 5 setprop sys.powerctl reboot,bootloader || :
    sleep 5 || :
    timeout --foreground -s KILL 5 /system/bin/reboot bootloader || :
'''
    text = replace(text, reset, '    setprop vendor.a9ml.wifi.android.ready 0 || :\n')
    text = text.replace('requesting bootloader reset', 'retaining Android; Wi-Fi failed')
    # Stop still has a fresh bounded operation budget; no historical session cap.
    text = replace(text, '            last_end=$((guard_start + TOTAL + 30 - 5))',
                   '            last_end=$stop_end')
    text = replace(text, '            last_offline=$((guard_start + TOTAL - 5))',
                   '            last_offline=$offline_end')
    text = replace(text, '"$TOOLS/strace" --kill-on-exit -f', '"$TOOLS/strace" -A --kill-on-exit -f')
    text = replace(text, '} 2>&1 | cat > "$D/$role.log"', '} 2>&1 | cat >> "$D/$role.log"')
    # Retain startup audit in kernel/logcat; continuous diagnostic files bounded.
    text = replace(text,
        '            set -- $(stat -f -c \'%f %S\' "$D")',
        '''            for role in $ROLES; do
                for file in "$D/$role.trace" "$D/$role.log"; do
                    bytes=$(stat -c %s "$file") || die 'diagnostic size unavailable'
                    if [ "$bytes" -gt 1048576 ]; then
                        ! grep -Eq 'A9_WIFI_FAULT|A9_WIFI_FATAL|A9_WIFI_DIAG_FAULT' "$file" || die 'companion reported fault'
                        : > "$file" || die 'diagnostic truncation failed'
                        echo 'A9_WIFI_RETAIN rolling diagnostics; full startup audit was completed' >> "$file"
                    fi
                done
            done
            set -- $(stat -f -c '%f %S' "$D")''')
    return text
