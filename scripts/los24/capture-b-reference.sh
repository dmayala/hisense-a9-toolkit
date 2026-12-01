#!/usr/bin/env bash
# Coordinator-only, two-stage read-only capture. Never reboots or mounts.
set -euo pipefail
umask 077
HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
# Reject paths/inputs and handle --help before a9-env can discover USB.
python3 -B "$HERE/capture_b_reference.py" "$@" --validate-only
for arg in "$@"; do case "$arg" in -h|--help|--validate-only) exit 0;; esac; done
. "$HERE/../a9-env.sh"
export A9_SERIAL
a9_usb_lock_inherit
# Shell stays alive as lock owner; the coordinator may also lend its lease.
python3 -B "$HERE/capture_b_reference.py" "$@"
