#!/usr/bin/env python3
"""Pure-Python PNG decoder, 16-color RGBA quantizer, and Sony PSP GIM writer.

Replaces pngquant + Sony GimConv (-bpp4 -N) using Python 3.8+ stdlib only.
Outputs index4, normal-order GIM files with 16-byte row pitch alignment and a
16-entry RGBA8888 palette (exact size: 0x110 + pitch * height).

Usage:
    python3 scripts/png_to_gim.py input.png -o output.GIM
    python3 scripts/png_to_gim.py --batch-dir textures/GUI --out-dir out_gim
"""
from __future__ import annotations

import argparse
from collections import Counter
import os
import struct
import sys
import time
from typing import Optional
import zlib

GIM_SIGNATURE = b"MIG.00.1PSP\x00\x00\x00\x00\x00"
BLOCK_ROOT, BLOCK_PICTURE, BLOCK_IMAGE, BLOCK_PALETTE = 0x0002, 0x0003, 0x0004, 0x0005
FMT_RGBA8888, FMT_INDEX4, ORDER_NORMAL = 3, 4, 0

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_ADAM7_PASSES = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))
_COLOR_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
_VALID_BIT_DEPTHS = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}

_GAMMA = 1.8
_INV_GAMMA = 1.0 / _GAMMA
_GAMMA_LUT = tuple((i / 255.0) ** _GAMMA for i in range(256))
_ALPHA_LUT = tuple(i / 255.0 for i in range(256))


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    return a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)


def _unfilter_row(ftype: int, src: memoryview, prior: bytearray, bpp: int, stride: int) -> bytearray:
    if ftype == 0:
        return bytearray(src)
    if ftype == 1:
        recon = bytearray(src)
        for i in range(bpp, stride):
            recon[i] = (recon[i] + recon[i - bpp]) & 0xFF
        return recon
    if ftype == 2:
        return bytearray((src[i] + prior[i]) & 0xFF for i in range(stride))
    if ftype == 3:
        recon = bytearray(stride)
        for i in range(bpp):
            recon[i] = (src[i] + (prior[i] >> 1)) & 0xFF
        for i in range(bpp, stride):
            recon[i] = (src[i] + ((recon[i - bpp] + prior[i]) >> 1)) & 0xFF
        return recon
    if ftype == 4:
        recon = bytearray(stride)
        for i in range(bpp):
            recon[i] = (src[i] + prior[i]) & 0xFF
        for i in range(bpp, stride):
            recon[i] = (src[i] + _paeth(recon[i - bpp], prior[i], prior[i - bpp])) & 0xFF
        return recon
    raise ValueError(f"Unsupported PNG filter type: {ftype}")


def _unfilter_pass(raw: memoryview, pos: int, height: int, bpp: int, stride: int):
    out = bytearray(height * stride)
    prior = bytearray(stride)
    for row in range(height):
        if pos + 1 + stride > len(raw):
            raise ValueError("Truncated PNG IDAT stream")
        recon = _unfilter_row(raw[pos], raw[pos + 1 : pos + 1 + stride], prior, bpp, stride)
        out[row * stride : (row + 1) * stride] = recon
        prior = recon
        pos += 1 + stride
    return out, pos


def _unpack_subbyte_row(row: bytes, width: int, bit_depth: int) -> list:
    if bit_depth not in (1, 2, 4):
        raise ValueError(f"Unexpected sub-byte bit depth: {bit_depth}")
    mask = (1 << bit_depth) - 1
    shifts = range(8 - bit_depth, -1, -bit_depth)
    vals = [0] * width
    idx = 0
    for b in row:
        for shift in shifts:
            vals[idx] = (b >> shift) & mask
            idx += 1
            if idx >= width:
                return vals
    return vals


def _decode_indexed(
    buf: bytearray, width: int, height: int, bit_depth: int, stride: int,
    palette_rgba: Optional[list], keep_indices: bool,
):
    if palette_rgba is None:
        raise ValueError("Indexed PNG missing palette")
    pal_len = len(palette_rgba)
    pal_bytes = [bytes(c) for c in palette_rgba]
    out = bytearray()
    indices = bytearray() if keep_indices else None
    for y in range(height):
        row_start = y * stride
        samples = (
            buf[row_start : row_start + width]
            if bit_depth == 8
            else _unpack_subbyte_row(buf[row_start : row_start + stride], width, bit_depth)
        )
        if indices is not None:
            indices.extend(samples)
        for pi in samples:
            if pi >= pal_len:
                raise ValueError(f"PNG palette index {pi} out of range (len={pal_len})")
            out.extend(pal_bytes[pi])
    return bytes(out), (bytes(indices) if indices is not None else None)


def _decode_rgba16(buf: bytearray, width: int, height: int, stride: int) -> bytes:
    out = bytearray()
    for y in range(height):
        off = y * stride
        out.extend(buf[off : off + width * 8 : 2])
    return bytes(out)


def _decode_rgb(
    buf: bytearray, width: int, height: int, bit_depth: int, stride: int, trns_rgb: Optional[tuple]
) -> bytes:
    out = bytearray()
    step = 3 if bit_depth == 8 else 6
    for y in range(height):
        off = y * stride
        for _ in range(width):
            if bit_depth == 8:
                r, g, b = buf[off], buf[off + 1], buf[off + 2]
                key = (r, g, b)
            else:
                r16 = (buf[off] << 8) | buf[off + 1]
                g16 = (buf[off + 2] << 8) | buf[off + 3]
                b16 = (buf[off + 4] << 8) | buf[off + 5]
                r, g, b, key = r16 >> 8, g16 >> 8, b16 >> 8, (r16, g16, b16)
            out.extend((r, g, b, 0 if (trns_rgb is not None and key == trns_rgb) else 255))
            off += step
    return bytes(out)


def _decode_gray_alpha(buf: bytearray, width: int, height: int, bit_depth: int, stride: int) -> bytes:
    out = bytearray()
    step, a_off = (2, 1) if bit_depth == 8 else (4, 2)
    for y in range(height):
        off = y * stride
        for _ in range(width):
            g = buf[off]
            out.extend((g, g, g, buf[off + a_off]))
            off += step
    return bytes(out)


def _decode_gray(
    buf: bytearray, width: int, height: int, bit_depth: int, stride: int, trns_gray: Optional[int]
) -> bytes:
    out = bytearray()
    scale = 1 if bit_depth >= 8 else (255 // ((1 << bit_depth) - 1))
    for y in range(height):
        off = y * stride
        if bit_depth == 8:
            samples = buf[off : off + width]
        elif bit_depth == 16:
            samples = [(buf[off + x * 2] << 8) | buf[off + x * 2 + 1] for x in range(width)]
        else:
            samples = _unpack_subbyte_row(buf[off : off + stride], width, bit_depth)
        for v in samples:
            g = (v >> 8) if bit_depth == 16 else (v * scale)
            out.extend((g, g, g, 0 if (trns_gray is not None and v == trns_gray) else 255))
    return bytes(out)


def _decode_scanlines_to_rgba(
    buf: bytearray, width: int, height: int, color_type: int, bit_depth: int, stride: int,
    palette_rgba: Optional[list], trns_gray: Optional[int], trns_rgb: Optional[tuple],
    keep_indices: bool,
):
    if color_type == 6 and bit_depth == 8:
        return bytes(buf), None
    if color_type == 3:
        return _decode_indexed(buf, width, height, bit_depth, stride, palette_rgba, keep_indices)
    if color_type == 6 and bit_depth == 16:
        return _decode_rgba16(buf, width, height, stride), None
    if color_type == 2:
        return _decode_rgb(buf, width, height, bit_depth, stride, trns_rgb), None
    if color_type == 4:
        return _decode_gray_alpha(buf, width, height, bit_depth, stride), None
    if color_type == 0:
        return _decode_gray(buf, width, height, bit_depth, stride, trns_gray), None
    raise ValueError(f"Unsupported PNG color_type={color_type}, bit_depth={bit_depth}")


def _parse_ihdr(chunk_data: bytes):
    if len(chunk_data) != 13:
        raise ValueError(f"Invalid IHDR length: {len(chunk_data)}")
    width, height, bit_depth, color_type, comp, flt, interlace = struct.unpack(">IIBBBBB", chunk_data)
    if width == 0 or height == 0:
        raise ValueError(f"Invalid PNG dimensions: {width}x{height}")
    if comp != 0 or flt != 0 or interlace not in (0, 1):
        raise ValueError(f"Unsupported PNG header flags: comp={comp}, flt={flt}, interlace={interlace}")
    if color_type not in _VALID_BIT_DEPTHS or bit_depth not in _VALID_BIT_DEPTHS[color_type]:
        raise ValueError(f"Invalid PNG color_type={color_type} / bit_depth={bit_depth}")
    return width, height, bit_depth, color_type, interlace


def _parse_png_chunks(data: bytes):
    if len(data) < 8 or data[:8] != PNG_SIGNATURE:
        raise ValueError("Not a valid PNG file (bad signature)")
    pos, data_len = 8, len(data)
    ihdr = plte_raw = trns_raw = None
    idat_parts = []
    seen_iend = False

    while pos + 12 <= data_len:
        chunk_len = struct.unpack_from(">I", data, pos)[0]
        chunk_type = data[pos + 4 : pos + 8]
        chunk_end = pos + 8 + chunk_len
        if chunk_end + 4 > data_len:
            raise ValueError(f"Truncated PNG chunk {chunk_type!r}")
        chunk_data = data[pos + 8 : chunk_end]
        pos = chunk_end + 4

        if chunk_type == b"IHDR":
            ihdr = _parse_ihdr(chunk_data)
        elif chunk_type == b"PLTE":
            plte_raw = chunk_data
        elif chunk_type == b"tRNS":
            trns_raw = chunk_data
        elif chunk_type == b"IDAT":
            idat_parts.append(chunk_data)
        elif chunk_type == b"IEND":
            seen_iend = True
            break

    if ihdr is None or not idat_parts or not seen_iend:
        raise ValueError("PNG missing required chunk (IHDR, IDAT, or IEND)")
    return ihdr, plte_raw, trns_raw, b"".join(idat_parts)


def _build_color_meta(color_type: int, plte_raw: Optional[bytes], trns_raw: Optional[bytes]):
    if color_type == 3:
        if not plte_raw or len(plte_raw) % 3 != 0:
            raise ValueError("Indexed PNG missing valid PLTE chunk")
        palette_rgba = [
            (
                plte_raw[i * 3], plte_raw[i * 3 + 1], plte_raw[i * 3 + 2],
                trns_raw[i] if (trns_raw is not None and i < len(trns_raw)) else 255,
            )
            for i in range(len(plte_raw) // 3)
        ]
        return palette_rgba, None, None
    if trns_raw is not None:
        if color_type == 0:
            if len(trns_raw) < 2:
                raise ValueError("Invalid grayscale tRNS chunk")
            return None, struct.unpack_from(">H", trns_raw, 0)[0], None
        if color_type == 2:
            if len(trns_raw) < 6:
                raise ValueError("Invalid RGB tRNS chunk")
            return None, None, struct.unpack_from(">HHH", trns_raw, 0)
    return None, None, None


def _decode_adam7(
    raw_view: memoryview, width: int, height: int, color_type: int, bit_depth: int,
    channels: int, bpp: int, palette_rgba: Optional[list], trns_gray: Optional[int],
    trns_rgb: Optional[tuple], keep_indices: bool,
):
    full_rgba = bytearray(width * height * 4)
    full_indices = bytearray(width * height) if keep_indices else None
    raw_pos = 0
    for x0, y0, dx, dy in _ADAM7_PASSES:
        if width <= x0 or height <= y0:
            continue
        pw, ph = (width - x0 + dx - 1) // dx, (height - y0 + dy - 1) // dy
        p_stride = (pw * channels * bit_depth + 7) // 8
        unfiltered, raw_pos = _unfilter_pass(raw_view, raw_pos, ph, bpp, p_stride)
        p_rgba, p_indices = _decode_scanlines_to_rgba(
            unfiltered, pw, ph, color_type, bit_depth, p_stride,
            palette_rgba, trns_gray, trns_rgb, keep_indices,
        )
        src = idx_src = 0
        for py in range(ph):
            row_base = (y0 + py * dy) * width
            for px in range(pw):
                dst_px = row_base + x0 + px * dx
                full_rgba[dst_px * 4 : dst_px * 4 + 4] = p_rgba[src : src + 4]
                src += 4
                if full_indices is not None and p_indices is not None:
                    full_indices[dst_px] = p_indices[idx_src]
                    idx_src += 1
    return bytes(full_rgba), (bytes(full_indices) if full_indices is not None else None)


def decode_png(data: bytes):
    """Decode PNG bytes into (width, height, rgba_bytes, indexed_info)."""
    (width, height, bit_depth, color_type, interlace), plte_raw, trns_raw, idat = _parse_png_chunks(data)
    palette_rgba, trns_gray, trns_rgb = _build_color_meta(color_type, plte_raw, trns_raw)
    keep_indices = color_type == 3 and palette_rgba is not None and len(palette_rgba) <= 16

    raw_view = memoryview(zlib.decompress(idat))
    channels = _COLOR_CHANNELS[color_type]
    bpp = max(1, (channels * bit_depth + 7) // 8)

    if interlace == 0:
        stride = (width * channels * bit_depth + 7) // 8
        unfiltered, _ = _unfilter_pass(raw_view, 0, height, bpp, stride)
        rgba_bytes, indices_bytes = _decode_scanlines_to_rgba(
            unfiltered, width, height, color_type, bit_depth, stride,
            palette_rgba, trns_gray, trns_rgb, keep_indices,
        )
    else:
        rgba_bytes, indices_bytes = _decode_adam7(
            raw_view, width, height, color_type, bit_depth, channels, bpp,
            palette_rgba, trns_gray, trns_rgb, keep_indices,
        )

    indexed_info = (
        {"palette": palette_rgba, "indices": indices_bytes, "bit_depth": bit_depth}
        if keep_indices
        else None
    )
    return width, height, rgba_bytes, indexed_info


def _rgba_to_fpixel(r: int, g: int, b: int, a: int):
    if a == 0:
        return (0.0, 0.0, 0.0, 0.0)
    fa = _ALPHA_LUT[a]
    return (_GAMMA_LUT[r] * fa, _GAMMA_LUT[g] * fa, _GAMMA_LUT[b] * fa, fa)


def _fpixel_to_rgba(fr: float, fg: float, fb: float, fa: float):
    if fa <= 0.0:
        return (0, 0, 0, 0)
    fa = min(fa, 1.0)
    a = int(round(fa * 255.0))
    if a <= 0:
        return (0, 0, 0, 0)
    inv_a = 1.0 / fa
    rgb = tuple(
        0 if c <= 0.0 else (255 if c >= 1.0 else int(round((c ** _INV_GAMMA) * 255.0)))
        for c in (fr * inv_a, fg * inv_a, fb * inv_a)
    )
    return (rgb[0], rgb[1], rgb[2], a)


def _color_diff(
    r1: float, g1: float, b1: float, a1: float,
    r2: float, g2: float, b2: float, a2: float,
) -> float:
    da = a2 - a1
    dr, dg, db = r1 - r2, g1 - g2, b1 - b2
    drw, dgw, dbw = dr + da, dg + da, db + da
    return max(dr * dr, drw * drw) + max(dg * dg, dgw * dgw) + max(db * db, dbw * dbw)


def _nearest_palette_idx(
    r: float, g: float, b: float, a: float, pr: list, pg: list, pb: list, pa: list
) -> int:
    """Return index of nearest palette entry under alpha-aware perceptual distance."""
    best_i = 0
    best_d = float("inf")
    for ci in range(len(pr)):
        da = pa[ci] - a
        dr, dg, db = r - pr[ci], g - pg[ci], b - pb[ci]
        drw, dgw, dbw = dr + da, dg + da, db + da
        er, erw = dr * dr, drw * drw
        eg, egw = dg * dg, dgw * dgw
        eb, ebw = db * db, dbw * dbw
        d = (erw if erw > er else er) + (egw if egw > eg else eg) + (ebw if ebw > eb else eb)
        if d < best_d:
            best_d = d
            best_i = ci
    return best_i


def _split_palette_channels(palette_f: list):
    return tuple([c[i] for c in palette_f] for i in range(4))


def _make_box(entries):
    w_sum = sr = sg = sb = sa = 0.0
    for fr, fg, fb, fa, w in entries:
        w_sum += w
        sr, sg, sb, sa = sr + fr * w, sg + fg * w, sb + fb * w, sa + fa * w
    inv_w = 1.0 / w_sum
    mr, mg, mb, ma = sr * inv_w, sg * inv_w, sb * inv_w, sa * inv_w
    total_err = sum(w * _color_diff(fr, fg, fb, fa, mr, mg, mb, ma) for fr, fg, fb, fa, w in entries)
    return [total_err, entries, (mr, mg, mb, ma), w_sum]


def _best_axis_split(entries, ch: int):
    ordered = sorted(entries, key=lambda e: e[ch])
    tot_w = tot_r = tot_g = tot_b = tot_a = tot_sq = 0.0
    for fr, fg, fb, fa, w in ordered:
        tot_w += w
        tot_r, tot_g, tot_b, tot_a = tot_r + fr * w, tot_g + fg * w, tot_b + fb * w, tot_a + fa * w
        tot_sq += (fr * fr + fg * fg + fb * fb + fa * fa) * w

    lw = lr = lg = lb = la = 0.0
    best_i, best_sse = -1, float("inf")
    for i in range(len(ordered) - 1):
        fr, fg, fb, fa, w = ordered[i]
        lw += w
        lr, lg, lb, la = lr + fr * w, lg + fg * w, lb + fb * w, la + fa * w
        if ordered[i][ch] == ordered[i + 1][ch]:
            continue
        rw = tot_w - lw
        if lw <= 0.0 or rw <= 0.0:
            continue
        rr, rg, rb, ra = tot_r - lr, tot_g - lg, tot_b - lb, tot_a - la
        sse = tot_sq - ((lr * lr + lg * lg + lb * lb + la * la) / lw + (rr * rr + rg * rg + rb * rb + ra * ra) / rw)
        if sse < best_sse:
            best_sse, best_i = sse, i + 1
    return best_sse, best_i, ordered


def _best_box_split(entries):
    if len(entries) < 2:
        return None
    best_sse, best_split = float("inf"), None
    for ch in range(4):
        sse, split_i, ordered = _best_axis_split(entries, ch)
        if split_i > 0 and sse < best_sse:
            best_sse, best_split = sse, (ordered[:split_i], ordered[split_i:])
    return best_split


def _mediancut(entries, target_colors: int):
    if not entries or target_colors <= 0:
        return []
    if len(entries) <= target_colors:
        return [(e[0], e[1], e[2], e[3]) for e in entries]
    boxes = [_make_box(entries)]
    while len(boxes) < target_colors:
        best_idx, best_err = -1, -1.0
        for idx, box in enumerate(boxes):
            if len(box[1]) >= 2 and box[0] > best_err:
                best_err, best_idx = box[0], idx
        if best_idx < 0 or best_err <= 0.0:
            break
        split = _best_box_split(boxes[best_idx][1])
        if split is None:
            boxes[best_idx][0] = 0.0
            continue
        boxes[best_idx] = _make_box(split[0])
        boxes.append(_make_box(split[1]))
    return [b[2] for b in boxes]


def _kmeans_refine(entries, centroids, pinned_transparent: bool, max_iters: int = 12):
    k = len(centroids)
    if k <= 1 or not entries:
        return centroids
    start_idx = 1 if pinned_transparent else 0
    cents, prev_assign = list(centroids), None

    for _ in range(max_iters):
        sum_w, sum_r, sum_g, sum_b, sum_a = ([0.0] * k for _ in range(5))
        assign = [0] * len(entries)
        cr, cg, cb, ca = _split_palette_channels(cents)
        for ei, (fr, fg, fb, fa, w) in enumerate(entries):
            best_c = _nearest_palette_idx(fr, fg, fb, fa, cr, cg, cb, ca)
            assign[ei] = best_c
            sum_w[best_c] += w
            sum_r[best_c] += fr * w
            sum_g[best_c] += fg * w
            sum_b[best_c] += fb * w
            sum_a[best_c] += fa * w
        if assign == prev_assign:
            break
        prev_assign = assign
        for ci in range(start_idx, k):
            if sum_w[ci] > 0.0:
                inv = 1.0 / sum_w[ci]
                cents[ci] = (sum_r[ci] * inv, sum_g[ci] * inv, sum_b[ci] * inv, sum_a[ci] * inv)
    return cents


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _is_tiny_err(r: float, g: float, b: float, a: float, eps: float = 1e-4) -> bool:
    return -eps < r < eps and -eps < g < eps and -eps < b < eps and -eps < a < eps


def _diffuse_err(cur: list, nxt: list, bx: int, step: int, err: float) -> None:
    cur[bx + step] += err * 0.4375
    nxt[bx - step] += err * 0.1875
    nxt[bx] += err * 0.3125
    nxt[bx + step] += err * 0.0625


def _remap_floyd_steinberg(
    width: int, height: int, pixels_u32: tuple, palette_f: list, exact_lut: dict, transparent_idx: int
) -> bytes:
    """Serpentine alpha-aware clamped Floyd-Steinberg dithering in f_pixel space."""
    pr, pg, pb, pa = _split_palette_channels(palette_f)
    f_cache = {}
    dither_level, max_err, row_len = 0.80, 0.12, width + 2
    cur = [[0.0] * row_len for _ in range(4)]
    nxt = [[0.0] * row_len for _ in range(4)]
    out = bytearray(width * height)

    for y in range(height):
        row_off = y * width
        xs, step = (range(width), 1) if (y & 1) == 0 else (range(width - 1, -1, -1), -1)
        cur_r, cur_g, cur_b, cur_a = cur
        nxt_r, nxt_g, nxt_b, nxt_a = nxt

        for x in xs:
            px_pos = row_off + x
            u = pixels_u32[px_pos]
            if u < 0x01000000:
                if transparent_idx >= 0:
                    out[px_pos] = transparent_idx
                    continue
                u = 0

            fp = f_cache.get(u)
            if fp is None:
                fp = _rgba_to_fpixel(u & 0xFF, (u >> 8) & 0xFF, (u >> 16) & 0xFF, u >> 24)
                f_cache[u] = fp
            sr, sg, sb, sa = fp

            bx = x + 1
            er_in, eg_in, eb_in, ea_in = cur_r[bx], cur_g[bx], cur_b[bx], cur_a[bx]
            if _is_tiny_err(er_in, eg_in, eb_in, ea_in):
                best = exact_lut[u]
                br, bg, bb, ba = palette_f[best]
                err_r, err_g, err_b, err_a = sr - br, sg - bg, sb - bb, sa - ba
            else:
                if sa >= 0.999:
                    ea_in *= 0.25
                ta = _clamp(sa + ea_in, 0.0, 1.0)
                tr, tg, tb = _clamp(sr + er_in, 0.0, ta), _clamp(sg + eg_in, 0.0, ta), _clamp(sb + eb_in, 0.0, ta)
                best = _nearest_palette_idx(tr, tg, tb, ta, pr, pg, pb, pa)
                err_r, err_g, err_b, err_a = tr - pr[best], tg - pg[best], tb - pb[best], ta - pa[best]

            out[px_pos] = best
            err_r, err_g, err_b, err_a = (
                err_r * dither_level, err_g * dither_level, err_b * dither_level, err_a * dither_level
            )
            if _is_tiny_err(err_r, err_g, err_b, err_a):
                continue

            _diffuse_err(cur_r, nxt_r, bx, step, _clamp(err_r, -max_err, max_err))
            _diffuse_err(cur_g, nxt_g, bx, step, _clamp(err_g, -max_err, max_err))
            _diffuse_err(cur_b, nxt_b, bx, step, _clamp(err_b, -max_err, max_err))
            _diffuse_err(cur_a, nxt_a, bx, step, _clamp(err_a, -max_err, max_err))

        cur, nxt = nxt, [[0.0] * row_len for _ in range(4)]
    return bytes(out)


def _quantize_lossless(pixels_u32: tuple, raw_counts: Counter, hist: dict, has_transparent: bool):
    palette, lut = ([((0, 0, 0, 0))], {0: 0}) if has_transparent else ([], {})
    for u, _ in sorted(hist.items(), key=lambda kv: (-kv[1], kv[0])):
        lut[u] = len(palette)
        palette.append((u & 0xFF, (u >> 8) & 0xFF, (u >> 16) & 0xFF, u >> 24))
    if has_transparent:
        for u in raw_counts:
            if u < 0x01000000:
                lut[u] = 0
    return palette, bytes(map(lut.__getitem__, pixels_u32))


def _build_palette(hist: dict, max_colors: int, has_transparent: bool) -> list:
    mc_entries, km_entries = [], []
    for u, cnt in hist.items():
        fr, fg, fb, fa = _rgba_to_fpixel(u & 0xFF, (u >> 8) & 0xFF, (u >> 16) & 0xFF, u >> 24)
        mc_entries.append((fr, fg, fb, fa, cnt ** 0.85))
        km_entries.append((fr, fg, fb, fa, float(cnt)))

    centroids = _mediancut(mc_entries, max_colors - (1 if has_transparent else 0))
    if has_transparent:
        centroids = [(0.0, 0.0, 0.0, 0.0)] + centroids
    centroids = _kmeans_refine(km_entries, centroids, pinned_transparent=has_transparent, max_iters=12)

    palette = [(0, 0, 0, 0)] if has_transparent else []
    seen = set(palette)
    for fr, fg, fb, fa in (centroids[1:] if has_transparent else centroids):
        rgba = _fpixel_to_rgba(fr, fg, fb, fa)
        if rgba not in seen:
            seen.add(rgba)
            palette.append(rgba)
    return palette or [(0, 0, 0, 0)]


def quantize_rgba(width: int, height: int, rgba_bytes: bytes, max_colors: int = 16, dither: bool = True):
    """Quantize 8-bit RGBA bytes to <= `max_colors` colors; returns (palette, indices)."""
    if max_colors < 1 or max_colors > 256:
        raise ValueError(f"max_colors must be in 1..256, got {max_colors}")
    n_pixels = width * height
    if len(rgba_bytes) != n_pixels * 4:
        raise ValueError(f"Expected {n_pixels * 4} RGBA bytes for {width}x{height}, got {len(rgba_bytes)}")

    pixels_u32 = struct.unpack(f"<{n_pixels}I", rgba_bytes)
    raw_counts = Counter(pixels_u32)
    hist = {u: cnt for u, cnt in raw_counts.items() if u >= 0x01000000}
    has_transparent = len(hist) < len(raw_counts)
    if len(hist) + int(has_transparent) <= max_colors:
        return _quantize_lossless(pixels_u32, raw_counts, hist, has_transparent)

    palette = _build_palette(hist, max_colors, has_transparent)
    palette_f = [_rgba_to_fpixel(r, g, b, a) for r, g, b, a in palette]
    pr, pg, pb, pa = _split_palette_channels(palette_f)
    transparent_idx = 0 if has_transparent else -1

    exact_lut = {}
    for u in raw_counts:
        if u < 0x01000000:
            exact_lut[u] = transparent_idx if transparent_idx >= 0 else 0
        else:
            fr, fg, fb, fa = _rgba_to_fpixel(u & 0xFF, (u >> 8) & 0xFF, (u >> 16) & 0xFF, u >> 24)
            exact_lut[u] = _nearest_palette_idx(fr, fg, fb, fa, pr, pg, pb, pa)

    if not dither or len(palette) <= 1:
        return palette, bytes(map(exact_lut.__getitem__, pixels_u32))
    indices = _remap_floyd_steinberg(width, height, pixels_u32, palette_f, exact_lut, transparent_idx)
    return palette, indices


def _pack_chunk_header(block_type: int, next_offs: int, child_offs: int) -> bytes:
    return struct.pack("<HHIII", block_type, 0, next_offs, child_offs, 0x10)


def _pack_image_header(
    fmt: int, width: int, height: int, bpp: int, total_size: int, plane_mask: int, level_type: int
) -> bytes:
    return struct.pack(
        "<12HIIII4HI", 0x30, 0, fmt, ORDER_NORMAL, width, height, bpp,
        16, 1, 2, 0, 0, 0x30, 0x40, total_size, plane_mask, level_type, 1, 3, 1, 0x40,
    ) + (b"\x00" * 12)


def gim_pitch_index4(width: int) -> int:
    """Return the 16-byte aligned row pitch in bytes for an index4 GIM image."""
    return (((width + 1) // 2) + 15) & ~15


def pack_gim_index4_normal(width: int, height: int, palette, indices: bytes) -> bytes:
    """Pack indexed pixels + palette into a Sony GimConv -bpp4 -N GIM file."""
    if width <= 0 or height <= 0:
        raise ValueError(f"Invalid dimensions: {width}x{height}")
    n_pal = len(palette)
    if n_pal < 1 or n_pal > 16:
        raise ValueError(f"INDEX4 palette must have 1..16 entries, got {n_pal}")
    if len(indices) != width * height:
        raise ValueError(f"Expected {width * height} indices, got {len(indices)}")

    pitch = gim_pitch_index4(width)
    pixel_buf = bytearray(pitch * height)
    half_w, is_odd = width // 2, (width & 1) != 0
    for y in range(height):
        src_off, dst_off = y * width, y * pitch
        for bx in range(half_w):
            p = src_off + (bx << 1)
            pixel_buf[dst_off + bx] = (indices[p] & 0x0F) | ((indices[p + 1] & 0x0F) << 4)
        if is_odd:
            pixel_buf[dst_off + half_w] = indices[src_off + width - 1] & 0x0F

    bd = 1 if n_pal <= 2 else (2 if n_pal <= 4 else 4)
    plane_mask = ((1 << bd) - 1) if bd < 4 else 0

    img_payload = _pack_image_header(FMT_INDEX4, width, height, 4, 0x40 + len(pixel_buf), plane_mask, 1) + bytes(pixel_buf)
    img_chunk = _pack_chunk_header(BLOCK_IMAGE, 0x10 + len(img_payload), 0x10 + len(img_payload)) + img_payload

    pal_buf = bytearray(64)
    for i, (r, g, b, a) in enumerate(palette):
        pal_buf[i * 4 : i * 4 + 4] = bytes((r & 0xFF, g & 0xFF, b & 0xFF, a & 0xFF))
    pal_payload = _pack_image_header(FMT_RGBA8888, 16, 1, 32, 0x80, 0, 2) + bytes(pal_buf)
    pal_chunk = _pack_chunk_header(BLOCK_PALETTE, 0x10 + len(pal_payload), 0x10 + len(pal_payload)) + pal_payload

    pic_children = img_chunk + pal_chunk
    pic_chunk = _pack_chunk_header(BLOCK_PICTURE, 0x10 + len(pic_children), 0x10) + pic_children
    root_chunk = _pack_chunk_header(BLOCK_ROOT, 0x10 + len(pic_chunk), 0x10) + pic_chunk
    return GIM_SIGNATURE + root_chunk


def _convert_png_bytes(png_bytes: bytes, max_colors: int = 16, dither: bool = True):
    width, height, rgba_bytes, indexed_info = decode_png(png_bytes)
    if indexed_info is not None and len(indexed_info["palette"]) <= max_colors:
        palette, indices, passthrough = indexed_info["palette"], indexed_info["indices"], True
    else:
        palette, indices = quantize_rgba(width, height, rgba_bytes, max_colors=max_colors, dither=dither)
        passthrough = False
    return pack_gim_index4_normal(width, height, palette, indices), width, height, len(palette), passthrough


def png_to_gim(png_bytes: bytes, max_colors: int = 16, dither: bool = True) -> bytes:
    """Convert raw PNG bytes directly into Sony PSP index4 normal GIM bytes."""
    return _convert_png_bytes(png_bytes, max_colors=max_colors, dither=dither)[0]


def convert_file(in_path: str, out_path: str, dither: bool = True) -> dict:
    """Convert a single PNG file on disk to a GIM file on disk."""
    with open(in_path, "rb") as f:
        gim_bytes, width, height, colors, passthrough = _convert_png_bytes(f.read(), dither=dither)
    parent = os.path.dirname(os.path.abspath(out_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(gim_bytes)
    return {
        "in_path": in_path, "out_path": out_path, "width": width, "height": height,
        "colors": colors, "gim_size": len(gim_bytes), "passthrough": passthrough,
    }


def convert_directory(in_dir: str, out_dir: Optional[str] = None, dither: bool = True, quiet: bool = False) -> list:
    """Recursively convert all *.png files under `in_dir` to *.GIM under `out_dir`."""
    in_root = os.path.abspath(in_dir)
    out_root = os.path.abspath(out_dir) if out_dir is not None else in_root
    png_files = []
    for root, dirs, files in os.walk(in_root):
        dirs.sort()
        png_files.extend(os.path.join(root, n) for n in sorted(files) if n.lower().endswith(".png"))

    results, t0 = [], time.monotonic()
    for src in png_files:
        rel = os.path.relpath(src, in_root)
        stem, _ = os.path.splitext(rel)
        info = convert_file(src, os.path.join(out_root, stem + ".GIM"), dither=dither)
        results.append(info)
        if not quiet:
            print(f"{rel} -> {stem}.GIM ({info['width']}x{info['height']}, {info['colors']} colors, {info['gim_size']} B)")
    if not quiet:
        print(f"Converted {len(results)} PNG(s) to GIM in {time.monotonic() - t0:.2f}s")
    return results


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Convert PNG texture(s) to Sony PSP index4 normal GIM (pure Python).")
    ap.add_argument("input", nargs="?", help="Input PNG file (single-file mode)")
    ap.add_argument("-o", "--output", help="Output GIM file (single-file mode)")
    ap.add_argument("--batch-dir", help="Recursively convert all *.png files in this directory")
    ap.add_argument("--out-dir", help="Output directory for --batch-dir (defaults to in-place)")
    ap.add_argument("--no-dither", action="store_true", help="Disable Floyd-Steinberg dithering")
    ap.add_argument("-q", "--quiet", action="store_true", help="Suppress progress output")
    args = ap.parse_args(argv)
    dither = not args.no_dither

    if args.batch_dir:
        if args.input or args.output:
            ap.error("Do not combine positional input/-o with --batch-dir")
        if not os.path.isdir(args.batch_dir):
            ap.error(f"Input directory does not exist: {args.batch_dir}")
        convert_directory(args.batch_dir, args.out_dir, dither=dither, quiet=args.quiet)
        return 0

    if not args.input:
        ap.error("Provide an input PNG file or --batch-dir")
    if not os.path.isfile(args.input):
        ap.error(f"Input file does not exist: {args.input}")

    out_path = args.output or (os.path.splitext(args.input)[0] + ".GIM")
    info = convert_file(args.input, out_path, dither=dither)
    if not args.quiet:
        print(f"{args.input} -> {out_path} ({info['width']}x{info['height']}, {info['colors']} colors, {info['gim_size']} B)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
