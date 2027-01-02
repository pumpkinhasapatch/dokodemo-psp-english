#!/usr/bin/env python3
"""Unit test suite for scripts/bpar_tool.py."""
from __future__ import annotations

import contextlib
import io
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import unittest
from typing import Dict, List, Optional, Sequence, Tuple

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import bpar_tool  # noqa: E402


def _align_up(n: int, align: int) -> int:
    rem = n % align if align > 1 else 0
    return n if rem == 0 else n + (align - rem)


def _parse_bytes(data: bytes, base: int = 0, size: Optional[int] = None) -> bpar_tool.BPHeader:
    return bpar_tool.parse_header(io.BytesIO(data), len(data) - base if size is None else size, base_offset=base)


def build_bp_archive(
    files: Sequence[Tuple[str, bytes]], *, align: int = 16, header_align: int = 16,
    empty_slots: Sequence[int] = (), empty_slot_bytes: bytes = b"\xFF" * 16,
    slot_permutation: Optional[Sequence[int]] = None, unknown_values: Optional[Sequence[int]] = None,
    header_pad_byte: int = 0x00, encoding: str = "cp932",
) -> bytes:
    num_files, empty_set = len(files), set(empty_slots)
    total_slots = num_files + len(empty_set)
    fn_offsets, names_blob = [], bytearray()
    for name, _ in files:
        fn_offsets.append(len(names_blob))
        names_blob += name.encode(encoding) + b"\x00"
    header_size = _align_up(16 + total_slots * 16 + len(names_blob), header_align)
    data_offsets, data_blob = [], bytearray()
    for _, payload in files:
        off = _align_up(len(data_blob), align)
        data_blob += b"\x00" * (off - len(data_blob)) + payload
        data_offsets.append(off)
    data_blob += b"\x00" * (_align_up(len(data_blob), align) - len(data_blob))

    perm_iter = iter(range(num_files) if slot_permutation is None else slot_permutation)
    unknowns = [0xFFFFFFFF] * num_files if unknown_values is None else list(unknown_values)
    header = bytearray(struct.pack("<4I", num_files, total_slots, len(names_blob), header_size))
    for slot_idx in range(total_slots):
        if slot_idx in empty_set:
            header += empty_slot_bytes
        else:
            fi = next(perm_iter)
            header += struct.pack("<4I", fn_offsets[fi], data_offsets[fi], len(files[fi][1]), unknowns[fi])
    header += names_blob + bytes([header_pad_byte]) * (header_size - len(header) - len(names_blob))
    return bytes(header) + bytes(data_blob)


def read_tree(root: Path) -> Dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def run_cli(argv: Sequence[str]) -> Tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = bpar_tool.main(list(argv))
    return rc, out.getvalue(), err.getvalue()


class TestBparTool(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="bpar_tool_test_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write(self, name: str, data: bytes) -> Path:
        p = self.tmp / name
        p.write_bytes(data)
        return p

    def _make_sample_bpm(self, pad: int = 0) -> Tuple[bytes, Dict[str, bytes]]:
        files = [
            ("NEKO.KSC", b"KSC\x00" + bytes(range(256)) + b"END_KSC!"),
            ("GUI\\DIC\\NJBASE.A", b"\xA2\x00\x00\x90" + b"DICT_BASE_" * 11 + b"XYZ"),
            ("GUI\\MAIN_MENU\\MENU1.GIM", b"MIG.00.1PSP" + b"\x11\x22\x33\x44" * 20),
            ("EMPTY.BIN", b""),
            ("SUB\\テスト.TXT", b"shift-jis-filename-content-1234567890"),
        ]
        blob = build_bp_archive(
            files, empty_slots=(0, 3, 6), slot_permutation=(2, 0, 4, 1, 3),
            unknown_values=(0x11111111, 0x22222222, 0x33333333, 0x44444444, 0x55555555), header_pad_byte=pad,
        )
        return blob, {k.replace("\\", "/"): v for k, v in files}

    def _make_sample_databp(self, pad: int = 0) -> Tuple[bytes, Dict[str, bytes], Dict[str, Dict[str, bytes]]]:
        ks = [("NEKO.KSC", b"KSC\x00" + b"TORO_SCRIPT_" * 30 + b"TAIL"), ("NEKO.DIC", b"\xA2\x00\x00\x90" + b"WORD_LIST_" * 20)]
        gui = [
            ("GUI\\DIC\\NJBASE.A", b"\xA2\x00\x00\x90" + b"BASE_IME_DATA_" * 15),
            ("GUI\\DIC\\NJLEARN.A", b"\xA2\x00\x00\x90" + b"LEARN_IME_" * 12),
            ("GUI\\MAIN_MENU\\MENU1.GIM", b"MIG.00.1PSP" + b"\xAB\xCD" * 64),
            ("GUI\\PRESENT\\TITLE.GIM", b"MIG.00.1PSP" + b"\x12\x34" * 40),
            ("GUI\\SHIRITORI\\TITLE.GIM", b"MIG.00.1PSP" + b"\x56\x78" * 40),
        ]
        font = [("FONT\\GLYPH000.GIM", b"MIG.00.1PSP" + b"\xEE" * 48)]
        extra = [
            ("NEKO\\TORO.DVS", b"DVS\x00\xFD\xB8\x73\x77" + b"MODEL_PAYLOAD" * 25),
            ("CHARMODEL_TITLE\\TORO.DVS", b"DVS\x00\xFD\xB8\x73\x77" + b"TITLE_MODEL!!" * 18),
        ]
        outer = [
            ("KSNEKO.BPM", build_bp_archive(ks, empty_slots=(1,), slot_permutation=(1, 0), unknown_values=(0xAAAA0001, 0xAAAA0002), header_pad_byte=pad)),
            ("GUI.BPM", build_bp_archive(gui, empty_slots=(0, 4), slot_permutation=(3, 0, 4, 2, 1), unknown_values=(0xBBBB0001, 0xBBBB0002, 0xBBBB0003, 0xBBBB0004, 0xBBBB0005), header_pad_byte=pad)),
            ("F000.BPM", build_bp_archive(font, unknown_values=(0xCCCC0001,))),
            ("NEKO.BPM", build_bp_archive(extra, empty_slots=(2,), slot_permutation=(1, 0), unknown_values=(0xDDDD0001, 0xDDDD0002))),
        ]
        databp = build_bp_archive(
            outer, align=2048, header_align=2048, empty_slots=(1, 4), slot_permutation=(2, 0, 3, 1),
            unknown_values=(0xF0000001, 0xF0000002, 0xF0000003, 0xF0000004), header_pad_byte=pad,
        )
        inner = {n: {k.replace("\\", "/"): v for k, v in fs} for n, fs in (("KSNEKO.BPM", ks), ("GUI.BPM", gui), ("F000.BPM", font), ("NEKO.BPM", extra))}
        return databp, dict(outer), inner

    def test_extract_list_and_verify(self) -> None:
        bpm_bytes, flat_exp = self._make_sample_bpm()
        bpm_path = self._write("SAMPLE.BPM", bpm_bytes)
        bpar_tool.extract(bpm_path, self.tmp / "flat", quiet=True)
        self.assertEqual(read_tree(self.tmp / "flat"), flat_exp)
        self.assertEqual(bpar_tool.verify_archive(bpm_path), (5, 0))

        databp_bytes, exp_bpms, exp_inner = self._make_sample_databp()
        bp = self._write("DATA.BP", databp_bytes)
        bpar_tool.extract(bp, self.tmp / "outer", deep=False, quiet=True)
        self.assertEqual(read_tree(self.tmp / "outer"), exp_bpms)
        bpar_tool.extract(bp, self.tmp / "deep", deep=True, quiet=True)
        self.assertEqual(read_tree(self.tmp / "deep"), {k: v for d in exp_inner.values() for k, v in d.items()})
        bpar_tool.extract(bp, self.tmp / "ks", deep=True, bpm_patterns=["KS*.BPM"], quiet=True)
        self.assertEqual(read_tree(self.tmp / "ks"), exp_inner["KSNEKO.BPM"])
        bpar_tool.extract(bp, self.tmp / "nofont", deep=True, exclude_bpm_patterns=["F[0-9][0-9][0-9].BPM"], quiet=True)
        self.assertEqual(read_tree(self.tmp / "nofont"), {k: v for b, d in exp_inner.items() if b != "F000.BPM" for k, v in d.items()})
        bpar_tool.extract(bp, self.tmp / "one", deep=True, members=["NEKO.KSC", "GUI/DIC/NJLEARN.A"], quiet=True)
        self.assertEqual(read_tree(self.tmp / "one"), {"NEKO.KSC": exp_inner["KSNEKO.BPM"]["NEKO.KSC"], "GUI/DIC/NJLEARN.A": exp_inner["GUI.BPM"]["GUI/DIC/NJLEARN.A"]})
        self.assertEqual({i.entry.name for i in bpar_tool.list_entries(bp, deep=False)}, set(exp_bpms))
        self.assertEqual({i.qualified_name for i in bpar_tool.list_entries(bp, deep=True, patterns=["*.KSC", "*.DIC"])}, {"KSNEKO.BPM:NEKO.KSC", "KSNEKO.BPM:NEKO.DIC"})
        self.assertEqual(bpar_tool.verify_archive(bp, deep=True), (4, 10))

    def test_inplace_same_and_smaller_preserves_metadata_and_zero_pads(self) -> None:
        bpm_bytes, _ = self._make_sample_bpm(pad=0x5A)
        orig_hdr = _parse_bytes(bpm_bytes)
        target = [e for e in orig_hdr.entries if e.name == "GUI\\DIC\\NJBASE.A"][0]

        same = b"\xA2\x00\x00\x90" + b"Q" * (target.filesize - 4)
        p_same = self._write("same.BPM", bpm_bytes)
        self.assertFalse(bpar_tool.inject(p_same, {"GUI\\DIC\\NJBASE.A": same}).repacked_outer)
        self.assertEqual(bpar_tool.read_member(p_same, "GUI\\DIC\\NJBASE.A"), same)

        smaller = b"\xA2\x00\x00\x90SMALLER"
        p_small = self._write("small.BPM", bpm_bytes)
        self.assertFalse(bpar_tool.inject(p_small, {"GUI/DIC/NJBASE.A": smaller}).repacked_outer)
        raw = p_small.read_bytes()
        self.assertEqual(len(raw), len(bpm_bytes))
        self.assertEqual(raw[target.abs_offset + len(smaller):target.abs_offset + target.filesize], b"\x00" * (target.filesize - len(smaller)))
        new_hdr = _parse_bytes(raw)
        self.assertEqual([(e.slot_index, e.data_offset, e.unknown) for e in new_hdr.entries], [(e.slot_index, e.data_offset, e.unknown) for e in orig_hdr.entries])
        table_end = 16 + orig_hdr.file_info_slots * 16
        self.assertEqual(new_hdr.header_bytes[table_end:], orig_hdr.header_bytes[table_end:])
        for s in (0, 3, 6):
            self.assertEqual(new_hdr.header_bytes[16 + s * 16:32 + s * 16], b"\xFF" * 16)

        databp_bytes, _, _ = self._make_sample_databp(pad=0xA5)
        bp = self._write("deep_small.BP", databp_bytes)
        res = bpar_tool.inject(bp, {"GUI\\DIC\\NJBASE.A": b"\xA2\x00\x00\x90SHORT"})
        self.assertFalse(res.repacked_outer)
        self.assertEqual(res.repacked_bpms, ())
        self.assertEqual(bp.stat().st_size, len(databp_bytes))
        self.assertEqual(bpar_tool.read_member(bp, "GUI\\DIC\\NJBASE.A"), b"\xA2\x00\x00\x90SHORT")

    def test_larger_flat_and_multi_bpm_batch_repack(self) -> None:
        bpm_bytes, flat_exp = self._make_sample_bpm(pad=0x7E)
        bpm_path = self._write("GROW.BPM", bpm_bytes)
        orig_hdr = _parse_bytes(bpm_bytes)
        big_ksc, grown_empty = b"KSC\x00" + b"GROWN_" * 100 + b"12345", b"NON_EMPTY_37_BYTES_PAYLOAD_0123456789"
        self.assertTrue(bpar_tool.inject(bpm_path, {"NEKO.KSC": big_ksc, "EMPTY.BIN": grown_empty}).repacked_outer)
        new_raw = bpm_path.read_bytes()
        new_hdr = _parse_bytes(new_raw)
        self.assertEqual(len(new_raw) % 16, 0)
        self.assertTrue(all(e.data_offset % 16 == 0 for e in new_hdr.entries))
        self.assertEqual(new_hdr.header_bytes[16 + orig_hdr.file_info_slots * 16:], orig_hdr.header_bytes[16 + orig_hdr.file_info_slots * 16:])
        flat_exp.update({"NEKO.KSC": big_ksc, "EMPTY.BIN": grown_empty})
        bpar_tool.extract(bpm_path, self.tmp / "grow_flat", quiet=True)
        self.assertEqual(read_tree(self.tmp / "grow_flat"), flat_exp)

        databp_bytes, _, exp_inner = self._make_sample_databp(pad=0x3C)
        bp = self._write("BATCH.BP", databp_bytes)
        orig_outer, orig_f000 = _parse_bytes(databp_bytes), bpar_tool.read_member(bp, "F000.BPM", deep=False)
        updates = {
            "NEKO.KSC": b"KSC\x00" + b"LONG_POOLED_TEXT_" * 250 + b"END",
            "NEKO.DIC": b"\xA2\x00\x00\x90X",
            "gui/dic/njbase.a": b"",
            "GUI\\DIC\\NJLEARN.A": b"\xA2\x00\x00\x90" + b"GROWN_LEARN_" * 100,
            "NEKO/TORO.DVS": b"DVS\x00\xFD\xB8\x73\x77" + b"HIGH_POLY_" * 80,
        }
        res = bpar_tool.inject(bp, updates)
        self.assertTrue(res.repacked_outer)
        self.assertEqual(set(res.repacked_bpms), {"KSNEKO.BPM", "GUI.BPM", "NEKO.BPM"})
        new_bp = bp.read_bytes()
        self.assertEqual(len(new_bp) % 2048, 0)
        new_outer = _parse_bytes(new_bp)
        self.assertEqual([(e.slot_index, e.name, e.unknown) for e in new_outer.entries], [(e.slot_index, e.name, e.unknown) for e in orig_outer.entries])
        for s in (1, 4):
            self.assertEqual(new_outer.header_bytes[16 + s * 16:32 + s * 16], b"\xFF" * 16)
        for bpm in new_outer.entries:
            self.assertEqual((bpm.data_offset % 2048, bpm.filesize % 16), (0, 0))
            self.assertTrue(all(e.data_offset % 16 == 0 for e in _parse_bytes(new_bp, bpm.abs_offset, bpm.filesize).entries))
        self.assertEqual(bpar_tool.read_member(bp, "F000.BPM", deep=False), orig_f000)

        exp_inner["KSNEKO.BPM"]["NEKO.KSC"], exp_inner["KSNEKO.BPM"]["NEKO.DIC"] = updates["NEKO.KSC"], updates["NEKO.DIC"]
        exp_inner["GUI.BPM"]["GUI/DIC/NJBASE.A"], exp_inner["GUI.BPM"]["GUI/DIC/NJLEARN.A"] = updates["gui/dic/njbase.a"], updates["GUI\\DIC\\NJLEARN.A"]
        exp_inner["NEKO.BPM"]["NEKO/TORO.DVS"] = updates["NEKO/TORO.DVS"]
        bpar_tool.extract(bp, self.tmp / "batch_out", deep=True, quiet=True)
        self.assertEqual(read_tree(self.tmp / "batch_out"), {k: v for d in exp_inner.values() for k, v in d.items()})

    def test_slack_outer_bpm_and_cli_in_process(self) -> None:
        databp_bytes, _, _ = self._make_sample_databp()
        bp = self._write("SLACK.BP", databp_bytes)
        grown_dic = bpar_tool.read_member(bp, "NEKO.DIC") + b"1234"  # 204 -> 208 fits in 16-byte slack
        res = bpar_tool.inject(bp, {"NEKO.DIC": grown_dic})
        self.assertEqual((res.repacked_bpms, res.repacked_outer, res.new_archive_size), (("KSNEKO.BPM",), False, res.old_archive_size))

        new_f000 = build_bp_archive([("FONT\\GLYPH000.GIM", b"MIG.00.1PSP" + b"\xAA" * 5000)])
        self.assertTrue(bpar_tool.inject(bp, {"F000.BPM": new_f000}).repacked_outer)
        self.assertEqual(bpar_tool.read_member(bp, "F000.BPM", deep=False), new_f000)

        tex = self.tmp / "textures"
        (tex / "GUI" / "PRESENT").mkdir(parents=True)
        (tex / "GUI" / "SHIRITORI").mkdir(parents=True)
        p1, p2 = b"MIG.00.1PSP" + b"\x77" * 90, b"MIG.00.1PSP" + b"\x88" * 20
        (tex / "GUI" / "PRESENT" / "TITLE.GIM").write_bytes(p1)
        (tex / "GUI" / "SHIRITORI" / "TITLE.GIM").write_bytes(p2)
        (tex / "GUI" / "PRESENT" / "TITLE.png").write_bytes(b"ignore")

        out_bp = self.tmp / "CLI_OUT.BP"
        self.assertEqual(run_cli(["inject", str(bp), "--from-dir", str(tex), "--glob", "*.GIM", "-o", str(out_bp), "-q"])[0], 0)
        self.assertEqual(bpar_tool.read_member(out_bp, "GUI\\PRESENT\\TITLE.GIM"), p1)
        self.assertEqual(bpar_tool.read_member(out_bp, "GUI\\SHIRITORI\\TITLE.GIM"), p2)

        ins = self.tmp / "insert"
        ins.mkdir()
        (ins / "NEKO.KSC").write_bytes(b"KSC\x00CLI_POS")
        old_cwd = os.getcwd()
        try:
            os.chdir(self.tmp)
            self.assertEqual(run_cli(["inject", str(out_bp), "insert/NEKO.KSC", "-q"])[0], 0)
        finally:
            os.chdir(old_cwd)
        self.assertEqual(bpar_tool.read_member(out_bp, "NEKO.KSC"), b"KSC\x00CLI_POS")

        mapped = self._write("custom.bin", b"\xA2\x00\x00\x90MAP")
        self.assertEqual(run_cli(["inject", str(out_bp), "--map", f"{mapped}=KSNEKO.BPM:NEKO.DIC", "-q"])[0], 0)
        self.assertEqual(bpar_tool.read_member(out_bp, "NEKO.DIC"), b"\xA2\x00\x00\x90MAP")
        rc, out, _ = run_cli(["list", str(out_bp), "--deep"])
        self.assertEqual((rc, len(out.strip().splitlines())), (0, 10))
        rc, out, _ = run_cli(["verify", str(out_bp)])
        self.assertEqual(rc, 0)
        self.assertIn("10 inner entries", out)

    def test_cp932_5c_trail_and_error_cases(self) -> None:
        weird_empty = struct.pack("<4I", 0x1234FFFF, 0xCAFEBABE, 0, 0x99887766)
        raw = build_bp_archive([("表\\ソ.DAT", b"SJIS_1"), ("NORMAL.BIN", b"NORM_2")], empty_slots=(0, 2), empty_slot_bytes=weird_empty)
        bpm = self._write("SJIS.BPM", raw)
        bpar_tool.extract(bpm, self.tmp / "sjis", quiet=True)
        self.assertEqual((self.tmp / "sjis" / "表" / "ソ.DAT").read_bytes(), b"SJIS_1")
        bpar_tool.inject(bpm, {"表/ソ.DAT": b"SJIS_GROWN_" * 10})
        hdr = _parse_bytes(bpm.read_bytes())
        for s in (0, 2):
            self.assertEqual(hdr.header_bytes[16 + s * 16:32 + s * 16], weird_empty)
        self.assertEqual(bpar_tool.read_member(bpm, "表\\ソ.DAT"), b"SJIS_GROWN_" * 10)

        databp = build_bp_archive(
            [("A.BPM", build_bp_archive([("SHARED.BIN", b"AAA"), ("SUB\\ONLY.BIN", b"ONLY")])),
             ("B.BPM", build_bp_archive([("SHARED.BIN", b"BBB")]))],
            align=2048, header_align=2048,
        )
        bp = self._write("AMBIG.BP", databp)
        for bad in ({"MISSING.BIN": b"x"}, {"ONLY.BIN": b"x"}, {"SHARED.BIN": b"x"}, {"SUB\\ONLY.BIN": b"1", "sub/only.bin": b"2"}):
            with self.assertRaises(bpar_tool.BparError):
                bpar_tool.inject(bp, bad)
        with self.assertRaises(bpar_tool.BparError):
            bpar_tool.inject(bp, {"WRONG\\ONLY.BIN": b"x"}, allow_root_basename=True)
        self.assertEqual(bp.read_bytes(), databp)
        bpar_tool.inject(bp, {"B.BPM:SHARED.BIN": b"BBB_NEW"})
        self.assertEqual((bpar_tool.read_member(bp, "A.BPM:SHARED.BIN"), bpar_tool.read_member(bp, "B.BPM:SHARED.BIN")), (b"AAA", b"BBB_NEW"))

        out_dir = self.tmp / "safe_out"
        for evil in ("..\\e.txt", "a\\..\\..\\e.txt", "/etc/passwd", "\\win\\cmd", "C:\\evil.txt", "bad\x00.txt"):
            with self.assertRaises(bpar_tool.BparError):
                bpar_tool.safe_extract_path(out_dir, evil)
        evil_bpm = self._write("EVIL.BPM", build_bp_archive([("..\\..\\escaped.txt", b"pwned")]))
        with self.assertRaises(bpar_tool.BparError):
            bpar_tool.extract(evil_bpm, out_dir, quiet=True)
        self.assertFalse((self.tmp / "escaped.txt").exists())

        # Aliased overlapping entries must repack safely without corrupting sibling
        names = b"A.BIN\x00B.BIN\x00"
        ahdr = bytearray(struct.pack("<4I", 2, 2, len(names), 64) + struct.pack("<4I", 0, 0, 16, 1) + struct.pack("<4I", 6, 0, 16, 2) + names)
        alias_bpm = self._write("ALIAS.BPM", bytes(ahdr) + b"\x00" * (64 - len(ahdr)) + b"SHARED_16_BYTES!")
        self.assertTrue(bpar_tool.inject(alias_bpm, {"A.BIN": b"ONLY_A"}).repacked_outer)
        self.assertEqual((bpar_tool.read_member(alias_bpm, "A.BIN"), bpar_tool.read_member(alias_bpm, "B.BIN")), (b"ONLY_A", b"SHARED_16_BYTES!"))

        corrupt = [
            b"\x01\x00\x00",
            struct.pack("<4I", 5, 2, 0, 64) + b"\x00" * 48,
            struct.pack("<4I", 1, 1, 16, 32) + b"\x00" * 64,
            struct.pack("<4I", 0, 0, 0, 4096) + b"\x00" * 32,
            struct.pack("<4I", 1, 1, 4, 64) + struct.pack("<4I", 10, 0, 0, 0) + b"a\x00\x00\x00" + b"\x00" * 28,
            struct.pack("<4I", 1, 1, 4, 64) + struct.pack("<4I", 0, 0, 0, 0) + b"ABCD" + b"\x00" * 28,
            struct.pack("<4I", 1, 1, 4, 64) + struct.pack("<4I", 0, 0, 999, 0) + b"a\x00\x00\x00" + b"\x00" * 28,
            struct.pack("<4I", 2, 2, 4, 64) + struct.pack("<4I", 0, 0, 0, 0) + b"\xFF" * 16 + b"a\x00\x00\x00" + b"\x00" * 12,
        ]
        for bad_hdr in corrupt:
            with self.assertRaises(bpar_tool.BparError):
                _parse_bytes(bad_hdr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
