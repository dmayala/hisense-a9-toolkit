#!/usr/bin/env bash
# Coordinator-only option-A takeover / explicit B data return. Host-only by default.
set -euo pipefail
HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
# Validate all host inputs BEFORE sourcing a9-env (which can discover USB).
python3 -B "$HERE/persistent_install.py" "$@" --validate-only
write=0
for arg in "$@"; do [[ $arg != --write ]] || write=1; done
(( write )) || exit 0
. "$HERE/../a9-env.sh"
a9_usb_lock_inherit
# Keep this shell alive: it owns the existing USB lock keeper.
python3 -B "$HERE/persistent_install.py" "$@"
