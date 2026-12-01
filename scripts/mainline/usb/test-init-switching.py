#!/usr/bin/env python3
"""Focused host replay of the shipped platform USB rules plus daily vendor rules.

This models init actions/configfs link constraints, not USB enumeration or MTP
traffic. Run host_init_verifier separately for Android's actual rc parser.
"""
import argparse
from collections import deque
import importlib.util
from pathlib import Path
import re
import shlex
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def actions(text):
    result = []
    for block in re.split(r'(?=^on )', text, flags=re.M):
        lines = block.splitlines()
        if not lines or not lines[0].startswith('on property:'):
            continue
        conditions = dict(p.removeprefix('property:').split('=', 1)
                          for p in lines[0][3:].split(' && '))
        commands = [shlex.split(l) for l in lines[1:]
                    if l.strip() and not l.lstrip().startswith('#')]
        result.append((conditions, commands))
    return result


class Replay:
    def __init__(self, rules):
        self.rules = rules
        self.props = {'sys.usb.configfs': '1', 'sys.usb.controller': 'fixture.udc',
                      'sys.usb.ffs.ready': '0'}
        self.functions = {'ffs.adb', 'ffs.mtp', 'ffs.ptp', 'rndis.gs4'}
        self.links = {}
        self.attrs = {}
        self.bound = False
        self.adbd = False
        self.errors = []
        self.queue = deque()

    def change(self, key, value):
        self.props[key] = value
        for conditions, commands in self.rules:
            if key in conditions and all(self.props.get(k) == v for k, v in conditions.items()):
                self.queue.append(commands)

    def emit(self, key, value):
        self.change(key, value)
        while self.queue:
            for command in self.queue.popleft():
                self.run(command)

    def run(self, command):
        cmd, *args = command
        args = [re.sub(r'\$\{([^}]+)\}', lambda m: self.props[m[1]], a) for a in args]
        if cmd == 'setprop':
            self.change(*args)
        elif cmd in ('start', 'stop'):
            assert args == ['adbd']
            self.adbd = cmd == 'start'
        elif cmd == 'write':
            path, value = args
            if path.endswith('/UDC'):
                if value == 'none':
                    self.bound = False
                elif not self.links or ('ffs.adb' in self.links.values() and self.props['sys.usb.ffs.ready'] != '1'):
                    self.errors.append('bind without functions/descriptors')
                else:
                    self.bound = True
            else:
                if self.bound and path.endswith(('/idVendor', '/idProduct')):
                    self.errors.append('descriptor change while bound')
                self.attrs[path.rsplit('/', 1)[-1]] = value
        elif cmd == 'symlink':
            function, slot = args[0].rsplit('/', 1)[-1], args[1].rsplit('/', 1)[-1]
            if function not in self.functions:
                # Expected legacy mtp.gs0/ptp.gs1 lookup failure. The init
                # builtin does not remove or replace the vendor's f1 link.
                assert function in ('mtp.gs0', 'ptp.gs1')
                return
            if slot not in self.links:
                if self.bound:
                    self.errors.append('link added while bound')
                else:
                    self.links[slot] = function
        elif cmd == 'rm':
            assert not self.bound
            self.links.pop(args[0].rsplit('/', 1)[-1], None)
        elif cmd in ('mkdir', 'rmdir'):
            name = args[0].rsplit('/', 1)[-1]
            if cmd == 'mkdir':
                self.functions.add(name)
            else:
                self.functions.discard(name)
        else:
            raise AssertionError(command)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--vendor', type=Path, required=True)
    ap.add_argument('--platform-init', type=Path, required=True)
    a = ap.parse_args()
    stage = load('usb_init', HERE/'stage-init-switching.py')
    read = lambda n: sp.check_output(['debugfs', '-R', 'cat /'+n, str(a.vendor)], stderr=sp.DEVNULL)
    payload = stage.payload(read)
    platform = (a.platform_init/'init.usb.configfs.rc').read_text()
    vendor = payload[stage.USB_RC].decode()
    system_init = (a.platform_init/'init.rc').read_text()
    assert system_init.index('/vendor/etc/init/hw/init.${ro.hardware}.rc') < system_init.index('/system/etc/init/hw/init.usb.configfs.rc')
    rules = actions(vendor)+actions(platform)
    expected = {'adb': ('4ee7', ['ffs.adb']), 'mtp': ('4ee1', ['ffs.mtp']),
                'mtp,adb': ('4ee2', ['ffs.mtp', 'ffs.adb']), 'ptp': ('4ee5', ['ffs.ptp']),
                'ptp,adb': ('4ee6', ['ffs.ptp', 'ffs.adb']), 'rndis': ('4ee3', ['rndis.gs4']),
                'rndis,adb': ('4ee4', ['rndis.gs4', 'ffs.adb'])}
    model = Replay(rules)
    # Repeated transitions expose stale links, descriptor ordering and the
    # platform's removal/recreation of rndis.gs4.
    for mode in list(expected)*2:
        model.emit('sys.usb.config', 'none')
        assert not model.bound and not model.links and not model.adbd
        assert model.props['sys.usb.state'] == 'none'
        model.emit('sys.usb.config', mode)
        if 'adb' in mode:
            assert not model.bound and model.adbd
            model.emit('sys.usb.ffs.ready', '1')
        pid, functions = expected[mode]
        assert model.bound and list(model.links.values()) == functions, (mode, model.links)
        assert model.attrs['idProduct'] == '0x'+pid and model.attrs['idVendor'] == '0x18d1'
        assert model.props['sys.usb.state'] == mode
        assert not model.errors, model.errors
    print('PASS 1: 14 mode transitions through none; ADB readiness, VID/PIDs, FFS links, state and RNDIS recreation')
    model.emit('init.svc.adbd', 'restarting')
    assert model.props['sys.usb.ffs.ready'] == '0'
    bad = Replay(actions(platform)+actions(vendor))
    bad.emit('sys.usb.config', 'mtp')
    assert bad.errors and not bad.bound, 'replay must detect incorrect import ordering'
    print('PASS 2: restart clears readiness; reversed import order is detected')
    hardware = payload[stage.HARDWARE].decode()
    for token in ('start adbd', 'setprop sys.usb.config adb', 'setprop sys.usb.configfs 1',
                  'serialnumber ${ro.serialno}', 'copy /vendor/etc/adb_keys', 'mount functionfs mtp', 'mount functionfs ptp'):
        assert token in hardware, token
    assert 'screen_brightness' not in hardware and '/g1/UDC' not in hardware
    helper = payload[stage.HELPER].decode()
    assert helper[helper.index('G=/config/usb_gadget/g1\n'):] == (HERE/'session-monitor-loop.sh').read_text()
    assert 'setprop sys.usb.configfs' not in helper
    assert (HERE/'boot-fallback.sh').read_text() in helper
    assert payload[stage.MONITOR].startswith(b'\x7fELF')
    assert b'<hal' not in payload[stage.MANIFEST] and b'\nservice ' not in payload[stage.HAL_RC]
    assert payload == stage.payload(lambda n: payload[n] if n in payload else read(n))
    print('PASS 3: early adbd/serial/mounts/fallback preserved, observer-only state loop, HAL withdrawn, brightness removed, migration idempotent')
    # Exercise the retaining installer's new explicit metadata-template path on
    # a tiny real ext4 image, avoiding another full vendor copy.
    release = load('release', HERE.parent/'release/build.py')
    with tempfile.TemporaryDirectory(prefix='a9-usb-init-') as name:
        root = Path(name)
        tree = root/'tree'; (tree/'etc/init/hw').mkdir(parents=True)
        (tree/stage.HARDWARE).write_bytes(b'# fixture\n')
        image = root/'base.img'
        with image.open('wb') as f:
            f.truncate(8*1024**2)
        sp.run(['mke2fs', '-q', '-F', '-t', 'ext4', '-d', str(tree), str(image)], check=True)
        work = root/'work'; work.mkdir()
        release.install(image, root/'out.img', {stage.USB_RC: payload[stage.USB_RC]}, set(), work,
                        new_templates={stage.USB_RC: stage.HARDWARE})
        assert release.metadata(image, stage.HARDWARE) == release.metadata(root/'out.img', stage.USB_RC)
        script = root/'helper.sh'; script.write_text(helper)
        sp.run(['sh', '-n', str(script)], check=True)
    print('PASS 4: actual ext4 new-file installation/metadata preservation and helper shell syntax')


if __name__ == '__main__':
    main()
