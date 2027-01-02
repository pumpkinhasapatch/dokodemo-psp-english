#!/usr/bin/env python3
"""Unit test suite for scripts/armips_patch.py."""
from __future__ import annotations

import contextlib
import hashlib
import io
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from typing import Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from armips_patch import AssemblerError, assemble_file, assemble_text, main as armips_main  # noqa: E402

BOOT_BIN_SIZE = 1_341_110  # 0x1476B6
ASM_PATH = REPO_ROOT / "patches" / "ime" / "boot_ime_patch.asm"

GOLDEN_SPANS = [
    ("List ptr @ 0x200D0", 0x020150, 0x020154, "a163a8c0be0a2b8bc44fa6082269433dd517e991e47d5fe88071d4903dbdfc76"),
    ("Lookup jal @ 0x20B60", 0x020BE0, 0x020BE4, "e798c659aebecefe5c2f4f310cb21a7004761b4c90b9fd0ada03456714dba6af"),
    ("DictLookup", 0x098C0C, 0x098DAC, "f76414723ca6192e0682588cb90fb8105d0f5a175818a73e390a41ae9cd40ea9"),
    ("FilterInput", 0x0E3874, 0x0E38EC, "ceda88b323c8b04c8a41dee6b12152fb6975ec2e85eb2502a78994332ed1daca"),
    ("Reloc 1", 0x129684, 0x129688, "84a36d7ebb1df1ce639a069bf3471bca7defcdc13d3b207dc35c96e583809ebd"),
    ("Reloc 2", 0x12968C, 0x129690, "c140dd415d1e9782da849d1bbb5a6d4ded6478c1b794b89f2375a38c002e1071"),
    ("Reloc 3", 0x129694, 0x129698, "42f611de42b31aaeafea4c2e6eed518830b0cf149d340963b6da32842e06d6d1"),
]
GOLDEN_FULL_SHA256 = "8e52958a61b0a061fa34c9c9674beb7536734369ac9df7299c4bee62ec9e2a14"


class TestBootImePatchBitForBit(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="armips_test_")
        cls.tmp_dir = Path(cls._tmp.name)
        (cls.tmp_dir / "BOOT.BIN").write_bytes(b"\x00" * BOOT_BIN_SIZE)
        cls.outputs = assemble_file(ASM_PATH, base_dir=str(cls.tmp_dir))
        cls.patched = (cls.tmp_dir / "BOOT.patched.BIN").read_bytes()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_golden_spans_full_hash_and_exact_words(self) -> None:
        self.assertEqual((len(self.patched), len(self.outputs)), (BOOT_BIN_SIZE, 1))
        for label, start, end, expected_sha in GOLDEN_SPANS:
            with self.subTest(span=label):
                self.assertEqual(hashlib.sha256(self.patched[start:end]).hexdigest(), expected_sha)
        self.assertEqual(hashlib.sha256(self.patched).hexdigest(), GOLDEN_FULL_SHA256)
        for off, word in ((0x020150, 0x24C6A868), (0x020BE0, 0x0C038DFD), (0x129684, 0x00098BCC), (0x12968C, 0x00098C28), (0x129694, 0x00098C3C)):
            self.assertEqual(struct.unpack_from("<I", self.patched, off)[0], word)

    def test_date_gender_blood_and_zodiac_sections(self) -> None:
        byte_checks = [
            (0x0D9D3C, b"%02d/\x00"), (0x0D9D44, b"%02d\x00\x00"), (0x0D9D4C, b"%04d/%02d/%02d\x00\x00"),
            (0x0D9D5C, b"%02d/%02d\x00\x00"), (0x0DA28C, b"%04d/\x00"), (0x0DA294, b"%02d/\x00"),
            (0x0DA29C, b"%02d\x00\x00"), (0x0DA658, b"%02d/\x00"), (0x0DA660, b"%02d\x00\x00"),
            (0x0DB9E8, b"%02d/%02d\x00\x00"), (0x0DBC58, b"%02d/%02d\x00"), (0x0DBC68, b"%02d/%02d\x00\x00"),
            (0x0DBFE4, b"%02d/%02d\x00\x00"), (0x0D8114, b"\x81\x8A\x00"), (0x0D8118, b"\x81\x89\x00"),
            (0x0D82F0, b"\x81\x89\x00"), (0x0D82F4, b"\x81\x8A\x00"), (0x0D82FA, b"\x90\x96"),
            (0x0D8302, b"\x90\x96"), (0x0D830A, b"\x90\x96"), (0x0D8312, b"\x90\x96"),
        ]
        for ram_addr, expected in byte_checks:
            self.assertEqual(self.patched[ram_addr + 0x80:ram_addr + 0x80 + len(expected)], expected)

        names = ("Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces")
        blob, ptrs, pc = bytearray(), [], 0x000D8318
        for name in names:
            ptrs.append(pc)
            raw = name.encode("ascii") + b"\x00"
            pad = (-(pc + len(raw))) % 4
            blob.extend(raw + b"\x00" * pad)
            pc += len(raw) + pad
        blob.extend(b"\x00" * (0x000D8394 - pc))
        self.assertEqual(self.patched[0x000D8398:0x000D8414], bytes(blob))
        self.assertEqual(list(struct.unpack_from("<12I", self.patched, 0x000E7EF8)), ptrs)

    def test_unicorn_filter_input_execution(self) -> None:
        try:
            from unicorn import UC_ARCH_MIPS, UC_MODE_LITTLE_ENDIAN, UC_MODE_MIPS32, Uc
            from unicorn.mips_const import UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_RA, UC_MIPS_REG_SP, UC_MIPS_REG_V0
        except ImportError:
            self.skipTest("unicorn is not installed")

        base = 0x08804000
        filter_addr, dict_addr, keybuf_addr = base + 0x0E37F4, base + 0x098B8C, base + 0x0EEF1E
        ret_sentinel, input_addr, stack_top = 0x08900000, 0x08910000, 0x08920000
        filter_code = self.patched[0x0E3874:0x0E38EC]
        dict_stub = struct.pack("<III", 0x24021337, 0x03E00008, 0x00000000)

        def run_case(inp: bytes) -> Tuple[int, int, bytes]:
            mu = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 | UC_MODE_LITTLE_ENDIAN)
            mu.mem_map(0x08800000, 0x200000)
            mu.mem_write(filter_addr, filter_code)
            mu.mem_write(dict_addr, dict_stub)
            mu.mem_write(input_addr, inp + b"\x00")
            mu.reg_write(UC_MIPS_REG_A0, 0x12345678)
            mu.reg_write(UC_MIPS_REG_A1, input_addr)
            mu.reg_write(UC_MIPS_REG_RA, ret_sentinel)
            mu.reg_write(UC_MIPS_REG_SP, stack_top)
            mu.emu_start(filter_addr, ret_sentinel, count=5000)
            return mu.reg_read(UC_MIPS_REG_V0), mu.reg_read(UC_MIPS_REG_A1), bytes(mu.mem_read(keybuf_addr, 64)).split(b"\x00", 1)[0]

        for inp, want in ((b"HeLLo", b"hello"), (b"He'llo World", b"helloworld"), (b"a" * 40, b"a" * 40)):
            self.assertEqual(run_case(inp), (0x1337, keybuf_addr, want))
        for bad in (b"", b"   '''  ", b"hello1", b"hello!", b"a" * 41, "猫".encode("utf-8")):
            self.assertEqual(run_case(bad)[0], 0, f"Expected FilterInput to reject {bad!r}")


class TestAssemblerFeaturesAndErrors(unittest.TestCase):
    def test_error_cases_and_area_fill(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "in.bin").write_bytes(b"\x00" * 64)
            assemble_text('.psp\n.open "in.bin", "out.bin", 0\n.org 0\n.area 8, 0xAA\n.db 1,2,3,4\n.endarea\n.close', base_dir=td)
            self.assertEqual((Path(td) / "out.bin").read_bytes()[:8], bytes([1, 2, 3, 4, 0xAA, 0xAA, 0xAA, 0xAA]))
            cases = [
                ("overflow", '.psp\n.open "in.bin", "o.bin", 0\n.org 0\n.area 4\nnop\nnop\n.endarea\n.close'),
                ("DoesNotExist", '.psp\n.open "in.bin", "o.bin", 0\n.org 0\nb DoesNotExist\nnop\n.close'),
                ("@@target", '.psp\n.open "in.bin", "o.bin", 0\n.org 0\nA:\n@@target:\nnop\nB:\nb @@target\nnop\n.close'),
                ("misaligned", '.psp\n.open "in.bin", "o.bin", 0\n.org 0\nb Odd\nnop\n.org 0x12\nOdd:\n.db 0\n.close'),
                ("range", '.psp\n.open "in.bin", "o.bin", 0\n.org 0\nb 0x40000\nnop\n.close'),
            ]
            for needle, src in cases:
                with self.subTest(err=needle), self.assertRaises(AssemblerError) as ctx:
                    assemble_text(src, base_dir=td)
                self.assertIn(needle.lower(), str(ctx.exception).lower())

    def test_inplace_open_expressions_escapes_and_siblings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "inplace.bin"
            f.write_bytes(b"\x00" * 0x100)
            src = r"""
            ; semicolon comment
            .psp
            .open "inplace.bin", 0x1000
            CONST equ ($10 + 0b100) * 2 / 2 % 100 ^ 0 | 0 & ~0 // trailing comment
            .org 0x1000
            Start: addu $t0, $t1, $t2 :: subu t0, t1, t2
                and t0, t1, t2 :: or t0, t1, t2 :: xor t0, t1, t2
                bne t0, t1, Target :: bgez t0, Target :: j Target
                sll t0, t1, 4 :: srl t0, t1, 4 :: sra t0, t1, 4
                lb t0, -4(sp) :: lh t0, (sp) :: sh t0, 2(sp)
            Target:
                .dw 0x12345678, CONST
                .ascii "a;b//c::d\n\t\r\\\"\0\xAB"
            .close
            """
            assemble_text(src, base_dir=td)
            out = f.read_bytes()
            expected_words = (
                (9 << 21) | (10 << 16) | (8 << 11) | 0x21, (9 << 21) | (10 << 16) | (8 << 11) | 0x23,
                (9 << 21) | (10 << 16) | (8 << 11) | 0x24, (9 << 21) | (10 << 16) | (8 << 11) | 0x25,
                (9 << 21) | (10 << 16) | (8 << 11) | 0x26, (0x05 << 26) | (8 << 21) | (9 << 16) | 8,
                (0x01 << 26) | (8 << 21) | (1 << 16) | 7, (0x02 << 26) | (0x1038 >> 2),
                (9 << 16) | (8 << 11) | (4 << 6) | 0x00, (9 << 16) | (8 << 11) | (4 << 6) | 0x02,
                (9 << 16) | (8 << 11) | (4 << 6) | 0x03, (0x20 << 26) | (29 << 21) | (8 << 16) | ((-4) & 0xFFFF),
                (0x21 << 26) | (29 << 21) | (8 << 16) | 0, (0x29 << 26) | (29 << 21) | (8 << 16) | 2,
            )
            self.assertEqual(struct.unpack("<14I", out[:56]), expected_words)
            self.assertEqual(struct.unpack_from("<II", out, 56), (0x12345678, 0x14))
            expected_str = b'a;b//c::d\n\t\r\\"\x00\xAB'
            self.assertEqual(out[64:64 + len(expected_str)], expected_str)

    def test_cli_base_dir_in_process(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "BOOT.BIN").write_bytes(b"\x00" * BOOT_BIN_SIZE)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = armips_main([str(ASM_PATH), "--base-dir", td, "-v"])
            self.assertEqual((rc, (Path(td) / "BOOT.patched.BIN").stat().st_size), (0, BOOT_BIN_SIZE))
            self.assertIn("BOOT.patched.BIN", buf.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=2)
