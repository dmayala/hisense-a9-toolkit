#!/usr/bin/env bash
# Retaining mode of android-boot.sh. TWRP RAM delivery, B images only; no format,
# owner lease, observation timer, return-to-A trap or golden-image restoration.
set -euo pipefail
STEP='reading arguments'
trap 'rc=$?; printf "Retaining B install failed during %s (exit %s, line %s).\n" "$STEP" "$rc" "$LINENO" >&2; exit "$rc"' ERR
HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd -- "$HERE/../../.." && pwd)"
BOOT= VENDOR= SYSTEM= DTBO= WRITE=0
while (($#)); do
    case "$1" in
        --boot) BOOT=${2:?}; shift;;
        --vendor) VENDOR=${2:?}; shift;;
        --system) SYSTEM=${2:?}; shift;;
        --dtbo) DTBO=${2:?}; shift;;
        --write) WRITE=1;;
        *) echo 'usage: android-boot.sh --retain --boot FILE --vendor FILE --system FILE --dtbo FILE [--write]' >&2; exit 2;;
    esac
    shift
done
for name in BOOT VENDOR SYSTEM DTBO; do
    image=${!name}
    STEP="verifying $name image"
    [[ -f $image && -f $image.sha256 ]] || { echo "$name image or SHA256 missing: $image" >&2; exit 1; }
    want=$(awk '{print $1}' "$image.sha256")
    resolved=$(readlink -f -- "$image")
    got=$(sha256sum "$resolved" | awk '{print $1}')
    [[ $got == "$want" ]] || { echo "$name image SHA256 mismatch: $image" >&2; exit 1; }
    # Sidecars belong to the supplied bundle path; transfers and size checks
    # must use the regular target file, including when it lives on the NAS.
    printf -v "$name" '%s' "$resolved"
    printf -v "${name}_SHA" '%s' "$want"
done
STEP='checking retaining boot header'
python3 -I - "$BOOT" <<'PY'
import pathlib,struct,sys
b=pathlib.Path(sys.argv[1]).read_bytes()
assert b[:8]==b'ANDROID!' and struct.unpack_from('<I',b,40)[0]==2
tokens=(b[64:576].split(b'\0')[0]+b' '+b[608:1632].split(b'\0')[0]).split()
assert [t for t in tokens if t.startswith(b'a9_deadline=')]==[b'a9_deadline=0']
assert [t for t in tokens if t.startswith(b'qcom_pon.beacon=')]==[b'qcom_pon.beacon=0']
assert b'enforcing=1' in tokens
assert len(b)<=100663296
PY
if (( ! WRITE )); then
    echo 'Retaining B images verified offline. Add --write for the phone owner to install.'
    exit 0
fi
STEP='acquiring USB lock'
. "$REPO/scripts/a9-env.sh"
a9_usb_lock
case "$(a9_adb_state)" in
    device)
        STEP='entering TWRP A'
        [[ $("$ADB" shell getprop ro.boot.slot_suffix | tr -d '\r\n') == _a ]] || {
            echo 'Enter stock TWRP A via the documented recovery route first.' >&2; exit 1; }
        "$REPO/scripts/a9-health.sh" >/dev/null
        "$REPO/scripts/twrp.sh" enter
        ;;
    recovery) ;;
    *) echo 'Start in Android A or stock TWRP A.' >&2; exit 1;;
esac
STEP='waiting for TWRP A'
a9_wait_stable recovery 180
[[ $("$ADB" shell getprop ro.boot.slot_suffix | tr -d '\r\n') == _a ]] || {
    echo 'TWRP A required; B must be inactive for RAM delivery.' >&2; exit 1; }
for part in system vendor; do
    image=$SYSTEM; want=$SYSTEM_SHA
    if [[ $part == vendor ]]; then image=$VENDOR; want=$VENDOR_SHA; fi
    STEP="checking ${part}_b size and mount state"
    size=$(stat -c %s "$image")
    "$ADB" shell "test \$(blockdev --getsize64 /dev/block/mapper/${part}_b) -ge $size"
    "$ADB" shell "! grep -q '/dev/block/mapper/${part}_b ' /proc/mounts"
    STEP="pushing $part image to TWRP RAM"
    "$ADB" push "$image" /tmp/a9-retaining.img
    STEP="writing ${part}_b"
    "$ADB" shell "blockdev --setrw /dev/block/mapper/${part}_b && dd if=/tmp/a9-retaining.img of=/dev/block/mapper/${part}_b bs=4M conv=fsync"
    STEP="verifying ${part}_b readback"
    got=$("$ADB" shell "head -c $size /dev/block/mapper/${part}_b | sha256sum" | tr -d '\r' | awk '{print $1}')
    [[ $got == "$want" ]] || { echo "$part B readback mismatch; retaining recovery" >&2; exit 1; }
    STEP="removing $part image from TWRP RAM"
    "$ADB" shell rm /tmp/a9-retaining.img
done
STEP='clearing TWRP boot command'
"$REPO/scripts/twrp.sh" bcb
STEP='entering bootloader'
"$ADB" reboot bootloader
a9_wait_fastboot no 180
STEP='flashing dtbo_b'
"$FB" flash dtbo_b "$DTBO"
STEP='flashing boot_b'
"$FB" flash boot_b "$BOOT"
STEP='selecting slot B'
"$FB" set_active b
STEP='rebooting slot B'
"$FB" reboot
echo 'B installed and retained. No timed observation/return job was started; verify boot separately.'
