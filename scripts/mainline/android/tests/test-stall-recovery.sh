#!/usr/bin/env bash
# Five offline groups: faults are observations even when sysfs is unreadable.
set -euo pipefail
HERE=$(cd "$(dirname "$0")/.." && pwd)
eval "$(sed '/^R=$(mktemp/,$d' "$HERE/tests/test-eink-gates.sh")"
SCRIPT=${A9ML_TEST_WATCHER:-$SCRIPT}
R=
trap 'if [ -n "$R" ]; then rm -rf "$R"; fi' EXIT
for scenario in auto-watch unreadable-watch counter-watch kmsg-{abort,stall,rail,max-on}-watch recover-closed; do
 R=$(mktemp -d); mk "$R" N; export R94_ROOT=$R R94_SCENARIO=$scenario
 M=$R/sys/module
 E=$R/sys/devices/platform/eink-display/drm/card1/card1-DSI-1/eink
 echo 'kind 0 pmic_hard 0 transport_hard 0 auto_recovery 1 recovery_pending 1' > "$E/stall_recovery"
 echo Y > "$M/a9_eink/parameters/auto_recovery"
 : > "$E/recover_stall"
 if [ "$scenario" = recover-closed ]; then
  echo vendor.a9ml.eink.gate=closed >> "$R/props"
  # Missing capability/telemetry cannot select a legacy recovery command.
  rm "$E/stall_recovery" "$M/a9_eink/parameters/auto_recovery"
  run "$R" recover
  [ "$(cat "$M/a9_eink/parameters/enable")$(cat "$M/fp9929a/parameters/allow_power_on")$(cat "$M/panel_hisense_hlte556n_eink/parameters/enable")" = NNN ]
  [ "$(tail -n1 "$R/props")" = vendor.a9ml.eink.gate=closed ]
  [ ! -e "$R/sleeps" ]
 else
  for gate in a9_eink/enable fp9929a/allow_power_on panel_hisense_hlte556n_eink/enable; do
   echo 1 > "$M/${gate%/*}/parameters/${gate#*/}"
  done
  echo vendor.a9ml.eink.gate=open >> "$R/props"
  : > "$R/messages"
  case "$scenario" in
   kmsg-abort-watch) reason='power-up aborted' ;;
   kmsg-stall-watch) reason='frame-progress fault' ;;
   kmsg-rail-watch) reason='FP9929A dropped out while the pipeline was on: rail fault latched' ;;
   kmsg-max-on-watch) reason='FP9929A: max_on_ms 20000 expired' ;;
   *) reason='' ;;
  esac
  if [ -n "$reason" ]; then echo "<6>[ 101.0] a9-eink: $reason" > "$R/messages"; fi
  cat > "$R/stubs/dmesg" <<'S'
#!/bin/sh
cat "$R94_ROOT/messages"
# Watcher diagnostics return through dmesg too; never rediscover our own logs.
if [ -f "$R94_ROOT/kmsg" ]; then sed 's/^/<6>[ 102.0] /' "$R94_ROOT/kmsg"; fi
S
  # Inject a single failed read of recovery/status, plus an unreadable module
  # capability for the whole test. Subsequent status reads recover normally.
  if [ "$scenario" = unreadable-watch ]; then
   CAT=$(command -v cat); export R94_CAT=$CAT
   cat > "$R/stubs/cat" <<'S'
#!/bin/sh
case "$1" in
 */parameters/auto_recovery) echo capability-unreadable >> "$R94_ROOT/read-errors"; exit 1 ;;
 */eink/status|*/eink/stall_recovery)
  if [ ! -f "$R94_ROOT/failed-${1##*/}" ]; then
   : > "$R94_ROOT/failed-${1##*/}"
   echo telemetry-unreadable >> "$R94_ROOT/read-errors"; exit 1
  fi ;;
esac
exec "$R94_CAT" "$@"
S
   chmod +x "$R/stubs/cat"
   # Present in the initial poll while status is unavailable.
   echo '<3>[ 101.0] a9-eink: power-up aborted' > "$R/messages"
  fi
  cat > "$R/stubs/sleep" <<'S'
#!/bin/sh
r=$R94_ROOT
m=$r/sys/module
e=$r/sys/devices/platform/eink-display/drm/card1/card1-DSI-1/eink
n=0; [ ! -f "$r/polls" ] || n=$(cat "$r/polls")
n=$((n+1)); echo "$n" > "$r/polls"
echo "$*" >> "$r/sleeps"
gates=$(cat "$m/a9_eink/parameters/enable")$(cat "$m/fp9929a/parameters/allow_power_on")$(cat "$m/panel_hisense_hlte556n_eink/parameters/enable")
if [ "$gates" != 111 ]; then echo "$gates" >> "$r/gate-failures"; n=4; fi
case "$R94_SCENARIO:$n" in
 auto-watch:1|unreadable-watch:1)
  sed -i 's/aborts 0/aborts 1/' "$e/status"
  echo '<3>[ 101.0] a9-eink eink-display: bridge start refused: -6; no drive frames sent' > "$r/messages" ;;
 auto-watch:2|unreadable-watch:2)
  sed -i 's/recovery_pending 1/recovery_pending 0/' "$e/stall_recovery" ;;
 counter-watch:1) sed -i 's/aborts 0/aborts 1/' "$e/status" ;;
 counter-watch:2) sed -i 's/stall_fault 0/stall_fault 1/' "$e/status" ;;
 counter-watch:3) sed -i 's/stall_fault 1/stall_fault 0/; s/rail_fault 0/rail_fault 1/' "$e/status" ;;
esac
# Fixture terminates after four polls. No physical gate is touched by it.
if [ "$n" -ge 4 ]; then echo vendor.a9ml.eink.gate=test-ended >> "$r/props"; fi
S
  chmod +x "$R/stubs/sleep" "$R/stubs/dmesg"
  run "$R" watch
  [ "$(cat "$R/polls")" = 4 ]
  [ ! -e "$R/gate-failures" ]
  [ "$(cat "$M/a9_eink/parameters/enable")$(cat "$M/fp9929a/parameters/allow_power_on")$(cat "$M/panel_hisense_hlte556n_eink/parameters/enable")" = 111 ]
  ! grep -Eq 'vendor.a9ml.eink.(gate=(closed|faulted|recovering)|fault=|abort_recovery_at=|recovery_stage=)' "$R/props"
  [ "$(sort -u "$R/sleeps")" = 1 ]  # no R74 abort-backoff
  case "$scenario" in
   auto-watch|unreadable-watch)
    [ "$(grep -c 'AUTO_RECOVERY kernel owns aborts=1;' "$R/kmsg")" = 1 ] ;;
   counter-watch)
    for reason in 'aborts 1' 'stall_fault 1' 'rail_fault 1'; do grep -q "$reason" "$R"/faults/*/state.txt; done ;;
   kmsg-*-watch)
    grep -qF "$reason" "$R"/faults/*/state.txt
    [ "$(find "$R/faults" -name state.txt | wc -l)" = 1 ] ;;
  esac
  [ "$scenario" != unreadable-watch ] || [ -s "$R/read-errors" ]
  grep -q 'FAULT observed:' "$R/kmsg"
  grep -q 'fault snapshot saved' "$R/kmsg"
  [ "$(find "$R/faults" -name state.txt | wc -l)" -le 3 ]
  # Real explicit close remains available after observation.
  echo vendor.a9ml.eink.gate=closed >> "$R/props"
  run "$R" close
  [ "$(cat "$M/a9_eink/parameters/enable")$(cat "$M/fp9929a/parameters/allow_power_on")$(cat "$M/panel_hisense_hlte556n_eink/parameters/enable")" = 000 ]
 fi
 [ ! -s "$E/recover_stall" ]
 [ ! -e "$M/a9_eink/parameters/clear_fault" ]
 [ ! -e "$M/fp9929a/parameters/clear_fault" ]
 echo "PASS $scenario"
 rm -rf "$R"; R=
done
