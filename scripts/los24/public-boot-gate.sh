#!/usr/bin/env bash
#
# public-boot-gate.sh — prove adb survives a boot with NO deadline (the public RC2 boot).
#
# Runs in TWO places, same checks, same token:
#   * TWRP (adb state recovery, root, /data decrypted) on a /data that has been booted once.
#     The better place: no extra boot. Reads the persisted stores straight from /data.
#   * Android on the adbsafe image (root adb) — the only way for a FRESH, just-formatted /data
#     (never booted: no persistent_properties yet), which must boot adbsafe first.
# Exit 0 = every check passed and a pass token for THIS /data was written; 1 = a named
# stranding case; 2 = cannot run (wrong mode, fresh /data, unreadable). Never touches the phone
# except `sync`, and (with --fix) the properties/key file named below.
#
#   public-boot-gate.sh [--fix]
#
# What decides adb at a public boot (frameworks/base AdbService.java:253-262, adbd tradeinmode doc):
#   * persist.sys.usb.config in /data/property/persistent_properties must contain "adb":
#     AdbService.systemReady() derives mIsAdbUsbEnabled from it, OVERWRITES Settings.Global
#     adb_enabled with it and starts adbd from it (so adb_enabled in the settings XML is
#     irrelevant at boot: reported as a note, not a failure). UsbDeviceManager.java:1068 writes
#     exactly "adb" when the user toggles USB debugging, so --fix writes "adb".
#   * trade-in mode needs ADB disabled (condition 1 in adb_tradeinmode.md): with adb persisted,
#     unprovisioned settings do not trigger it. A persisted persist.adb.tradeinmode of 1 or 2
#     does restrict adbd, so that is a failure; so is an armed /metadata/tradeinmode/wipe.
#   * the host key in /data/misc/adb/adb_keys (owner 1000:2000, mode 640, label adb_keys_file).
# Why persisted state is read from persistent_properties, not getprop: the adbsafe ramdisk
# (/force_debuggable + /adb_debug.prop) sets persist.sys.usb.config=adb as an ordinary,
# NON-persisted property, so getprop shows adb on a store that does not contain it (case 3).
#
# --fix from TWRP is limited to the property store and adb_keys (settings XML, possibly ABX, is
# only read, never written). The property file is rewritten IN PLACE (same inode, so owner, mode
# and SELinux label stay) from a host-side protobuf edit (persist-edit.py); the old file is
# kept in runs/public-boot-gate/ on the host; owner/mode/label are compared before and after.
#
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=gate-lib.sh
. "$HERE/gate-lib.sh"
FIX=0; [ "${1:-}" = "--fix" ] && FIX=1
HOSTKEY="${A9_HOST_ADBKEY:-$HOME/.android/adbkey.pub}"
KEYS=/data/misc/adb/adb_keys
PROPS=/data/property/persistent_properties
FAILS=()

fail() { # fail <case> <what> <make-it-safe command>
  FAILS+=("$1"); echo "  FAIL [$1] $2"; echo "       fix: $3"; }
ok() { echo "  ok   $1"; }
note() { echo "  note $1"; }
twrp() { [ "$GMODE" = recovery ]; }

# settings value: Android = `settings get`; TWRP = the settings XML (text or ABX) decoded on the host
sget() { # sget global|secure <name>
  if twrp; then
    local f=/data/system/users/0/settings_$1.xml
    adbsh "base64 $f" | "$HERE/abx-decode.py" 2>/dev/null | sed -n "s/^$2=//p" | head -1
  else adbsh "settings get $1 $2"; fi
}

run_checks() {
  FAILS=()
  GMODE=$(a9_adb_state)
  case "$GMODE" in device) GMODE=android;; recovery) :;;
    *) echo "GATE: phone not in Android adb or TWRP (adb state '$GMODE'). Run from TWRP (booted-once /data) or on the adbsafe boot."; exit 2;; esac
  [ "$(adbsh "id -u")" = 0 ] || { echo "GATE: adb shell is not root: not TWRP and not the adbsafe boot. Use TWRP, or boot boot-adbsafe.img first (a9-recover skill)."; exit 2; }
  [ -r "$HOSTKEY" ] || { echo "GATE: host adb public key $HOSTKEY not found (set A9_HOST_ADBKEY)"; exit 2; }
  if [ "$(adbsh "[ -f $PROPS ] && echo yes")" != yes ]; then
    echo "GATE: $PROPS missing: /data has never booted Android (fresh format) or is not mounted. Take the adbsafe first-boot path (a9-escape.sh write-boot boot-adbsafe.img, boot, provision, run this on adbsafe)."; exit 2; fi
  PERSIST=$(adbsh "base64 $PROPS" | "$HERE/persist-decode.py" 2>/dev/null) || { echo "GATE: cannot decode $PROPS"; exit 2; }
  pget() { printf '%s\n' "$PERSIST" | sed -n "s/^$1=//p" | head -1; }
  echo "  (mode: $GMODE)"

  uc=$(pget persist.sys.usb.config)
  if twrp; then hint="--fix (writes it into $PROPS)"; live=""; else hint="adb shell setprop persist.sys.usb.config adb   (or --fix)"; live=" (live getprop='$(adbsh "getprop persist.sys.usb.config")' is only the adbsafe ramdisk override)"; fi
  case ",$uc," in *,adb,*) ok "persisted persist.sys.usb.config='$uc'";;
    *) fail "case3" "persisted persist.sys.usb.config='$uc' lacks adb$live; a public boot comes up MTP-only" "$hint";; esac
  tim=$(pget persist.adb.tradeinmode)
  case "${tim:-0}" in 1|2) fail "case1" "persist.adb.tradeinmode=$tim (1 = trade-in mode: adbd restricted and keys ignored; 2 = evaluation = factory reset on reboot)" "--fix (sets persist.adb.tradeinmode=0)";;
    *) ok "persist.adb.tradeinmode='${tim:-unset}'";; esac
  [ "$(adbsh "[ -e /metadata/tradeinmode/wipe ] && echo armed")" = armed ] && fail "case1" "/metadata/tradeinmode/wipe exists: first-stage init will wipe the phone at the next boot" "rm /metadata/tradeinmode/wipe from TWRP (no --fix: deleting a wipe marker is your decision)"
  if ! twrp; then
    tg=$(adbsh "tradeinmode getstatus 2>&1" | tr '\n' ' ')
    if printf '%s' "$tg" | grep -qiE '(^|[^a-z])(foyer|evaluation)([^a-z]|$)'; then fail "case1" "tradeinmode getstatus reports trade-in active: $tg" "setprop persist.adb.tradeinmode 0 (or --fix)"; else ok "tradeinmode getstatus not active ('${tg:0:60}')"; fi
  fi
  # Settings are informational: at a public boot AdbService overwrites adb_enabled from the persisted
  # usb config, and trade-in mode needs ADB disabled, so these cannot strand a phone with adb persisted.
  for spec in "global adb_enabled" "global device_provisioned" "secure user_setup_complete"; do
    v=$(sget ${spec}); [ "$v" = 1 ] && ok "${spec#* }=1" || note "${spec#* }='${v:-unreadable}' (informational: adb comes from persist.sys.usb.config, trade-in mode needs adb off)"
  done
  hk=$(awk '{print $1}' "$HOSTKEY" | head -1)
  if [ -n "$hk" ] && adbsh "cat $KEYS" | grep -qF "$hk"; then ok "host adb key present in $KEYS"
  else fail "case2" "host adb key missing from $KEYS (a user-build adbd would show 'unauthorized' or CLSE)" "append $HOSTKEY to $KEYS, chown 1000:2000, chmod 640   (or --fix)"; fi
  meta=$(adbsh "stat -c '%u %g %a %C' $KEYS")
  # AOSP: adbd/AdbDebuggingManager own /data/misc/adb as system:shell (1000:2000), file 0640, label adb_keys_file
  want="1000 2000 640 u:object_r:adb_keys_file:s0"
  if [ "$meta" = "$want" ]; then ok "adb_keys owner/mode/label '$meta'"
  elif twrp && [ "$(printf '%s' "$meta" | cut -d' ' -f1-3)" = "1000 2000 640" ] && ! printf '%s' "$meta" | grep -q 'u:object_r:'; then
    note "adb_keys owner/mode ok, label not readable in TWRP ('$meta'); Android relabels /data/misc/adb at boot"
  else fail "case2" "adb_keys owner/mode/label is '$meta', want '$want'" "chown 1000:2000 $KEYS; chmod 640 $KEYS; restorecon $KEYS   (or --fix)"; fi
}

fix_props() { # TWRP: edit persistent_properties in place, host-side protobuf
  local args=() b64 new bak pm1 pm2
  case ",$uc," in *,adb,*) :;; *) args+=("persist.sys.usb.config=adb");; esac
  case "${tim:-0}" in 1|2) args+=("persist.adb.tradeinmode=0");; esac
  [ ${#args[@]} -gt 0 ] || return 0
  mkdir -p "$GATE_DIR"; new=$(mktemp); bak="$GATE_DIR/persistent_properties.$(date +%Y%m%d-%H%M%S).bak"
  b64=$(adbsh "base64 $PROPS")
  printf '%s' "$b64" | base64 -d > "$bak" 2>/dev/null
  printf '%s' "$b64" | "$HERE/persist-edit.py" "${args[@]}" | base64 -d > "$new" || { echo "  --fix: cannot edit $PROPS (backup $bak)"; rm -f "$new"; return 1; }
  [ -s "$new" ] || { echo "  --fix: edited property file is empty; not writing"; rm -f "$new"; return 1; }
  pm1=$(adbsh "stat -c '%u %g %a %C' $PROPS")
  adbq push "$new" /tmp/a9-persist.new >/dev/null 2>&1 || { echo "  --fix: push failed"; rm -f "$new"; return 1; }
  rm -f "$new"
  # in place (cat >): same inode, so owner/mode/label stay; a rename would need a relabel TWRP may not do
  adbsh "cat /tmp/a9-persist.new > $PROPS; sync; rm -f /tmp/a9-persist.new" >/dev/null
  pm2=$(adbsh "stat -c '%u %g %a %C' $PROPS")
  echo "  --fix: wrote ${args[*]} to $PROPS (previous copy: $bak; owner/mode/label '$pm1' -> '$pm2')"
  [ "$pm1" = "$pm2" ] || echo "  --fix: WARNING owner/mode/label changed"
}

fix_keys() {
  if ! adbsh "cat $KEYS" | grep -qF "$(awk '{print $1}' "$HOSTKEY" | head -1)"; then
    adbq push "$HOSTKEY" /data/local/tmp/a9-hostkey.pub >/dev/null 2>&1 || adbq push "$HOSTKEY" /tmp/a9-hostkey.pub >/dev/null 2>&1
    S "[ -d /data/misc/adb ] || { mkdir -p /data/misc/adb; chown 1000:2000 /data/misc/adb; chmod 2750 /data/misc/adb; }; cat /data/local/tmp/a9-hostkey.pub /tmp/a9-hostkey.pub 2>/dev/null >> $KEYS; rm -f /data/local/tmp/a9-hostkey.pub /tmp/a9-hostkey.pub"
  fi
  S "chown 1000:2000 $KEYS; chmod 640 $KEYS; restorecon $KEYS 2>/dev/null || chcon u:object_r:adb_keys_file:s0 $KEYS 2>/dev/null; true"
}

echo "== public-boot-gate"
run_checks
if [ ${#FAILS[@]} -gt 0 ] && [ $FIX = 1 ]; then
  echo "== --fix ($GMODE)"
  S() { adbsh "$1" >/dev/null; }
  if twrp; then fix_props
  else
    S "setprop persist.sys.usb.config adb"
    S "setprop persist.adb.tradeinmode 0"
    S "settings put global adb_enabled 1"; S "settings put global device_provisioned 1"; S "settings put secure user_setup_complete 1"
  fi
  fix_keys
  S sync
  echo "== re-verify"; run_checks
fi
if [ ${#FAILS[@]} -gt 0 ]; then
  echo "GATE FAIL: STRANDING RISK ($(printf '%s ' "${FAILS[@]}")). Do NOT boot a no-deadline image. Stay in $GMODE; re-run with --fix."
  rm -f "$GATE_TOKEN"; exit 1
fi
adbsh sync >/dev/null; adbsh sync >/dev/null
mkdir -p "$GATE_DIR"
id=$(data_id); boot=$(adbsh "cat /proc/sys/kernel/random/boot_id")
[ -n "$id" ] || { echo "GATE: cannot read the /data id (f2fs superblock UUID); no token written"; exit 2; }
python3 -I -c 'import json,sys,time;json.dump({"data_id":sys.argv[1],"boot_id":sys.argv[2],"time":time.time(),"mode":sys.argv[4]},open(sys.argv[3],"w"))' "$id" "$boot" "$GATE_TOKEN" "$GMODE"
echo "GATE PASS: adb will survive a public boot on this /data ($id, checked from $GMODE). Token valid ${GATE_MAX_AGE}s: $GATE_TOKEN"
