#!/usr/bin/env bash
# Author-only host rehearsal: test_accept.py. Phone execution belongs to Yamamoto.
set -Eeuo pipefail
umask 077
sections=${ACCEPT_SECTIONS:-eink,light,standby,wifi,camera_codec}
if [[ ${1:-} == --only ]]; then
    [[ $# == 3 ]] || { echo 'usage: accept-phone.sh [--only section[,section...]] <new-outdir>' >&2; exit 2; }
    sections=$2; shift 2
fi
[[ $# == 1 ]] || { echo 'usage: accept-phone.sh [--only section[,section...]] <new-outdir>' >&2; exit 2; }
sections=${sections//,/ }
read -r -a requested <<< "$sections"
(( ${#requested[@]} )) || { echo 'No sections selected' >&2; exit 2; }
sections="${requested[*]}"
for item in "${requested[@]}"; do
    case $item in eink|light|standby|wifi|camera_codec|media|vulkan|gnss|clearkey|standby_image|frontlight|rtc|workspace|dynamic_refresh|frontlight_dedupe|clearkey_decrypt|decode_frames|gnss_fix|torch_af|reader_keys) ;;
        *) echo 'Unknown acceptance section' >&2; exit 2;; esac
done
selected() { [[ " $sections " == *" $1 "* ]]; }
: "${A9_SERIAL:?Set A9_SERIAL outside the repository}"
command -v python3 >/dev/null
command -v timeout >/dev/null
out=$1
mkdir -- "$out" # Refuse an existing evidence directory.
helper=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/accept_phone.py
printf 'section\tstatus\tdetail\n' > "$out/summary.tsv"
# Run each section in its own shell, including its snapshot/EXIT restoration.
# A failed command or explicit exit ends that section; the parent collects its
# status and starts the next one only after cleanup completes. Do not invoke
# run_section in an if/|| condition: Bash would disable errexit inside it.
run_section() {
set -Eeuo pipefail
sections=$1
section=setup
failed=0
key_down=0
awake=0
preview=0
media_owned=0
media_uri=
media_name=
player_package=
image_backup=
image_dir=
image_before=
shade_open=0
# EXIT can run after errexit unwinds run_section's function scope. Keep the
# restoration snapshot global to this child shell so it survives that unwind.
declare -ga spaces=() keys=() values=()
# adb diagnostics can contain identifiers: never forward raw stderr to the terminal.
a() { timeout 25 adb -s "${A9_SERIAL:?}" "$@" 2>/dev/null; }
# Shell probes must never consume a host loop/heredoc stdin. content write uses a() explicitly.
r() { a shell "$1" </dev/null; }
quote() { printf "'%s'" "${1//\'/\'\\\'\'}"; }
record() {
    printf '%s\t%s\t%s\n' "$section" "$1" "$2" >> "$out/summary.tsv"
    [[ $1 != FAIL ]] || failed=1
}
note() { printf '%s\n' "$*" >> "$out/$section.txt"; }
check() {
    if [[ $2 == "$3" ]]; then record PASS "$1"; else record FAIL "$1 expected=$3 observed=$2"; fi
}
get() { r "settings --user 0 get $1 $2" | tr -d '\r'; }
put() { r "settings --user 0 put $1 $2 $(quote "$3")" >/dev/null; }
save() {
    local value
    value=$(get "$1" "$2") # Abort before mutation if a read/transport fails.
    spaces+=("$1"); keys+=("$2"); values+=("$value")
    printf '%s\t%s\t%s\n' "$1" "$2" "$value" >> "$out/settings-before.tsv"
}
restore() {
    local rc=$? bad=0 i actual
    trap - EXIT INT TERM HUP ERR
    set +e
    section=restore
    if (( shade_open )); then r 'cmd statusbar collapse' >/dev/null || bad=1; fi
    if [[ -n $player_package ]]; then
        r "am force-stop --user 0 $(quote "$player_package")" >/dev/null || bad=1
    fi
    if [[ -n $media_name ]]; then
        r "content delete --user 0 --uri content://media/external/video/media --where $(quote "_display_name='$media_name'")" >/dev/null || bad=1
    fi
    if (( media_owned )); then
        r 'rm -f /data/local/tmp/a9-enc.mp4' >/dev/null || bad=1
    fi
    # A signal can arrive between input down/up or while the screen is asleep.
    if (( key_down )); then
        r 'sendevent /dev/input/event3 1 766 0 && sendevent /dev/input/event3 0 0 0' >/dev/null || bad=1
    fi
    (( ! awake )) || r 'input keyevent KEYCODE_WAKEUP' >/dev/null || bad=1
    if (( preview )); then sleep 11; fi # Let the app's own preview expire, including on interruption.
    r 'input keyevent KEYCODE_BACK' >/dev/null || bad=1
    if [[ -n $image_backup ]]; then
        # Existing images stay on the phone; move restores the original inode,
        # ownership, mode and SELinux label. Never pull personal selections.
        sleep 2
        for name in standby.png poweroff.png; do
            r "if test -f $image_backup/$name; then mv -f $image_backup/$name $image_files/$name; elif test -f $image_backup/$name.absent; then rm -f $image_files/$name $image_backup/$name.absent; fi" >/dev/null || bad=1
        done
        actual=$(image_state) || bad=1
        if [[ $actual != "$image_before" ]]; then
            note "Image restoration mismatch; preserve backup: $image_backup"
            bad=1
        else
            r "rmdir $image_backup" >/dev/null || bad=1
        fi
    fi
    if [[ -n $image_dir ]]; then
        # Remove only our randomly named fixture's MediaStore row/file.
        r "content delete --user 0 --uri content://media/external/file --where $(quote "_data='$image_storage_path'")" >/dev/null || bad=1
        r "rm -f $image_dir/$image_name && rmdir $image_dir" >/dev/null || bad=1
    fi
    for ((i=${#keys[@]}-1; i>=0; i--)); do
        if [[ ${values[i]} == null ]]; then
            r "settings --user 0 delete ${spaces[i]} ${keys[i]}" >/dev/null || bad=1
        else
            put "${spaces[i]}" "${keys[i]}" "${values[i]}" || bad=1
        fi
    done
    # Settings observers are asynchronous; verify after they settle.
    sleep 2
    for ((i=0; i<${#keys[@]}; i++)); do
        actual=$(get "${spaces[i]}" "${keys[i]}") || bad=1
        if [[ $actual != "${values[i]}" ]]; then
            note "NOT RESTORED: ${spaces[i]} ${keys[i]}"
            bad=1
        fi
    done
    if (( bad )); then record FAIL 'restoration incomplete; coordinator must inspect settings-before.tsv';
    else record PASS 'all recorded settings restored (mute intentionally retained)'; fi
    (( rc == 0 && failed == 0 && bad == 0 )) || rc=1
    exit "$rc"
}
trap restore EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP
trap 'record FAIL "command failed; interrupted section"' ERR

# Snapshot all settings touched directly, by sheet handlers, or their framework observers.
# doze values restore last, after the presentation mode observer; night timestamp last too.
if selected eink || selected light || selected standby || selected standby_image || selected frontlight; then
for spec in \
 'secure doze_enabled' 'secure doze_always_on' 'secure eink_color_fade' \
 'secure night_display_last_activated_time' \
 'system a9_eink_image_revision' 'system a9_eink_poweroff' \
 'system a9_eink_standby' 'system a9_eink_default_mode' 'system a9_eink_app_modes' \
 'system a9_eink_sheet_global_apps' 'system a9_eink_clear_every' 'system a9_eink_dynamic_refresh' \
 'system a9_eink_preset' 'system a9_eink_dark_text' 'system a9_eink_key_action' \
 'system screen_brightness' 'system screen_brightness_float' \
 'system screen_auto_brightness_adj' 'system screen_brightness_mode' \
 'secure eink_frontlight_enabled' 'secure night_display_activated' \
 'secure night_display_color_temperature'; do
    read -r ns key <<< "$spec"; save "$ns" "$key"
done
fi
# Explicit brief exception: never restore louder audio. No playback or audio stream is opened.
# Streams first: zeroing a ringer-affected stream (5) after SILENT flips the ringer to VIBRATE.
touch "$out/setup.txt"
for stream in 1 3 5; do
    r "cmd audio set-volume $stream 0" >> "$out/setup.txt"
    volume=$(r "cmd audio get-stream-volume $stream")
    [[ $volume =~ \-\>\ 0$ ]] || { record FAIL "mute stream $stream unconfirmed"; exit 1; }
done
r 'cmd audio set-ringer-mode SILENT' >> "$out/setup.txt"
r 'dumpsys audio' | python3 "$helper" ringer >> "$out/setup.txt" || { record FAIL 'ringer SILENT unconfirmed'; exit 1; }
record PASS 'ringer SILENT and streams 1/3/5 zero; retained after run'
[[ $(r 'id -u') == 0 ]] || { record FAIL 'root adbd required'; exit 1; }
[[ $(r 'am get-current-user') == 0 ]] || { record FAIL 'foreground user must be 0'; exit 1; }
# Caller supplies an already awake, unlocked test session; no credential/keyguard bypass.
r 'dumpsys power' | python3 "$helper" interactive || { record FAIL 'start awake and unlocked'; exit 1; }
awake=1

screenshot() { a exec-out screencap -p > "$out/$1.png"; }
ui() {
    local coords
    # A17 uiautomator writes nothing useful to /proc/self/fd/1; dump to a file and cat it.
    local hierarchy dump
    hierarchy=$(r 'uiautomator dump /data/local/tmp/a9-accept-ui.xml >/dev/null && cat /data/local/tmp/a9-accept-ui.xml') &&
        coords=$(printf '%s\n' "$hierarchy" | python3 "$helper" ui "$1") || {
            dump=$(mktemp "$out/$section-ui-failure-XXXXXX.xml")
            printf '%s\n' "$hierarchy" > "$dump"
            note "UI miss=$1; private hierarchy=${dump##*/}"
            return 1
        }
    r "input tap $coords" >/dev/null
    sleep 1
}
target_coords() {
    local hierarchy coords dump
    hierarchy=$(r 'uiautomator dump /data/local/tmp/a9-accept-ui.xml >/dev/null && cat /data/local/tmp/a9-accept-ui.xml') &&
        coords=$(printf '%s\n' "$hierarchy" | python3 "$helper" ui_target "$@") && {
            printf '%s\n' "$coords"; return 0;
        }
    if [[ -n $section ]]; then
        dump=$(mktemp "$out/$section-ui-failure-XXXXXX.xml")
        printf '%s\n' "$hierarchy" > "$dump"
        note "UI target unavailable kind=$1 label=$2; private hierarchy=${dump##*/} (may be empty on dump/transport failure)"
    fi
    return 1
}
target() {
    local coords
    coords=$(target_coords "$@") || return 1
    note "UI target kind=$1 label=$2 coordinates=$coords"
    r "input tap $coords" >/dev/null || return 1
    sleep 1
}
scroll_target() {
    local i
    for i in 1 2 3 4 5 6; do
        if target "$@"; then return 0; fi
        r 'input swipe 400 1200 400 500 350' >/dev/null || return 1
        sleep 1
    done
    return 1
}

sheet_target() {
    local page='Display controls, page 1 of 2' i hierarchy swipe
    case $2 in
        'Volume keys turn pages'|'Hold volume keys for shortcuts'|'Use volume keys while screen is off') page='Keys, page 2 of 2';;
    esac
    # Select the requested page before searching. R31 fits without scrolling;
    # retain the bounded fallback only when the hierarchy has a ScrollView.
    target button "$page" || return 1
    for i in 0 1 2 3 4 5; do
        if target "$@"; then return 0; fi
        (( i < 5 )) || break
        hierarchy=$(r 'uiautomator dump /data/local/tmp/a9-accept-ui.xml >/dev/null && cat /data/local/tmp/a9-accept-ui.xml') || return 1
        swipe=$(printf '%s\n' "$hierarchy" | python3 "$helper" sheet_swipe) || return 1
        note "sheet swipe inside ScrollView: $swipe; next target search re-dumps hierarchy"
        r "input swipe $swipe 350" >/dev/null || return 1
        sleep 1
    done
    return 1
}

open_sheet() { r 'am start -W -n org.a9.parts/.SheetActivity' >/dev/null; sleep 1; }
focus() { r 'dumpsys window' | python3 "$helper" focus; }
read_eink() {
    r 'for f in /sys/devices/platform/eink-display/drm/card*/card*-*/eink/mode; do cat "$f"; done' | tr -d '\r'
}
threshold() {
    r 'for f in /sys/devices/platform/eink-display/drm/card*/card*-*/eink/black_threshold; do cat "$f"; done' | tr -d '\r'
}
status() {
    r 'for f in /sys/devices/platform/eink-display/drm/card*/card*-*/eink/status; do cat "$f"; done' >> "$out/$section.txt"
}
key_press() {
    # Down and up in ONE device shell: separate adb round trips can exceed the long-press timeout.
    key_down=1
    r "sendevent /dev/input/event3 1 766 1 && sendevent /dev/input/event3 0 0 0 && sleep $1 && sendevent /dev/input/event3 1 766 0 && sendevent /dev/input/event3 0 0 0" >/dev/null
    key_down=0
    sleep 1
}
light_read() {
    r 'getprop sys.linevibrator_open; getprop sys.linevibrator_short; cat /sys/class/leds/a9:warm:center/brightness; cat /sys/class/leds/a9:white:center/brightness' | tr -d '\r'
}

if selected eink; then
section=eink
: > "$out/eink.txt"
put system a9_eink_key_action sheet
r 'input keyevent KEYCODE_HOME' >/dev/null
sleep 1
# The sheet remembers the underlying app, not its own focused window.
app_package=$(r 'dumpsys window' | python3 "$helper" focused_package)
key_press 0.1
if focus; then record PASS 'scan 766 tap focuses SheetActivity'; else record FAIL 'scan 766 tap did not focus SheetActivity'; fi
open_sheet
screenshot sheet
for pair in Balanced:513 Clear:515 Smooth:518 Speed:521; do
    name=${pair%:*}; expected=${pair#*:}
    if sheet_target parts "$name"; then
        got=$(read_eink); note "$name mode=$got"; check "$name mode readback" "$got" "$expected"
    else record FAIL "$name control unavailable (English Parts UI required)"; fi
done
previous_threshold=$(threshold)
for i in 1 2; do
    if sheet_target toggle 'Dark text'; then
        dark=$(get system a9_eink_app_modes | python3 "$helper" dark_text "$app_package" "$(get system a9_eink_dark_text)")
        case $dark in 0) expected=30;; 1) expected=50;; *) expected=invalid;; esac
        got=$(threshold); note "dark=$dark black_threshold=$got"
        check 'dark text threshold' "$got" "$expected"
        case $previous_threshold in 30) flipped=50;; 50) flipped=30;; *) flipped=invalid;; esac
        check "dark text toggle $i flips threshold" "$got" "$flipped"
        previous_threshold=$got
    else record FAIL 'Dark text control unavailable'; fi
done
# Exercise actual foreground context (no pkg extra) and compare all five profile
# values across apps. The section's EXIT trap restores profiles and shared defaults.
context_sheet() {
    local action=$1 package=$2 label=$3
    r 'input keyevent KEYCODE_BACK' >/dev/null
    r "$action" >/dev/null
    sleep 1
    check "$label is focused before sheet" "$(r 'dumpsys window' | python3 "$helper" focused_package)" "$package"
    open_sheet
}
sheet_state() {
    local label=$1 page=${2:-Display}
    r 'uiautomator dump /data/local/tmp/a9-accept-ui.xml >/dev/null && cat /data/local/tmp/a9-accept-ui.xml' |
        python3 "$helper" sheet_state "$label" "$page"
}
profile_state() {
    target button 'Display controls, page 1 of 2' || return 1
    sheet_state "$1" || return 1
    target button 'Keys, page 2 of 2' || return 1
    sheet_state "$1" Keys
}
context_sheet 'am start -W -n com.android.deskclock/.DeskClock' com.android.deskclock Clock
clock_before=$(profile_state Clock) || { record FAIL 'Clock contextual header/profile unavailable'; exit 1; }
record PASS 'sheet header names focused app: E Ink · Clock'
context_sheet 'am start -W -a android.settings.SETTINGS' com.android.settings Settings
settings_before=$(profile_state Settings) || { record FAIL 'Settings contextual header/profile unavailable'; exit 1; }
record PASS 'sheet header names focused app: E Ink · Settings'
target button 'Display controls, page 1 of 2'
if [[ $settings_before == *'"remember": "false"'* ]]; then
    target checkbox 'Remember for Settings only' false
fi
target_coords checkbox 'Remember for Settings only' true >/dev/null || { record FAIL 'Settings Remember CheckBox not checked'; exit 1; }
# Pick a different mode and cadence, so an ignored edit cannot pass isolation.
if [[ $settings_before == *'"mode": "Speed"'* ]]; then next_mode=Balanced; else next_mode=Speed; fi
sheet_target parts "$next_mode"
sheet_target cadence 'Clear every'
if [[ $settings_before == *'"cadence": "4"'* ]]; then next_cadence=8; else next_cadence=4; fi
target cadence_option "$next_cadence"
settings_after=$(profile_state Settings)
if [[ $settings_after != "$settings_before" && $settings_after == *"\"mode\": \"$next_mode\""* && $settings_after == *"\"cadence\": \"$next_cadence\""* ]]; then
    record PASS 'Settings per-app mode and Clear every changed'
else record FAIL 'Settings per-app edit did not take effect'; fi
context_sheet 'am start -W -n com.android.deskclock/.DeskClock' com.android.deskclock Clock
check 'Settings per-app edit preserves all Clock profile values' "$(profile_state Clock)" "$clock_before"
context_sheet 'am start -W -a android.settings.SETTINGS' com.android.settings Settings
check 'Settings per-app values persist after app switch' "$(profile_state Settings)" "$settings_after"
target button 'Display controls, page 1 of 2'
note 'Full clear: status before/after; completion on glass needs coordinator observation.'
status
if sheet_target parts 'Clear screen'; then record INFO 'sheet full clear requested; write-only request is not completion proof'; else record FAIL 'Clear screen unavailable'; fi
status
before=$(read_eink)
r 'input keyevent KEYCODE_BACK' >/dev/null
hold_ms=$(get secure long_press_timeout)
[[ $hold_ms =~ ^[0-9]+$ ]] || hold_ms=500
hold=$(python3 -c 'import sys; print(int(sys.argv[1])/1000 + .4)' "$hold_ms")
key_press "$hold"
if focus; then record FAIL 'hold release unexpectedly opened sheet'; else record PASS 'hold release did not open sheet'; fi
check 'hold retained refresh mode' "$(read_eink)" "$before"
status
record INFO 'hold-clear completion and optical mode differences require glass observation'

fi

if selected light; then
section=light
: > "$out/light.txt"

put system screen_brightness_mode 0
previous_sum=-1
for level in 0.1 0.5 0.8; do
    put secure eink_frontlight_enabled 1
    r "cmd display set-brightness $level" >/dev/null
    sleep 1
    got=$(light_read); note "level=$level warm_prop/white_prop/warm_led/white_led: $got"
    if printf '%s\n' "$got" | python3 "$helper" leds on; then
        mapfile -t channels <<< "$got"
        total=$((channels[2] + channels[3]))
        if (( total > previous_sum )); then record PASS "framework brightness $level increases LED output";
        else record FAIL "framework brightness $level did not increase LED output"; fi
        previous_sum=$total
    else record FAIL "framework brightness $level LED readback"; fi
done
put secure eink_frontlight_enabled 0
sleep 1
got=$(light_read); note "off: $got"
if printf '%s\n' "$got" | python3 "$helper" leds off; then record PASS 'frontlight off LEDs zero'; else record FAIL 'frontlight off LED readback'; fi
put secure eink_frontlight_enabled 1
put secure night_display_activated 1
# Current product NightDisplay range is 2596..4082 K.
previous_warm=-1; previous_white=2048
for temp in 4082 3339 2596; do
    put secure night_display_color_temperature "$temp"
    sleep 1
    check "framework warmth setting $temp" "$(get secure night_display_color_temperature)" "$temp"
    got=$(light_read); note "kelvin=$temp warm_prop/white_prop/warm_led/white_led: $got"
    if printf '%s\n' "$got" | python3 "$helper" leds on; then
        mapfile -t channels <<< "$got"
        if (( channels[2] > previous_warm && channels[3] < previous_white )); then record PASS "warmth $temp shifts LEDs toward warm";
        else record FAIL "warmth $temp did not shift LED channels"; fi
        previous_warm=${channels[2]}; previous_white=${channels[3]}
    else record FAIL "warmth $temp LED readback"; fi
done
for mode in 1 0; do
    put system screen_brightness_mode "$mode"
    sleep 1
    check 'adaptive brightness setting' "$(get system screen_brightness_mode)" "$mode"
done
record INFO 'LED levels logged; lux response, pixel neutrality and sheet/shade synchronization require observation'

fi

if selected standby; then
section=standby
: > "$out/standby.txt"
for mode in last overlay; do
    put system a9_eink_standby "$mode"
    sleep 1
    check "standby $mode doze_enabled" "$(get secure doze_enabled)" "$([[ $mode == overlay ]] && echo 1 || echo 0)"
    check "standby $mode doze setting" "$(get secure doze_always_on)" "$([[ $mode == overlay ]] && echo 1 || echo 0)"
    r 'input keyevent KEYCODE_SLEEP' >/dev/null
    sleep 3
    power=$(r 'dumpsys power' | python3 "$helper" power)
    windows=$(r 'dumpsys window windows' | python3 "$helper" standby)
    note "$mode: $power; overlay_windows=$windows"
    if [[ $power == *Dozing* || $power == *Asleep* ]]; then record PASS "$mode entered noninteractive state"; else record FAIL "$mode sleep state unconfirmed"; fi
    check "$mode overlay window" "$windows" "$([[ $mode == overlay ]] && echo 1 || echo 0)"
    screenshot "aod-$mode"
    got=$(light_read); note "sleep LEDs: $got"
    if printf '%s\n' "$got" | python3 "$helper" leds off; then record PASS "$mode sleep LEDs zero"; else record FAIL "$mode sleep LED readback"; fi
    r 'input keyevent KEYCODE_WAKEUP' >/dev/null
    sleep 1
    check "$mode wake removes overlay" "$(r 'dumpsys window windows' | python3 "$helper" standby)" 0
done
r 'am start -W -n org.a9.parts/.EInkSettingsActivity' >/dev/null
sleep 1
# Preview receiver is private. Tap only the app's explicit 10-second preview row.
found=0
for i in 1 2 3 4; do
    if ui 'Preview power-off image'; then found=1; break; fi
    r 'input swipe 400 1200 400 500 350' >/dev/null
    sleep 1
done
if (( found )); then
    preview=1
    count=$(r 'dumpsys window windows' | python3 "$helper" standby)
    if [[ $count == 1 ]]; then screenshot poweroff-preview; record INFO 'app preview visible; real shutdown untested';
    else record INFO 'preview not shown; select an image in Parts before a subsequent run'; fi
    sleep 11
    preview=0
    if [[ $count == 1 ]]; then
        check '10 second preview removed' "$(r 'dumpsys window windows' | python3 "$helper" standby)" 0
    fi
else record INFO 'preview row unavailable; no exported preview intent used'; fi

fi

# Opt-in E16/E18: exercise Parts' ACTION_OPEN_DOCUMENT result, not private-file planting.
if selected standby_image; then
section=standby_image
: > "$out/standby_image.txt"
image_files=/data/user_de/0/org.a9.parts/files
r 'am start -W -n org.a9.parts/.EInkSettingsActivity' >/dev/null
sleep 1
image_state() {
    r "test -d $image_files && test -r $image_files && test -x $image_files && for name in standby.png poweroff.png; do if test -L \"/data/user_de/0/org.a9.parts/files/\$name\"; then exit 1; fi; done" >/dev/null || return 1
    r 'for name in standby.png poweroff.png; do f=/data/user_de/0/org.a9.parts/files/$name; if test -f "$f"; then sha256sum "$f" || exit 1; elif test -e "$f"; then exit 1; else echo "$name absent"; fi; done' | tr -d '\r'
}
# image_state must succeed before any image mutation (unknown ls errors are not absence).
image_before=$(image_state)
token=$(python3 -c 'import secrets; print(secrets.token_hex(12))')
image_name=a9-accept-$token.png
backup_path=$image_files/a9-accept-$token
r "umask 077; mkdir $backup_path" >/dev/null
image_backup=$backup_path
for name in standby.png poweroff.png; do
    r "if test -f $image_files/$name; then mv $image_files/$name $image_backup/$name; else touch $image_backup/$name.absent; fi" >/dev/null
done
revision_before=$(get system a9_eink_image_revision)
[[ $revision_before == null || $revision_before =~ ^[0-9]+$ ]] || { record FAIL 'E16 image revision is not numeric/null'; exit 1; }
image_storage_path=/storage/emulated/0/Download/a9-accept-$token/$image_name
image_dir=/sdcard/Download/a9-accept-$token
r "mkdir $image_dir" >/dev/null
python3 "$helper" fixture "$out/standby-fixture.png"
a push "$out/standby-fixture.png" "$image_dir/$image_name" >/dev/null
# Downloads search excludes raw media while MediaScanner indexes it. The
# provider's scan_file call is synchronous; a broadcast alone races the picker.
# A failed scan still permits exact filesystem navigation in Downloads.
image_scanned=0
if r "content call --user 0 --uri content://media --method scan_file --arg $image_storage_path" |
   python3 "$helper" scan_uri; then image_scanned=1; fi
note "fixture_media_scan_confirmed=$image_scanned"
r 'am start -W -n org.a9.parts/.EInkSettingsActivity' >/dev/null
sleep 1
if ! scroll_target parts 'Standby background'; then
    record FAIL 'E16 Parts Standby background row unavailable (English UI required)'; exit 1
fi
if ! target picker 'Show roots'; then
    record FAIL 'E16 DocumentsUI Show roots unavailable after ACTION_OPEN_DOCUMENT'; exit 1
fi
if ! target picker Downloads; then
    record FAIL 'E16 DocumentsUI Downloads root unavailable'; exit 1
fi
# Prefer filesystem navigation: the unique folder and file are exact XML
# labels. This works without relying on search indexing or grid coordinates.
if scroll_target picker "a9-accept-$token"; then
    note 'picker_route=Downloads_folder'
    if ! scroll_target picker "$image_name"; then
        record FAIL 'E16 DocumentsUI fixture folder opened but exact PNG row unavailable; no file selected'; exit 1
    fi
else
    # Reset to the root after scrolling; search is a bounded fallback for
    # providers/views which omit folders in the image-only picker.
    if ! target picker 'Show roots' || ! target picker Downloads; then
        record FAIL 'E16 DocumentsUI fixture folder unavailable and Downloads root could not be reopened'; exit 1
    fi
    if ! target picker Search && ! target picker 'Search this device'; then
        record FAIL 'E16 DocumentsUI fixture folder unavailable and Downloads Search control unavailable'; exit 1
    fi
    note 'picker_route=Downloads_search'
    r "input text $image_name && input keyevent KEYCODE_ENTER" >/dev/null
    sleep 2
    if ! scroll_target picker "$image_name"; then
        record FAIL "E16 DocumentsUI exact fixture folder and PNG search result unavailable (media_scan_confirmed=$image_scanned); no file selected"; exit 1
    fi
fi
imported=0
for i in 1 2 3 4 5; do
    sleep 1
    revision=$(get system a9_eink_image_revision)
    if [[ $revision =~ ^[0-9]+$ ]] && (( revision == ${revision_before/null/0} + 1 )) &&
       r 'dumpsys window' | python3 "$helper" parts_focus; then
        imported=1; break
    fi
done
(( imported )) || { record FAIL 'E16 picker did not return/import or image revision did not advance exactly once'; exit 1; }
a pull "$image_files/standby.png" "$out/standby-normalized.png" >/dev/null
if python3 "$helper" normalized_png "$out/standby-normalized.png" >> "$out/standby_image.txt"; then
    record PASS 'E16 picker returned; private normalized PNG matches fixture pixels; revision advanced'
else record FAIL 'E16 normalized private PNG invalid or does not match fixture'; exit 1; fi
note "image_revision_before=$revision_before image_revision_after=$revision"
put system a9_eink_standby overlay
sleep 1
r 'input keyevent KEYCODE_SLEEP' >/dev/null
sleep 3
check 'E16 image AOD window shown' "$(r 'dumpsys window windows' | python3 "$helper" standby_count)" 1
screenshot aod-image
r 'input keyevent KEYCODE_WAKEUP' >/dev/null
sleep 1
check 'E16 wake removes image AOD' "$(r 'dumpsys window windows' | python3 "$helper" standby_count)" 0
r 'am start -W -n org.a9.parts/.EInkSettingsActivity' >/dev/null
sleep 1
# No poweroff.png is selected during this probe: preview uses the imported standby fallback.
preview=1
if ! scroll_target parts 'Preview power-off image'; then
    record FAIL 'E18 Parts preview row unavailable'; exit 1
fi
count=$(r 'dumpsys window windows' | python3 "$helper" standby_count)
check 'E18 preview window shown' "$count" 1
if [[ $count == 1 ]]; then screenshot poweroff-image-preview; fi
sleep 11
preview=0
check 'E18 preview window removed after approximately 10 seconds' "$(r 'dumpsys window windows' | python3 "$helper" standby_count)" 0
record INFO 'E16 inspect image behind clock in aod-image.png; E18 inspect preview pixels/glass; actual shutdown retention untested'
fi

if selected frontlight; then
section=frontlight
: > "$out/frontlight.txt"
put system screen_brightness_mode 0
r 'cmd display set-brightness 0.5' >/dev/null
put secure eink_frontlight_enabled 0
sleep 1
check 'E21 external off secure flag' "$(get secure eink_frontlight_enabled)" 0
got=$(light_read); note "external_off LEDs: $got"
if printf '%s\n' "$got" | python3 "$helper" leds off; then record PASS 'E21 external off LEDs zero'; else record FAIL 'E21 external off LEDs not zero'; fi
open_sheet
if ! sheet_target button 'Increase Brightness'; then
    record FAIL 'E21 Increase Brightness button unavailable on Display controls page'; exit 1
fi
r 'input keyevent KEYCODE_BACK' >/dev/null
open_sheet
if ! target button 'Display controls, page 1 of 2'; then record FAIL 'E21 Display controls page dot unavailable on resume'; exit 1; fi
check 'E21 edit/resume retains external off flag' "$(get secure eink_frontlight_enabled)" 0
got=$(light_read); note "off_after_edit_resume LEDs: $got"
if printf '%s\n' "$got" | python3 "$helper" leds off; then record PASS 'E21 edit/resume keeps LEDs dark'; else record FAIL 'E21 edit/resume relit LEDs'; fi
# R31 keeps activation in Command Center; the sheet only edits retained levels.
r 'input keyevent KEYCODE_BACK' >/dev/null
shade_open=1
r 'cmd statusbar expand-settings' >/dev/null
sleep 1
if target cc_switch Brightness false; then
    note 'ui_target=com.android.systemui android.widget.Switch content-desc=Brightness checked=false'
    check 'E21 Command Center Brightness toggle secure flag' "$(get secure eink_frontlight_enabled)" 1
    got=$(light_read); note "explicit_enable LEDs: $got"
    if printf '%s\n' "$got" | python3 "$helper" leds on; then record PASS 'E21 explicit UI enable relights warm/white LEDs'; else record FAIL 'E21 explicit UI enable did not relight LEDs'; fi
    if target_coords cc_switch Brightness true >/dev/null; then record PASS 'E21 Command Center Brightness switch reports checked'; else record FAIL 'E21 Command Center Brightness switch did not report checked'; fi
    screenshot frontlight-enabled
else record FAIL 'E21 unchecked Command Center Brightness Switch unavailable; no toggle executed'; fi
r 'cmd statusbar collapse' >/dev/null
shade_open=0
record INFO 'external secure off retained through sheet edits; Command Center activation tested'
fi

if selected rtc; then
section=rtc
: > "$out/rtc.txt"
# Bracket each RTC read by system seconds. Never set date, RTC, ATS or network time.
rtc_first=$(r 'date +%s; cat /sys/class/rtc/rtc0/since_epoch; date +%s')
sleep 60
rtc_second=$(r 'date +%s; cat /sys/class/rtc/rtc0/since_epoch; date +%s')
if printf '%s\n%s\n' "$rtc_first" "$rtc_second" | python3 "$helper" rtc >> "$out/rtc.txt"; then
    record PASS 'Y03 RTC advances across 60 second sample interval; drift reported against system time'
else record FAIL 'Y03 RTC unavailable, not advancing or system bracketing/interval invalid'; fi
record INFO 'same-boot diagnostic only; system time may be synced; cold pre-network ATS restoration untested'
fi

if selected wifi; then
section=wifi
: > "$out/wifi.txt"
# Raw network data exists only in this pipe; helper emits a fixed allowlist of facts.
r 'cmd wifi status' | python3 "$helper" wifi > "$out/wifi.txt"
if grep -q '^connected=yes$' "$out/wifi.txt"; then
    record PASS 'framework Wi-Fi connected'
    if r 'ping -I wlan0 -c3 -W2 1.1.1.1' | python3 "$helper" ping >> "$out/wifi.txt"; then record PASS 'Wi-Fi ping 3/3'; else record FAIL 'Wi-Fi ping failed'; fi
    # Toybox netcat, DNS and HTTP only; request/response never go into an app/media player.
    if r "printf 'GET /generate_204 HTTP/1.0\r\nHost: connectivitycheck.gstatic.com\r\nConnection: close\r\n\r\n' | toybox nc -s \$(ip -4 -o addr show wlan0 | awk '{split(\$4,a,\"/\"); print a[1]; exit}') -w 5 -W 5 connectivitycheck.gstatic.com 80" | python3 "$helper" http >> "$out/wifi.txt"; then
        record PASS 'Wi-Fi HTTP 204'
    else record FAIL 'Wi-Fi HTTP 204 failed or Toybox nc unavailable'; fi
else record INFO 'Wi-Fi disconnected; credential delivery belongs to coordinator; network probes skipped'; fi
r 'cmd wifi list-scan-results' | python3 "$helper" scans >> "$out/wifi.txt"
record INFO 'scan count logged; no scan started, network names and addresses omitted'

fi

if selected camera_codec; then
section=camera_codec
: > "$out/camera_codec.txt"
# Inventory only: neither camera nor codec commands open a stream.
r 'cmd media.camera help' | python3 "$helper" camera_help >> "$out/camera_codec.txt"
cameras=$(r 'dumpsys media.camera' | python3 "$helper" cameras)
note "camera_count=$cameras"
if [[ $cameras =~ ^[0-9]+$ ]] && (( cameras >= 2 )); then record PASS 'at least two cameras enumerated'; else record FAIL 'two-camera prerequisite absent'; fi
r 'dumpsys media.player' | python3 "$helper" codecs >> "$out/camera_codec.txt" && record PASS 'four Venus AVC/HEVC encoders/decoders listed' || record FAIL 'Venus codec inventory incomplete'
r 'dumpsys media.audio_flinger' | python3 "$helper" fastmixer >> "$out/camera_codec.txt" && record PASS 'FastMixer present (inventory only)' || record FAIL 'FastMixer absent'
record INFO 'no camera capture, encode/decode, microphone or playback acceptance performed'

fi

# New hardware sections are opt-in; the default R13 run remains unchanged.
if selected media; then
section=media
: > "$out/media.txt"
# Refuse to overwrite a coordinator-owned recording. The directory is shell-private.
r 'test ! -e /data/local/tmp/a9-enc.mp4' || { record FAIL 'recording path already exists; preserve it'; exit 1; }
media_owned=1
marker="a9accept-$(python3 -c 'import secrets; print(secrets.token_hex(12))')"
r "log -t A9Accept $marker" >/dev/null
# AOSP screenrecord captures display video only, never a microphone/audio stream.
if r 'screenrecord --time-limit 5 --bit-rate 2000000 /data/local/tmp/a9-enc.mp4' >/dev/null; then
    if a pull /data/local/tmp/a9-enc.mp4 "$out/a9-enc.mp4" >/dev/null &&
       python3 "$helper" mp4 "$out/a9-enc.mp4" >> "$out/media.txt"; then
        record PASS 'H10 nonempty AVC MP4 structurally validated; exactly one video track and no audio'
    else record FAIL 'H10 recording missing, malformed, empty or not video-only'; exit 1; fi
else record FAIL 'H10 screenrecord failed'; exit 1; fi
codec_log() {
    r 'logcat -d -v brief -s A9Accept:I CCodec:V MediaCodec:V Codec2Client:V ACodec:V' |
        python3 "$helper" codec_event "$marker" "$1" >> "$out/media.txt"
}
if codec_log encoder; then record PASS 'H10 c2.v4l2.avc.encoder created during this recording';
else record FAIL 'H10 no fresh hardware encoder creation evidence'; fi
record INFO 'H10 HEVC untested: A17 screenrecord configures video/avc; --codec-name alone cannot select HEVC'

# Use the exact pulled and validated file for every path. No caller-supplied media.
# stagefright defaults to video; -o (audio playback), -a and -s are never used.
marker="a9accept-$(python3 -c 'import secrets; print(secrets.token_hex(12))')"
r "log -t A9Accept $marker" >/dev/null
if r 'command -v stagefright' >/dev/null; then
    if r 'stagefright -N c2.v4l2.avc.decoder -m 60 /data/local/tmp/a9-enc.mp4' |
       python3 "$helper" decoded >> "$out/media.txt"; then
        record PASS 'H09 stagefright decoded video frames without an audio output path'
    else record FAIL 'H09 stagefright failed or decoded no frames'; fi
    if codec_log decoder; then record PASS 'H09 fresh c2.v4l2.avc.decoder creation';
    else record FAIL 'H09 no fresh hardware decoder creation evidence'; fi
else
    # MediaProvider grants the player access through a content URI. Publish only
    # the host-validated silent bytes, then delete this one row in the EXIT trap.
    media_name="a9-accept-$marker.mp4"
    r "content insert --user 0 --uri content://media/external/video/media --bind _display_name:s:$media_name --bind mime_type:s:video/mp4 --bind relative_path:s:Movies/" >/dev/null
    media_uri=$(r "content query --user 0 --uri content://media/external/video/media --projection _id --where $(quote "_display_name='$media_name'")" |
        python3 "$helper" media_uri) || { record FAIL 'H09 cannot find published silent recording'; exit 1; }
    a shell "content write --user 0 --uri $(quote "$media_uri")" < "$out/a9-enc.mp4" >/dev/null
    if component=$(r "cmd package resolve-activity --brief --user 0 -a android.intent.action.VIEW -d $(quote "$media_uri") -t video/mp4" |
        python3 "$helper" player); then
        player_package=${component%%/*}
        if r "am start -W --user 0 -n $(quote "$component") -a android.intent.action.VIEW -d $(quote "$media_uri") -t video/mp4 -f 0x1" |
           python3 "$helper" activity; then
            sleep 7
            if codec_log decoder; then record PASS 'H09 player opened validated silent MP4 with c2.v4l2.avc.decoder';
            else record FAIL 'H09 player produced no fresh hardware decoder creation evidence'; fi
            record INFO 'H09 player path: hardware creation observed; decoded frame count unavailable'
        else record FAIL 'H09 video player failed to start'; fi
        r "am force-stop --user 0 $(quote "$player_package")" >/dev/null
        player_package=
    else record INFO 'H09 no video player/stagefright available; decode untested'; fi
fi
fi

if selected vulkan; then
section=vulkan
: > "$out/vulkan.txt"
if r 'cmd gpu vkjson' | python3 "$helper" vulkan >> "$out/vulkan.txt"; then
    record PASS 'D05 Vulkan device and driver enumerated (no rendering test)'
else record FAIL 'D05 Vulkan enumeration unavailable or no device'; fi
fi

if selected gnss; then
section=gnss
: > "$out/gnss.txt"
{ r 'service list' || true; r 'lshal --interface' || true; } | python3 "$helper" gnss_hal >> "$out/gnss.txt"
{ r 'dumpsys location' || true; } | python3 "$helper" location >> "$out/gnss.txt"
record INFO 'H06 GNSS HAL/provider state logged; no location request, enable or fix attempt'
fi

if selected clearkey; then
section=clearkey
: > "$out/clearkey.txt"
if { r 'dumpsys media.drm' || true; r 'service list' || true; r 'lshal --interface' || true; } |
   python3 "$helper" clearkey >> "$out/clearkey.txt"; then
    record PASS 'H19 ClearKey DRM plugin/factory listed (inventory only)'
else record FAIL 'H19 ClearKey plugin/factory not listed'; fi
fi

for residual in workspace dynamic_refresh frontlight_dedupe clearkey_decrypt decode_frames gnss_fix torch_af reader_keys; do
    if selected "$residual"; then
        section=$residual
        # The Python child owns UI/workspace/settings/media cleanup. Forward a
        # signal and wait for it before the existing shell EXIT restore runs.
        python3 "${helper%/*}/accept_residuals.py" "$residual" "$out" &
        residual_child=$!
        trap 'kill -TERM "$residual_child" 2>/dev/null || true; wait "$residual_child" || true; exit 143' INT TERM HUP
        residual_rc=0
        wait "$residual_child" || residual_rc=$?
        trap 'exit 130' INT
        trap 'exit 143' TERM HUP
        if (( residual_rc != 0 )); then record FAIL 'R20 section failed; its restoration finished'; fi
    fi
done
}

overall=0
child=
interrupted=0
stop_sections() {
    interrupted=1
    # The active section owns restoration; let its signal trap finish it.
    if [[ -n $child ]]; then kill -TERM "$child" 2>/dev/null || true; fi
}
trap stop_sections INT TERM HUP
# Preserve the established execution order, regardless of --only list order.
for item in eink light standby standby_image frontlight rtc wifi camera_codec media vulkan gnss clearkey workspace dynamic_refresh frontlight_dedupe clearkey_decrypt decode_frames gnss_fix torch_af reader_keys; do
    selected "$item" || continue
    (( ! interrupted )) || break
    run_section "$item" &
    child=$!
    rc=0
    wait "$child" || rc=$?
    if (( interrupted )); then
        # A trapped signal interrupts wait before the child's cleanup finishes.
        wait "$child" || true
        overall=1
        break
    fi
    child=
    (( rc == 0 )) || overall=1
done
(( ! interrupted )) || overall=1
printf 'Acceptance evidence: %s/summary.tsv\n' "$out"
exit "$overall"
