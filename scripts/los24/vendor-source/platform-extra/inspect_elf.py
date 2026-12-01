#!/usr/bin/env python3
"""Offline ELF identity check for the coordinator's exact extracted ICU members.

No extraction, native build, execution, cache discovery, or binding is performed.
The caller must first verify the plan's container receipt and member provenance.
"""
import struct


def inspect(data, expected_soname):
    if len(data) < 64 or data[:6] != b'\x7fELF\x02\x01' or struct.unpack_from('<H', data, 18)[0] != 183:
        raise ValueError('ELF64 little-endian AArch64 required')
    offset = struct.unpack_from('<Q', data, 32)[0]
    size, count = struct.unpack_from('<HH', data, 54)
    if size < 56 or count > 1024 or offset + size * count > len(data):
        raise ValueError('invalid program headers')
    loads, dynamics = [], []
    for i in range(count):
        kind, _, start, va, _, length, _, _ = struct.unpack_from('<IIQQQQQQ', data, offset + i * size)
        if start + length > len(data):
            raise ValueError('segment exceeds file')
        if kind == 1:
            loads.append((va, start, length))
        elif kind == 2:
            dynamics.append((start, length))
    if len(dynamics) != 1:
        raise ValueError('one dynamic segment required')
    start, length = dynamics[0]
    if length % 16:
        raise ValueError('unaligned dynamic segment')
    tags, terminated = {}, False
    for pos in range(start, start + length, 16):
        tag, value = struct.unpack_from('<QQ', data, pos)
        if tag == 0:
            terminated = True
            break
        tags.setdefault(tag, []).append(value)
    if not terminated or any(len(tags.get(t, [])) != 1 for t in (5, 10, 14)):
        raise ValueError('dynamic string table and SONAME required')
    address, string_size = tags[5][0], tags[10][0]
    candidates = [start + address - va for va, start, length in loads if va <= address and address + string_size <= va + length]
    if len(candidates) != 1:
        raise ValueError('ambiguous or unmapped dynamic strings')
    strings = data[candidates[0]:candidates[0] + string_size]
    def string(index):
        end = strings.find(b'\0', index)
        if index >= len(strings) or end < 0:
            raise ValueError('invalid dynamic string offset')
        return strings[index:end].decode('ascii')
    soname = string(tags[14][0])
    if soname != expected_soname:
        raise ValueError('SONAME differs: ' + soname)
    return dict(elf_class=64, machine=183, soname=soname,
                needed=[string(n) for n in tags.get(1, [])],
                runtime_qualified=False, consumer_symbol_compatibility_verified=False)
