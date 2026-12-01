#!/usr/bin/env -S python3 -I
"""Decode a SettingsProvider settings_{global,secure,system}.xml (base64 on stdin) to name=value lines.

Handles plain text XML and Android Binary XML (ABX, magic 'ABX\\0'; libcore/.../BinaryXmlSerializer.java:
token byte = type<<4 | command; strings are 2-byte-length UTF; interned strings use a 2-byte table index,
0xFFFF = new entry follows). Only <setting name=.. value=..> elements are reported.
"""
import base64, struct, sys, re
import xml.etree.ElementTree as ET

START_TAG, END_TAG, TEXT, ATTRIBUTE = 2, 3, 4, 15
T_NULL, T_STR, T_INTERN, T_HEX, T_B64, T_INT, T_INTHEX, T_LONG, T_LONGHEX, T_FLOAT, T_DOUBLE, T_TRUE, T_FALSE = range(1, 14)

def abx(b):
    i = 4; interned = []; stack = []; settings = []
    def u16():
        nonlocal i; v = struct.unpack_from('>H', b, i)[0]; i += 2; return v
    def utf():
        nonlocal i; n = u16(); s = b[i:i + n].decode('utf-8', 'replace'); i += n; return s
    def intern():
        idx = u16()
        if idx == 0xFFFF: interned.append(utf()); return interned[-1]
        return interned[idx]
    cur = None
    while i < len(b):
        tok = b[i]; i += 1; cmd, typ = tok & 0x0f, tok >> 4
        if cmd == 0: continue            # START_DOCUMENT
        if cmd == 1: break               # END_DOCUMENT
        if cmd == START_TAG: cur = {'tag': intern(), 'a': {}}; stack.append(cur)
        elif cmd == END_TAG:
            intern()
            t = stack.pop()
            if t['tag'] == 'setting': settings.append(t['a'])
            cur = stack[-1] if stack else None
        elif cmd == ATTRIBUTE:
            name = intern()
            if typ == T_STR: v = utf()
            elif typ == T_INTERN: v = intern()
            elif typ == T_INT: v = str(struct.unpack_from('>i', b, i)[0]); i += 4
            elif typ == T_INTHEX: v = '%x' % struct.unpack_from('>I', b, i)[0]; i += 4
            elif typ == T_LONG: v = str(struct.unpack_from('>q', b, i)[0]); i += 8
            elif typ == T_LONGHEX: v = '%x' % struct.unpack_from('>Q', b, i)[0]; i += 8
            elif typ == T_FLOAT: v = str(struct.unpack_from('>f', b, i)[0]); i += 4
            elif typ == T_DOUBLE: v = str(struct.unpack_from('>d', b, i)[0]); i += 8
            elif typ in (T_HEX, T_B64): n = u16(); v = b[i:i + n].hex(); i += n
            elif typ == T_TRUE: v = 'true'
            elif typ == T_FALSE: v = 'false'
            elif typ == T_NULL: v = None
            else: raise SystemExit('bad ABX attribute type %d' % typ)
            if cur is not None: cur['a'][name] = v
        elif cmd in (TEXT, 5, 6, 7, 8, 9, 10):
            if typ == T_STR: utf()
        else: raise SystemExit('bad ABX command %d at %d' % (cmd, i))
    return settings

raw = base64.b64decode(sys.stdin.read())
if raw[:4] == b'ABX\0':
    rows = abx(raw)
else:
    rows = [e.attrib for e in ET.fromstring(raw).iter('setting')]
for a in rows:
    if a.get('name') is not None: print('%s=%s' % (a['name'], a.get('value') if a.get('value') is not None else ''))
