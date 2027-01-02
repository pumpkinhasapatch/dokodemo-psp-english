#!/usr/bin/env python3
"""Tests for scripts/png_to_gim.py."""
from __future__ import annotations

import contextlib
import glob
import io
import math
import os
from pathlib import Path
import struct
import sys
import tempfile
import time
from typing import Optional
import unittest
import zlib

try:
    from PIL import Image
except ImportError:
    Image = None

HERE = os.path.dirname(os.path.abspath(__file__))
GUI_DIR = os.path.join(os.path.dirname(HERE), "textures", "GUI")

sys.path.insert(0, HERE)
import png_to_gim as p2g  # noqa: E402


def _make_png(
    w: int, h: int, bd: int, ctype: int, scanlines: bytes,
    plte: Optional[bytes] = None, trns: Optional[bytes] = None,
) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    parts = [p2g.PNG_SIGNATURE, chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, bd, ctype, 0, 0, 0))]
    if plte is not None:
        parts.append(chunk(b"PLTE", plte))
    if trns is not None:
        parts.append(chunk(b"tRNS", trns))
    parts.extend([chunk(b"IDAT", zlib.compress(scanlines)), chunk(b"IEND", b"")])
    return b"".join(parts)


def _pack_rows(grid: list, bd: int) -> bytes:
    raw, ppb = bytearray(), 8 // bd
    for row in grid:
        raw.append(0)
        if bd == 8:
            raw.extend(row)
        else:
            for x in range(0, len(row), ppb):
                b = 0
                for k in range(ppb):
                    b |= (row[x + k] if x + k < len(row) else 0) << (8 - bd * (k + 1))
                raw.append(b)
    return bytes(raw)


def read_gim(data: bytes) -> dict:
    """Parse a PSP index4/RGBA8888 GIM file into chunks, headers, palette, indices, and RGBA."""
    if len(data) < 32 or data[:11] != b"MIG.00.1PSP":
        raise ValueError("Not a valid PSP GIM file")
    chunks, hdrs = [], {}

    def walk(start: int, end: int) -> None:
        off = start
        while off + 16 <= end:
            btype, unused, nxt, child, doff = struct.unpack_from("<HHIII", data, off)
            if nxt < 16 or off + nxt > end:
                raise ValueError(f"Invalid GIM chunk at 0x{off:x}")
            chunks.append((btype, unused, off, nxt, child, doff))
            if btype in (p2g.BLOCK_IMAGE, p2g.BLOCK_PALETTE):
                ho = off + doff
                f = struct.unpack_from("<12HIIII4H", data, ho)
                first_off = struct.unpack_from("<I", data, ho + f[12])[0]
                hdrs[btype] = (f + (first_off,), ho + first_off)
            elif child < nxt:
                walk(off + child, off + nxt)
            off += nxt

    walk(16, len(data))
    ih, img_off = hdrs[p2g.BLOCK_IMAGE]
    ph, pal_off = hdrs[p2g.BLOCK_PALETTE]
    palette = [tuple(data[pal_off + i * 4 : pal_off + i * 4 + 4]) for i in range(ph[4] * ph[5])]
    w, h, palign = ih[4], ih[5], ih[7]
    raw_row = (w + 1) // 2
    pitch = (raw_row + palign - 1) & ~(palign - 1) if palign > 0 else raw_row
    indices = bytes(
        ((data[img_off + y * pitch + (x >> 1)] >> 4) if (x & 1) else (data[img_off + y * pitch + (x >> 1)] & 0x0F))
        for y in range(h) for x in range(w)
    )
    return {
        "sig": data[:16], "chunks": chunks, "ih": ih, "ph": ph, "img_off": img_off,
        "palette": palette, "indices": indices, "rgba": b"".join(bytes(palette[i]) for i in indices),
    }


def _assert_valid_gim(
    tc: unittest.TestCase, gim_bytes: bytes, exp_w: int, exp_h: int, exp_colors: Optional[int] = None,
) -> dict:
    pitch = p2g.gim_pitch_index4(exp_w)
    tc.assertEqual(len(gim_bytes), 0x110 + pitch * exp_h)
    g = read_gim(gim_bytes)
    tc.assertEqual(g["sig"], p2g.GIM_SIGNATURE)
    tc.assertEqual([(c[0], c[1], c[5]) for c in g["chunks"]], [(2, 0, 16), (3, 0, 16), (4, 0, 16), (5, 0, 16)])
    ih = g["ih"]
    tc.assertEqual(
        ih[:15] + ih[16:],
        (0x30, 0, p2g.FMT_INDEX4, p2g.ORDER_NORMAL, exp_w, exp_h, 4, 16, 1, 2, 0, 0, 0x30, 0x40, 0x40 + pitch * exp_h, 1, 1, 3, 1, 0x40),
    )
    tc.assertEqual(
        g["ph"],
        (0x30, 0, p2g.FMT_RGBA8888, p2g.ORDER_NORMAL, 16, 1, 32, 16, 1, 2, 0, 0, 0x30, 0x40, 0x80, 0, 2, 1, 3, 1, 0x40),
    )
    if exp_colors is not None:
        bd = 1 if exp_colors <= 2 else (2 if exp_colors <= 4 else 4)
        tc.assertEqual(ih[15], ((1 << bd) - 1) if bd < 4 else 0)
        tc.assertTrue(all(c == (0, 0, 0, 0) for c in g["palette"][exp_colors:]))
    raw_row = (exp_w + 1) // 2
    for y in range(exp_h):
        row_off = g["img_off"] + y * pitch
        if exp_w & 1:
            tc.assertEqual(gim_bytes[row_off + raw_row - 1] & 0xF0, 0)
        tc.assertEqual(gim_bytes[row_off + raw_row : row_off + pitch], b"\x00" * (pitch - raw_row))
    return g


def _premul_psnr(orig: bytes, recon: bytes) -> float:
    if len(orig) != len(recon):
        raise ValueError("RGBA buffer length mismatch")
    sq_err = 0.0
    for i in range(0, len(orig), 4):
        oa, ra = orig[i + 3] / 255.0, recon[i + 3] / 255.0
        dr, dg, db = orig[i] * oa - recon[i] * ra, orig[i + 1] * oa - recon[i + 1] * ra, orig[i + 2] * oa - recon[i + 2] * ra
        da = orig[i + 3] - recon[i + 3]
        sq_err += dr * dr + dg * dg + db * db + da * da
    return float("inf") if sq_err <= 1e-12 else 10.0 * math.log10((255.0 * 255.0) / (sq_err / len(orig)))


def _parse_bp(buf: memoryview) -> list:
    if len(buf) < 16:
        return []
    num_files, file_info, fn_len, hdr_size = struct.unpack_from("<IIII", buf, 0)
    fn_base = 16 + file_info * 16
    if num_files == 0 or file_info > 100000 or hdr_size > len(buf) or fn_base + fn_len > len(buf):
        return []
    out = []
    for i in range(file_info):
        off = 16 + i * 16
        if buf[off] == 0xFF and buf[off + 1] == 0xFF:
            continue
        fn_off, data_off, fsize, _ = struct.unpack_from("<IIII", buf, off)
        abs_off, s = hdr_size + data_off, fn_base + fn_off
        e = bytes(buf[s : s + 256]).find(b"\x00")
        if abs_off + fsize > len(buf) or e < 0:
            return []
        out.append((bytes(buf[s : s + e]).decode("ascii", "replace").replace("\\", "/"), abs_off, fsize))
    return out


class TestPngToGim(unittest.TestCase):
    def _assert_matches_pillow(self, png_bytes: bytes, label: str = ""):
        w, h, rgba, info = p2g.decode_png(png_bytes)
        if Image is not None:
            with Image.open(io.BytesIO(png_bytes)) as im:
                self.assertEqual((w, h), im.size, label)
                self.assertEqual(rgba, im.convert("RGBA").tobytes(), label)
        return w, h, rgba, info

    def _run_cli(self, argv: list):
        out_buf, err_buf = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            rc = p2g.main(argv)
        return rc, out_buf.getvalue(), err_buf.getvalue()

    def test_decode_all_197_gui_pngs_pixel_exact_vs_pillow(self):
        if Image is None:
            self.skipTest("Pillow not installed")
        paths = sorted(glob.glob(os.path.join(GUI_DIR, "**", "*.png"), recursive=True))
        self.assertEqual(len(paths), 197)
        interlaced = passthrough = 0
        for path in paths:
            raw = Path(path).read_bytes()
            interlaced += int(raw[28] == 1)
            _, _, rgba, info = self._assert_matches_pillow(raw, path)
            if info is not None:
                passthrough += 1
                self.assertLessEqual(len(info["palette"]), 16)
                self.assertEqual(b"".join(bytes(info["palette"][i]) for i in info["indices"]), rgba, path)
        self.assertEqual((interlaced, passthrough), (13, 4))

    def test_convert_all_197_gui_textures_and_quality_floor(self):
        with tempfile.TemporaryDirectory() as tmp_d, tempfile.TemporaryDirectory() as tmp_nd:
            t0 = time.monotonic()
            res_d = p2g.convert_directory(GUI_DIR, tmp_d, dither=True, quiet=True)
            elapsed = time.monotonic() - t0
            res_nd = p2g.convert_directory(GUI_DIR, tmp_nd, dither=False, quiet=True)
            self.assertEqual((len(res_d), len(res_nd)), (197, 197))

            psnrs, narrow, checked_tub1 = [], set(), False
            for info_d, info_nd in zip(res_d, res_nd):
                w, h = info_d["width"], info_d["height"]
                _, _, orig_rgba, _ = p2g.decode_png(Path(info_d["in_path"]).read_bytes())
                gd_bytes = Path(info_d["out_path"]).read_bytes()
                gd = _assert_valid_gim(self, gd_bytes, w, h, exp_colors=info_d["colors"])
                _assert_valid_gim(self, Path(info_nd["out_path"]).read_bytes(), w, h, exp_colors=info_nd["colors"])
                if os.path.basename(info_d["in_path"]) == "TUB1.png":
                    self.assertEqual((w, h, len(gd_bytes)), (51, 16, 784))
                    checked_tub1 = True
                if w < 32:
                    narrow.add((w, h))
                val = _premul_psnr(orig_rgba, gd["rgba"])
                if not math.isinf(val):
                    psnrs.append(val)

            self.assertTrue(checked_tub1 and narrow)
            self.assertLess(elapsed, 10.0)
            self.assertGreaterEqual(sum(psnrs) / len(psnrs), 39.0)
            self.assertGreater(min(psnrs), 30.0)

    def test_synthetic_color_counts_and_plane_mask(self):
        for n_colors, exp_mask in ((1, 1), (2, 1), (3, 3), (4, 3), (5, 0), (16, 0)):
            w, h = 16, 4
            rgba = b"".join(
                bytes((((i % n_colors) * 17) & 0xFF, ((i % n_colors) * 31) & 0xFF, ((i % n_colors) * 53) & 0xFF, 255))
                for i in range(w * h)
            )
            pal, indices = p2g.quantize_rgba(w, h, rgba, max_colors=16, dither=True)
            self.assertEqual(len(pal), n_colors)
            g = _assert_valid_gim(self, p2g.pack_gim_index4_normal(w, h, pal, indices), w, h, n_colors)
            self.assertEqual((g["ih"][15], g["rgba"]), (exp_mask, rgba))

    def test_synthetic_odd_widths_and_pitch_alignment(self):
        pal = [(i * 16, 255 - i * 16, (i * 37) & 0xFF, 255) for i in range(16)]
        for w, exp_pitch in ((1, 16), (31, 16), (32, 16), (33, 32), (51, 32)):
            indices = bytes((x + y * 3) % 16 for y in range(5) for x in range(w))
            self.assertEqual(p2g.gim_pitch_index4(w), exp_pitch)
            g = _assert_valid_gim(self, p2g.pack_gim_index4_normal(w, 5, pal, indices), w, 5, exp_colors=16)
            self.assertEqual(g["indices"], indices)

    def test_synthetic_indexed_passthrough_all_depths(self):
        pal_rgb = bytes([0, 0, 0, 255, 0, 0, 0, 255, 0, 0, 0, 255, 255, 255, 0, 0, 255, 255, 255, 0, 255, 255, 255, 255])
        trns = bytes([0, 255, 200, 128, 255, 255, 255, 255])
        for bd, n_cols in ((1, 2), (2, 4), (4, 8), (8, 8)):
            w, h = 13, 9
            grid = [[(x * 3 + y * 5) % n_cols for x in range(w)] for y in range(h)]
            png = _make_png(w, h, bd, 3, _pack_rows(grid, bd), plte=pal_rgb[: n_cols * 3], trns=trns[:n_cols])
            dw, dh, _, info = self._assert_matches_pillow(png)
            self.assertEqual((dw, dh), (w, h))
            g = _assert_valid_gim(self, p2g.png_to_gim(png), w, h, exp_colors=n_cols)
            self.assertEqual((g["palette"][:n_cols], g["indices"]), (info["palette"], info["indices"]))

    def test_synthetic_16bit_modes_and_trns(self):
        raw_g16 = b"".join(
            b"\x00" + b"".join(struct.pack(">H", 0x1234 if (x == 0 and y == 0) else ((x * 0x2000 + y * 0x1000) & 0xFFFF)) for x in range(6))
            for y in range(4)
        )
        _, _, rgba, info = p2g.decode_png(_make_png(6, 4, 16, 0, raw_g16, trns=struct.pack(">H", 0x1234)))
        self.assertIsNone(info)
        self.assertEqual(rgba[:8], bytes([0x12, 0x12, 0x12, 0, 0x20, 0x20, 0x20, 255]))

        raw_rgb16 = b"".join(
            b"\x00" + b"".join(struct.pack(">HHH", *(0x0102, 0x0304, 0x0506) if (x == 1 and y == 1) else (0xAA11, 0xBB22, 0xCC33)) for x in range(6))
            for y in range(4)
        )
        _, _, rgba, _ = p2g.decode_png(_make_png(6, 4, 16, 2, raw_rgb16, trns=struct.pack(">HHH", 0x0102, 0x0304, 0x0506)))
        self.assertEqual((rgba[:4], rgba[28:32]), (bytes([0xAA, 0xBB, 0xCC, 255]), bytes([0x01, 0x03, 0x05, 0])))

        _, _, r_ga, _ = p2g.decode_png(_make_png(3, 2, 16, 4, (b"\x00" + struct.pack(">HH", 0x4455, 0x8899) * 3) * 2))
        _, _, r_16, _ = p2g.decode_png(_make_png(3, 2, 16, 6, (b"\x00" + struct.pack(">HHHH", 0x1100, 0x2200, 0x3300, 0x4400) * 3) * 2))
        self.assertEqual((r_ga[:4], r_16[:4]), (bytes([0x44, 0x44, 0x44, 0x88]), bytes([0x11, 0x22, 0x33, 0x44])))

    def test_synthetic_subbyte_and_8bit_trns(self):
        for bd, tval, scale in ((1, 0, 255), (2, 1, 85), (4, 5, 17)):
            w, h, mask = 7, 3, (1 << bd) - 1
            grid = [[(x + y) & mask for x in range(w)] for y in range(h)]
            exp = b"".join(bytes((v * scale, v * scale, v * scale, 0 if v == tval else 255)) for row in grid for v in row)
            _, _, drgba, _ = p2g.decode_png(_make_png(w, h, bd, 0, _pack_rows(grid, bd), trns=struct.pack(">H", tval)))
            self.assertEqual(drgba, exp)

        if Image is not None:
            l_px = bytes(42 if (x + y) % 3 == 0 else (x * 20 + y * 10) % 256 for y in range(7) for x in range(9))
            rgb_px = b"".join(bytes((10, 20, 30) if (x + y) % 3 == 0 else (x * 25, y * 30, 128)) for y in range(7) for x in range(9))
            for mode, raw_px, tval in (("L", l_px, 42), ("RGB", rgb_px, (10, 20, 30))):
                buf = io.BytesIO()
                Image.frombytes(mode, (9, 7), raw_px).save(buf, format="PNG", transparency=tval)
                self._assert_matches_pillow(buf.getvalue(), mode)

    def test_synthetic_all_5_png_filters_and_adam7(self):
        w, h, bpp = 10, 5, 4
        rows = [bytes((x * 23 + y * 41 + c * 67) & 0xFF for x in range(w) for c in range(4)) for y in range(h)]
        filtered, prior = bytearray(), bytes(w * 4)
        for ft, row in enumerate(rows):
            filtered.append(ft)
            for i in range(w * 4):
                a, b, c = (row[i - bpp] if i >= bpp else 0), prior[i], (prior[i - bpp] if i >= bpp else 0)
                filtered.append((row[i] - (0, a, b, (a + b) >> 1, p2g._paeth(a, b, c))[ft]) & 0xFF)
            prior = row
        _, _, drgba, _ = p2g.decode_png(_make_png(w, h, 8, 6, bytes(filtered)))
        self.assertEqual(drgba, b"".join(rows))

        if Image is not None:
            for mode in ("L", "RGB", "P", "LA", "RGBA"):
                for sw, sh in ((1, 1), (3, 5), (9, 9)):
                    raw_px = b"".join(
                        bytes(((x * 37) % 256, (y * 53) % 256, ((x + y) * 29) % 256, (255 - x * 20) % 256))
                        for y in range(sh) for x in range(sw)
                    )
                    im = Image.frombytes("RGBA", (sw, sh), raw_px)
                    buf = io.BytesIO()
                    (im.quantize(colors=8) if mode == "P" else im.convert(mode)).save(buf, format="PNG", interlace=1)
                    self._assert_matches_pillow(buf.getvalue(), f"{mode} {sw}x{sh}")

    def test_cli_single_and_batch(self):
        sample = os.path.join(GUI_DIR, "MAIN_MENU", "MENU1.png")
        with tempfile.TemporaryDirectory() as tmp:
            out_single = os.path.join(tmp, "MENU1.GIM")
            self.assertEqual(self._run_cli([sample, "-o", out_single, "-q"]), (0, "", ""))
            self.assertEqual(read_gim(Path(out_single).read_bytes())["ih"][2], p2g.FMT_INDEX4)

            sub_in, sub_out = os.path.join(GUI_DIR, "TITLE"), os.path.join(tmp, "batch_out")
            self.assertEqual(self._run_cli(["--batch-dir", sub_in, "--out-dir", sub_out, "--no-dither", "-q"]), (0, "", ""))
            self.assertEqual(len(glob.glob(os.path.join(sub_out, "*.GIM"))), len(glob.glob(os.path.join(sub_in, "*.png"))))

    def test_optional_real_game_iso_crosscheck(self):
        iso_path = os.environ.get("DDI_ISO_PATH")
        if not iso_path or not os.path.isfile(iso_path):
            self.skipTest("Set DDI_ISO_PATH=/path/to/game.iso to run real-game GIM cross-check")
        try:
            import iso_extract
        except ImportError:
            self.skipTest("iso_extract module not available")

        with tempfile.TemporaryDirectory() as tmp:
            databp = os.path.join(tmp, "DATA.BP")
            with iso_extract.Iso9660(iso_path) as iso:
                iso.extract_file("PSP_GAME/USRDIR/data/DATA.BP", databp)
            data = memoryview(Path(databp).read_bytes())
            orig_gims = {
                iname.upper(): bytes(data[off + ioff : off + ioff + isz])
                for _, off, sz in _parse_bp(data)
                for iname, ioff, isz in _parse_bp(data[off : off + sz])
                if iname.upper().startswith("GUI/") and iname.upper().endswith(".GIM")
            }
            paths = sorted(glob.glob(os.path.join(GUI_DIR, "**", "*.png"), recursive=True))
            self.assertEqual(len(paths), 197)
            for p in paths:
                rel = os.path.relpath(p, GUI_DIR).replace("\\", "/")
                orig = orig_gims[("GUI/" + os.path.splitext(rel)[0] + ".GIM").upper()]
                ours = p2g.png_to_gim(Path(p).read_bytes(), dither=True)
                self.assertEqual(len(ours), len(orig), rel)
                og, ug = read_gim(orig), read_gim(ours)
                self.assertEqual((ug["ih"][2:4], ug["ih"][6:9], ug["ph"][4]), (og["ih"][2:4], og["ih"][6:9], og["ph"][4]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
