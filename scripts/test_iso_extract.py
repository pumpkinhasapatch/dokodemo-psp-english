#!/usr/bin/env python3
"""Unit tests for scripts/iso_extract.py (and shared Python 3.8 stdlib check)."""

import ast
import contextlib
import io
import os
import struct
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import iso_extract  # noqa: E402

SECTOR = 2048
def _both(fmt, val):
    return struct.pack("<" + fmt, val) + struct.pack(">" + fmt, val)


def _run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = iso_extract.main(argv)
    return rc, out.getvalue(), err.getvalue()


def _snapshot(root_dir):
    dirs, files = [], {}
    for dp, dns, fns in os.walk(root_dir):
        dns.sort()
        fns.sort()
        rel = os.path.relpath(dp, root_dir)
        if rel != ".":
            dirs.append(rel.replace(os.sep, "/"))
        for fn in fns:
            full = os.path.join(dp, fn)
            with open(full, "rb") as fh:
                files[os.path.relpath(full, root_dir).replace(os.sep, "/")] = fh.read()
    return sorted(dirs), files


class SyntheticIsoBuilder:
    """Minimal ECMA-119 ISO9660 image builder for tests."""

    def __init__(self, block_size=SECTOR, volume_id="DOKODEMO_TEST"):
        self.bs, self.volume_id, self.root = block_size, volume_id, {"dirs": {}, "files": []}

    def _dir(self, parts):
        node = self.root
        for p in parts:
            node = node["dirs"].setdefault(p, {"dirs": {}, "files": []})
        return node

    def add_dir(self, path):
        self._dir([p for p in path.strip("/").split("/") if p])

    def add_file(self, path, data, raw_name=None, chunks=None):
        parts = [p for p in path.strip("/").split("/") if p]
        raw = (parts[-1] + ";1").encode("latin1") if raw_name is None else (
            raw_name.encode("latin1") if isinstance(raw_name, str) else raw_name)
        self._dir(parts[:-1])["files"].append((raw, list(chunks) if chunks is not None else [data]))

    @staticmethod
    def _rec(raw_name, lba, size, is_dir=False, extra=0):
        rec_len = 33 + len(raw_name) + ((33 + len(raw_name)) % 2)
        buf = bytearray(rec_len)
        buf[0], buf[25], buf[32] = rec_len, (0x02 if is_dir else 0x00) | extra, len(raw_name)
        buf[2:10], buf[10:18], buf[28:32] = _both("I", lba), _both("I", size), _both("H", 1)
        buf[33 : 33 + len(raw_name)] = raw_name
        return bytes(buf)

    def _encode_dir(self, node, parent, dir_meta, file_extents):
        recs = [self._rec(b"\x00", *dir_meta.get(id(node), (0, 0)), is_dir=True),
                self._rec(b"\x01", *dir_meta.get(id(parent), (0, 0)), is_dir=True)]
        for name in sorted(node["dirs"]):
            recs.append(self._rec(name.encode("latin1"), *dir_meta.get(id(node["dirs"][name]), (0, 0)), is_dir=True))
        for idx, (raw_name, chunks) in enumerate(node["files"]):
            exts = file_extents.get((id(node), idx), [(0, 0)] * len(chunks))
            for i, (elba, esz) in enumerate(exts):
                recs.append(self._rec(raw_name, elba, esz, False, 0x80 if i < len(exts) - 1 else 0))
        out = bytearray()
        for rec in recs:
            rem = len(out) % self.bs
            if rem + len(rec) > self.bs:
                out.extend(b"\x00" * (self.bs - rem))
            out.extend(rec)
        rem = len(out) % self.bs
        return bytes(out + b"\x00" * (self.bs - rem if rem else (self.bs if not out else 0)))

    def build_bytes(self):
        nodes, queue, next_lba = [], [(self.root, self.root)], (18 * SECTOR) // self.bs
        while queue:
            node, parent = queue.pop(0)
            nodes.append((node, parent))
            queue.extend((node["dirs"][n], node) for n in sorted(node["dirs"]))
        dir_meta, file_extents, data_blocks, dir_blocks = {}, {}, bytearray(), bytearray()
        for node, parent in nodes:
            sz = len(self._encode_dir(node, parent, {}, {}))
            dir_meta[id(node)] = (next_lba, sz)
            next_lba += (sz + self.bs - 1) // self.bs
        for node, _ in nodes:
            for idx, (_, chunks) in enumerate(node["files"]):
                exts = []
                for chunk in chunks:
                    rem = len(chunk) % self.bs
                    pad = b"\x00" * self.bs if not chunk else (chunk if rem == 0 else chunk + b"\x00" * (self.bs - rem))
                    exts.append((next_lba, len(chunk)))
                    data_blocks.extend(pad)
                    next_lba += len(pad) // self.bs
                file_extents[(id(node), idx)] = exts
        for node, parent in nodes:
            dir_blocks.extend(self._encode_dir(node, parent, dir_meta, file_extents))
        pvd, term = bytearray(SECTOR), bytearray(SECTOR)
        pvd[0], pvd[1:6], pvd[6] = 1, b"CD001", 1
        pvd[8:40], pvd[40:72] = b"PSP GAME".ljust(32), self.volume_id.encode("latin1")[:32].ljust(32)
        pvd[80:88], pvd[120:132] = _both("I", next_lba), _both("H", 1) + _both("H", 1) + _both("H", self.bs)
        pvd[156:190] = self._rec(b"\x00", *dir_meta[id(self.root)], is_dir=True)
        term[0], term[1:6], term[6] = 255, b"CD001", 1
        return bytes(bytearray(16 * SECTOR) + pvd + term + dir_blocks + data_blocks)

    def write(self, path):
        with open(path, "wb") as fh:
            fh.write(self.build_bytes())
        return path


def _build_psp_iso(dest_path):
    b = SyntheticIsoBuilder()
    files = {
        "UMD_DATA.BIN": b"UCJS-10002|0001|0001|G\x00" + b"\x00" * 64, "EMPTY.DAT": b"",
        "PSP_GAME/PARAM.SFO": b"\x00PSF" + bytes(range(256)) * 2,
        "PSP_GAME/ICON0.PNG": b"\x89PNG\r\n\x1a\n" + b"ICON" * 64,
        "PSP_GAME/SYSDIR/BOOT.BIN": b"\x7fELF" + bytes((i * 13) % 256 for i in range(4096)),
        "PSP_GAME/SYSDIR/EBOOT.BIN": b"~PSP" + bytes((i * 29) % 256 for i in range(2048)),
        "PSP_GAME/USRDIR/data/DATA.BP": b"BPAR" + bytes((i * 37) % 256 for i in range(16385)),
    }
    for k, v in files.items():
        b.add_file(k, v)
    for k, raw, data in (("README", "README.;1", b"readme\n"), ("FOO", "FOO.;1", b"dot"), ("NOEXT", "NOEXT;1", b"nodot")):
        b.add_file(k, data, raw_name=raw)
        files[k] = data
    b.add_dir("PSP_GAME/USRDIR/EMPTY_DIR")
    chunks = [bytes(i % 251 for i in range(4096)), bytes((i * 7) % 251 for i in range(2048)), b"TAIL" + bytes(range(123))]
    b.add_file("PSP_GAME/USRDIR/MULTI.BIN", b"", raw_name="MULTI.BIN;1", chunks=chunks)
    files["PSP_GAME/USRDIR/MULTI.BIN"] = b"".join(chunks)
    for idx in range(125):
        rel, payload = f"PSP_GAME/USRDIR/MANY/ENTRY_{idx:03d}.DAT", f"f{idx:03d}-".encode("ascii") + bytes([idx % 256]) * 17
        b.add_file(rel, payload)
        files[rel] = payload
    b.write(dest_path)
    return files


class IsoExtractTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = self.tmpdir.name
        self.iso_path = os.path.join(self.root, "ddi.iso")
        self.expected = _build_psp_iso(self.iso_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_md5_walk_multi_extent_case_and_full_extract(self):
        vec = os.path.join(self.root, "vec.bin")
        with open(vec, "wb") as fh:
            fh.write(b"The quick brown fox jumps over the lazy dog")
        self.assertEqual(iso_extract.md5_file(vec, chunk_size=7), "9e107d9d372bb6826bd81d3542a419d6")
        self.assertEqual(iso_extract.md5_file(self.iso_path, chunk_size=4096), iso_extract.md5_file(self.iso_path))

        with iso_extract.Iso9660(self.iso_path) as iso:
            self.assertEqual((iso.block_size, iso.volume_id), (2048, "DOKODEMO_TEST"))
            self.assertEqual(set(iso.list_files()), set(self.expected))
            multi = iso.get_entry("psp_game\\usrdir\\multi.bin")
            self.assertEqual((multi.path, len(multi.extents)), ("PSP_GAME/USRDIR/MULTI.BIN", 3))
            m_out = os.path.join(self.root, "multi.bin")
            iso.extract_file("PSP_GAME\\USRDIR\\MULTI.BIN", m_out, chunk_size=137)
            with open(m_out, "rb") as fh:
                self.assertEqual(fh.read(), self.expected["PSP_GAME/USRDIR/MULTI.BIN"])
            self.assertIsNone(iso.get_entry("psp_game/usrdir/data/data.bp", case_sensitive=True))
            self.assertIsNotNone(iso.get_entry("PSP_GAME/USRDIR/data/DATA.BP", case_sensitive=True))

        out_dir = os.path.join(self.root, "full")
        self.assertEqual(_run_cli([self.iso_path, "-o", out_dir, "-q"])[0], 0)
        dirs, got = _snapshot(out_dir)
        self.assertIn("PSP_GAME/USRDIR/EMPTY_DIR", dirs)
        self.assertEqual(got, self.expected)

    def test_cli_list_md5_only_flat_and_overwrite(self):
        good_md5 = iso_extract.md5_file(self.iso_path)
        rc, out, _ = _run_cli([self.iso_path, "--list"])
        self.assertEqual((rc, len(out.splitlines())), (0, 136))
        self.assertEqual(_run_cli([self.iso_path, "--md5", good_md5.upper()])[0], 0)

        fail_out = os.path.join(self.root, "md5_fail")
        rc, _, err = _run_cli([self.iso_path, "-o", fail_out, "--md5", "0" * 32])
        self.assertTrue(rc != 0 and "md5" in err.lower() and not os.path.exists(fail_out))

        flat_out = os.path.join(self.root, "flat")
        rc = _run_cli([self.iso_path, "-o", flat_out, "--md5", good_md5,
                       "--only", "psp_game\\usrdir\\data\\data.bp", "--flat", "-q"])[0]
        self.assertEqual((rc, os.listdir(flat_out)), (0, ["DATA.BP"]))

        nested = os.path.join(self.root, "nested")
        self.assertEqual(_run_cli([self.iso_path, "-o", nested, "--only", "PSP_GAME/SYSDIR", "--only", "umd_data.bin", "-q"])[0], 0)
        self.assertEqual(sorted(_snapshot(nested)[1]), ["PSP_GAME/SYSDIR/BOOT.BIN", "PSP_GAME/SYSDIR/EBOOT.BIN", "UMD_DATA.BIN"])

        miss = os.path.join(self.root, "miss")
        self.assertTrue(_run_cli([self.iso_path, "-o", miss, "--only", "PSP_GAME/NOPE.BIN"])[0] != 0 and not os.path.exists(miss))

        target = os.path.join(nested, "UMD_DATA.BIN")
        with open(target, "wb") as fh:
            fh.write(b"MOD")
        self.assertNotEqual(_run_cli([self.iso_path, "-o", nested, "--only", "UMD_DATA.BIN", "-q"])[0], 0)
        with open(target, "rb") as fh:
            self.assertEqual(fh.read(), b"MOD")
        self.assertEqual(_run_cli([self.iso_path, "-o", nested, "--only", "UMD_DATA.BIN", "--overwrite", "-q"])[0], 0)
        with open(target, "rb") as fh:
            self.assertEqual(fh.read(), self.expected["UMD_DATA.BIN"])

    def test_block_size_512_version_gt1_and_flat_collision(self):
        b = SyntheticIsoBuilder(block_size=512, volume_id="BLK512")
        b.add_file("VER2", b"v2", raw_name="VER2.;2")
        b.add_file("DIR_A/SAME.BIN", b"aaa")
        b.add_file("DIR_B/SAME.BIN", b"bbb")
        iso512 = b.write(os.path.join(self.root, "blk512.iso"))
        with iso_extract.Iso9660(iso512) as iso:
            self.assertEqual((iso.block_size, iso.list_files()), (512, ["DIR_A/SAME.BIN", "DIR_B/SAME.BIN", "VER2"]))
            out_f = os.path.join(self.root, "ver2.bin")
            iso.extract_file("VER2", out_f)
        with open(out_f, "rb") as fh:
            self.assertEqual(fh.read(), b"v2")
        rc, _, err = _run_cli([iso512, "-o", os.path.join(self.root, "col"), "--flat"])
        self.assertTrue(rc != 0 and "same output path" in err.lower())

    def test_path_traversal_and_corrupt_isos(self):
        for idx, raw_name in enumerate([b"..;1", b"../EVIL.TXT;1", b"..\\EVIL.TXT;1", b"/ETC/PASSWD;1", b"C:EVIL.TXT;1", b".;1", b"...;1"]):
            b = SyntheticIsoBuilder()
            b.add_file("X", b"boom", raw_name=raw_name)
            bad = b.write(os.path.join(self.root, f"evil_{idx}.iso"))
            with self.subTest(evil=raw_name), self.assertRaises(iso_extract.IsoError):
                with iso_extract.Iso9660(bad) as iso:
                    iso.extract_all(os.path.join(self.root, f"evil_out_{idx}"))
            self.assertFalse(os.path.exists(os.path.join(self.root, "EVIL.TXT")))

        with open(self.iso_path, "rb") as fh:
            raw = bytearray(fh.read())
        bad_magic, bad_bs = bytearray(raw), bytearray(raw)
        bad_magic[16 * SECTOR + 1 : 16 * SECTOR + 6] = b"NO001"
        struct.pack_into("<H", bad_bs, 16 * SECTOR + 128, 300)
        b_u = SyntheticIsoBuilder()
        b_u.add_file("BROKEN.BIN", b"abc")
        img_u = bytearray(b_u.build_bytes())
        img_u[img_u.index(b"BROKEN.BIN;1") - 33 + 25] |= 0x80
        b_c = SyntheticIsoBuilder()
        b_c.add_dir("LOOP")
        img_c = bytearray(b_c.build_bytes())
        rec = img_c.index(b"LOOP") - 33
        img_c[rec + 2 : rec + 10] = _both("I", struct.unpack_from("<I", img_c, 16 * SECTOR + 158)[0])

        cases = (("tiny", b"short", None), ("magic", bad_magic, None), ("bs", bad_bs, None),
                 ("trunc", raw[:-SECTOR], lambda i: i.extract_all(os.path.join(self.root, "t"))),
                 ("unterm", img_u, lambda i: i.list_files()), ("cycle", img_c, lambda i: i.list_files()))
        for label, blob, fn in cases:
            p = os.path.join(self.root, f"{label}.iso")
            with open(p, "wb") as fh:
                fh.write(blob)
            with self.subTest(case=label), self.assertRaises(iso_extract.IsoError):
                with iso_extract.Iso9660(p) as iso:
                    if fn:
                        fn(iso)

    def test_python38_ast_and_stdlib_only(self):
        stdlib_allowed = {
            "__future__", "argparse", "ast", "collections", "contextlib", "dataclasses", "datetime",
            "fnmatch", "hashlib", "io", "math", "operator", "os", "pathlib", "re", "shutil", "struct",
            "sys", "tempfile", "time", "typing", "zlib",
        }
        project_modules = {
            "armips_patch", "atlas_patch", "bpar_tool", "iso_extract", "png_to_gim", "pool_build", "run_tool",
        }
        repo_root = os.path.dirname(HERE)
        targets = [
            (os.path.join(repo_root, "build.py"), stdlib_allowed | project_modules),
            (os.path.join(HERE, "extract_all.py"), stdlib_allowed | project_modules),
            *((os.path.join(HERE, n), stdlib_allowed)
              for n in ("iso_extract.py", "atlas_patch.py", "bpar_tool.py", "armips_patch.py", "png_to_gim.py")),
        ]
        for path, allowed in targets:
            with self.subTest(script=os.path.relpath(path, repo_root)):
                self.assertTrue(os.path.isfile(path), f"Missing expected build module: {path}")
                with open(path, encoding="utf-8") as fh:
                    tree = ast.parse(fh.read(), filename=path, feature_version=(3, 8))
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for a in node.names:
                            self.assertIn(a.name.split(".")[0], allowed)
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        self.assertIn(node.module.split(".")[0], allowed)


if __name__ == "__main__":
    unittest.main()
