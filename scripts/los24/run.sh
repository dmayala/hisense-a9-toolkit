#!/usr/bin/env bash
# Run a command (default: interactive shell) in the LOS 24 build container.
#   scripts/los24/run.sh                 # shell in /share/build/los24
#   scripts/los24/run.sh repo sync ...   # one command
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
img=localhost/a9-los24-build:latest
sudo podman image exists "$img" || sudo podman build -t "$img" "$here"
mkdir -p /share/build/los24 /share/build/ccache /share/build/home
tty=(); [ -t 0 ] && tty=(-it)
# Rootful podman (rootless has no runtime dir here), running as our uid:
# the NFS export squashes root, and files must stay owned by user.
# This VM also runs the homelab. Cap the build's RAM so the kernel reclaims and
# swaps the build's own pages, not the services' (Soong analysis peaks ~52 GB
# and otherwise pushes everything else out), and give it the lowest CPU/IO share.
# Override with A9_BUILD_MEM (e.g. 48g) if the box changes.
exec sudo podman run --rm "${tty[@]}" --user "$(id -u):$(id -g)" --network=host \
  --memory "${A9_BUILD_MEM:-64g}" --memory-swap -1 \
  --cpu-shares 128 --blkio-weight 10 \
  -v /share/build:/share/build \
  -e HOME=/share/build/home -w /share/build/los24 \
  "$img" "${@:-bash}"
