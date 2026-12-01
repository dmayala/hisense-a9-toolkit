#!/usr/bin/env bash
#
# write-public-boot.sh <boot.img> <a|b> — write a boot image to boot_<slot> FROM TWRP, with
# exact-length readback. A boot image with no deadline token (public) is refused unless a
# public-boot-gate.sh pass token for the CURRENT /data is younger than 30 min.
# Images with a deadline token on their cmdline (adbsafe, lab) need no token.
#
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=gate-lib.sh
. "$HERE/gate-lib.sh"
IMG=${1:-}; SLOT=${2:-}
[ -f "$IMG" ] && case "$SLOT" in a|b) :;; *) false;; esac || { echo "usage: $0 <boot.img> <a|b>"; exit 2; }
[ "$(a9_adb_state)" = recovery ] || { echo "REFUSE: run from TWRP (adb state '$(a9_adb_state)'); scripts/twrp.sh enter"; exit 1; }
cls=$(boot_class "$IMG")
[ "$cls" = invalid ] && { echo "REFUSE: $IMG is not an Android boot image"; exit 1; }
echo "boot image class: $cls"
if [ "$cls" = public ]; then
  if ! msg=$(token_check); then
    echo "REFUSE: STRANDING RISK (no-deadline boot without adb proof): $msg"
    echo "  make it safe: boot boot-adbsafe.img on this /data and run scripts/los24/public-boot-gate.sh --fix (writes the token), then return to TWRP and retry."
    exit 1
  fi
  echo "gate token: $msg"
fi
DEV=/dev/block/bootdevice/by-name/boot_$SLOT
size=$(stat -c %s "$IMG"); want=$(sha256sum "$IMG" | awk '{print $1}')
psz=$(adbsh "blockdev --getsize64 $DEV")
[ -n "$psz" ] && [ "$psz" -ge "$size" ] || { echo "REFUSE: boot_$SLOT is '$psz' bytes, image is $size"; exit 1; }
adbq push "$IMG" /tmp/a9-boot.img >/dev/null || { echo "push failed"; exit 1; }
adbsh "dd if=/tmp/a9-boot.img of=$DEV bs=4M conv=fsync 2>&1 | tail -1; sync" >/dev/null
got=$(adbsh "head -c $size $DEV | sha256sum" | awk '{print $1}')
adbsh "rm -f /tmp/a9-boot.img" >/dev/null
[ "$got" = "$want" ] || { echo "READBACK MISMATCH boot_$SLOT (${got:0:8} != ${want:0:8})"; exit 1; }
mkdir -p "$A9_HOME/runs/public-boot-gate"
python3 -I -c 'import json,sys,os;p=sys.argv[1];d=json.load(open(p)) if os.path.exists(p) else {};d[sys.argv[2]]={"sha":sys.argv[3],"class":sys.argv[4]};json.dump(d,open(p,"w"))' "$A9_HOME/runs/public-boot-gate/slots.json" "$SLOT" "${want:0:8}" "$cls"
echo "boot_$SLOT READBACK OK ${want:0:8} $size ($cls)"
