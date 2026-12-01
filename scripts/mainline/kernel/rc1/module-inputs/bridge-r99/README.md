# Shipped RC1-A bridge/panel inputs

These are the final R99 addendum-gpio C inputs, not the older R93 module
snapshots in ../bridge. Native Image remains R93. source-build.json binds both
source digests to the historical build outputs that equal the RC1-A vendor
module bytes. The original R99 addendum was not committed; this export versions
the recovered source. Existing source copyright/SPDX comments are preserved.

Use a fresh copy of compiled-inputs/ as the module directory. It contains the
actual compiled C files, Makefile and FP9929A published header. The panel build
rewrote one include to use that header; source-build.json records the exact
transform and every compiled-input digest. The original path-layout snapshots
under drivers/ preserve the pre-staging source-pins.json inputs.
After the build, strip each module with the recorded --strip-debug command;
the shipped files are not the unstripped module-directory outputs.
Build with normal external-module Kbuild against the exact R93 prepared tree
using the command in source-build.json. No patch must be reapplied to these
already-patched C files. The prepared kernel, generated inputs and exact
portable compiler closure are not reconstructed here. This is source recovery,
not a verified reproducible build recipe or a new hardware/power change.
