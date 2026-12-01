#!/usr/bin/env bash
# Coordinator-run, after review. Builds only the vendor battery module.
# Does not rebuild Image/boot or access a device or vendor image.
set -euo pipefail
task_root=/home/user/A9-wt/byakuya-battery-transient-r9
module_output=/home/user/A9-build/los24-rc1/byakuya/battery-transient-r9-module
cd "$task_root"
export PYTHONDONTWRITEBYTECODE=1
export NIX_CONFIG=$'substituters =\nbuilders =\nmax-jobs = 0\n'
exec nix-shell --pure --option substituters '' --option builders '' --option max-jobs 0 \
  /share/build/los24-rc1g-toshiro-r9/offline-toolchain.nix \
  --run "python3 -B '$task_root/scripts/mainline/kernel/rc1g/build_battery_module.py' --out '$module_output'"
