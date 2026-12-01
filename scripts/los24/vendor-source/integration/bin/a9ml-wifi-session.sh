#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Autonomous daily Wi-Fi manager; no trial or attended-review lifecycle.
set -u
umask 077
CONF=/vendor/etc/a9-wifi/session
TOOLS=/mnt/a9-wifi/tools
STATE=/mnt/a9-wifi/session
SELF_CTL=$TOOLS/coordinator-target.sh
note() {
    echo "A9_WIFI_SESSION $*"
    echo "a9wifi-session $*" > /dev/kmsg 2>/dev/null || :
    # Init discards stdout and an AVC-only dmesg export omits these messages.
    # Also retain native stage failures in the ordinary private logcat capture.
    /system/bin/log -p i -t a9wifi-session "$*" 2>/dev/null || :
}
state() { setprop vendor.a9ml.wifi.session.state "$1" || :; }
fail() { note "FAILED: $*"; state "failed"; exit 1; }
disable() { note "DISABLED: $*"; state "disabled"; exit 0; }
uptime_s() { read -r up idle < /proc/uptime || return 1; echo "${up%%.*}"; }

case "${1:-}" in
    stop)
        [ "$(getprop vendor.a9ml.wifi.session.state)" = serving ] || [ "$(getprop vendor.a9ml.wifi.session.state)" = starting ] || [ "$(getprop vendor.a9ml.wifi.session.state)" = recovering ] || {
            echo "session not active: $(getprop vendor.a9ml.wifi.session.state)"; exit 0; }
        setprop vendor.a9ml.wifi.session.stop 1
        end=$(( $(uptime_s) + 75 ))
        while :; do
            case "$(getprop vendor.a9ml.wifi.session.state)" in ended*|failed*) break;; esac
            [ "$(uptime_s)" -lt "$end" ] || { echo "session did not end within 75 s"; exit 1; }
            sleep 1
        done
        echo "session $(getprop vendor.a9ml.wifi.session.state)"
        exit 0 ;;
    start) ;;
    *) echo "usage: $0 start|stop" >&2; exit 2 ;;
esac

# ---- gates: build flags, identity of the environment, one attempt per boot
[ "$(id -u)" = 0 ] || fail 'root required'
[ "$(getprop ro.a9ml.vendor)" = 1 ] && [ "$(getprop ro.a9ml.wifi)" = 1 ] && [ "$(getprop ro.a9ml.wifi.android)" = 1 ] \
    && [ "$(getprop ro.a9ml.wifi.session)" = 1 ] || disable 'not a Wi-Fi session image'
{ [ "$(getprop ro.boot.slot_suffix)" = _a ] || [ "$(getprop ro.boot.slot_suffix)" = _b ]; } &&
    [ "$(getprop vendor.a9.data.ready)" = 1 ] &&
    awk '$2=="/data" {n++; if ($3!="f2fs") bad=1}
         END {exit !(n==1 && !bad)}' /proc/mounts || disable 'persistent data on slot A/B required'
case "$(uname -r)" in 7.*) ;; *) disable 'mainline kernel required';; esac
[ -d /mnt/a9-wifi ] && [ ! -L /mnt/a9-wifi ] && [ "$(stat -c %u:%a /mnt/a9-wifi)" = 0:700 ] || fail 'root-only /mnt/a9-wifi required'
mkdir -p -m 700 "$STATE" || fail 'state directory'
[ ! -L "$STATE" ] && [ "$(stat -c %u:%a "$STATE")" = 0:700 ] || fail 'unsafe state directory' 
[ "$(getprop vendor.a9ml.wifi.session.stop)" != 1 ] || disable 'stop already requested'
state starting

# ---- configuration (root-owned image file, strict keys only)
[ -f "$CONF/session.conf" ] && [ ! -L "$CONF/session.conf" ] || fail 'session.conf missing'
seconds= identity= preliminary= ack_start= ack_risk= iw_sha= awk_sha=
while IFS='=' read -r key value; do
    case "$key" in ''|'#'*) continue;; esac
    case "$value" in ''|*[!A-Za-z0-9_]*) fail "bad value for $key";; esac
    case "$key" in
        seconds) seconds=$value;; identity_sha256) identity=$value;; preliminary_sha256) preliminary=$value;;
        ack_start) ack_start=$value;; ack_risk) ack_risk=$value;;
        *) fail "unknown key $key";;
    esac
done < "$CONF/session.conf"
case "$seconds" in ''|*[!0-9]*) fail 'bad session length';; esac
[ "$seconds" = 0 ] || fail 'retaining image requires seconds=0'
for digest in "$identity"; do
    case "$digest" in ''|*[!0-9a-f]*) fail 'bad digest';; esac
    [ "${#digest}" = 64 ] || fail 'bad digest length'
done
# the country is mandatory and checked BEFORE any modem start (no silent EEPROM/world fallback)
[ -f "$CONF/country" ] && [ ! -L "$CONF/country" ] || fail 'no country in the image'
read -r country extra < "$CONF/country" || fail 'country unreadable'
[ -z "$extra" ] || fail 'country malformed'
case "$country" in [A-Z][A-Z]) ;; *) fail 'country must be two capital letters';; esac

# ---- tools: dedicated exec tmpfs, copied from the image, verified, then pinned by prepare
mkdir -p -m 700 "$TOOLS" || fail 'tools directory'
[ ! -L "$TOOLS" ] && [ "$(stat -c %u:%a "$TOOLS")" = 0:700 ] || fail 'unsafe tools directory'
if ! awk -v p="$TOOLS" '$2==p && $3=="tmpfs" {n++} END {exit !(n==1)}' /proc/mounts; then
    mount -t tmpfs -o rw,nosuid,nodev,mode=0700,size=8m a9-tools "$TOOLS" || fail 'tools tmpfs'
fi
for f in iw audit-opens.awk coordinator-target.sh coordinator-tools.lock.json SHA256SUMS; do
    [ -f "$CONF/tools/$f" ] && [ ! -L "$CONF/tools/$f" ] || fail "tool $f missing"
    if [ -e "$TOOLS/$f" ]; then
        cmp -s "$CONF/tools/$f" "$TOOLS/$f" || fail "existing tool $f differs"
    else
        cat "$CONF/tools/$f" > "$TOOLS/$f" || fail "copy $f"
    fi
done
chmod 0700 "$TOOLS/iw" "$TOOLS/coordinator-target.sh" || fail chmod
chmod 0600 "$TOOLS/audit-opens.awk" "$TOOLS/SHA256SUMS" || fail chmod
(cd "$TOOLS" && sha256sum -c SHA256SUMS > /dev/null) || fail 'tool hashes differ from the image manifest'
sums() { while read -r hash name; do [ "$name" != "$1" ] || { echo "$hash"; return; }; done < "$TOOLS/SHA256SUMS"; }
iw_sha=$(sums iw); awk_sha=$(sums audit-opens.awk)
[ -n "$iw_sha" ] && [ -n "$awk_sha" ] || fail 'SHA256SUMS incomplete'

# Runtime acquisition completed synchronously by init, before owner startup.
/system/bin/sh /vendor/bin/a9-owner-inputs.sh wifi || fail 'owner inputs acquisition failed'
[ -f /mnt/vendor/a9-identity/wifi/ready ] || fail 'owner inputs unavailable'
cp /mnt/vendor/a9-identity/wifi/factory-mac "$STATE/factory-mac" || fail 'factory MAC unavailable'
chmod 0600 "$STATE/factory-mac"

# Autonomous owner. Every generation uses the same verified confined RAM-only
# helpers. A failed generation is rearmed only after complete quiescence.
terminated() { setprop vendor.a9ml.wifi.session.stop 1; }
trap terminated HUP INT TERM
wait_controller() {
    daily_ctl=$1
    while :; do
        wait "$daily_ctl"; daily_rc=$?
        kill -0 "$daily_ctl" 2>/dev/null || return "$daily_rc"
    done
}
while [ "$(getprop vendor.a9ml.wifi.session.stop)" != 1 ]; do
    state recovering
    if /system/bin/sh "$SELF_CTL" daily-rearm > "$STATE/recovery.out" 2>&1; then
        state starting
        note 'daily prepare'
        /system/bin/sh "$SELF_CTL" prepare "$iw_sha" "$awk_sha" > "$STATE/prepare.out" 2>&1 &
        wait_controller "$!"
        daily_rc=$?
        if [ "$daily_rc" = 0 ] && [ "$(getprop vendor.a9ml.wifi.session.stop)" != 1 ]; then
            note 'daily automatic MPSS start and framework handoff'
            /system/bin/sh "$SELF_CTL" daily-serve "$identity" > "$STATE/run.out" 2>&1 &
            wait_controller "$!"
            daily_rc=$?
        fi
        note "daily radio operation ended rc=$daily_rc"
    else
        note 'daily cleanup pending; retaining RAM and waiting for quiescence'
    fi
    [ "$(getprop vendor.a9ml.wifi.session.stop)" != 1 ] || break
    state recovering
    sleep 10
done
# Do not change Android's persisted Wi-Fi preference during shutdown.
/system/bin/sh "$SELF_CTL" stop > "$STATE/stop.out" 2>&1 || :
state ended
note 'daily owner stopped'
