#!/usr/bin/env python3
"""Run the real a9-owner-lp logic against a REAL factory Virtual-A/B super layout.

Needs a host build of the helper (A9_OWNER_LP_HOST, built from the same owner-lp.cpp
against the Android 12.1 liblp; see check-host.py) and the first 1 MiB of a factory super
(A9_STOCK_SUPER_HEAD: geometry + the three metadata slots, e.g. super_1.img of the stock
package, which carries no firmware payload). Skipped when either is absent. The super is
a sparse 10 GiB scratch file; nothing touches a phone.
"""
import os, shutil, subprocess as sp, tempfile, unittest
from pathlib import Path

LP = os.environ.get('A9_OWNER_LP_HOST'); HEAD = os.environ.get('A9_STOCK_SUPER_HEAD')
SUPER_BYTES = 10 * 1024**3
SYSTEM, VENDOR = 2369118208, 847532032   # RC2 system.img / vendor.img sizes


def run(*a, ok=True):
    r = sp.run([LP, *map(str, a)], text=True, capture_output=True)
    if ok: assert r.returncode == 0, (a, r.stderr)
    return r


@unittest.skipUnless(LP and HEAD and Path(LP).is_file() and Path(HEAD).is_file(), 'host helper / factory super head absent')
class RealSuper(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(prefix='a9-lp-real-'); self.d = Path(self.t.name)
        self.super = self.d / 'super.img'
        with open(self.super, 'wb') as f: f.truncate(SUPER_BYTES)
        with open(self.super, 'r+b') as f, open(HEAD, 'rb') as h: f.write(h.read())
    def tearDown(self): self.t.cleanup()
    def lpdump(self, slot):
        return sp.run(['lpdump', '-s', str(slot), str(self.super)], text=True, capture_output=True, check=True).stdout

    def test_self_test_and_geometry(self):
        self.assertIn('PASS', run('self-test').stdout)
        self.assertIn('Metadata slot count: 3', self.lpdump(0))     # the case the old tool refused
        self.assertEqual(int(run('size', self.super, 'system_a').stdout), 4273311744)
        self.assertEqual(run('size', self.super, 'system_b').stdout.strip(), '0')

    def test_table_for_dmctl(self):
        row = run('table', self.super, 'vendor_a').stdout.split()
        self.assertEqual(row[0], 'linear'); self.assertEqual(row[3], str(self.super))

    def test_plan_apply_both_directions_keeps_source(self):
        for suffix, other in (('b', 'a'), ('a', 'b')):
            with open(self.super, 'r+b') as f, open(HEAD, 'rb') as h: f.write(h.read())
            if suffix == 'a':   # make the other slot the populated one first: plan b, apply b, then target a
                pb, pa = self.d / 'p0.lp', self.d / 'p1.lp'
                run('plan', self.super, 'b', SYSTEM, VENDOR, pb, pa); run('apply', self.super, 'b', pb, pa)
            src_before = {n: run('table', self.super, f'{n}_{other}').stdout for n in ('system', 'vendor')}
            before, after = self.d / f'before-{suffix}.lp', self.d / f'after-{suffix}.lp'
            self.assertIn('super_free_bytes=', run('plan', self.super, suffix, SYSTEM, VENDOR, before, after).stdout)
            run('apply', self.super, suffix, before, after)
            self.assertEqual(int(run('size', self.super, f'system_{suffix}').stdout), SYSTEM)
            self.assertEqual(int(run('size', self.super, f'vendor_{suffix}').stdout), VENDOR)
            self.assertEqual(src_before, {n: run('table', self.super, f'{n}_{other}').stdout for n in ('system', 'vendor')})
            self.assertEqual(self.lpdump(0).split('\n', 1)[1], self.lpdump(1).split('\n', 1)[1])
            self.assertIn('virtual_ab_device', self.lpdump(0))
            self.assertNotIn(f'Name: product_{suffix}\n  Group: qti_dynamic_partitions_{suffix}\n  Attributes: readonly\n  Extents:\n    0 ..', self.lpdump(0))

    def test_refuses_oversize_and_second_plan_file(self):
        before, after = self.d / 'b.lp', self.d / 'a.lp'
        self.assertNotEqual(run('plan', self.super, 'b', 9 * 1024**3, VENDOR, before, after, ok=False).returncode, 0)
        run('plan', self.super, 'b', SYSTEM, VENDOR, self.d / 'c.lp', self.d / 'd.lp')
        self.assertNotEqual(run('plan', self.super, 'b', SYSTEM, VENDOR, self.d / 'c.lp', self.d / 'd.lp', ok=False).returncode, 0)


if __name__ == '__main__': unittest.main(verbosity=2)
