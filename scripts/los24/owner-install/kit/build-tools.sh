#!/bin/sh
# Build the pinned e2fsprogs 1.47.4 and patchelf 0.15.2 into ./tools (no root, no install).
# Needs: C and C++ compilers, make, curl or wget, xz, bzip2, sha256sum. About 3 minutes.
# a9-owner-build.sh puts ./tools/bin and ./tools/sbin first on PATH when they exist.
set -eu
here=$(cd "$(dirname "$0")" && pwd); dest="$here/tools"; work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
fetch() { # url sha256 file
    if command -v curl >/dev/null; then curl -fL -o "$work/$3" "$1"; else wget -O "$work/$3" "$1"; fi
    [ "$(sha256sum "$work/$3" | cut -d' ' -f1)" = "$2" ] || { echo "checksum mismatch for $3" >&2; exit 1; }
}
mkdir -p "$dest"
fetch https://mirrors.kernel.org/pub/linux/kernel/people/tytso/e2fsprogs/v1.47.4/e2fsprogs-1.47.4.tar.xz \
    fd5bf388cbdbe006a3d3b318d983b2948382440acc85a87f1e7d108653e8db0b e2fs.tar.xz
fetch https://github.com/NixOS/patchelf/releases/download/0.15.2/patchelf-0.15.2.tar.bz2 \
    17745f564159c8e228fc412da65a2048b846c4b6b4220b77cbf22416e02f2d7c patchelf.tar.bz2
cd "$work" && tar xf e2fs.tar.xz && tar xf patchelf.tar.bz2
(cd e2fsprogs-1.47.4 && ./configure --prefix="$dest" --disable-nls --disable-fuse2fs >/dev/null && make -j"$(nproc)" >/dev/null && make install >/dev/null)
(cd patchelf-0.15.2 && ./configure --prefix="$dest" >/dev/null && make -j"$(nproc)" >/dev/null && make install >/dev/null)
echo "built into $dest: $("$dest/sbin/mke2fs" -V 2>&1 | head -1), $("$dest/bin/patchelf" --version)"
