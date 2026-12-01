#!/usr/bin/env -S python3 -I
"""Decode /data/property/persistent_properties (base64 on stdin or argv file) to name=value lines.

AOSP PersistentProperties protobuf: repeated message 1 { string name = 1; string value = 2; }.
"""
import base64, sys

def varint(b, i):
    n = s = 0
    while True:
        c = b[i]; i += 1; n |= (c & 0x7f) << s; s += 7
        if not c & 0x80: return n, i

def fields(b):
    i = 0
    while i < len(b):
        k, i = varint(b, i); f, w = k >> 3, k & 7
        if w == 2:
            n, i = varint(b, i); yield f, b[i:i + n]; i += n
        elif w == 0: _, i = varint(b, i)
        elif w == 1: i += 8
        elif w == 5: i += 4
        else: raise SystemExit('bad wire type %d' % w)

raw = base64.b64decode(sys.stdin.read())
for f, rec in fields(raw):
    if f != 1: continue
    d = dict(fields(rec))
    print('%s=%s' % (d.get(1, b'').decode(), d.get(2, b'').decode()))
