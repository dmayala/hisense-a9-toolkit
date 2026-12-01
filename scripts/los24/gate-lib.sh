# gate-lib.sh — shared helpers for public-boot-gate.sh, write-public-boot.sh and
# a9-escape.sh. Sourced, not run. See docs/phone-harness.md.
# shellcheck shell=bash
GL_HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../a9-env.sh
. "$GL_HERE/../a9-env.sh"
GATE_DIR="$A9_HOME/runs/public-boot-gate"
GATE_TOKEN="$GATE_DIR/pass.json"
GATE_MAX_AGE="${A9_GATE_MAX_AGE:-1800}"
T_ADB="${A9_ADB_TIMEOUT:-60}"; T_FB="${A9_FB_TIMEOUT:-60}"

# every adb/fastboot call goes through these: a hung USB call must not hang a runner (trap f)
adbq() { timeout "$T_ADB" "$ADB" "$@"; }
fbq()  { timeout "$T_FB" "$FB" "$@"; }
adbsh() { adbq shell "$1" 2>/dev/null | tr -d '\r'; }

# Identity of the CURRENT /data: the f2fs superblock UUID of the device mounted on /data.
# mkfs.f2fs generates a random UUID, so `twrp format data` changes it (measured on a scratch
# image 2026-12-01: two mkfs runs, two different v4 UUIDs; uuid[16] is at superblock offset 108,
# superblock at byte 1024, so bytes 1132..1147 of the device). Read through the mounted
# (decrypted dm-default-key) device, which is what TWRP and Android root both see. `stat %W`
# is '?' in TWRP, and the raw userdata partition is ciphertext, so neither is used.
DATA_ID_CMD="d=\$(grep ' /data ' /proc/mounts | head -1 | cut -d' ' -f1); [ -b \"\$d\" ] && dd if=\$d bs=4 skip=256 count=31 2>/dev/null | od -An -v -tx1 | tr -d ' \\n'"
data_id() {
  local hex; hex=$(adbsh "$DATA_ID_CMD" | head -1)
  python3 -I -c '
import sys
h = sys.argv[1].strip()
if len(h) < 248 or h[:8] != "1020f5f2": sys.exit(0)      # not f2fs (magic 0xF2F52010, little endian)
u = h[216:248]                                              # bytes 108..123
if u.strip("0"): print("f2fs-" + u)
' "$hex"
}

# boot_class <img-or-file>: prints "escaping" (deadline token on the cmdline) or "public".
# Boot header v2 cmdline = 512 bytes at 64 + 1024 bytes at 608.
boot_class() {
  python3 -I - "$1" <<'PY'
import sys
b = open(sys.argv[1], 'rb').read(2048)
if b[:8] != b'ANDROID!': print('invalid'); sys.exit(0)
cmd = (b[64:576].split(b'\0')[0] + b' ' + b[608:1632].split(b'\0')[0]).decode('latin1')
print('escaping' if any(t.startswith(('a9_deadline=', 'androidboot.a9_deadline=')) for t in cmd.split()) else 'public')
PY
}

# token_check: 0 and prints "ok <age>s" if a pass token for the current /data is fresh.
token_check() {
  local id; id=$(data_id)
  [ -n "$id" ] || { echo "cannot read the current /data id (is /data mounted and the phone reachable?)"; return 2; }
  [ -f "$GATE_TOKEN" ] || { echo "no pass token ($GATE_TOKEN)"; return 1; }
  python3 -I - "$GATE_TOKEN" "$id" "$GATE_MAX_AGE" <<'PY'
import json, sys, time
t = json.load(open(sys.argv[1])); age = time.time() - t['time']
if t['data_id'] != sys.argv[2]: print('token is for a different /data (data_id %s, now %s): /data was formatted or changed' % (t['data_id'], sys.argv[2])); sys.exit(1)
if age > int(sys.argv[3]): print('token is %d s old (max %s s)' % (age, sys.argv[3])); sys.exit(1)
print('ok %ds' % age)
PY
}
