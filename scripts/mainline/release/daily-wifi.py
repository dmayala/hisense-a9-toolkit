#!/usr/bin/env python3
"""Daily Wi-Fi lifecycle over the unchanged RAM-only radio confinement code."""
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent


def replace(text, old, new, count=1):
    if text.count(old) != count:
        raise ValueError('daily Wi-Fi input changed: '+old[:90])
    return text.replace(old, new)


def stage(text, name, body):
    pattern = r'(?ms)^    '+re.escape(name)+r'\)\n.*?(?=^    (?:[a-zA-Z*-]|--))'
    text, count = re.subn(pattern, lambda _: '    '+name+')\n'+body+'        ;;\n', text, count=1)
    if count != 1:
        raise ValueError('daily Wi-Fi stage absent: '+name)
    return text


def wlan_readiness(text):
    # DIAG logging is not a WLAN dependency. The first dev10 generation had
    # already initialized ath10k when this trial-only handshake gate stopped
    # MPSS. Use the existing WLAN readiness path for the daily owner, retaining
    # its live/fault-free DIAG, MPSS, PD64/WLFW69 and monitor requirements.
    text = replace(text, '[ -e "$D/observe-wlan-mode" ] && [ ! -e "$D/diag-router.exit" ] &&',
                   '[ -e "$D/daily-mode" ] && [ ! -e "$D/diag-router.exit" ] &&')
    text = replace(text, 'diag-handshake-absent (observe-wlan:', 'diag-handshake-absent (daily WLAN:')
    begin = text.index('        # Run 13: the DIAG handshake')
    end = text.index('        while ! grep', begin)
    text = text[:begin]+'''        # WLAN can be ready without a DIAG feature exchange. Require the
        # same live companions, modem, services and monitors as the existing
        # WLAN observation path; record absence rather than restarting MPSS.
'''+text[end:]
    # The old evidence stream omitted these metadata-only messages, losing the
    # missing-handshake boundary when the owner replaced run.out on recovery.
    text = replace(text, "A9_WIFI_TEARDOWN|_NOTE|A9_WIFI_DIAG_HANDSHAKE'",
                   "A9_WIFI_TEARDOWN|_NOTE|A9_WIFI_DIAG_HANDSHAKE|A9_WIFI_DIAG (command-peer-connected|first-control)'")
    return text


def controller(text):
    text = wlan_readiness(text)
    # Shell > opens with O_CREAT. On a cold sysfs lookup the VFS can audit
    # add_name before finding the existing attribute. Only open that attribute;
    # keep disabling MPSS recovery and its mandatory readback unchanged.
    text = replace(text, '        echo disabled > "$m/recovery"',
                   '        echo disabled | dd of="$m/recovery" conv=nocreat,notrunc status=none')
    # The daily owner replaces run.out on the next generation. Preserve the
    # actual refusal, rather than just its generic outer-stage failure.
    text = replace(text, '    echo "STOP: $*; no retry. Preserve $D; coordinator must stop MPSS before servers." >&2',
        '''    echo "STOP: $*; no retry. Preserve $D; coordinator must stop MPSS before servers." >&2
    /system/bin/log -p e -t a9wifi-controller "STOP: $*" 2>/dev/null || :''')
    text = replace(text,
        '        if(bad || chips!=1 || firmwares!=1 || cd!=fd || chip=="0xff" || (board=="0xff" && board_ff!=1)) exit 1',
        '''        if(bad || chips!=1 || firmwares!=1 || cd!=fd || chip=="0xff" || (board=="0xff" && board_ff!=1)) {
            printf("A9_WIFI_IDENTITY_INVALID chip_records=%d fw_records=%d malformed=%d\\n", chips, firmwares, bad+0) > "/dev/stderr"
            exit 1
        }''')
    # No lifetime anchor, reserved trial observation or elapsed activation cap.
    begin = text.index('total_load() {'); end = text.index('cleanup_limits() {', begin)
    text = text[:begin]+'''start_budget() { monitors; }
'''+text[end:]
    text = replace(text, '[ "$(getprop persist.vendor.a9ml.wifi.services)" != 1 ] || die \'clear the stale legacy persistent Wi-Fi opt-in before this coordinator trial\'\n', '')
    text = stage(text, '--start', '''        [ "$#" = 2 ] && [ "$2" = I_AUTHORIZE_ONE_MPSS_START ] || die 'internal start token required'
        /system/bin/sh "$SELF" --start-guarded "$2" || die 'daily activation failed'
        /system/bin/sh "$SELF" --post-start || die 'daily post-start readiness failed'
''')
    watchdog = text.split('    --watchdog)\n', 1)[1].split('    --worker)\n', 1)[0]
    watchdog = '        echo ready > "$D/watchdog-ready"\n'+watchdog[watchdog.index('        while [ ! -e "$D/complete" ]; do'):]
    watchdog = watchdog.rsplit('        ;;\n', 1)[0]
    text = stage(text, '--watchdog', watchdog)
    # The minimal MPSS/RMTFS release still has its ten-second operation bound.
    # The later full confinement census is not a timed trial observation.
    text = replace(text,
        '        clock_now; [ "$clock_value" -lt "$end" ] || { release_revoke; die \'MPSS startup budget exhausted\'; }\n', '')
    # Stop operations retain their own bounded I/O; no uptime/lifetime anchor.
    text = re.sub(r'(?ms)^        if \[ -e "\$D/guard-armed.uptime" \]; then\n.*?^        fi\n', '', text)
    text = replace(text, '[ -e "$D/session-total" ] && [ -e "$D/identity-reviewed.sha256" ] || die \'not a session run\'',
                   '[ -e "$D/daily-mode" ] && [ -e "$D/identity-reviewed.sha256" ] || die \'not a daily owner\'')
    text = replace(text, '        session_regulatory\n', '''        session_regulatory
        echo requested > "$D/wlan-up-requested"
        timeout --foreground -s KILL 10 ip link set wlan0 up || die 'WLAN link up failed'
''')
    text = replace(text, '        echo session > "$D/stage"', '        echo serving > "$D/stage"\n        echo serving > "$D/daily-serving"')
    text = replace(text, '''        timeout --foreground -s KILL 8 /system/bin/cmd wifi set-wifi-enabled disabled > /dev/null 2>&1 || :
        sleep 2
''', '')
    text = replace(text, '        for svc in vendor.a9ml_wifi_hal wpa_supplicant hostapd; do',
                   '        for svc in wpa_supplicant hostapd; do')
    # A fresh attempt must not ingest old kernel QMI identities/faults.
    text = replace(text, '        stamp start-attempt\n', '''        read -r daily_epoch daily_idle < /proc/uptime || die 'startup clock unavailable'
        echo "$daily_epoch" > "$D/kernel-epoch"
        stamp start-attempt
''')
    text = replace(text, '    timeout --foreground -s KILL 10 dmesg > "$D/kernel-$1.txt" || die \'kernel evidence unavailable\'',
                   '''    timeout --foreground -s KILL 10 dmesg > "$D/kernel-raw.txt" || die 'kernel evidence unavailable'
    read -r daily_epoch < "$D/kernel-epoch" || die 'kernel epoch missing'
    awk -v epoch="$daily_epoch" '
        /^\\[[ ]*[0-9]+[.][0-9]+\\]/ {
            time=$0; sub(/^\\[[ ]*/, "", time); sub(/\\].*$/, "", time)
            if(time+0 >= epoch+0) print
        }' "$D/kernel-raw.txt" > "$D/kernel-$1.txt" || die 'kernel epoch filter failed' ''')
    # PID birth identities allow recovery to join the whole previous generation.
    text = replace(text, '            prepare_workers="$prepare_workers $!"', '''            daily_worker=$!
            prepare_workers="$prepare_workers $daily_worker"
            record=$(process_record "$daily_worker") || die 'worker identity unavailable'
            set -- $record
            printf '%s %s\\n' "$daily_worker" "$2" > "$D/$role.worker-owner"''')
    text = replace(text, '        prepare_workers=\n', '        echo launching > "$D/workers-begin"\n        prepare_workers=\n')
    text = text.replace('PREPARED: confined companions ready; MPSS is still offline. Review evidence before start.',
                        'A9_WIFI_DAILY confined companions ready; continuing automatic startup.')
    # Daily use never opens real modem stores, even for a retrospective audit.
    begin=text.index('stores() {'); end=text.index('access_flags() {', begin)
    text=text[:begin]+text[end:]
    begin=text.index('scan_if_reviewed() {'); end=text.index('tool() {', begin)
    text=text[:begin]+text[end:]
    begin=text.index('        if [ -e "$D/start-attempted" ] && [ ! -e "$D/stores-post-complete" ]; then')
    end=text.index('        fi\n', begin)+len('        fi\n')
    text=text[:begin]+text[end:]
    # The trial run/scan/review entrypoints are not part of this daily executable.
    keep = {'--offline-proof','--stop-state','--stop-modem','--guardian','--watchdog',
            '--worker','prepare','--start-guarded','--start','--post-start',
            '--session-body','stop','--stop-body','--stop-tail'}
    begin=text.index('case "${1:-}" in\n')
    head, cases=text[:begin],text[begin:]
    blocks=re.split(r'(?=^    (?:--[a-z-]+|[a-z][a-z-]*|\*)\)\n)',cases,flags=re.M)
    result=[blocks[0]]
    for block in blocks[1:]:
        name=block.split(')',1)[0].strip()
        if name in keep:
            result.append(block)
    cases=''.join(result)
    # No guarded trial branches survive, including the old 300-second anchor.
    text=head+cases+(HERE/'daily-wifi-cases.sh.inc').read_text()+'''    *) die 'daily Wi-Fi internal operation required';;
esac
'''
    text=text.replace('; no retry.', '; daily owner will recover after verified cleanup.')
    text=text.replace('single trial failed; preserve all private evidence', 'radio operation failed; preserving private evidence for recovery')
    text=text.replace('No retry or EFS restore.', 'No EFS write or restore.')
    text=text.replace('actual QMI identity differs from the reviewed one; no Android gate', 'QMI identity differs from the image pin; Android admission stays closed')
    text=text.replace('I_AUTHORIZE_ONE_MPSS_START', 'A9_DAILY_START')
    text=text.replace('cumulative start/observation/cleanup budget exhausted', 'fault monitors unavailable before activation')
    text=text.replace('one prepare attempt per fresh boot; preserve previous evidence', 'previous radio generation must be rearmed')
    text=text.replace('no retry even if state write fails', 'one in-flight writer per generation')
    text='#!/system/bin/sh\n# Autonomous daily Wi-Fi; RAM-only confined radio companions.\n'+text[text.index('set -eu\n'):]
    return text


def starter(text):
    text=replace(text, '[ ! -e "$STATE" ] || fail \'one session attempt per boot\'\nmkdir -m 700 "$STATE" || fail \'state directory\'',
                 '''mkdir -p -m 700 "$STATE" || fail 'state directory'
[ ! -L "$STATE" ] && [ "$(stat -c %u:%a "$STATE")" = 0:700 ] || fail 'unsafe state directory' ''')
    text=replace(text, 'mkdir -m 700 "$TOOLS" || fail \'tools directory (one session per boot)\'\nmount -t tmpfs -o rw,nosuid,nodev,mode=0700,size=8m a9-tools "$TOOLS" || fail \'tools tmpfs\'',
                 '''mkdir -p -m 700 "$TOOLS" || fail 'tools directory'
[ ! -L "$TOOLS" ] && [ "$(stat -c %u:%a "$TOOLS")" = 0:700 ] || fail 'unsafe tools directory'
if ! awk -v p="$TOOLS" '$2==p && $3=="tmpfs" {n++} END {exit !(n==1)}' /proc/mounts; then
    mount -t tmpfs -o rw,nosuid,nodev,mode=0700,size=8m a9-tools "$TOOLS" || fail 'tools tmpfs'
fi''')
    text = replace(text, '    cat "$CONF/tools/$f" > "$TOOLS/$f" || fail "copy $f"',
        '''    if [ -e "$TOOLS/$f" ]; then
        cmp -s "$CONF/tools/$f" "$TOOLS/$f" || fail "existing tool $f differs"
    else
        cat "$CONF/tools/$f" > "$TOOLS/$f" || fail "copy $f"
    fi''')
    text = replace(text, '[ "$(getprop vendor.a9ml.wifi.session.state)" = serving ] || [ "$(getprop vendor.a9ml.wifi.session.state)" = starting ] || {',
        '[ "$(getprop vendor.a9ml.wifi.session.state)" = serving ] || [ "$(getprop vendor.a9ml.wifi.session.state)" = starting ] || [ "$(getprop vendor.a9ml.wifi.session.state)" = recovering ] || {')
    # No acknowledgements, preliminary trial evidence or attended review stage.
    text=replace(text, '''[ "$ack_start" = I_AUTHORIZE_ONE_MPSS_START ] && [ "$ack_risk" = I_ACCEPT_UNPROVEN_MPSS_TZ_AND_CELLULAR_RF ] \\
    || fail 'acknowledgements absent: this image was not built as a pre-authorised session'
''', '')
    text=replace(text, 'for digest in "$identity" "$preliminary"; do', 'for digest in "$identity"; do')
    start=text.index('# ---- the reviewed stages, unchanged order\n')
    text=text[:start]+(HERE/'daily-wifi-owner.sh.inc').read_text()
    return '#!/system/bin/sh\n# Autonomous daily Wi-Fi manager; no trial or attended-review lifecycle.\n'+text[text.index('set -u\n'):]


def android_starter(text):
    # HAL registration waits for radio admission, without an elapsed trial cap.
    # This preserves country/identity-before-TX. Supplicant stays framework-owned.
    text=replace(text, '[ "$(/system/bin/getprop vendor.a9ml.wifi.android.ready)" = 1 ] || exit 1',
                 '''if [ "$1" = hal ]; then
    while [ "$(/system/bin/getprop vendor.a9ml.wifi.android.ready)" != 1 ]; do
        /system/bin/sleep 1
    done
else
    [ "$(/system/bin/getprop vendor.a9ml.wifi.android.ready)" = 1 ] || exit 1
fi''')
    return text


def android_rc(text):
    text=replace(text, '    start vendor.a9ml_wifi_hal\n    start wpa_supplicant\n',
                 '    restart vendor.a9ml_wifi_hal\n')
    return text+'''
on boot && property:ro.vendor.a9ml.retain=1
    start vendor.a9ml_wifi_hal
'''


def session_rc(text):
    # Persistent service; the script itself owns backoff and safe rearming.
    marker='service a9ml_wifi_session /system/bin/sh /vendor/bin/a9ml-wifi-session.sh start\n'
    before,body=text.split(marker,1)
    body=replace(body,'    oneshot\n','    restart_period 10\n')
    return before+marker+body
