#!/usr/bin/env bash
# Offline artifact construction only; never invokes a phone command.
set -euo pipefail
exec python3 -B "$(dirname "${BASH_SOURCE[0]}")/make_a_ram.py" "$@"
