#!/usr/bin/env bash
#
# run-tests.sh — offline tests of the flashing scripts against a fake phone
# (tests/fake-bin: adb, fastboot, lsusb simulated from a JSON state file).
# No phone, no network; never touches a real device (PATH is replaced).
#
# Fixtures: two small ext4 images built from the real v6 (crDroid key) and the
# testkey image in ~/a9-assets/roms/a16, holding only what the scripts read
# (build.prop, plat_mac_permissions.xml, framework-res.apk, netbpfload.rc).
#
# Usage: tests/run-tests.sh        (about 2 minutes; exit 0 = all passed)
#
set -uo pipefail
T="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; A9="$(dirname "$T")"
R=${A9_ROMS:-$HOME/a9-assets/roms/a16}
V6=$R/a9-los23.2-dozeoff-gapps-20260603-hwcguard-v6.img
TK=$R/a9-los23.2-testkey-mochibuilds-20260823-hwcguard.img
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
PASS=0; FAILN=0
pass() { echo "  PASS  $1"; PASS=$((PASS + 1)); }
fail() { echo "  FAIL  $1"; FAILN=$((FAILN + 1)); }

# ---------------------------------------------------------------- fixtures
fixture() { # fixture <src.img> <out.img>
  local d="$W/fx-$(basename "$2" .img)"; mkdir -p "$d/system/etc/selinux" "$d/system/framework" "$d/system/etc/init" "$d/system/etc/vintf" "$d/system/system_ext/apex"
  for f in build.prop etc/selinux/plat_mac_permissions.xml framework/framework-res.apk etc/init/netbpfload.rc; do
    debugfs -R "dump /system/$f $d/system/$f" "$1" >/dev/null 2>&1
  done
  for m in $(debugfs -R "ls /system/etc/vintf" "$1" 2>/dev/null | grep -o 'compatibility_matrix\.[0-9]*\.xml' | sort -u); do
    debugfs -R "dump /system/etc/vintf/$m $d/system/etc/vintf/$m" "$1" >/dev/null 2>&1
  done
  for a in $(debugfs -R "ls /system/system_ext/apex" "$1" 2>/dev/null | grep -o 'com\.android\.vndk\.v[0-9]*\.apex' | sort -u); do : > "$d/system/system_ext/apex/$a"; done
  mke2fs -q -t ext4 -d "$d" "$2" 96M >/dev/null 2>&1 && sha256sum "$2" | sed "s|  .*|  $(basename "$2")|" > "$2.sha256"
}
echo "== building fixtures"
fixture "$V6" "$W/v6.img" && fixture "$TK" "$W/testkey.img" || { echo "fixture build failed"; exit 1; }
mkdir -p "$W/files"; cp "$W/fx-v6/system/framework/framework-res.apk" "$W/fx-v6/system/etc/selinux/plat_mac_permissions.xml" "$W/files/"
printf 'ANDROID!' > "$W/boot.img"; head -c 32 /dev/zero >> "$W/boot.img"; printf '\002\000\000\000' >> "$W/boot.img"; head -c 4096 /dev/zero >> "$W/boot.img"

# isolated A9_HOME: runs/ and the lock go to the temp dir, data/ is the real one
mkdir -p "$W/home"; ln -s "$A9/scripts" "$W/home/scripts"; ln -s "$A9/data" "$W/home/data"
export A9_HOME="$W/home" XDG_RUNTIME_DIR="$W" PATH="$T/fake-bin:$PATH" A9_SETTLE=0 A9_BOOT_TIMEOUT=20 \
       FAKE_FILES="$W/files" FAKE_LOG="$W/calls.log" FAKE_STATE="$W/state.json" ANDROID_SERIAL=FAKE0001 A9_SERIAL=FAKE0001 FAKE_SERIAL=FAKE0001
S="$A9/scripts"
reset() { echo "{\"mode\":\"android\",\"slot\":\"${1:-a}\",\"boot_ok\":{\"a\":true,\"b\":${2:-true}}}" > "$FAKE_STATE"; : > "$FAKE_LOG"; }
state() { python3 -I -c "import json,sys;print(eval(sys.argv[1],{},json.load(open('$FAKE_STATE'))))" "$1"; }

echo "== edl write guard"
mkdir -p "$W/edlbin"; printf '#!/bin/sh\necho FAKE-EDL "$@"\n' > "$W/edlbin/edl"; chmod +x "$W/edlbin/edl"
for c in "w persist" "w devinfo" "w diag" "w modemst1" "w abl_a" "w xbl_b" "ws 0" "wl d" "e misc" "qfil a b c"; do
  PATH="$W/edlbin:$PATH" LOADER=/dev/null "$S/edl" $c x >/dev/null 2>&1; [ $? = 3 ] && pass "edl refuses '$c'" || fail "edl did not refuse '$c'"
done
touch "$W/loader"
PATH="$W/edlbin:$PATH" LOADER="$W/loader" "$S/edl" w super x 2>&1 | grep -q FAKE-EDL && pass "edl allows 'w super'" || fail "edl blocked 'w super'"
PATH="$W/edlbin:$PATH" LOADER="$W/loader" A9_EDL_ALLOW_BOOTCHAIN=1 "$S/edl" w abl_a x 2>&1 | grep -q FAKE-EDL && pass "edl allows abl_a with A9_EDL_ALLOW_BOOTCHAIN=1" || fail "opt-in ignored"
PATH="$W/edlbin:$PATH" EDL_RAW=1 "$S/edl" w persist x >/dev/null 2>&1; [ $? = 3 ] && pass "EDL_RAW=1 does not bypass the guard" || fail "EDL_RAW bypassed the guard"

echo "== a9-compat"
reset a
"$S/a9-compat.sh" "$W/v6.img" >/dev/null && pass "v6 compatible with (fake) running v6" || fail "v6 refused"
"$S/a9-compat.sh" "$W/testkey.img" >/dev/null; [ $? = 1 ] && pass "testkey image refused (platform key)" || fail "testkey image not refused"
out=$("$S/a9-compat.sh" "$W/testkey.img" --against "$W/v6.img"); printf '%s' "$out" | grep -q "REFUSE: platform key differs" && pass "--against image works" || fail "--against"

echo "== flash-test-b"
reset a
"$S/flash-test-b.sh" "$W/v6.img" >/dev/null && ! grep -qE "fastboot (flash|set_active)|adb reboot" "$FAKE_LOG" && pass "check mode passes and writes nothing" || fail "check mode"
reset b
"$S/flash-test-b.sh" "$W/v6.img" >/dev/null 2>&1; [ $? = 1 ] && pass "refuses when the phone is on slot b" || fail "did not refuse on slot b"
reset a
"$S/flash-test-b.sh" "$W/testkey.img" >/dev/null 2>&1; [ $? = 1 ] && ! grep -q "fastboot flash" "$FAKE_LOG" && pass "refuses a key-changing image, nothing flashed" || fail "testkey image flashed or not refused"
reset a
"$S/flash-test-b.sh" "$W/v6.img" --write --no-readback >/dev/null 2>&1; rc=$?
[ $rc = 0 ] && [ "$(state 'written')" = "['system_b']" ] && [ "$(state 'slot')" = b ] && pass "write: only system_b written, ends on slot b" || fail "write path (rc $rc, written $(state 'written'), slot $(state 'slot'))"
grep -E "fastboot flash .*_a|set_active a" "$FAKE_LOG" >/dev/null && fail "write path touched slot a" || pass "write path never touches slot a"
reset a
"$S/flash-test-b.sh" "$W/v6.img" --boot "$W/boot.img" --write --no-readback >/dev/null 2>&1
[ "$(state 'written')" = "['boot_b', 'system_b']" ] && pass "--boot writes boot_b (bootloader) then system_b (fastbootd)" || fail "--boot (written $(state 'written'))"
reset a
"$S/flash-test-b.sh" --boot "$W/boot.img" --write --no-readback >/dev/null 2>&1
[ "$(state 'written')" = "['boot_b']" ] && pass "try-boot: boot_b only, system untouched" || fail "try-boot (written $(state 'written'))"
reset a false
timeout 900 "$S/flash-test-b.sh" "$W/v6.img" --write --no-readback >/dev/null 2>&1; rc=$?
[ $rc = 1 ] && [ "$(state 'slot')" = a ] && [ "$(state 'mode')" = android ] && pass "B fails to boot -> returns to slot a by itself" || fail "fallback (rc $rc, slot $(state 'slot'), mode $(state 'mode'))"
reset a
"$S/flash-test-b.sh" "$W/v6.img" --write --back >/dev/null 2>&1; rc=$?
[ $rc = 0 ] && [ "$(state 'slot')" = a ] && pass "--back (with readback) passes and returns to slot a" || fail "--back (rc $rc, slot $(state 'slot'))"
ls "$W/home/runs/" 2>/dev/null | grep -q flash-test-b && pass "run dirs written under runs/" || fail "no run dir"

echo "== promote-b-to-a"
reset a; "$S/flash-test-b.sh" "$W/v6.img" --write >/dev/null 2>&1
"$S/promote-b-to-a.sh" "$W/v6.img" >/dev/null 2>&1 && pass "promote check passes after a tested flash" || fail "promote check"
"$S/promote-b-to-a.sh" "$W/testkey.img" >/dev/null 2>&1; [ $? = 1 ] && pass "promote refuses an image that is not on system_b" || fail "promote accepted an untested image"
"$S/promote-b-to-a.sh" "$W/v6.img" --write >/dev/null 2>&1; rc=$?
[ "$(state 'slot')" = a ] && [ "$(state 'written')" = "['system_b', 'system_a']" ] && pass "promote writes system_a and ends on slot a" || fail "promote (rc $rc, written $(state 'written'), slot $(state 'slot'))"

echo "== usb lock"
( exec 9>"$W/a9-usb.lock"; flock 9; sleep 5 ) & sleep 1
reset a; "$S/flash-test-b.sh" "$W/v6.img" --write --no-readback >/dev/null 2>&1; rc=$?
[ $rc = 3 ] && pass "second writer refused while the USB lock is held" || fail "lock not enforced (rc $rc)"
wait
"$(dirname "$0")/test-usb-lock-adb-server.sh" && pass "lock released although an adb server was spawned under it" || fail "adb server keeps the USB lock"
"$(dirname "$0")/test-usb-lock-children.sh" >/dev/null && pass "lock released after kill -9 although children (tee, sleep, subshell) survive" || fail "surviving children keep the USB lock"
"$(dirname "$0")/test-usb-lock-edl.sh" >"$W/lock-edl.out" 2>&1 && pass "every EDL/reboot script takes the USB lock (rc 3 when held); nested scripts inherit it" || { fail "EDL/reboot scripts and the USB lock"; sed "s/^/    /" "$W/lock-edl.out"; }

echo "== flash-recovery"
mkrec() { python3 -I -c "
import struct,sys
h=bytearray(4096); h[:8]=b'ANDROID!'; struct.pack_into('<I',h,36,4096); struct.pack_into('<I',h,40,2); struct.pack_into('<I',h,1632,int(sys.argv[2]))
open(sys.argv[1],'wb').write(bytes(h)+bytes(8192))" "$1" "$2"; sha256sum "$1" | sed "s|  .*|  $(basename "$1")|" > "$1.sha256"; }
mkrec "$W/twrp-good.img" 88722; mkrec "$W/twrp-new.img" 88722; mkrec "$W/twrp-bad.img" 88722; mkrec "$W/twrp-nodtbo.img" 0
# the real abl-check (Unicorn, real ABL) has its own suite, tests/abl-check-tests.sh; stub it here
printf '#!/bin/sh\necho "abl-check $*" >> "$FAKE_LOG"\nexit ${FAKE_ABL_RC:-0}\n' > "$W/abl-check-stub"; chmod +x "$W/abl-check-stub"
export A9_ABL_CHECK="$W/abl-check-stub"
reset a; FAKE_ABL_RC=1 "$S/flash-recovery.sh" "$W/twrp-new.img" --rollback "$W/twrp-good.img" --write >/dev/null 2>&1; rc=$?
[ $rc = 1 ] && grep -q "abl-check $W/twrp-new.img recovery" "$FAKE_LOG" && ! grep -q "fastboot flash" "$FAKE_LOG" && pass "abl-check failure stops the flash before any write" || fail "abl-check failure ignored (rc $rc)"
reset a; "$S/flash-recovery.sh" "$W/twrp-nodtbo.img" --rollback "$W/twrp-good.img" >/dev/null 2>&1; [ $? = 1 ] && pass "refuses an image without recovery_dtbo" || fail "accepted an image without recovery_dtbo"
reset a; "$S/flash-recovery.sh" "$W/twrp-new.img" --rollback "$W/twrp-good.img" >/dev/null 2>&1 && ! grep -q "fastboot flash" "$FAKE_LOG" && pass "check mode writes nothing" || fail "check mode"
reset a; python3 -I -c "import json;p='$FAKE_STATE';d=json.load(open(p));d['mode']='bootloader';json.dump(d,open(p,'w'))"
"$S/flash-recovery.sh" "$W/twrp-new.img" --rollback "$W/twrp-good.img" >/dev/null 2>&1; [ $? = 0 ] && pass "flash-recovery check passes from bootloader fastboot (a9-escape flash-recovery path)" || fail "flash-recovery check refused in bootloader mode"
reset a; "$S/flash-recovery.sh" "$W/twrp-new.img" --rollback "$W/twrp-good.img" --write >/dev/null 2>&1; rc=$?
[ $rc = 0 ] && [ "$(state 'written')" = "['recovery_a', 'recovery_b']" ] && [ "$(state 'mode')" = android ] && pass "writes both recovery slots, verifies in TWRP, returns to Android" || fail "recovery write (rc $rc, written $(state 'written'), mode $(state 'mode'))"
reset a; ( # simulate the human: once the bad recovery sits unauthorized, enter the bootloader by hand
  for i in $(seq 1 60); do grep -q recovery_unauth "$FAKE_STATE" && { sleep 2; python3 -I -c "import json;p='$FAKE_STATE';d=json.load(open(p));d['mode']='bootloader';json.dump(d,open(p,'w'))"; break; }; sleep 1; done ) &
A9_HUMAN_WAIT=60 "$S/flash-recovery.sh" "$W/twrp-bad.img" --rollback "$W/twrp-good.img" --write >/dev/null 2>&1; rc=$?; wait
[ $rc = 1 ] && [ "$(state 'written')" = "['recovery_a', 'recovery_b', 'recovery_a', 'recovery_b']" ] && [ "$(state 'hash')" != "" ] && [ "$(state 'mode')" = android ] && pass "unauthorized recovery -> rolls back to the good image" || fail "rollback (rc $rc, written $(state 'written'), mode $(state 'mode'))"
grep -q "flash recovery" "$FAKE_LOG" && ! awk '/reboot fastboot/{f=1} /reboot bootloader/{f=0} f && /flash recovery/' "$FAKE_LOG" | grep -q . && pass "never flashes recovery from fastbootd" || fail "flashed recovery from fastbootd"

echo "== device registry (local/device.json)"
REG="$W/reg.json"; reset a
r=$(env -u A9_SERIAL A9_DEVICE_JSON="$REG" bash -c ". $S/a9-env.sh; echo \$A9_SERIAL")
[ "$r" = FAKE0001 ] && [ "$(python3 -I -c "import json;print(json.load(open('$REG'))['default'])")" = FAKE0001 ] && pass "first run records the only A9 as default" || fail "first-run registry ($r)"
FAKE_EXTRA_A9=FAKE0002 A9_DEVICE_JSON="$REG" "$S/a9-devices.sh" scan >/dev/null 2>&1
r=$(env -u A9_SERIAL A9_DEVICE_JSON="$REG" bash -c ". $S/a9-env.sh; echo \$A9_SERIAL")
[ "$r" = FAKE0001 ] && pass "a second A9 is recorded but the default stays" || fail "default changed ($r)"
r=$(env -u A9_SERIAL A9_DEVICE=a9-2 A9_DEVICE_JSON="$REG" bash -c ". $S/a9-env.sh; echo \$A9_SERIAL")
[ "$r" = FAKE0002 ] && pass "A9_DEVICE=a9-2 selects the second phone" || fail "A9_DEVICE by name ($r)"
r=$(env -u A9_SERIAL A9_DEVICE=nosuch A9_DEVICE_JSON="$REG" bash -c ". $S/a9-env.sh; echo \$A9_SERIAL" 2>/dev/null)
case "$r" in unknown-A9_DEVICE-*) pass "unknown A9_DEVICE targets nothing (no fallback to any phone)" ;; *) fail "unknown A9_DEVICE resolved to '$r'" ;; esac
A9_DEVICE_JSON="$REG" "$S/a9-devices.sh" use a9-2 >/dev/null && r=$(env -u A9_SERIAL A9_DEVICE_JSON="$REG" bash -c ". $S/a9-env.sh; echo \$A9_SERIAL")
[ "$r" = FAKE0002 ] && pass "a9-devices.sh use switches the default" || fail "use ($r)"

echo "== gsi-check"
"$S/gsi-check.sh" "$W/v6.img" --no-phone >/dev/null && pass "gsi-check: v6 fixture has no blocking failure" || fail "gsi-check v6"


echo "== public-boot gate + a9-escape (the three historical no-adb strandings)"
L="$A9/scripts/los24"; export A9_TWRP_SH="$W/twrp-stub.sh"
printf '#!/bin/sh\necho TWRP-EXIT >> "$FAKE_LOG"\npython3 -I -c "import json;p=\\"$FAKE_STATE\\";d=json.load(open(p));d[\\"mode\\"]=\\"android\\";json.dump(d,open(p,\\"w\\"))"\n' > "$W/twrp-stub.sh"; chmod +x "$W/twrp-stub.sh"
printf 'AAAAB3HOSTKEYDATA test@host\n' > "$W/hostkey.pub"; export A9_HOST_ADBKEY="$W/hostkey.pub"
python3 -I - "$W" <<'PY'
import sys
w = sys.argv[1]
b = bytearray(b'ANDROID!' + bytes(8184)); c = b'a9_deadline=600 androidboot.a9_deadline=r140'; b[64:64+len(c)] = c
open(w + '/boot-escaping.img', 'wb').write(b)
open(w + '/boot-public.img', 'wb').write(b'ANDROID!' + bytes(8184))
PY
GOOD='{"uid":0,"persist":{"persist.sys.usb.config":"adb"},"settings":{"adb_enabled":"1","device_provisioned":"1","user_setup_complete":"1"},"keys":"AAAAB3HOSTKEYDATA test@host\n","key_meta":"1000 2000 640 u:object_r:adb_keys_file:s0","tradein":"Command not available","live_usb":"adb","deadline":"r140","data_id":"100-200","hal12":true}'
greset() { # greset <mode> '<gate json patch>'
  echo "{\"mode\":\"${1:-android}\",\"slot\":\"b\",\"boot_ok\":{\"a\":true,\"b\":true},\"gate\":$(python3 -I -c "import json,sys;g=json.loads(sys.argv[1]);g.update(json.loads(sys.argv[2]));print(json.dumps(g))" "$GOOD" "${2:-{\}}")}" > "$FAKE_STATE"; : > "$FAKE_LOG"; rm -rf "$A9_HOME/runs/public-boot-gate"; }
gate() { "$L/public-boot-gate.sh" "$@" 2>&1; }
gcase() { # gcase <name> <patch> <expect-case-word>
  greset android "$2"; out=$(gate); rc=$?
  [ $rc = 1 ] && printf '%s' "$out" | grep -q "$3" && [ ! -f "$A9_HOME/runs/public-boot-gate/pass.json" ] && pass "gate refuses $1 ($3), no token" || fail "gate $1 (rc $rc): $out"
}
gcase "case 1: unprovisioned /data, trade-in mode" '{"settings":{"adb_enabled":"1","device_provisioned":"0","user_setup_complete":"0"},"persist":{"persist.sys.usb.config":"adb","persist.adb.tradeinmode":"1"}}' "FAIL \[case1\]"
gcase "case 2: fresh /data, adb off, no key" '{"settings":{},"keys":"","key_meta":"","persist":{}}' "FAIL \[case2\]"
gcase "case 3: adb_enabled=1 but usb config only in the adbsafe ramdisk" '{"persist":{}}' "persisted persist.sys.usb.config=''"
gcase "wrong adb_keys owner/mode" '{"key_meta":"0 0 644 u:object_r:system_data_file:s0"}' "owner/mode/label"
greset android; out=$(gate); rc=$?
[ $rc = 0 ] && [ -f "$A9_HOME/runs/public-boot-gate/pass.json" ] && printf '%s' "$out" | grep -q "GATE PASS" && grep -q "^sync$\|shell sync" "$FAKE_LOG" && pass "fixed state passes, runs sync, writes the token" || fail "good state (rc $rc): $out"
greset android '{"persist":{},"settings":{},"keys":"","key_meta":""}'; out=$(gate --fix); rc=$?
[ $rc = 0 ] && [ -f "$A9_HOME/runs/public-boot-gate/pass.json" ] && pass "--fix repairs cases 1-3 and re-verifies" || fail "--fix (rc $rc): $out"
greset android '{"uid":2000}'; gate >/dev/null; [ $? = 2 ] && pass "gate refuses a non-root (public) shell" || fail "non-root shell accepted"

echo "-- gate from TWRP (booted-once /data)"
E="$L/a9-escape.sh"
setslot() { python3 -I -c "
import json,base64,sys;p='$FAKE_STATE';d=json.load(open(p));h=open('$W/boot-$2.img','rb').read(2048);d.setdefault('pushed_head_by_part',{})['boot_$1']=base64.b64encode(h).decode();json.dump(d,open(p,'w'))"; }
rgate() { greset recovery "${1:-{\}}"; out=$(gate ${2:-}); rc=$?; }
rgate; [ $rc = 0 ] && printf '%s' "$out" | grep -q "checked from recovery" && grep -q '"mode": "recovery"' "$A9_HOME/runs/public-boot-gate/pass.json" && pass "TWRP: good /data passes, token written" || fail "TWRP good (rc $rc): $out"
python3 -I -c "import json;t=json.load(open('$A9_HOME/runs/public-boot-gate/pass.json'));import re;sys=__import__('sys');sys.exit(0 if re.fullmatch(r'f2fs-[0-9a-f]{32}',t['data_id']) else 1)" && pass "token data_id is the f2fs superblock UUID" || fail "data_id format"
rgate '{"persist":{}}'; [ $rc = 1 ] && printf '%s' "$out" | grep -q "FAIL \[case3\]" && [ ! -f "$A9_HOME/runs/public-boot-gate/pass.json" ] && pass "TWRP: persisted usb config without adb refused (case 3), no token" || fail "TWRP case3 (rc $rc): $out"
rgate '{"persist":{"persist.sys.usb.config":"adb","persist.adb.tradeinmode":"1"}}'; [ $rc = 1 ] && printf '%s' "$out" | grep -q "FAIL \[case1\]" && pass "TWRP: persisted trade-in mode refused" || fail "TWRP case1 (rc $rc)"
rgate '{"wipe_marker":true}'; [ $rc = 1 ] && printf '%s' "$out" | grep -q "tradeinmode/wipe" && pass "TWRP: armed trade-in wipe marker refused" || fail "wipe marker (rc $rc)"
greset recovery '{"persist":{"persist.adb.tradeinmode":"1","persist.x.keep":"v"},"keys":"","key_meta":"","settings":{}}'; out=$(gate --fix); rc=$?
[ $rc = 0 ] && [ "$(state "(lambda g:(g['persist'].get('persist.sys.usb.config'),g['persist'].get('persist.adb.tradeinmode'),g['persist'].get('persist.x.keep'),g['persist_writes']))(locals()['gate'])")" = "('adb', '0', 'v', 1)" ] && [ "$(state "locals()['gate']['key_meta']")" = "1000 2000 640 u:object_r:adb_keys_file:s0" ] && ls "$A9_HOME/runs/public-boot-gate/"persistent_properties.*.bak >/dev/null 2>&1 && pass "TWRP --fix: protobuf edit keeps other props, sets adb + tradeinmode 0, fixes the key, backs up the old file" || fail "TWRP --fix (rc $rc): $out"
printf '%s' "$out" | grep -q "owner/mode/label '0 0 600 u:object_r:property_data_file:s0' -> '0 0 600 u:object_r:property_data_file:s0'" && pass "TWRP --fix reports unchanged owner/mode/label of the property file" || fail "pmeta report"
! grep -q "settings put\|setprop" "$FAKE_LOG" && pass "TWRP --fix never runs settings/setprop (property store + adb_keys only)" || fail "TWRP --fix touched settings"
rgate '{"abx":true,"settings":{"adb_enabled":"1","device_provisioned":"1","user_setup_complete":"1"}}'; printf '%s' "$out" | grep -q "ok   device_provisioned=1" && printf '%s' "$out" | grep -q "ok   user_setup_complete=1" && pass "TWRP: ABX settings XML decoded (device_provisioned/user_setup_complete read)" || fail "ABX decode: $out"
rgate '{"abx":false,"settings":{"adb_enabled":"0","device_provisioned":"0","user_setup_complete":"0"}}'; [ $rc = 0 ] && printf '%s' "$out" | grep -q "device_provisioned='0'" && pass "TWRP: unprovisioned settings with adb persisted are informational (plain XML), gate passes" || fail "unprovisioned TWRP (rc $rc): $out"
rgate '{"abx":true,"settings":{"adb_enabled":"0","device_provisioned":"0"}}'; [ $rc = 0 ] && printf '%s' "$out" | grep -q "device_provisioned='0'" && pass "same with ABX settings" || fail "unprovisioned ABX (rc $rc)"
rgate '{"key_meta":"1000 2000 640 ?"}'; [ $rc = 0 ] && printf '%s' "$out" | grep -q "label not readable in TWRP" && pass "TWRP: unreadable SELinux label is a note, owner/mode still checked" || fail "TWRP label note (rc $rc): $out"
rgate '{"key_meta":"0 0 644 ?"}'; [ $rc = 1 ] && pass "TWRP: wrong owner/mode still refused" || fail "TWRP wrong owner (rc $rc)"
rgate '{"fresh":true}'; [ $rc = 2 ] && printf '%s' "$out" | grep -q "never booted" && pass "TWRP on a fresh /data: exit 2, points at the adbsafe first-boot path" || fail "fresh /data (rc $rc): $out"
# the whole point: gate in TWRP, then reboot-system into a public boot is allowed
greset recovery; setslot b public; "$L/public-boot-gate.sh" >/dev/null 2>&1; "$E" reboot-system >/dev/null 2>&1; rc=$?
[ $rc = 0 ] && grep -q TWRP-EXIT "$FAKE_LOG" && pass "gate in TWRP then reboot-system into the public boot allowed" || fail "TWRP gate -> reboot (rc $rc)"
greset recovery '{"data_id":"x"}'; "$L/public-boot-gate.sh" >/dev/null 2>&1; python3 -I -c "import json;p='$FAKE_STATE';d=json.load(open(p));d['gate']['data_id']='y';json.dump(d,open(p,'w'))"; setslot b public
"$E" reboot-system >/dev/null 2>&1; [ $? = 1 ] && pass "token from another /data (f2fs UUID changed by a format) refused" || fail "stale-uuid token accepted"
# r231 bug 8: from TWRP the slot to classify is the one the bootloader boots NEXT, not the booted one
greset recovery '{"booted":"b"}'; setslot a escaping; setslot b public; python3 -I -c "import json;p='$FAKE_STATE';d=json.load(open(p));d['slot']='a';json.dump(d,open(p,'w'))"; "$E" reboot-system >/dev/null 2>&1; rc=$?
[ $rc = 0 ] && grep -q TWRP-EXIT "$FAKE_LOG" && pass "r231: TWRP booted from public B, next slot A is escaping: reboot-system allowed" || fail "r231 next-slot reboot (rc $rc)"
greset recovery '{"booted":"a"}'; setslot a escaping; setslot b public; python3 -I -c "import json;p='$FAKE_STATE';d=json.load(open(p));d['slot']='b';json.dump(d,open(p,'w'))"; "$E" reboot-system >/dev/null 2>&1; rc=$?
[ $rc = 1 ] && ! grep -q TWRP-EXIT "$FAKE_LOG" && pass "next slot B public without token refused even though TWRP booted from escaping A" || fail "next-slot public (rc $rc)"
greset recovery '{"hal12":false}'; setslot a escaping; setslot b public; "$E" reboot-system 2>&1 | grep -q "reboot-bootloader" ; rc=${PIPESTATUS[0]}
[ $rc = 1 ] && ! grep -q TWRP-EXIT "$FAKE_LOG" && pass "next slot undeterminable (HAL 1.1) and a no-deadline boot present: refused, points at reboot-bootloader" || fail "unknown next slot (rc $rc)"
greset recovery '{"hal12":false}'; setslot a escaping; setslot b escaping; "$E" reboot-system >/dev/null 2>&1; [ $? = 0 ] && grep -q TWRP-EXIT "$FAKE_LOG" && pass "next slot undeterminable but both boots escaping: allowed" || fail "both escaping, unknown next"
greset recovery '{"hal12":false}'; setslot a escaping; setslot b public; python3 -I -c "import json;p='$FAKE_STATE';d=json.load(open(p));d['slot']='a';json.dump(d,open(p,'w'))"; "$E" classify-slot a >/dev/null 2>&1; "$E" reboot-bootloader >/dev/null 2>&1; "$E" reboot-system >/dev/null 2>&1; rc=$?; python3 -I -c "import json;p='$FAKE_STATE';d=json.load(open(p));print(d['mode'])" | grep -q android && [ $rc = 0 ] && pass "fallback path: reboot-bootloader then reboot-system from fastboot (current-slot) accepted" || fail "bootloader fallback (rc $rc)"
echo "-- helpers"
python3 -I - "$A9/scripts/los24" <<'PY' && pass "persist-edit/persist-decode round trip; abx-decode reads text and ABX" || fail "helper unit test"
import base64, subprocess, sys
d = sys.argv[1]
def ld(f, b): return bytes([f << 3 | 2, len(b)]) + b
raw = b''.join(ld(1, ld(1, k.encode()) + ld(2, v.encode())) for k, v in [('a', '1'), ('persist.sys.usb.config', 'mtp')])
o = subprocess.run([d + '/persist-edit.py', 'persist.sys.usb.config=adb', 'new.p=2', 'a='], input=base64.b64encode(raw).decode(), capture_output=True, text=True, check=True).stdout
r = subprocess.run([d + '/persist-decode.py'], input=o, capture_output=True, text=True, check=True).stdout
assert r == 'persist.sys.usb.config=adb\nnew.p=2\n', r
PY

echo "-- write-public-boot (TWRP side)"
greset recovery; "$L/write-public-boot.sh" "$W/boot-public.img" b >/dev/null 2>&1; rc=$?
[ $rc = 1 ] && [ "$(state "locals().get('written',[])")" = "[]" ] && pass "public boot without a token is refused, nothing written" || fail "no-token write (rc $rc)"
greset android; gate >/dev/null; python3 -I -c "import json;p='$FAKE_STATE';d=json.load(open(p));d['mode']='recovery';json.dump(d,open(p,'w'))"
"$L/write-public-boot.sh" "$W/boot-public.img" b >/dev/null 2>&1; rc=$?
[ $rc = 0 ] && [ "$(state "locals().get('written')")" = "['boot_b']" ] && pass "public boot with a fresh token: written, readback OK" || fail "token write (rc $rc)"
python3 -I -c "import json;p='$A9_HOME/runs/public-boot-gate/pass.json';d=json.load(open(p));d['time']-=3600;json.dump(d,open(p,'w'))"
"$L/write-public-boot.sh" "$W/boot-public.img" b >/dev/null 2>&1; [ $? = 1 ] && pass "token older than 30 min refused" || fail "stale token accepted"
greset android; gate >/dev/null; python3 -I -c "import json;p='$FAKE_STATE';d=json.load(open(p));d['mode']='recovery';d['gate']['data_id']='999-999';json.dump(d,open(p,'w'))"
"$L/write-public-boot.sh" "$W/boot-public.img" b >/dev/null 2>&1; [ $? = 1 ] && pass "token from a different /data (after a format) refused" || fail "token for another /data accepted"
greset recovery; "$L/write-public-boot.sh" "$W/boot-escaping.img" b >/dev/null 2>&1; [ $? = 0 ] && pass "deadline (escaping) boot needs no token" || fail "escaping boot refused"

echo "-- a9-escape"
greset recovery; setslot b public; "$E" reboot-system >/dev/null 2>&1; rc=$?
[ $rc = 1 ] && ! grep -q TWRP-EXIT "$FAKE_LOG" && pass "reboot-system into a public boot without a token refused" || fail "reboot-system (rc $rc)"
greset recovery; setslot b escaping; "$E" reboot-system >/dev/null 2>&1; rc=$?
[ $rc = 0 ] && grep -q TWRP-EXIT "$FAKE_LOG" && pass "reboot-system into an escaping boot goes through twrp.sh exit (BCB)" || fail "escaping reboot (rc $rc)"
greset recovery; setslot b public; "$E" format-data >/dev/null 2>&1; rc=$?
[ $rc = 1 ] && [ "$(state "locals().get('formatted',False)")" = False ] && pass "format-data with a public boot on the slot refused (cases 1/2)" || fail "format-data public (rc $rc)"
greset recovery; setslot b escaping; "$E" format-data >/dev/null 2>&1; rc=$?
[ $rc = 0 ] && [ "$(state "locals().get('formatted',False)")" = True ] && pass "format-data with an adbsafe/escaping boot runs" || fail "format-data escaping (rc $rc)"
greset android; "$E" power-off >/dev/null 2>&1; [ $? = 1 ] && ! grep -q "reboot -p\|poweroff" "$FAKE_LOG" && pass "power-off refused (off-mode charging)" || fail "power-off"
greset recovery; python3 -I -c "import json;p='$FAKE_STATE';d=json.load(open(p));d['unbootable']={'a':True};json.dump(d,open(p,'w'))"
"$E" set-unbootable b >/dev/null 2>&1; [ $? = 1 ] && [ "$(state "locals().get('unbootable',{}).get('b',False)")" = False ] && pass "set-unbootable refused when the other slot is already unbootable" || fail "set-unbootable both"
greset recovery; "$E" set-unbootable a >/dev/null 2>&1; [ $? = 0 ] && [ "$(state "locals().get('unbootable',{}).get('a')")" = True ] && pass "set-unbootable allowed when the other slot stays bootable" || fail "set-unbootable ok"
greset bootloader; python3 -I -c "import json;p='$FAKE_STATE';d=json.load(open(p));d['unbootable']={'a':True};json.dump(d,open(p,'w'))"
"$E" set-active a >/dev/null 2>&1; [ $? = 1 ] && [ "$(state 'slot')" = b ] && pass "set-active to a slot of UNKNOWN content refused (bootloader, nothing recorded)" || fail "set-active unknown content"
# r231 (2026-12-01): A is marked unbootable but its boot carries a deadline token: it self-escapes and
# set_active clears the mark, so refusing was a false refusal. B public without a token stays refused.
greset recovery; python3 -I -c "import json;p='$FAKE_STATE';d=json.load(open(p));d['unbootable']={'a':True};json.dump(d,open(p,'w'))"; setslot a escaping; setslot b public
"$E" set-active a >/dev/null 2>&1; rc=$?
[ $rc = 0 ] && [ "$(state 'slot')" = a ] && [ "$(state "locals().get('unbootable',{}).get('a',False)")" = False ] && pass "r231: set-active to an unbootable slot whose boot has a deadline token is allowed (mark cleared)" || fail "r231 false refusal (rc $rc)"
greset recovery; "$E" set-active b >/dev/null 2>&1; rc=$?
[ $rc = 1 ] && [ "$(state 'slot')" = b ] && ! grep -q "set-active-boot-slot" "$FAKE_LOG" && pass "r231: set-active to a public boot without a gate token refused" || fail "r231 public set-active (rc $rc)"
greset recovery; setslot a public; python3 -I -c "import json;p='$FAKE_STATE';d=json.load(open(p));d['unbootable']={'a':True};json.dump(d,open(p,'w'))"
"$L/public-boot-gate.sh" >/dev/null 2>&1; "$E" set-active a >/dev/null 2>&1; rc=$?
[ $rc = 0 ] && [ "$(state 'slot')" = a ] && pass "set-active to an unbootable slot with a public boot and a fresh gate token allowed" || fail "token set-active (rc $rc)"
# bootctl answers by exit code only (TWRP prints nothing): both slots unbootable must be seen
greset recovery; python3 -I -c "import json;p='$FAKE_STATE';d=json.load(open(p));d['unbootable']={'b':True};json.dump(d,open(p,'w'))"
"$E" set-unbootable a >/dev/null 2>&1; [ $? = 1 ] && [ "$(state "locals().get('unbootable',{}).get('a',False)")" = False ] && pass "both-unbootable guard reads the bootctl exit code (stdout is empty)" || fail "exit-code guard inactive"
for m in android recovery fastbootd; do greset $m; "$E" reboot-bootloader >/dev/null 2>&1; [ "$(state 'mode')" = bootloader ] && pass "reboot-bootloader from $m" || fail "reboot-bootloader from $m"; done
greset bootloader; "$E" reboot-bootloader >/dev/null 2>&1; [ $? = 0 ] && pass "reboot-bootloader in the bootloader is a no-op" || fail "reboot-bootloader no-op"
greset absent; "$E" reboot-bootloader >/dev/null 2>&1; [ $? = 2 ] && pass "reboot-bootloader with no phone reports unreachable" || fail "reboot-bootloader absent"
greset fastbootd; "$E" flash-recovery "$W/boot-public.img" >/dev/null 2>&1; [ $? = 1 ] && ! grep -q "flash recovery" "$FAKE_LOG" && pass "recovery flash from fastbootd refused" || fail "fastbootd recovery flash"
greset absent; "$E" session-start >/dev/null 2>&1; [ $? = 2 ] && pass "session-start with no adb/fastboot reports the stranding risk (rc 2)" || fail "session-start absent"
greset android '{"deadline":""}'; "$E" session-start 2>&1 | grep -q "PUBLIC" && pass "session-start classifies the running boot" || fail "session-start class"
greset android '{"deadline":"","persist":{},"live_usb":""}'; "$E" session-end >/dev/null 2>&1; [ $? = 1 ] && pass "session-end on a public boot without persisted adb refused (case 3)" || fail "session-end case 3"
greset android '{"deadline":"","persist":{"persist.sys.usb.config":"adb"},"live_usb":"adb"}'; "$E" session-end >/dev/null 2>&1; [ $? = 0 ] && pass "session-end clean: public boot, adb proven, asleep, muted" || fail "session-end good"
printf '#!/bin/sh\nadb shell id\ntimeout 5 adb shell id\n' > "$W/bad.sh"; "$E" lint "$W/bad.sh" >/dev/null 2>&1; r1=$?
printf '#!/bin/sh\ntimeout 5 adb shell id\n' > "$W/ok.sh"; "$E" lint "$W/ok.sh" >/dev/null 2>&1; r2=$?
[ $r1 = 1 ] && [ $r2 = 0 ] && pass "lint flags an adb call without timeout" || fail "lint ($r1,$r2)"
"$E" lint "$L/a9-escape.sh" "$L/public-boot-gate.sh" "$L/write-public-boot.sh" "$L/gate-lib.sh" >/dev/null 2>&1 && pass "the harness scripts pass their own lint" || fail "harness lint"

echo "RESULT: $PASS passed, $FAILN failed"
[ "$FAILN" = 0 ]
