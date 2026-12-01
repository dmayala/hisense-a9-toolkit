#!/usr/bin/env bash
# Offline artifact construction only; no installation or data initialization.
set -euo pipefail
exec python3 -B "$(dirname "${BASH_SOURCE[0]}")/make_persistent.py" "$@"
