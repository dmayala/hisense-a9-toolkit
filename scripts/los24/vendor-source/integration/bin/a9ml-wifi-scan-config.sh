#!/system/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Device capability configuration only; never reads a network or credential.
set -eu
if ! timeout --foreground -s KILL 10 /system/bin/cmd device_config put wifi software_pno_enabled true >/dev/null 2>&1; then
    /system/bin/log -p e -t a9wifi-scan 'software PNO configuration failed'
    exit 1
fi
value=$(timeout --foreground -s KILL 10 /system/bin/cmd device_config get wifi software_pno_enabled 2>/dev/null) || exit 1
[ "$value" = true ] || exit 1
/system/bin/log -p i -t a9wifi-scan 'software PNO enabled'
