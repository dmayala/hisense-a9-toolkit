# A9 maXTouch HSYNC recovery

`../kernel/patches/0068-input-atmel-mxt-stock-hsync-recovery.patch` applies to
Linux 7.2.10's `drivers/input/touchscreen/atmel_mxt_ts.c` (dev10 source SHA256
`610bd342ab48fd940e7aef264ce28dca2a53c09e05426dc5cac8f109a8f87c3b`).
The ordinary `kernel/build.sh` patch-series loop picks it up. It is scoped to
the root machine compatible `hisense,hlte556n`.

On **each** T6 SIGERR report, it clears T46 byte 4, then flattened T111 bytes
25, 55 and 85, stopping at the first failed write. This reproduces stock's
branch at `0xffffff800899e41c` and calls at `0xffffff800899e448`,
`0xffffff800899e774`, `0xffffff800899e818`, `0xffffff800899e96c`.
Offsets are checked against size times instance count; there is no assumption
that T111 has 30-byte instances. The upstream single-instance write helper
is unchanged.

The always-compiled, ratelimited outcome looks like:

```text
A9_MXT_HSYNC_LOST T6=0x20 recovery=4/4 ret=0
```

`recovery` counts completed writes. For example, `2/4 ret=-5` means the third
write failed after two succeeded. Log rate limiting never suppresses recovery.
There is no cable callback, T6 calibration, controller reset or BACKUPNV change.

The companion change to `../pmic/battery/pmi632-battery.c` always emits its
existing `A9_USB_POWER present=old->new ...` line on a sampled cable-presence
edge, even with `event_debug=0`. Initial and steady samples stay quiet. Extra
ONLINE-only and battery-status messages still require `event_debug=1`. This
is the existing roughly one-second battery poll, not the precise USB-port IRQ
time, and the log adds no charging-policy or register write.

## Native incremental kernel builder

For the builder using `adb-stall-20261027/test-kernel-*`, apply 0068 to a
**private, materialized** copy of `drivers/input/touchscreen/atmel_mxt_ts.c`.
A patch through an existing source symlink would alter its shared target.
Leave the existing USB patches, source snapshots and running build files alone.

```sh
patch --batch --fuzz=0 -p1 -d "$K" \
  -i "$REPO/scripts/mainline/kernel/patches/0068-input-atmel-mxt-stock-hsync-recovery.patch"
```

Recompile **`drivers/input/touchscreen/atmel_mxt_ts.o`** with the saved dev10
`.atmel_mxt_ts.o.cmd`, redirecting its source/include roots and output into the
private build. Replace that member in the ordered native link inputs. Merely
applying the patch while reusing the old touch object has no effect. Relink
and run the builder's existing image/export checks normally.

Cable logging is in the separate **`pmi632-battery.ko` vendor module**. Rebuild
it from this branch with `pmic/battery/module-payload.py`'s existing
`build(out, kernel, prepared=..., source=...)` interface and replace the module
in the vendor staging tree. A boot-only update cannot install the cable log.
This source change leaves `power_supply_changed()` and charging behavior intact.

Compiled handoff in
`/home/user/A9-build/mainline/touch-after-unplug-20261028/hsync-implementation/`:

- `atmel_mxt_ts.o`: compiled against dev10 retained headers/config; the pristine
  replay exactly matches the retained dev10 object after stripping debug.
- `battery-r2/pmi632-battery.ko`: built against dev10, all 51 import CRCs and
  vermagic verified. `battery-r2/battery-build.json` pins all module sources.
- `touch-build.json`, `compile-commands.json`, `symbol-check.json`,
  `host-tests.log`: exact identities, commands and focused results.

The touch object is a convenience for the current builder. The committed patch
and source change are the reproducible inputs; no object, module or firmware
is committed. These artifacts have not been linked into or tested on a phone.

## Focused host checks

After applying the patch:

```sh
python3 -B scripts/mainline/touch/test-hsync.py \
  --source "$K/drivers/input/touchscreen/atmel_mxt_ts.c"
```

This compiles the actual patched functions with mocked I²C and tests the
status trigger, repeat reports, two instance layouts, ordered writes,
first-error handling and cable log transitions. It supplements the real arm64
object/module builds; it does not establish that HSYNC loss caused the incident.
Stock evidence and limits are in
[`runs/touch-after-unplug-20261028.md`](../../../runs/touch-after-unplug-20261028.md).
