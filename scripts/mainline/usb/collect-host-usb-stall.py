#!/usr/bin/env python3
"""Owner-run host USB metadata capture. Never invokes a phone tool.

Reads an EXISTING usbmon node with GETX(data=NULL, alloc=0): no URB payload
is copied to this process. Only anonymous ADB bulk counters reach stdout.
Does not load modules, mount debugfs, change permissions, or submit USB I/O.
"""
import argparse
from collections import Counter
import ctypes
import fcntl
import json
import os
from pathlib import Path
import select
import signal
import struct
import sys
import time


HEADER = struct.Struct('=QBBBBHccqiiII8siiII')
GET_SIZE = struct.calcsize('@PPN')
GETX = 0x40000000 | (GET_SIZE << 16) | 0x920A
STATS = 0x80089203


def adb_interface(device):
    """Only interface/endpoint metadata; never serial/manufacturer/strings."""
    bus = int((device/'busnum').read_text())
    address = int((device/'devnum').read_text())
    found = []
    for interface in device.glob('*:*'):
        triplet = [int((interface/name).read_text(), 16) for name in
                   ('bInterfaceClass', 'bInterfaceSubClass', 'bInterfaceProtocol')]
        if triplet != [0xff, 0x42, 1]:
            continue
        endpoints = set()
        for ep in interface.glob('ep_*'):
            if int((ep/'bmAttributes').read_text(), 16) & 3 == 2:
                endpoints.add(int((ep/'bEndpointAddress').read_text(), 16))
        found.append(endpoints)
    if (not 1 <= bus <= 65535 or not 1 <= address <= 127 or len(found) != 1
            or len(found[0]) != 2 or sum(bool(x & 128) for x in found[0]) != 1
            or any(not 1 <= (x & 127) <= 15 for x in found[0])):
        raise ValueError('ambiguous interface')
    return bus, address, found[0]


class Monitor:
    def __init__(self, fd):
        self.fd = fd
        self.header_buffer = ctypes.create_string_buffer(HEADER.size)
        # Alloc=0 and data=NULL are essential: never request a payload buffer.
        self.request = struct.pack('@PPN', ctypes.addressof(self.header_buffer), 0, 0)

    def event(self):
        fcntl.ioctl(self.fd, GETX, self.request)
        return HEADER.unpack(self.header_buffer.raw)

    def dropped(self):
        _, dropped = struct.unpack('=II', fcntl.ioctl(self.fd, STATS, bytes(8)))
        return dropped


class Totals:
    def __init__(self, bus, address, endpoints):
        self.bus, self.address, self.endpoints = bus, address, endpoints
        self.counts = {'in': Counter(), 'out': Counter()}
        self.pending = {}
        self.dropped = self.unmatched = self.reused = 0

    def event(self, h, now):
        tag, event, transfer, endpoint, address, bus = h[:6]
        if transfer != 3 or (bus, address) != (self.bus, self.address) or endpoint not in self.endpoints:
            return
        if event not in (ord('S'), ord('C'), ord('E')):
            return
        status, length = h[10], h[11]
        side = 'in' if endpoint & 128 else 'out'
        c = self.counts[side]
        if event == ord('S'):
            c['submitted'] += 1
            c['submitted_bytes'] += length
            if tag in self.pending:
                self.reused += 1
            self.pending[tag] = (side, length, now)
            if len(self.pending) > 65536:
                raise ValueError('correlation limit')
        else:
            previous = self.pending.pop(tag, None)
            if previous is None:
                self.unmatched += 1
                c['unmatched_terminal_events'] += 1
            c['callbacks' if event == ord('C') else 'submission_errors'] += 1
            if event == ord('C') and status == 0:
                c['completed_ok'] += 1
                c['completed_ok_bytes'] += length
                if previous and length < previous[1]:
                    c['short_completions'] += 1
            elif -4095 <= status < 0:
                c['errno_' + str(-status)] += 1

    def snapshot(self, now):
        sides = {}
        for side, counters in self.counts.items():
            pending = [entry for entry in self.pending.values() if entry[0] == side]
            sides[side] = dict(counters, observed_pending=len(pending),
                               observed_pending_bytes=sum(x[1] for x in pending),
                               oldest_observed_pending_seconds=round(max(
                                   (now-x[2] for x in pending), default=0), 3))
        return {'bulk': sides, 'dropped_events_total': self.dropped,
                'unmatched_terminal_events': self.unmatched,
                'reused_pending_tags': self.reused,
                'correlation_incomplete': bool(self.dropped or self.reused or self.unmatched)}


def emit(value):
    print(json.dumps(value, sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sysfs-device', required=True, type=Path,
                        help='owner-selected host USB device directory, not an interface')
    parser.add_argument('--seconds', default=135, type=int, choices=range(2, 181),
                        metavar='2..180')
    args = parser.parse_args()
    fd = None
    stopped = False

    def stop(_signum, _frame):
        nonlocal stopped
        stopped = True

    try:
        if sys.byteorder != 'little' or GET_SIZE != 24:
            raise ValueError('unsupported ABI')
        bus, address, endpoints = adb_interface(args.sysfs_device)
        fd = os.open('/dev/usbmon' + str(bus), os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        reader, totals = Monitor(fd), Totals(bus, address, endpoints)
        poller = select.poll()
        poller.register(fd, select.POLLIN)
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, stop)
        start = time.monotonic()
        next_report = start + 1
        emit({'host_usb_capture_version': 1, 'ready': True,
              'start_unix_seconds': round(time.time(), 3), 'payload_buffer_bytes': 0})
        while not stopped and time.monotonic() - start < args.seconds:
            # Drain for at most 200ms before checking deadline/report/signal.
            until = time.monotonic() + 0.2
            while time.monotonic() < until:
                try:
                    totals.event(reader.event(), time.monotonic())
                except BlockingIOError:
                    break
                except InterruptedError:
                    continue
            now = time.monotonic()
            if now >= next_report:
                totals.dropped += reader.dropped()
                emit(dict(totals.snapshot(now), elapsed_seconds=round(now-start, 3)))
                next_report = now + 1
            poller.poll(100)
        totals.dropped += reader.dropped()
        emit(dict(totals.snapshot(time.monotonic()), complete=True,
                  elapsed_seconds=round(time.monotonic()-start, 3), interrupted=stopped))
        return 0
    except OSError as error:
        emit({'capture_failed': True, 'errno': error.errno})
        return 1
    except (ValueError, OverflowError):
        emit({'capture_failed': True, 'reason': 'unsupported_or_ambiguous_metadata'})
        return 1
    finally:
        if fd is not None:
            os.close(fd)


if __name__ == '__main__':
    raise SystemExit(main())
