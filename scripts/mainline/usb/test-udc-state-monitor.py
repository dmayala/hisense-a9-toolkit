#!/usr/bin/env python3
"""Build the observer and execute its state-machine tests under Android/QEMU."""
import argparse
import importlib.util
import os
from pathlib import Path
import subprocess as sp

HERE = Path(__file__).resolve().parent
SYSROOT = Path('/home/user/A9-build/mainline/adsp/review77/manifest-sysroot/system')
QEMU = '/nix/store/va22pj11gdvzz2vzb8410f62lj53mjq2-qemu-user-10.1.0/bin/qemu-aarch64'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    spec = importlib.util.spec_from_file_location('usb_stage', HERE/'stage-init-switching.py')
    stage = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(stage)
    stage.build_monitor(a.out/'observer-test', HERE/'test-udc-state-monitor.c')
    stage.build_monitor(a.out/'a9ml-usb-state')
    sp.run([QEMU, '-L', '/', str(SYSROOT/'bin/linker64'), str(a.out/'observer-test')],
           env=dict(os.environ, LD_LIBRARY_PATH=str(SYSROOT/'lib64')), check=True, timeout=10)


if __name__ == '__main__':
    main()
