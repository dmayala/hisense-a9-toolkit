#!/system/bin/sh
# Complete the two daemon prerequisites omitted by a boot-image-only install.
# The pinned APK's BusyBox runs by absolute path before its applets are installed.
set -eu
umask 077
src=$1
bb=$src/busybox
secure=/data/adb
dst=$secure/magisk
[ ! -L "$secure" ] && [ ! -L "$dst" ]
"$bb" mkdir -p "$dst"
"$bb" chmod 0700 "$secure"
"$bb" chmod 0755 "$dst"
for tool in busybox magiskpolicy; do
    [ ! -L "$dst/$tool" ]
    if ! "$bb" cmp -s "$src/$tool" "$dst/$tool"; then
        "$bb" cp -f "$src/$tool" "$dst/$tool"
    fi
    "$bb" chmod 0755 "$dst/$tool"
    "$bb" chown 0:0 "$dst/$tool"
done
echo 'A9_MAGISK_R57 bootstrap complete' >&2
