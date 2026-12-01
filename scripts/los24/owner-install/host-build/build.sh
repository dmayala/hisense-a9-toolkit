#!/bin/sh
# Build a9-owner-lp from owner-lp.cpp against the Android 12.1 liblp (the TWRP tree's), on the host or
# cross-compiled static AArch64. Usage: build.sh ANDROID_TREE OUTDIR [aarch64]
# Run under: nix-shell -p gcc openssl.dev zlib.dev   (host)  or
#            nix-shell -p pkgsCross.aarch64-multiplatform.pkgsStatic.stdenv.cc \
#                         pkgsCross.aarch64-multiplatform.pkgsStatic.zlib openssl.dev   (aarch64)
# The libcrypto dependency is replaced by sha256_shim.c (also what the TWRP build does).
set -eu
T=$1; O=$2; ARCH=${3:-host}; H=$(cd "$(dirname "$0")" && pwd); SRC=$H/..
L=$T/system/core/fs_mgr/liblp; B=$T/system/libbase; S=$T/system/core/libsparse
mkdir -p "$O/obj"; printf '%s\n' '#define __builtin_available(...) 1' '#if defined(__cplusplus) && !defined(__GLIBC__)' 'static inline const char* getprogname(void) { return "a9-owner-lp"; }' '#endif' > "$O/fi.h"
# libstdc++ rejects one std::find in liblp/utility.cpp (pointer to group vs vector of pointers): loop instead.
python3 - "$L/utility.cpp" "$O/utility_patched.cpp" <<'PY'
import sys
s=open(sys.argv[1]).read()
a="auto it = std::find(new_group_ptrs.begin(), new_group_ptrs.end(),\n                            &metadata->groups[partition.group_index]);"
assert a in s
open(sys.argv[2],'w').write(s.replace(a,"auto it = new_group_ptrs.begin(); while (it != new_group_ptrs.end() && static_cast<void*>(*it) != static_cast<void*>(&metadata->groups[partition.group_index])) ++it;"))
PY
if [ "$ARCH" = aarch64 ]; then CXX=aarch64-unknown-linux-musl-g++; CC=aarch64-unknown-linux-musl-gcc; LD="-static"; else CXX=g++; CC=gcc; LD=; fi
INC="-include $O/fi.h -I$H -I$T/system/extras/ext4_utils/include -I$L/include -I$B/include -I$S/include -I$T/system/logging/liblog/include -I$T/system/core/libcutils/include -I$L -I$S -I$(echo "$NIX_CFLAGS_COMPILE" | tr ' ' '\n' | grep -m1 openssl | sed 's/^-isystem //;s/^-I//' || true)"
FL="-O1 -w -fexceptions -D_FILE_OFFSET_BITS=64 -D_LARGEFILE64_SOURCE -D_GNU_SOURCE -DA9_LIBLP_NO_VALIDATE_SERIALIZE"
cc17() { $CXX -std=c++17 $FL $INC -c "$1" -o "$O/obj/$(basename "$1").o"; }
for f in $L/builder.cpp $L/reader.cpp $L/writer.cpp $L/partition_opener.cpp $L/images.cpp $L/property_fetcher.cpp \
         $B/file.cpp $B/logging.cpp $B/strings.cpp $B/stringprintf.cpp $B/threads.cpp $B/errors_unix.cpp $B/parsebool.cpp $B/mapped_file.cpp \
         $S/sparse.cpp $S/backed_block.cpp $S/output_file.cpp $S/sparse_crc32.cpp $S/sparse_err.cpp $S/sparse_read.cpp \
         "$O/utility_patched.cpp" "$H/stubs.cpp"; do cc17 "$f"; done
$CXX -std=c++20 $FL $INC -c "$SRC/owner-lp.cpp" -o "$O/obj/owner-lp.o"
$CC -O1 -w -c "$H/sha256_shim.c" -o "$O/obj/sha256_shim.o"
$CXX $LD "$O"/obj/*.o -lz -o "$O/a9-owner-lp"
echo "built $O/a9-owner-lp"
