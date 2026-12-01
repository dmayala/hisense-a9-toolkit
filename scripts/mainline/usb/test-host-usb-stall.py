#!/usr/bin/env python3
"""Synthetic host-only smoke. Never opens a USB/sysfs/usbmon device."""
import ctypes
import importlib.util
import io
import json
from pathlib import Path
import struct
import tempfile
from unittest.mock import patch
from contextlib import redirect_stdout


HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('usb_capture', HERE/'collect-host-usb-stall.py')
capture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(capture)


def header(tag=0x123456789abc, event='S', endpoint=2, status=-115, length=16384,
           address=8, bus=4, transfer=3):
    return capture.HEADER.pack(tag, ord(event), transfer, endpoint, address, bus,
                               b'Z', b'Z', 1000, 20, status, length, 0,
                               b'PRIVATE!', 0, 0, 0, 0)


with tempfile.TemporaryDirectory(prefix='usb-host-fixture-') as name:
    root = Path(name)
    (root/'busnum').write_text('4\n')
    (root/'devnum').write_text('8\n')
    (root/'serial').write_text('PRIVATE_SENTINEL')
    for index, triplet in enumerate(((255, 66, 1), (6, 1, 1))):
        interface = root/f'fixture:1.{index}'
        interface.mkdir()
        for key, value in zip(('bInterfaceClass', 'bInterfaceSubClass', 'bInterfaceProtocol'), triplet):
            (interface/key).write_text(f'{value:02x}\n')
        for endpoint in (2, 0x81):
            ep = interface/f'ep_{endpoint:02x}'
            ep.mkdir()
            (ep/'bmAttributes').write_text('02\n')
            (ep/'bEndpointAddress').write_text(f'{endpoint:02x}\n')
    before = {str(p): p.read_bytes() for p in root.rglob('*') if p.is_file()}
    assert capture.adb_interface(root) == (4, 8, {2, 0x81})
    assert before == {str(p): p.read_bytes() for p in root.rglob('*') if p.is_file()}
print('PASS selects ADB bulk metadata from fixtures without reading serial or mutation')


def ioctl(_fd, request, arg):
    if request == capture.GETX:
        pointer, data, alloc = struct.unpack('@PPN', arg)
        assert data == 0 and alloc == 0, 'payload requested'
        ctypes.memmove(pointer, header(), capture.HEADER.size)
        return 0
    assert request == capture.STATS
    return struct.pack('=II', 7, 2)


with patch.object(capture.fcntl, 'ioctl', side_effect=ioctl), \
        patch.object(capture.os, 'open', side_effect=AssertionError('live device open')):
    reader = capture.Monitor(99)
    h = reader.event()
    assert len(reader.header_buffer.raw) == 64 and h[11] == 16384
    assert reader.dropped() == 2
print('PASS GETX uses a 64-byte header with NULL payload pointer and zero allocation')


totals = capture.Totals(4, 8, {2, 0x81})
feed = lambda now, **kw: totals.event(capture.HEADER.unpack(header(**kw)), now)
feed(1, address=9)  # unrelated device
feed(1, transfer=2)  # control, including the private setup bytes
assert totals.snapshot(2)['bulk']['out']['observed_pending'] == 0
feed(2)
s = totals.snapshot(5)
assert s['bulk']['out']['submitted_bytes'] == 16384
assert s['bulk']['out']['oldest_observed_pending_seconds'] == 3
feed(6, event='C', status=0, length=4096)
feed(7, event='C', endpoint=0x81, tag=5, status=0, length=24)  # preexisting IN
feed(8, tag=7)
feed(9, tag=7, event='E', status=-12)
feed(10, tag=8)
feed(11, tag=8)  # loss/reuse cannot be called complete correlation
totals.dropped += 2
s = totals.snapshot(12)
assert s['bulk']['out']['completed_ok_bytes'] == 4096
assert s['bulk']['out']['short_completions'] == 1
assert s['bulk']['out']['errno_12'] == 1
assert s['unmatched_terminal_events'] == 1 and s['correlation_incomplete']
output = io.StringIO()
with redirect_stdout(output):
    capture.emit(s)
assert 'PRIVATE' not in output.getvalue()
assert str(0x123456789abc) not in output.getvalue()
assert all(key not in output.getvalue() for key in ('"bus"', '"address"', '"tag"', '"endpoint"'))
assert json.loads(output.getvalue()) == s
print('PASS pending/completed/short/error/drop evidence and anonymous output')
