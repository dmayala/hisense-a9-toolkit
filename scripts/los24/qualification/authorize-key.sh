#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
# COORDINATOR ONLY, TWRP. One normalized Android RSA public-key token on stdin.
set +x
set -eu
umask 077
die() { echo 'RC1-K key authorization: REFUSED' >&2; exit 1; }
[ "$(id -u)" = 0 ] && [ -n "$(getprop ro.twrp.version)" ] || die
[ "$(getprop ro.product.device)" = HLTE556N ] || die
[ "$(getprop twrp.all.users.decrypted)" = true ] || die
[ "$(stat -f -c %T /data)" = f2fs ] && [ -d /data/system_de/0 ] || die
[ -d /metadata/vold/metadata_encryption/key ] || die
for p in /data/misc /data/misc/adb /data/misc/adb/adb_keys; do [ ! -L "$p" ] || die; done
[ ! -e /data/misc/adb/adb_keys ] || [ -f /data/misc/adb/adb_keys ] || die
IFS= read -r key || die
case "$key" in ''|*[!A-Za-z0-9+/=]*) die;; esac
[ "${#key}" = 700 ] || die
if IFS= read -r extra; then die; fi
mkdir -p /data/misc/adb
chown 1000:2000 /data/misc/adb
chmod 2750 /data/misc/adb
work=/data/misc/adb/.rc1-k-key.$$
mkdir "$work" || die
trap 'rm -f "$work/input" "$work/old" "$work/new"; rmdir "$work"' EXIT
printf '%s\n' "$key" > "$work/input"
if [ -f /data/misc/adb/adb_keys ]; then cat /data/misc/adb/adb_keys > "$work/old"; else : > "$work/old"; fi
awk 'NR==FNR {key=$1;next} {print;if($1==key) found=1} END {if(!found) print key" rc1-k-owner"}' "$work/input" "$work/old" > "$work/new"
chown 1000:2000 "$work/new"
chmod 0640 "$work/new"
# Explicit target-Android context: recovery restorecon may use other contexts.
chcon u:object_r:adb_keys_file:s0 /data/misc/adb "$work/new" || die
mv "$work/new" /data/misc/adb/adb_keys
sync
[ "$(stat -c %u:%g:%a /data/misc/adb)" = 1000:2000:2750 ] || die
[ "$(stat -c %u:%g:%a /data/misc/adb/adb_keys)" = 1000:2000:640 ] || die
ls -Zd /data/misc/adb /data/misc/adb/adb_keys | awk 'index($0,"u:object_r:adb_keys_file:s0"){n++} END {exit n!=2}' || die
echo 'owner_key_metadata=PASS'
echo 'owner_key_store=owner-data-only'
echo 'android_images_modified=false'
