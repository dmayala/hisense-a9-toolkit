# Recovered RC1 kernel inputs

Read `docs/los24-corresponding-source.md` from the export root. The cumulative
baseline patch, final sparse overlay, full config, display module snapshots and
103-module inventory recover source inputs for R93/R90/R131. They are not yet a
verified clean full build. A matching release string or ABI is insufficient.

The native overlay stage indices in source-lineage.json are ordered:
0 wrapped-Unicode native source; 1 INTEG36 native source; 2 INTEG43 native source;
3 renewable FP9929A; 4 R90 no-latch; 5 R93 GENI. Files identical to the tracked
baseline are omitted. Missing old symlinks are counted, not claimed recovered.
R93 bridge/panel files live separately in module-inputs/bridge. Kernel
provisioned DTS inputs are deliberately absent.

RC1-E adds the measured RC1-A Image and all 103 module identities,
modinfo metadata, exact R99 bridge/panel snapshots, all upstream Linux SPDX
licence texts/exceptions, and original retained-member hashes. Read RC1-E.md.
The older bridge/ snapshot is historical R93; it is not the shipped R99 pair.

The clean replacement build is in ../rc1g/. Its compiler/ABI/two-run execution
is pending; source-recovery evidence here retains its historical scope.
