#!/usr/bin/env bash
# Coordinator-only. Adapted from release/flash-retaining-b.sh, A targets only.
# Default is HOST-ONLY validation. This worker never executes --write/--back.
set -euo pipefail
STEP='arguments'
trap 'rc=$?; echo "A RAM install failed at $STEP (rc=$rc); no automatic restore or slot change." >&2; exit "$rc"' ERR
HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
REPO=$(cd -- "$HERE/../.." && pwd)
BUNDLE=/share/build/los24-out/aram
WRITE=0 BACK=0 GROW=0
while (($#)); do
    case "$1" in
        --bundle) BUNDLE=${2:?}; shift;;
        --write) WRITE=1;;
        --grow-system-a) GROW=1;;
        --back) BACK=1;;
        -h|--help) echo 'install-a-ram.sh [--bundle DIR] [--write [--grow-system-a] | --back]'; exit 0;;
        *) echo "Unknown option/target; only fixed A destinations are supported: $1" >&2; exit 2;;
    esac
    shift
done
[[ $GROW == 0 || $BACK == 0 ]] || { echo '--grow-system-a cannot accompany --back' >&2; exit 2; }
[[ $WRITE == 0 || $BACK == 0 ]] || { echo 'Choose --write or --back' >&2; exit 2; }
if (( ! BACK )); then
    STEP='offline bundle check'
    python3 -B "$HERE/aram_plan.py" bundle "$BUNDLE"
    if (( ! WRITE )); then
        echo 'Host-only check complete; no phone accessed. PREPARATORY bundles cannot be installed.'
        exit 0
    fi
    # Refuse incomplete security/policy/SYSTEM integration before sourcing any
    # device tooling. Artifact filenames are not a proof of readiness.
    PLAN=$(python3 -B "$HERE/aram_plan.py" bundle "$BUNDLE" --ready --shell)
    while IFS=$'\t' read -r key path hash size; do
        printf -v "$key" '%s' "$path"
        printf -v "${key}_SHA" '%s' "$hash"
        printf -v "${key}_SIZE" '%s' "$size"
    done <<< "$PLAN"
fi
# Device code below is entered only with explicit coordinator --write/--back.
# Reuse the standard selected-device environment and existing exclusive lock.
. "$REPO/scripts/a9-env.sh"
a9_usb_lock
METADATA_RO_OWNED=0
cleanup_metadata_ro() {
    if (( METADATA_RO_OWNED )); then
        "$ADB" shell 'umount /metadata' || echo 'Owner must unmount temporary read-only /metadata' >&2
    fi
}
trap cleanup_metadata_ro EXIT
if (( BACK )); then
    STEP='returning to daily B'
    case "$(a9_adb_state)" in
        recovery)
            "$REPO/scripts/twrp.sh" bcb
            "$ADB" reboot bootloader;;
        device) "$ADB" reboot bootloader;;
        *)
            # An interrupted reboot-recovery may leave the BCB set while we
            # are still in bootloader. Clear it in unchanged recovery B first.
            a9_wait_fastboot no 180
            "$FB" set_active b
            [[ $(a9_fbvar current-slot) == b ]] || { echo 'B selection failed' >&2; exit 1; }
            "$FB" reboot recovery
            a9_wait_stable recovery 180
            "$REPO/scripts/twrp.sh" bcb
            "$ADB" reboot bootloader;;
    esac
    a9_wait_fastboot no 180
    "$FB" set_active b
    [[ $(a9_fbvar current-slot) == b ]] || { echo 'B selection failed' >&2; exit 1; }
    "$FB" reboot
    a9_wait_boot 600
    [[ $("$ADB" shell getprop ro.boot.slot_suffix | tr -d '\r\n') == _b ]]
    "$REPO/scripts/a9-health.sh"
    echo 'Returned to daily B; no B image written.'
    exit 0
fi
STEP='TWRP prerequisites'
a9_wait_stable recovery 30
# Keep the daily slot selected until every A image has passed readback. A
# partial install must not leave an already-selected, half-written A to boot.
[[ $("$ADB" shell getprop ro.boot.slot_suffix | tr -d '\r\n') == _b ]] || {
    echo 'Start in TWRP B with daily B selected; no A images written.' >&2; exit 1; }
# Enter TWRP manually via the owner's known route, never auto-decrypt personal
# Data or call the old B installer / golden restore / b-try scripts.
"$ADB" shell 'test -z "$(awk '\''$2=="/data" || $2=="/metadata" {print $2}'\'' /proc/mounts)"'
TMP=$(mktemp -d /tmp/a9-aram-install.XXXXXX)
# This private evidence directory is retained on success/failure for the owner.
echo "Owner evidence: $TMP"
# TWRP has no lpdump: copy the super metadata head (geometry + primary slots,
# well under 1 MiB) read-only and parse it with the host lpdump.
lpdump_slot() {
    local head
    head=$(mktemp "$TMP/super-head.XXXXXX")
    "$ADB" exec-out 'dd if=/dev/block/by-name/super bs=1048576 count=1 2>/dev/null' > "$head"
    [[ $(stat -c %s "$head") == 1048576 ]]
    lpdump --slot="$1" "$head"
}
# Optional, narrowly scoped LP metadata edits. No raw super writes or
# fastbootd logical image flashing. Snapshot state is independently checked.
capture_all_lp() {
    local dest=$1 count i
    mkdir -p "$dest"
    lpdump_slot 0 | tr -d '\r' > "$dest/lp0.txt"
    count=$(python3 -B "$HERE/aram_resize.py" count "$dest/lp0.txt")
    for ((i=1;i<count;i++)); do
        lpdump_slot "$i" | tr -d '\r' > "$dest/lp$i.txt"
    done
}
if (( GROW )); then
    STEP='A growth preflight, every LP metadata slot'
    capture_all_lp "$TMP/grow-before"
    # Read persistent snapshot state through a temporary read-only, no-journal-
    # replay metadata mount. Never mount Data or create/cancel/merge snapshots.
    # Failure is terminal; missing snapshot state/tool is not an idle proof.
    "$ADB" shell 'mount -t ext4 -o ro,noload /dev/block/by-name/metadata /metadata'
    METADATA_RO_OWNED=1
    "$ADB" shell 'test -f /metadata/ota/state && test -r /metadata/ota/state'
    if ! "$ADB" shell 'snapshotctl dump' > "$TMP/grow-before/snapshot.txt" 2>&1; then
        "$ADB" shell 'umount /metadata'
        METADATA_RO_OWNED=0
        echo 'snapshotctl could not prove idle; no LP edits performed' >&2
        exit 1
    fi
    "$ADB" shell 'umount /metadata'
    METADATA_RO_OWNED=0
    tr -d '\r' < "$TMP/grow-before/snapshot.txt" > "$TMP/snapshot.clean"
    mv "$TMP/snapshot.clean" "$TMP/grow-before/snapshot.txt"
    python3 -B "$HERE/aram_resize.py" plan "$TMP/grow-before" "$SYSTEM_SIZE" "$VENDOR_SIZE" > "$TMP/grow-plan.json"
    grow=$(python3 -c 'import json,sys; print(int(json.load(open(sys.argv[1]))["grow"]))' "$TMP/grow-plan.json")
    target=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["system_a_bytes"])' "$TMP/grow-plan.json")
    if (( grow )); then
        # Compare every B record after EACH edit; stop before the next edit if
        # a tool moved B. No attempt to restore changed LP metadata automatically.
        for operation in product_a system_ext_a system_a; do
            STEP="fastbootd LP edit $operation"
            "$ADB" reboot fastboot
            a9_wait_fastboot yes 180
            [[ $(a9_fbvar current-slot) == b ]] || { echo 'Daily B must remain selected during LP edits' >&2; exit 1; }
            [[ $(a9_fbvar is-userspace) == yes ]]
            [[ $(a9_fbvar snapshot-update-status) == none ]] || { echo 'Snapshot HAL state unknown or busy' >&2; exit 1; }
            case "$operation" in
                product_a|system_ext_a)
                    # Deletion is idempotent only when the fresh dump proves
                    # the partition absent; do not mask a fastboot failure.
                    if python3 -c 'import sys; sys.path.insert(0,sys.argv[1]); from aram_resize import slots; sys.exit(0 if sys.argv[3] in slots(__import__("pathlib").Path(sys.argv[2]))["parts"] else 1)' "$HERE" "$TMP/grow-before" "$operation"; then
                        "$FB" delete-logical-partition "$operation"
                    fi;;
                system_a) "$FB" resize-logical-partition system_a "$target";;
                *) echo 'Refused LP edit' >&2; exit 1;;
            esac
            "$FB" reboot recovery
            a9_wait_stable recovery 180
            [[ $("$ADB" shell getprop ro.boot.slot_suffix | tr -d '\r\n') == _b ]] || {
                echo 'Expected recovery B after LP edit; stopping' >&2; exit 1; }
            "$ADB" shell 'test -z "$(awk '\''$2=="/data" || $2=="/metadata" {print $2}'\'' /proc/mounts)"'
            capture_all_lp "$TMP/grow-after-$operation"
            intermediate=(); [[ $operation == system_a ]] || intermediate=(--intermediate)
            python3 -B "$HERE/aram_resize.py" compare "$TMP/grow-before" "$TMP/grow-after-$operation" "$target" "${intermediate[@]}"
        done
    fi
fi
STEP='fresh LP metadata and live A mappings'
lpdump_slot 0 > "$TMP/lp0.txt"
lpdump_slot 1 > "$TMP/lp1.txt"
"$ADB" shell "stat -Lc '%t:%T' /dev/block/by-name/super" > "$TMP/super-dev.txt"
# TWRP has no dmctl. Prove the live mapping from sysfs instead (dm name, sector
# count equal to the fresh LP size, sole slave = physical super), then render
# the LP extents in dmctl's table format for the unchanged fit check.
live_table() {
    local part=$1 out=$2 super_blk dm
    super_blk=$("$ADB" shell 'basename $(readlink -f /dev/block/by-name/super)' | tr -d '\r')
    dm=$("$ADB" shell "for d in /sys/block/dm-*; do [ \"\$(cat \$d/dm/name)\" = $part ] && echo \$d; done; true" | tr -d '\r')
    [[ -n $dm && $dm != *$'\n'* ]] || { echo "no unique live mapper for $part" >&2; return 1; }
    [[ $("$ADB" shell "ls $dm/slaves" | tr -d '\r') == "$super_blk" ]] || { echo "$part not on physical super" >&2; return 1; }
    python3 - "$TMP/lp0.txt" "$part" "$(tr -d '\r' < "$TMP/super-dev.txt")" "$("$ADB" shell "cat $dm/size" | tr -d '\r')" > "$out" <<'PY'
import re, sys
text, part, live = open(sys.argv[1]).read().replace('\r', ''), sys.argv[2], int(sys.argv[4])
dev = ':'.join(str(int(x, 16)) for x in sys.argv[3].split(':'))  # dmctl prints decimal
block = text.split('Name: ' + part + '\n', 1)[1].split('------------------------', 1)[0]
ext = [tuple(map(int, m)) for m in re.findall(r'(\d+) \.\. (\d+) linear super (\d+)', block)]
if not ext or ext[-1][1] + 1 != live: sys.exit('live mapper size differs from fresh LP ' + part)
for start, last, phys in ext: print(f'{start}-{last + 1}: linear, {dev} {phys}')
PY
}
live_table system_a "$TMP/table-system.txt"
live_table vendor_a "$TMP/table-vendor.txt"
tr -d '\r' < "$TMP/lp0.txt" > "$TMP/lp0.clean"
tr -d '\r' < "$TMP/lp1.txt" > "$TMP/lp1.clean"
tr -d '\r' < "$TMP/table-system.txt" > "$TMP/table-system.clean"
tr -d '\r' < "$TMP/table-vendor.txt" > "$TMP/table-vendor.clean"
python3 -B "$HERE/aram_plan.py" fit "$BUNDLE" "$TMP/lp0.clean" "$TMP/lp1.clean" \
    "$TMP/table-system.clean" "$TMP/table-vendor.clean" "$TMP/super-dev.txt" > "$TMP/fit.json"
cat "$TMP/fit.json"
# Never accepts an arbitrary partition/path. Optional growth above uses only LP
# commands; no raw super/Data/metadata dd or fastbootd vendor flash exists.
write_logical() {
    local part=$1 image=$2 want=$3 size=$4 got
    case "$part" in system_a|vendor_a) ;; *) echo 'Refused logical target' >&2; return 1;; esac
    STEP="checking $part size and mount state"
    "$ADB" shell "test \$(blockdev --getsize64 /dev/block/mapper/$part) -ge $size"
    "$ADB" shell "! grep -q '/dev/block/mapper/$part ' /proc/mounts"
    # Detect mounts under alternate aliases by matching the underlying dev_t.
    "$ADB" shell "dev=\$(stat -Lc '%t:%T' /dev/block/mapper/$part); for m in \$(awk '\$1 ~ /^\\/dev\\// {print \$1}' /proc/mounts); do test \"\$(stat -Lc '%t:%T' \"\$m\" 2>/dev/null)\" != \"\$dev\" || exit 1; done"
    STEP="RAM transfer $part"
    "$ADB" shell "test \$(df -Pk /tmp | awk 'NR==2 {print \$4}') -gt $((size / 1024 + 65536))"
    "$ADB" push "$image" /tmp/a9-aram-image
    STEP="write $part"
    "$ADB" shell "blockdev --setrw /dev/block/mapper/$part && dd if=/tmp/a9-aram-image of=/dev/block/mapper/$part bs=4M conv=fsync"
    STEP="readback $part"
    got=$("$ADB" shell "head -c $size /dev/block/mapper/$part | sha256sum" | tr -d '\r' | awk '{print $1}')
    [[ $got == "$want" ]] || { echo "$part readback differs; staying in recovery" >&2; return 1; }
    "$ADB" shell rm /tmp/a9-aram-image
}
write_logical system_a "$SYSTEM" "$SYSTEM_SHA" "$SYSTEM_SIZE"
write_logical vendor_a "$VENDOR" "$VENDOR_SHA" "$VENDOR_SIZE"
STEP='BCB prefix clear through existing helper'
# Only this existing helper may clear the bootloader_message prefix. VAB state
# and all other misc bytes are preserved; no arbitrary misc write option.
"$REPO/scripts/twrp.sh" bcb
STEP='bootloader A-only flashes'
"$ADB" reboot bootloader
a9_wait_fastboot no 180
[[ $(a9_fbvar current-slot) == b ]] || { echo 'Daily B must remain selected' >&2; exit 1; }
flash_a() {
    case "$1" in boot_a|dtbo_a) ;; *) echo 'Refused physical target' >&2; return 1;; esac
    [[ $(a9_fbvar is-userspace) == no ]] || { echo 'Bootloader required, not fastbootd' >&2; return 1; }
    "$FB" flash "$1" "$2"
}
flash_a boot_a "$BOOT"
flash_a dtbo_a "$DTBO"
# A9 bootloader offers no reliable readback: return to unchanged recovery and
# verify the exact image lengths on the actual A block devices before booting A.
STEP='recovery readback of boot_a/dtbo_a'
"$FB" reboot recovery
a9_wait_stable recovery 180
[[ $("$ADB" shell getprop ro.boot.slot_suffix | tr -d '\r\n') == _b ]] || {
    echo 'Expected unchanged recovery B; refusing A selection' >&2; exit 1; }
"$ADB" shell 'test -z "$(awk '\''$2=="/data" || $2=="/metadata" {print $2}'\'' /proc/mounts)"'
for key in BOOT DTBO; do
    part=boot_a; [[ $key != DTBO ]] || part=dtbo_a
    size_key=${key}_SIZE; hash_key=${key}_SHA
    got=$("$ADB" shell "head -c ${!size_key} /dev/block/by-name/$part | sha256sum" | tr -d '\r' | awk '{print $1}')
    [[ $got == "${!hash_key}" ]] || { echo "$part readback mismatch; staying in recovery" >&2; exit 1; }
done
# Re-capture LP state; direct A writes must not change any extent/metadata.
lpdump_slot 0 | tr -d '\r' > "$TMP/lp0-after.txt"
cmp "$TMP/lp0.clean" "$TMP/lp0-after.txt"
lpdump_slot 1 | tr -d '\r' > "$TMP/lp1-after.txt"
cmp "$TMP/lp1.clean" "$TMP/lp1-after.txt"
"$REPO/scripts/twrp.sh" bcb
STEP='selecting A'
"$ADB" reboot bootloader
a9_wait_fastboot no 180
[[ $(a9_fbvar current-slot) == b ]] || { echo 'Daily B must remain selected' >&2; exit 1; }
"$FB" set_active a
[[ $(a9_fbvar current-slot) == a ]] || { echo 'A selection failed' >&2; exit 1; }
"$FB" reboot
echo 'A RAM trial started. No automatic return timer; coordinator observes and invokes --back to return B.'
