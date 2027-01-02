#!/usr/bin/env python3
"""Tests for the parts of build.py that replaced Windows tools. Needs no game files or packages:

    python scripts/test_build_tools.py
"""
import os
import struct
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import atlas       # noqa: E402
import bp_archive  # noqa: E402
import gim         # noqa: E402
import ksc_pool    # noqa: E402

TABLE = ksc_pool.load_table(os.path.join(os.path.dirname(HERE), "shiftjis.tbl"))


def pack(files):
    names = table = data = b""
    for name, content in files:
        table += struct.pack("<4I", len(names), len(data), len(content), 0) + b"\xFF" * 16
        names += name.encode() + b"\0"
        data += content
    return struct.pack("<4I", len(files), len(files) * 2, len(names), 16 + len(table) + len(names)) + table + names + data


class AtlasTest(unittest.TestCase):
    """The expected bytes are what Atlas.exe 1.12 writes for the same script."""

    def run_script(self, script):
        target = bytearray(b"\xEE" * 24)
        warnings = atlas.apply_text(script, target, TABLE)
        return bytes(target), warnings

    def check(self, script, start, expected):
        self.assertEqual(self.run_script(script)[0], (b"\xEE" * start + expected).ljust(24, b"\xEE"))

    def test_padding(self):
        self.check("#JMP($4)\r\n#FIXEDLENGTH(6,0)\r\nab<END>\r\n", 4, b"ab\0\0\0\0")

    def test_exact_fit_drops_the_terminator(self):
        self.check("#JMP($4)\n#FIXEDLENGTH(2,0)\nab<END>\n", 4, b"ab")

    def test_too_long_is_cut_off_with_a_warning(self):
        target, warnings = self.run_script("#JMP($4)\n#FIXEDLENGTH(3,0)\nabcdefg<END>\n")
        self.assertEqual(target[4:8], b"abc\xEE")
        self.assertEqual(len(warnings), 1)

    def test_length_stays_set_and_lines_are_joined(self):
        self.check("#FIXEDLENGTH(6,0)\n#JMP($4)\nab\n// comment\ncd<END>\n#JMP($A)\nef<END>", 4, b"abcd\0\0ef\0\0\0\0")

    def test_codes(self):
        self.check("#JMP($4)\n<$81><$9b>[WORD3]<END>\n", 4, b"\x81\x9b\x16\x14\x03\0\x16\0")

    def test_errors(self):
        for script in ("#WRITE(Ptr, $4)", "#JMP($20)\nab<END>", "\U0001F600"):
            with self.assertRaises(atlas.AtlasError):
                self.run_script(script)


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = os.path.join(self.temp.name, "DATA.BP")
        self.files = {"NEKO.KSC": b"k" * 32, "NEKO.DIC": b"d" * 16, "GUI\\A\\T.GIM": b"g" * 48, "LAST.BIN": b"z" * 16}
        items = list(self.files.items())
        with open(self.path, "wb") as f:
            f.write(pack([("KSNEKO.BPM", pack(items[:2])), ("GUI.BPM", pack(items[2:]))]))

    def replace(self, name, new, expected):
        archive = bp_archive.Archive(self.path)
        archive.replace(name, new)
        archive.save()
        self.files[name.replace("/", "\\")] = expected
        archive = bp_archive.Archive(self.path)
        self.assertEqual({n: archive.read(n) for n in archive.files}, self.files)

    def test_same_size(self):
        self.replace("GUI/A/T.GIM", b"n" * 48, b"n" * 48)

    def test_bigger(self):
        self.replace("NEKO.KSC", b"n" * 320, b"n" * 320)

    def test_smaller_is_padded(self):
        self.replace("NEKO.KSC", b"n" * 8, b"n" * 8 + b"\0" * 24)

    def test_unknown_name(self):
        with self.assertRaises(KeyError):
            bp_archive.Archive(self.path).read("NOPE.GIM")


class GimTest(unittest.TestCase):
    def test_layout(self):
        data = gim.encode(34, 2, bytes([1, 2] + [0] * 66), bytes(range(64)))
        self.assertEqual(gim.size(data), (34, 2))
        self.assertEqual(len(data), 272 + 32 * 2)          # rows are padded to 16 bytes
        self.assertEqual(data[0x80], 0x21)                 # the left pixel is the low half
        self.assertEqual(data[-64:], bytes(range(64)))


if __name__ == "__main__":
    unittest.main()
