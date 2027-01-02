#!/usr/bin/env python3
"""Unit tests for scripts/atlas_patch.py."""

import contextlib
import glob
import io
import os
import re
import sys
import tempfile
import unittest

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import atlas_patch  # noqa: E402

SHIFTJIS_TBL = os.path.join(REPO_ROOT, "shiftjis.tbl")
PATCHES_DIR = os.path.join(REPO_ROOT, "patches")
SENTINEL = 0xCC


def _buf(size: int) -> bytearray:
    return bytearray([SENTINEL] * size)


@contextlib.contextmanager
def _chdir(path: str):
    prev = os.getcwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(prev)


def _run_cli(argv, cwd=REPO_ROOT):
    out, err = io.StringIO(), io.StringIO()
    with _chdir(cwd), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = atlas_patch.main(argv)
    return rc, out.getvalue(), err.getvalue()


def _required_size(script_path: str) -> int:
    with open(script_path, encoding="utf-8", newline="") as fh:
        lines = fh.read().split("\n")
    max_end = cursor = fixed_len = 0
    for raw in lines:
        st = raw.rstrip("\r").lstrip(" \t")
        m = re.match(r"^#(JMP|FIXEDLENGTH)\s*\(([^,)]+)", st, re.IGNORECASE)
        if m:
            a = m.group(2).strip()
            val = int(a[1:], 16) if a.startswith("$") else int(a, 0)
            if m.group(1).upper() == "JMP":
                cursor = val
            else:
                fixed_len = val
            max_end = max(max_end, cursor + fixed_len)
        elif st and not st.startswith(("//", "#")):
            max_end = max(max_end, cursor + max(fixed_len, len(st.encode("utf-8")) * 2))
    return max_end + 4096


class TableAndEncodingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.table = atlas_patch.load_table(SHIFTJIS_TBL)

    def test_shiftjis_tokens_longest_match_and_errors(self) -> None:
        self.assertEqual((self.table.end_tokens, self.table.newline_tokens), ({}, {}))
        for tok, expected in (
            ("<END>", b"\x00"), ("[LR]", b"\x0a"), ("♥", b"\x85\x40"), ("©", b"\x85\x43"),
            ("=", b"\x3d"), (" ", b"\x20"), ("　", b"\x81\x40"),
            ("[WORD0]", b"\x16\x14\x00\x00\x16"), ("[WORD10]", b"\x16\x14\x0a\x00\x16"),
            ("[WORD15]", b"\x16\x14\x0f\x00\x16"), ("[WORDNYA]", b"\x16\x17\x17\x00\x16"),
            ("[VAR0]", b"\x14\x00\x00"), ("[NYA]", b"\x17\x17\x00"),
            ("[171800]", b"[171800]"), ("[140000]", b"[140000]"), ("[WOOF]", b"[WOOF]"), ("($aB)", b"($aB)"),
        ):
            self.assertEqual(atlas_patch.encode_text(tok, self.table), expected)
        for bad in ("<$aB>", "<$Ab>", "Hello \U0001F63A<END>"):
            with self.assertRaises(atlas_patch.AtlasError):
                atlas_patch.encode_text(bad, self.table)

    def test_raw_hex_tokens_all_256_four_formats(self) -> None:
        for b in range(256):
            exp = bytes([b])
            for tok in (f"<${b:02X}>", f"<${b:02x}>", f"(${b:02X})", f"(${b:02x})"):
                self.assertEqual(atlas_patch.encode_text(tok, self.table), exp)

    def test_table_prefix_dispatch_crlf_and_lf(self) -> None:
        lines = ["!a", "$b", "(c", "@d", "[e", "{f", "*0A=[NL]", "/00=<STOP>", "41=A", "42=B", "3D==", "20= "]
        for eol in ("\r\n", "\n"):
            with self.subTest(eol=repr(eol)), tempfile.TemporaryDirectory() as tmp:
                tbl_path = os.path.join(tmp, "custom.tbl")
                with open(tbl_path, "wb") as fh:
                    fh.write((eol.join(lines) + eol).encode("utf-8"))
                tbl = atlas_patch.load_table(tbl_path)
                self.assertEqual((tbl.newline_tokens, tbl.end_tokens), ({"[NL]": b"\x0a"}, {"<STOP>": b"\x00"}))
                self.assertEqual(atlas_patch.encode_text("A=B [NL]<STOP>", tbl), b"A=B \x0a\x00")
                buf = _buf(32)
                script = '#VAR(T, TABLE)\n#ADDTBL("custom.tbl", T)\n#ACTIVETBL(T)\n#JMP($4)\n#FIXEDLENGTH(4, 0)\nA<STOP>\nBB<STOP>\n'
                res = atlas_patch.patch_bytes(buf, script, base_dir=tmp)
                self.assertEqual((res.blocks_written, bytes(buf[4:12])), (2, b"A\x00\x00\x00BB\x00\x00"))
                self.assertEqual((buf[3], buf[12]), (SENTINEL, SENTINEL))


class CommittedPatchesTests(unittest.TestCase):
    def _apply(self, path: str):
        buf = _buf(_required_size(path))
        with open(path, encoding="utf-8", newline="") as fh:
            return buf, atlas_patch.patch_bytes(buf, fh.read(), base_dir=REPO_ROOT, script_name=path)

    def test_all_committed_patches_and_pool_test_patch(self) -> None:
        patch_files = sorted(glob.glob(os.path.join(PATCHES_DIR, "*.txt")))
        basenames = {os.path.basename(p) for p in patch_files}
        for name in ("boot.txt", "jun_messages.txt", "pierre_excel.txt", "suzuki_messages.txt",
                     "toro_diary.txt", "toro_dictionary.txt", "toro_excel.txt", "toro_messages.txt"):
            self.assertIn(name, basenames)
        pool_test = os.path.join(SCRIPT_DIR, "pool_test_patch.txt")
        if os.path.isfile(pool_test):
            patch_files.append(pool_test)

        with tempfile.TemporaryDirectory() as tmp:
            for path in patch_files:
                with self.subTest(patch=os.path.basename(path)):
                    buf, res = self._apply(path)
                    self.assertGreater(res.blocks_written, 0)
                    target = os.path.join(tmp, os.path.basename(path) + ".bin")
                    with open(target, "wb") as fh:
                        fh.write(bytes([SENTINEL] * len(buf)))
                    rc, _, err = _run_cli([target, path])
                    self.assertEqual(rc, 0, err)
                    with open(target, "rb") as fh:
                        self.assertEqual(fh.read(), bytes(buf))

    def test_boot_txt_exact_bytes(self) -> None:
        buf, res = self._apply(os.path.join(PATCHES_DIR, "boot.txt"))
        self.assertEqual(res.blocks_written, 78)
        self.assertEqual((buf[0xD8193], bytes(buf[0xD8194:0xD8197]), buf[0xD8197]), (SENTINEL, b"\x81\x8a\x00", SENTINEL))
        self.assertEqual((bytes(buf[0xD8334:0xD833B]), buf[0xD833B]), (b"Toro\x00\x00\x00", SENTINEL))
        self.assertEqual((bytes(buf[0xD8378:0xD837F]), buf[0xD837F]), (bytes.fromhex("54797065208260"), SENTINEL))
        self.assertEqual((bytes(buf[0xD92C8 : 0xD92C8 + 51]), buf[0xD92C8 + 51]), (b".@/:~\x00" + b"\x00" * 45, SENTINEL))
        self.assertEqual(bytes(buf[0xDA13C : 0xDA13C + 44]), b" " * 32 + b"\x81\x9b\x81\x46Okay\x00\x00\x00\x00")
        self.assertEqual((buf[0xDA13B], bytes(buf[0xDA168 : 0xDA168 + 5])), (SENTINEL, b"Start"))

    def test_diary_pierre_toro_excel_and_dictionary_semantics(self) -> None:
        buf, _ = self._apply(os.path.join(PATCHES_DIR, "toro_diary.txt"))
        body = (b"Went to the\x0abath with $_FME \x85\x40\x0aWashed each other\x0a"
                b"Sang $_W2\x81\x63\x0aHanging around\x0aFeels good \x85\x40\x00sleep\x00")
        self.assertEqual(bytes(buf[0x8E811 : 0x8E811 + 114]), body.ljust(114, b"\x00"))
        self.assertEqual((buf[0x8E810], buf[0x8E811 + 114]), (SENTINEL, SENTINEL))

        buf, res = self._apply(os.path.join(PATCHES_DIR, "pierre_excel.txt"))
        self.assertEqual(res.truncations, 14)
        self.assertEqual((bytes(buf[0x6C140:0x6C144]), buf[0x6C144]), (b"woof", SENTINEL))
        self.assertEqual(bytes(buf[0x639C0 : 0x639C0 + 22]), b"I was surprised\x0a" + bytes.fromhex("5B3137313830"))
        self.assertIn(b"[140000]", bytes(buf[0x63A65 : 0x63A65 + 36]))
        self.assertEqual(bytes(buf[0x63B01 : 0x63B01 + 22]), b"care for a\x0awhile [WOOF")

        buf, res = self._apply(os.path.join(PATCHES_DIR, "toro_excel.txt"))
        self.assertEqual((res.blocks_written, bytes(buf[0xC7F7 : 0xC7F7 + 6]), buf[0xC7F7 + 6]), (7, b" Meow!", SENTINEL))

        buf, res = self._apply(os.path.join(PATCHES_DIR, "toro_dictionary.txt"))
        self.assertEqual(res.blocks_written, 4)
        self.assertEqual(bytes(buf[0x1C4A : 0x1C4A + 8]), b"abs\x00\x00\x00\x00\x00")
        self.assertEqual(bytes(buf[0x1C53 : 0x1C53 + 8]), b"abs\x00\x00\x00\x00\x00")
        self.assertEqual(bytes(buf[0x2026 : 0x2026 + 8]), b"Bye bye ")
        self.assertEqual(bytes(buf[0x202F : 0x202F + 8]), b"Bye bye ")


class SemanticsAndCliTests(unittest.TestCase):
    def test_sticky_fixedlength_continuation_slashes_and_whitespace(self) -> None:
        buf = _buf(64)
        script = (
            '#var(Table, table)\n#addtbl("shiftjis.tbl", Table)\n#activetbl(Table)\n'
            '#jmp( $04 )\n#fixedlength(6, $20)\nHi<END>\n#JMP($10)\nOk<END>\n'
            '#FIXEDLENGTH(4, 0)\nCD<END>\n#FIXEDLENGTH(0, 0)\nEF<END>\n'
            '#ACTIVETBL(Table)\na//b\n   \t  \n  // indented comment\n/c<END>\n'
        )
        res = atlas_patch.patch_bytes(buf, script, base_dir=REPO_ROOT)
        self.assertEqual(res.blocks_written, 5)
        self.assertEqual(bytes(buf[0x04:0x0A]), b"Hi\x00   ")
        self.assertEqual(bytes(buf[0x10:0x24]), b"Ok\x00   CD\x00\x00EF\x00a//b/c\x00")
        self.assertEqual(buf[0x24], SENTINEL)

    def test_param_sfo_and_addtbl_resolution(self) -> None:
        build_date = "2026-04-15 12:34"
        expected = f"Doko Demo Issyo PSP English Fan Translation (build {build_date})\x00".encode("utf-8").ljust(128, b"\x00")
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "PARAM.SFO")
            with open(target, "wb") as fh:
                fh.write(bytes([SENTINEL] * 0x240))
            rc, _, err = _run_cli([target, "--param-sfo", "--build-date", build_date, "-v"], cwd=tmp)
            self.assertEqual(rc, 0, err)
            with open(target, "rb") as fh:
                data = fh.read()
            self.assertEqual((data[0x157], data[0x158 : 0x158 + 128], data[0x158 + 128]), (SENTINEL, expected, SENTINEL))

            cwd_dir, script_dir = os.path.join(tmp, "cwd"), os.path.join(tmp, "scripts")
            os.makedirs(cwd_dir)
            os.makedirs(script_dir)
            with open(os.path.join(script_dir, "local.tbl"), "w", encoding="utf-8") as fh:
                fh.write("41=A\n00=<END>\n")
            sp = os.path.join(script_dir, "patch.txt")
            with open(sp, "w", encoding="utf-8") as fh:
                fh.write('#VAR(T, TABLE)\n#ADDTBL("local.tbl", T)\n#ACTIVETBL(T)\n#JMP(0)\nA<END>\n')
            bin_path = os.path.join(tmp, "t.bin")
            with open(bin_path, "wb") as fh:
                fh.write(b"\xff\xff\xff\xff")
            self.assertEqual(_run_cli([bin_path, sp], cwd=cwd_dir)[0], 0)
            with open(bin_path, "rb") as fh:
                self.assertEqual(fh.read(), b"A\x00\xff\xff")
            with open(os.path.join(cwd_dir, "local.tbl"), "w", encoding="utf-8") as fh:
                fh.write("42=A\n00=<END>\n")
            self.assertEqual(_run_cli([bin_path, sp], cwd=cwd_dir)[0], 0)
            with open(bin_path, "rb") as fh:
                self.assertEqual(fh.read(), b"B\x00\xff\xff")

    def test_cli_errors_leave_target_untouched_and_verbose_truncation(self) -> None:
        hdr = '#VAR(T, TABLE)\n#ADDTBL("shiftjis.tbl", T)\n#ACTIVETBL(T)\n'
        cases = (
            ("unmapped", hdr + "#JMP(0)\nOK<END>\n#JMP(4)\n\U0001F63A<END>\n", "Unmapped character"),
            ("oob", hdr + "#JMP($10)\nA<END>\n", "exceeds target size"),
            ("bad_dir", hdr + "#BOGUS(1)\n", "unsupported directive"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "target.bin")
            initial = b"\xaa" * 16
            with open(target, "wb") as fh:
                fh.write(initial)
            for name, body, expect_err in cases:
                with self.subTest(case=name):
                    sp = os.path.join(tmp, f"{name}.txt")
                    with open(sp, "w", encoding="utf-8") as fh:
                        fh.write(body)
                    rc, _, err = _run_cli([target, sp])
                    self.assertNotEqual(rc, 0)
                    self.assertIn(expect_err, err)
                    with open(target, "rb") as fh:
                        self.assertEqual(fh.read(), initial)
            trunc = os.path.join(tmp, "trunc.txt")
            with open(trunc, "w", encoding="utf-8") as fh:
                fh.write(hdr + "#JMP(0)\n#FIXEDLENGTH(3, 0)\nTOOLONG<END>\n")
            rc, _, err = _run_cli([target, trunc, "-v"])
            self.assertEqual(rc, 0, err)
            self.assertIn("truncating block", err)
            with open(target, "rb") as fh:
                self.assertEqual(fh.read()[:4], b"TOO\xaa")


if __name__ == "__main__":
    unittest.main()
