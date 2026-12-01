# SPDX-License-Identifier: MIT
"""Whole phone script fixture: mock mounts/partitions only, real file operations.

No production test overrides. Rewrite fixed paths in the private script copy;
no mounts, phone commands, partitions or real identifiers are accessed.
"""
from pathlib import Path
import json
import os
import subprocess
import tempfile

HERE=Path(__file__).resolve().parent


class PreparationFixture:
    def __init__(self):
        self.temp=tempfile.TemporaryDirectory(prefix='rc1a-preparation-')
        self.root=Path(self.temp.name)
        for n in ('ram','vendor/etc/a9-identity','vendor/etc/a9-wifi/seeds',
                  'vendor/etc/bluetooth','proc/self','sys/devices/soc0',
                  'persist/sensors/registry','persist/bluetooth','parts'):
            (self.root/n).mkdir(parents=True,exist_ok=True)
        (self.root/'proc/mounts').write_text('')
        (self.root/'proc/self/mountinfo').write_text('')
        (self.root/'vendor/etc/a9-identity/identity-lib.sh').write_bytes((HERE/'identity-lib.sh').read_bytes())
        (self.root/'static-assets').write_text('rmtfs 1 '+'0'*64+'\n')
        (self.root/'vendor/etc/a9-wifi/assets.sha256').write_bytes((self.root/'static-assets').read_bytes())
        (self.root/'vendor/etc/bluetooth/local-bd-address').write_bytes(b'')
        (self.root/'persist/wlan_mac.bin').write_text('Intf0MacAddress=020102030405\n')
        (self.root/'persist/bluetooth/.bt_nv.bin').write_bytes(bytes([1,1,6,5,4,3,2,1,2]))
        (self.root/'persist/sensors/registry/cal').write_bytes(b'owner-fixture')
        for n in ('hw_platform','platform_subtype','platform_subtype_id','platform_version','revision','soc_id'):
            (self.root/'sys/devices/soc0'/n).write_text('fixture\n')
        for n,size in [('modemst1',2097152),('modemst2',2097152),('fsg',2097152),('fsc',131072)]:
            (self.root/'parts'/n).write_bytes(b'x'*size)
        code=(HERE/'a9-owner-inputs.sh').read_text()
        code=code.replace('R=/mnt/vendor/a9-identity','R='+str(self.root/'ram'))
        code=code.replace('V=/vendor','V='+str(self.root/'vendor'))
        code=code.replace('PROC=/proc','PROC='+str(self.root/'proc'))
        code=code.replace('SYS=/sys','SYS='+str(self.root/'sys'))
        code=code.replace('MOUNT_HELPER=$V/bin/a9-owner-mount','MOUNT_HELPER=fixture_mount_helper')
        code=code.replace('/dev/block/by-name/',str(self.root/'parts')+'/')
        code=code.replace('[ -b ', '[ -f ')
        code=code.replace('/system/bin/log','fixture_log').replace('/dev/kmsg',str(self.root/'kmsg'))
        code=code.replace('STEP=start', self.hooks()+'\nSTEP=start',1)
        self.script=self.root/'prepare.sh';self.script.write_text(code)

    def close(self):self.temp.cleanup()

    def hooks(self):
        return 'F='+str(self.root)+r'''
fixture_log() { printf '%s\n' "$5" >> "$F/events"; }
id() { echo 0; }
chcon() { :; }
chown() { :; }
getprop() { :; }
setprop() { printf '%s\n' "$1" >> "$F/property-names"; }
stat() {
    if [ "$1 $2 $3" = '-f -c %T' ]; then echo tmpfs; else command stat "$@"; fi
}
blockdev() { command stat -c %s "$2"; }
remove_mount() {
    awk -v p="$1" '$5!=p' "$PROC/self/mountinfo" > "$F/mountinfo.next" || return 1
    command mv "$F/mountinfo.next" "$PROC/self/mountinfo"
}
mount() {
    case "$2" in
        tmpfs)
            printf 'tmpfs %s tmpfs rw 0 0\n' "$R" > "$PROC/mounts"
            printf '1 0 0:1 / %s rw - tmpfs tmpfs rw\n' "$R" >> "$PROC/self/mountinfo";;
        ext4)
            [ ! -e "$F/fail-persist" ] || return 1
            command cp -R "$F/persist/." "$D/persist/" || return 1
            printf '2 1 8:1 / %s ro - ext4 fixture ro\n' "$D/persist" >> "$PROC/self/mountinfo";;
        *) echo unexpected-mount >&2; return 1;;
    esac
}
fixture_mount_helper() {
    case "$1" in
        release-persist)
            if grep -Fq " $2 ro - ext4 fixture ro" "$PROC/self/mountinfo"; then
                command rm -rf "$2";command mkdir "$2";remove_mount "$2"
            fi;;
        bind-ro)
            if [ -f "$F/fail-publish" ] && [ "$(cat "$F/fail-publish")" = "$3" ]; then return 1; fi
            if [ -d "$2" ]; then command cp -R "$2/." "$3/"; else command cp "$2" "$3"; fi
            printf '3 1 0:1 / %s ro - tmpfs fixture rw\n' "$3" >> "$PROC/self/mountinfo";;
        unbind)
            if [ -f "$F/foreign-bind" ] && [ "$(cat "$F/foreign-bind")" = "$3" ]; then return 1; fi
            if grep -Fq " $3 ro - tmpfs fixture rw" "$PROC/self/mountinfo"; then
                case "$3" in
                    */seeds) command rm -rf "$3";command mkdir "$3";;
                    */assets.sha256) command cp "$F/static-assets" "$3";;
                    */local-bd-address) : > "$3";;
                esac
                remove_mount "$3"
            fi;;
        *) return 99;;
    esac
}
'''

    def run(self,role):
        target=json.loads(os.environ.get('A9_IDENTITY_TEST_SHELL','["bash"]'))
        return subprocess.run([*target,str(self.script),role],capture_output=True,timeout=30)

    def events(self):return (self.root/'events').read_text() if (self.root/'events').exists() else ''
