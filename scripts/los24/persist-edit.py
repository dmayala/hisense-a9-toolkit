#!/usr/bin/env -S python3 -I
"""Edit /data/property/persistent_properties: base64 on stdin, NAME=VALUE (set) or NAME= (delete) args,
base64 of the new file on stdout. Order of existing records is kept; a new name is appended.

AOSP PersistentProperties protobuf: repeated message 1 { string name = 1; string value = 2; }
(system/core/init/persistent_properties.cpp). proto3 omits empty strings, so a record with an
empty value is never written: setting NAME= deletes the record.
"""
import base64, sys

def varint(b, i):
    n = s = 0
    while True:
        c = b[i]; i += 1; n |= (c & 0x7f) << s; s += 7
        if not c & 0x80: return n, i

def enc(n):
    o = b''
    while True:
        c = n & 0x7f; n >>= 7
        o += bytes([c | (0x80 if n else 0)])
        if not n: return o

def ld(f, b): return enc(f << 3 | 2) + enc(len(b)) + b

def parse(raw):
    recs, i = [], 0
    while i < len(raw):
        k, i = varint(raw, i); f, w = k >> 3, k & 7
        if w != 2: raise SystemExit('unexpected wire type %d at top level' % w)
        n, i = varint(raw, i); body = raw[i:i + n]; i += n
        if f != 1: raise SystemExit('unexpected top-level field %d' % f)
        d, j = {}, 0
        while j < len(body):
            k, j = varint(body, j); g, w = k >> 3, k & 7
            if w != 2: raise SystemExit('unexpected wire type %d in record' % w)
            m, j = varint(body, j); d[g] = body[j:j + m]; j += m
        recs.append([d.get(1, b'').decode(), d.get(2, b'').decode()])
    return recs

recs = parse(base64.b64decode(sys.stdin.read()))
for a in sys.argv[1:]:
    name, _, val = a.partition('=')
    recs = [r for r in recs if r[0] != name] if not val else recs
    if val:
        for r in recs:
            if r[0] == name: r[1] = val; break
        else: recs.append([name, val])
out = b''.join(ld(1, ld(1, n.encode()) + (ld(2, v.encode()) if v else b'')) for n, v in recs)
print(base64.b64encode(out).decode())
