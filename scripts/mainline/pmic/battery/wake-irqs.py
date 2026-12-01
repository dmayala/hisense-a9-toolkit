#!/usr/bin/env python3
"""Add R125 charger wake IRQs to a derived mainline DTB; never edits an image.

The PMI632 charger node inherits the four-cell SPMI interrupt domain. Specifiers
come from the saved stock merged DT, not GPIO guesses. Use on a private DT copy.
"""
import argparse
from pathlib import Path
import subprocess as sp

# name, USID, peripheral, IRQ bit, trigger (1 rising / 3 both)
IRQS = [
    ('usbin-plugin', 2, 19, 4, 3),
    ('usbin-src-change', 2, 19, 6, 1),
    ('usbin-ov', 2, 19, 3, 3),
    ('usbin-uv', 2, 19, 2, 1),
    ('chg-state-change', 2, 16, 1, 1),
    ('chgr-error', 2, 16, 0, 1),
    ('bat-temp', 2, 18, 0, 1),
    ('bat-ov', 2, 18, 2, 3),
    ('bat-therm-or-id-missing', 2, 18, 4, 3),
    ('bat-terminal-missing', 2, 18, 5, 3),
    ('temp-change', 2, 22, 6, 1),
    ('wdog-bark', 2, 22, 1, 1),
    ('wdog-snarl', 2, 22, 0, 1),
]


def apply(dtb, node, tools):
    dtb, tools = Path(dtb), Path(tools)
    sp.run([str(tools/'fdtput'), '-t', 's', str(dtb), node,
            'interrupt-names', *(r[0] for r in IRQS)], check=True)
    sp.run([str(tools/'fdtput'), '-t', 'x', str(dtb), node,
            'interrupts', *(f'{v:x}' for r in IRQS for v in r[1:])], check=True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--dtb', type=Path, required=True)
    ap.add_argument('--node', required=True)
    ap.add_argument('--tools', type=Path, default=Path('/nix/store/yaiai057d2syqi8g5rnajklffq8f8jah-dtc-1.7.2/bin'))
    args = ap.parse_args()
    apply(args.dtb, args.node, args.tools)
