#!/usr/bin/env bash
#
# a9-escape.sh — the ONE entry point for boot-changing phone actions and for the start/end of
# a phone session. It classifies the boot it is about to start (deadline token on the cmdline =
# "escaping": the phone returns to fastboot by itself; no token = "public": only adb gets you
# out) and refuses any action that would leave NO software escape. Every refusal names the
# stranding case and the command that makes it safe. Docs: docs/phone-harness.md
#
#   a9-escape.sh session-start
#   a9-escape.sh session-end
#   a9-escape.sh write-boot <img> <a|b>        (from TWRP; delegates to write-public-boot.sh)
#   a9-escape.sh classify-slot <a|b>           (from TWRP; records what boot_<slot> holds)
#   a9-escape.sh set-active <a|b>              (TWRP bootctl or bootloader fastboot)
#   a9-escape.sh set-unbootable <a|b>          (TWRP)
#   a9-escape.sh reboot-system | reboot-recovery | format-data
#   a9-escape.sh reboot-bootloader            (always safe: the bootloader always offers fastboot)
#   a9-escape.sh power-off                     (always refused)
#   a9-escape.sh flash-recovery <img>          (bootloader fastboot only)
#   a9-escape.sh lint <script>...              (adb/fastboot/edl call without timeout)
#
# Exit: 0 ok, 1 refused / not clean, 2 usage or phone unreachable.
#
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=gate-lib.sh
. "$HERE/gate-lib.sh"
SLOTS="$A9_HOME/runs/public-boot-gate/slots.json"
TWRP_SH="${A9_TWRP_SH:-$A9_HOME/scripts/twrp.sh}"

die()    { echo "REFUSE: $*" >&2; exit 1; }
strand() { echo "STRANDING RISK [$1]: $2" >&2; echo "  make it safe: $3" >&2; exit 1; }

mode() { # android|recovery|bootloader|fastbootd|absent
  case "$(a9_adb_state)" in device) echo android; return;; recovery) echo recovery; return;; esac
  if timeout "$T_FB" "$FB" devices 2>/dev/null | grep -q fastboot; then
    [ "$(fbq getvar is-userspace 2>&1 | sed -n 's/^is-userspace: *//p' | head -1)" = yes ] && echo fastbootd || echo bootloader
  else echo absent; fi
}
fbvar() { fbq getvar "$1" 2>&1 | sed -n "s/^$1: *//p" | head -1; }
active_slot() { # a|b
  case "$MODE" in
    android|recovery) adbsh "getprop ro.boot.slot_suffix" | tr -d '_' ;;
    *) fbvar current-slot ;;
  esac
}
slot_class() { # slot -> escaping|public|unknown   (live in TWRP, recorded elsewhere)
  local s=$1 tmp
  if [ "$MODE" = recovery ]; then
    tmp=$(mktemp); adbsh "dd if=/dev/block/bootdevice/by-name/boot_$s bs=2048 count=1 2>/dev/null | base64" | base64 -d > "$tmp" 2>/dev/null
    boot_class "$tmp"; rm -f "$tmp"; return
  fi
  python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1])).get(sys.argv[2],{}).get("class","unknown"))' "$SLOTS" "$s" 2>/dev/null || echo unknown
}
need_proof_for() { # need_proof_for <slot> <action>: refuse if booting <slot> would leave no escape
  local s=$1 act=$2 cls; cls=$(slot_class "$s")
  case "$cls" in
    escaping) return 0;;
    unknown) strand "unknown-boot" "$act would start boot_$s whose content is unknown (no deadline token proven)" "from TWRP: scripts/los24/a9-escape.sh classify-slot $s";;
    *) if [ "$MODE" = recovery ]; then
         msg=$(token_check) || strand "case1/2/3 (no-deadline boot without adb proof)" "$act would start the public boot_$s: $msg" "in TWRP, on a /data that has booted once: scripts/los24/public-boot-gate.sh --fix (writes the token). On a fresh /data: boot boot-adbsafe.img, run the gate there, return to TWRP"
       else
         [ -f "$GATE_TOKEN" ] && python3 -I -c 'import json,sys,time;sys.exit(0 if time.time()-json.load(open(sys.argv[1]))["time"]<int(sys.argv[2]) else 1)' "$GATE_TOKEN" "$GATE_MAX_AGE" \
           || strand "case3 (no-deadline boot without gate pass token)" "$act would start the public boot_$s" "boot adbsafe and run scripts/los24/public-boot-gate.sh --fix (token younger than $((GATE_MAX_AGE/60)) min; data id is only verifiable from TWRP/Android)"
       fi;;
  esac
}
slot_bootable() { # slot -> yes|no|?
  if [ "$MODE" = recovery ]; then
    # measured 2026-12-01: TWRP bootctl prints NOTHING; the answer is the exit code: 0 = bootable,
    # 70 (EX_SOFTWARE) = not bootable; anything else (127 = no bootctl, adb failure) = unknown.
    case "$(adbsh "bootctl is-slot-bootable $([ "$1" = a ] && echo 0 || echo 1) >/dev/null 2>&1; echo rc=\$?" | sed -n 's/^rc=//p' | tail -1)" in 0) echo yes;; 70) echo no;; *) echo '?';; esac
  else case "$(fbvar slot-unbootable:$1)" in yes) echo no;; no) echo yes;; *) echo '?';; esac; fi
}
idx() { [ "$1" = a ] && echo 0 || echo 1; }

cmd=${1:-}; shift || true
case "$cmd" in lint|power-off|"") :;; *) MODE=$(mode); [ "$MODE" = absent ] && { echo "STRANDING RISK [unreachable]: no adb and no fastboot device. Only the user can fix this (hold Power 10-15 s / Vol Down)." >&2; exit 2; };; esac

case "$cmd" in
session-start)
  s=$(active_slot); echo "mode=$MODE active_slot=${s:-?}"
  case "$MODE" in
    android) d=$(adbsh "getprop ro.boot.a9_deadline"); [ -n "$d" ] && echo "boot class: escaping (deadline $d)" || echo "boot class: PUBLIC (no deadline); escape = adb only"
             echo "escape route: adb";;
    recovery) echo "escape route: adb (TWRP); leave ONLY via a9-escape.sh reboot-system (clears the BCB)";;
    bootloader) echo "escape route: fastboot";;
    fastbootd) strand "fastbootd" "phone is in fastbootd: recovery flashes report OKAY and write nothing" "fastboot reboot bootloader";;
  esac; echo "SESSION START OK";;
session-end)
  [ "$MODE" = android ] || strand "left-in-$MODE" "phone ends the session in $MODE, not Android" "a9-escape.sh reboot-system (TWRP uses twrp.sh exit)"
  d=$(adbsh "getprop ro.boot.a9_deadline"); bad=0
  if [ -z "$d" ]; then
    uc=$(adbsh "getprop persist.sys.usb.config"); ae=$(adbsh "settings get global adb_enabled")
    case ",$uc," in *,adb,*) :;; *) strand "case3" "public boot with persist.sys.usb.config='$uc' (adb will be gone after the next reboot)" "scripts/los24/public-boot-gate.sh --fix on adbsafe, or: adb shell settings put global adb_enabled 1 (UsbDeviceManager then persists it)";; esac
    [ "$ae" = 1 ] || strand "case2" "public boot with adb_enabled='$ae'" "adb shell settings put global adb_enabled 1"
    echo "ok: public boot, adb proven (persist.sys.usb.config=$uc, adb_enabled=1)"
  else echo "ok: self-escaping boot (deadline $d)"; fi
  w=$(adbsh "dumpsys power | grep -o 'mWakefulness=[A-Za-z]*' | head -1")
  case "$w" in *Asleep*|*Dozing*) echo "ok: $w";; *) echo "NOT CLEAN: screen not asleep ($w): adb shell input keyevent KEYCODE_SLEEP"; bad=1;; esac
  m=$(adbsh "dumpsys audio | grep -m1 -A3 'STREAM_MUSIC' | grep -c 'Muted: true'")
  [ "${m:-0}" -ge 1 ] && echo "ok: music muted" || { echo "NOT CLEAN: not muted: adb shell cmd audio set-ringer-mode; mute STREAM_MUSIC (a9-device skill)"; bad=1; }
  [ $bad = 0 ] && echo "SESSION END OK" || { echo "SESSION END NOT CLEAN" >&2; exit 1; };;
write-boot) [ $# = 2 ] || exit 2; [ "$MODE" = recovery ] || die "write-boot runs from TWRP (mode $MODE): scripts/twrp.sh enter"
  exec "$HERE/write-public-boot.sh" "$@";;
classify-slot) [ "$MODE" = recovery ] || die "classify-slot runs from TWRP"
  c=$(slot_class "$1"); mkdir -p "$(dirname "$SLOTS")"
  python3 -I -c 'import json,sys,os;p=sys.argv[1];d=json.load(open(p)) if os.path.exists(p) else {};d.setdefault(sys.argv[2],{})["class"]=sys.argv[3];json.dump(d,open(p,"w"))' "$SLOTS" "$1" "$c"; echo "boot_$1: $c";;
set-active)
  s=${1:-}; case "$s" in a|b) :;; *) exit 2;; esac
  case "$MODE" in recovery|bootloader) :;; *) die "set-active needs TWRP or bootloader fastboot (mode $MODE)";; esac
  # An unbootable mark is NOT a reason to refuse: set-active (bootctl set-active-boot-slot / fastboot
  # set_active) clears it. What matters is whether booting <slot> leaves a software escape:
  # need_proof_for allows a self-escaping boot (deadline tokens) or a public one with a valid gate token.
  need_proof_for "$s" "set-active $s"
  if [ "$MODE" = recovery ]; then adbq shell "bootctl set-active-boot-slot $(idx "$s")"; else fbq set_active "$s"; fi;;
set-unbootable)
  s=${1:-}; o=$([ "$s" = a ] && echo b || echo a); case "$s" in a|b) :;; *) exit 2;; esac
  [ "$MODE" = recovery ] || die "set-unbootable runs from TWRP (bootctl)"
  [ "$(slot_bootable "$o")" = yes ] || strand "case-c (both slots unbootable)" "slot $o is not provably bootable ($(slot_bootable "$o")); marking $s unbootable could leave none" "verify slot $o first: bootctl is-slot-bootable $(idx "$o"); fastboot getvar slot-unbootable:$o"
  adbq shell "bootctl set-slot-as-unbootable $(idx "$s")"
  if [ "$(slot_bootable "$o")" != yes ] && [ "$(slot_bootable "$s")" != yes ]; then
    adbq shell "bootctl set-active-boot-slot $(idx "$o")"; strand "case-c (both slots unbootable)" "after the change neither slot is bootable; slot $o re-activated" "inspect: bootctl is-slot-bootable 0/1"; fi
  echo "slot $s unbootable, slot $o still bootable";;
reboot-system)
  if [ "$MODE" = recovery ]; then
    # ro.boot.slot_suffix is the slot TWRP booted from, NOT the slot the bootloader will boot next
    # (r231: owner.sh finish selected A while TWRP ran from B). get-active-boot-slot needs HAL 1.2;
    # this phone's TWRP has 1.1, so it usually prints nothing. Without a reliable answer, classify
    # BOTH slots: safe only if neither can strand; otherwise go through the bootloader (current-slot is exact there).
    n=$(adbsh "bootctl get-active-boot-slot 2>/dev/null" | head -1)
    case "$n" in 0) s=a;; 1) s=b;; *) s="";; esac
    if [ -n "$s" ]; then need_proof_for "$s" "reboot-system (next slot $s)"
    else
      ca=$(slot_class a); cb=$(slot_class b)
      if [ "$ca" != escaping ] || [ "$cb" != escaping ]; then
        strand "next-slot-unknown" "TWRP cannot tell which slot boots next (bootctl get-active-boot-slot unavailable on HAL 1.1); boot_a is '$ca', boot_b is '$cb', so a no-deadline boot could start unproven" "scripts/los24/a9-escape.sh reboot-bootloader, then scripts/los24/a9-escape.sh reboot-system from fastboot (it reads current-slot exactly)"
      fi
    fi
  else s=$(active_slot); need_proof_for "$s" "reboot-system"; fi
  case "$MODE" in
    recovery) exec "$TWRP_SH" exit;;
    android) adbq reboot;;
    bootloader) fbq reboot;;
    *) die "reboot-system from $MODE";;
  esac;;
reboot-bootloader) # always safe: the bootloader always offers fastboot
  case "$MODE" in android|recovery) adbq reboot bootloader;; fastbootd) fbq reboot bootloader;; bootloader) echo "already in the bootloader";; *) die "reboot-bootloader from $MODE";; esac;;
reboot-recovery)
  case "$MODE" in android) adbq reboot recovery;; bootloader|fastbootd) fbq reboot recovery;; *) die "already in $MODE";; esac;;
format-data)
  [ "$MODE" = recovery ] || die "format-data runs from TWRP (mode $MODE)"
  s=$(active_slot); c=$(slot_class "$s")
  [ "$c" = escaping ] || strand "case1/2 (fresh /data on a no-deadline boot)" "boot_$s is '$c'; a public boot on fresh /data has adb off and adbd in trade-in mode" "scripts/los24/a9-escape.sh write-boot /share/build/los24-rc2-vb4/boot-adbsafe.img $s   (then format)"
  adbq shell "twrp format data"; rc=$?; rm -f "$GATE_TOKEN"; exit $rc;;
power-off) strand "off-mode-charging (b)" "powering off with USB attached drops into off-mode charging with no adb, no deadline; the phone cannot be woken in software" "do not power off. To idle the phone: adb shell input keyevent KEYCODE_SLEEP; only the user powers off.";;
flash-recovery)
  [ "$MODE" = bootloader ] || strand "case-d (recovery flash from $MODE)" "from fastbootd a recovery flash reports OKAY and writes nothing (safety rule 3)" "fastboot reboot bootloader, then retry"
  exec "$A9_HOME/scripts/flash-recovery.sh" "$1" --write;;
lint) bad=0
  for f in "$@"; do
    out=$(grep -nE '(^|[;&|(]|\$\()[[:space:]]*(\$ADB|\$FB|\$EDL|adb|fastboot|edl)([[:space:]]|$)' "$f" | grep -vE '^[0-9]+:[[:space:]]*#|timeout |adbq|fbq|adbsh|\.\.\.|echo |strand |die ' || true)
    [ -n "$out" ] && { echo "$f: adb/fastboot/edl call without timeout (case f):"; echo "$out" | sed 's/^/  /'; bad=1; }
  done; [ $bad = 0 ] || { echo "make it safe: prefix with 'timeout 60' or use adbq/fbq from scripts/los24/gate-lib.sh" >&2; exit 1; };;
*) sed -n '2,/^set -u/p' "$0" | sed 's/^# \{0,1\}//' | head -30; exit 2;;
esac
