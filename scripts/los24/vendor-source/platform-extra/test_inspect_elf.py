"""Three focused synthetic groups; never opens a build output or APEX."""
import struct
import unittest
from inspect_elf import inspect


def fixture():
    b = bytearray(512)
    b[:6] = b'\x7fELF\x02\x01'
    struct.pack_into('<H', b, 18, 183)
    struct.pack_into('<Q', b, 32, 64)
    struct.pack_into('<HH', b, 54, 56, 2)
    struct.pack_into('<IIQQQQQQ', b, 64, 1, 4, 0, 0x1000, 0, 512, 512, 4096)
    struct.pack_into('<IIQQQQQQ', b, 120, 2, 4, 192, 0x10c0, 0, 80, 80, 8)
    strings = b'\0libicuuc.so\0libc.so\0'
    b[320:320+len(strings)] = strings
    for i, pair in enumerate([(5, 0x1140), (10, len(strings)), (14, 1), (1, 13), (0, 0)]):
        struct.pack_into('<QQ', b, 192+i*16, *pair)
    return b


class ELF(unittest.TestCase):
    def test_identity(self):
        row = inspect(fixture(), 'libicuuc.so')
        self.assertEqual(row['needed'], ['libc.so'])
        self.assertFalse(row['consumer_symbol_compatibility_verified'])

    def test_wrong_abi_or_soname(self):
        b = fixture()
        struct.pack_into('<H', b, 18, 62)
        with self.assertRaises(ValueError): inspect(b, 'libicuuc.so')
        with self.assertRaises(ValueError): inspect(fixture(), 'libicui18n.so')

    def test_malformed(self):
        for mutation in ('truncated', 'strings', 'unterminated'):
            b = fixture()
            if mutation == 'truncated': b = b[:100]
            if mutation == 'strings': struct.pack_into('<QQ', b, 192, 5, 0xffff)
            if mutation == 'unterminated': struct.pack_into('<QQ', b, 256, 1, 13)
            with self.assertRaises(ValueError): inspect(b, 'libicuuc.so')


if __name__ == '__main__': unittest.main()
