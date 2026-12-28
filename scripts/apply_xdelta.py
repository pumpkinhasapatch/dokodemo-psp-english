#!/usr/bin/env python3
"""Apply an xdelta3 / VCDIFF patch (RFC 3284) with plain Python, no xdelta3.exe needed.

The build uses this for the English IME patch (patches/ime/boot_ime_patch.xdelta). The bundled
tools/xdelta3/xdelta3.exe does not work on Windows 10 (it treats its own options as file names,
see jmacd/xdelta issue 225), and a 1 KB patch does not need a program of its own.

    python3 scripts/apply_xdelta.py SOURCE PATCH OUTPUT

Supports what xdelta3 writes by default: the standard code table, source and target windows, the
application header, and the Adler32 checksum of each window (checked: a wrong result is an error,
never a silently broken file). Not supported: secondary compression (-S) and custom code tables;
they are refused with a clear message. Python 3 standard library only.
"""
import os
import sys
import zlib

MAGIC = b"\xd6\xc3\xc4"


class PatchError(Exception):
    pass


def _varint(buf, pos):
    value = 0
    while True:
        if pos >= len(buf):
            raise PatchError("the patch file is cut off")
        c = buf[pos]
        pos += 1
        value = (value << 7) | (c & 0x7F)
        if not c & 0x80:
            return value, pos


def _code_table():
    """RFC 3284 section 5.6: (type1, size1, mode1, type2, size2, mode2) for each of the 256 codes."""
    t = [("RUN", 0, 0, None, 0, 0)]
    t += [("ADD", s, 0, None, 0, 0) for s in range(18)]
    for mode in range(9):
        t += [("COPY", s, mode, None, 0, 0) for s in [0] + list(range(4, 19))]
    for mode in range(6):
        for add in range(1, 5):
            for copy in range(4, 7):
                t.append(("ADD", add, 0, "COPY", copy, mode))
    for mode in range(6, 9):
        for add in range(1, 5):
            t.append(("ADD", add, 0, "COPY", 4, mode))
    for mode in range(9):
        t.append(("COPY", 4, mode, "ADD", 1, 0))
    assert len(t) == 256
    return t


CODE_TABLE = _code_table()


def apply_patch(source, patch, verify=True):
    """Return the patched bytes. `source` and `patch` are bytes."""
    if patch[:3] != MAGIC or len(patch) < 5:
        raise PatchError("this is not an xdelta3/VCDIFF patch")
    pos = 4
    indicator = patch[pos]
    pos += 1
    if indicator & 0x01:
        raise PatchError("the patch uses secondary compression, which this script does not support")
    if indicator & 0x02:
        raise PatchError("the patch uses a custom code table, which this script does not support")
    if indicator & 0x04:                      # application header (xdelta3 stores the file names here)
        n, pos = _varint(patch, pos)
        pos += n

    out = bytearray()
    while pos < len(patch):
        win = patch[pos]
        pos += 1
        seg_len = seg_pos = 0
        if win & 0x03:
            seg_len, pos = _varint(patch, pos)
            seg_pos, pos = _varint(patch, pos)
        delta_len, pos = _varint(patch, pos)
        end = pos + delta_len
        if end > len(patch):
            raise PatchError("the patch file is cut off")
        target_len, pos = _varint(patch, pos)
        if patch[pos]:
            raise PatchError("the patch compresses its data sections, which this script does not support")
        pos += 1
        add_len, pos = _varint(patch, pos)
        inst_len, pos = _varint(patch, pos)
        addr_len, pos = _varint(patch, pos)
        checksum = None
        if win & 0x04:
            checksum = int.from_bytes(patch[pos:pos + 4], "big")
            pos += 4
        add = patch[pos:pos + add_len]
        inst = patch[pos + add_len:pos + add_len + inst_len]
        addr = patch[pos + add_len + inst_len:pos + add_len + inst_len + addr_len]

        if win & 0x01:                         # the source segment is part of the original file
            if seg_pos + seg_len > len(source):
                raise PatchError(f"the original file is too small (it is {len(source)} bytes; the patch needs at least "
                                 f"{seg_pos + seg_len}). It is not the file this patch was made for")
            seg = bytes(source[seg_pos:seg_pos + seg_len])
        elif win & 0x02:                       # the source segment is part of what was already produced
            seg = bytes(out[seg_pos:seg_pos + seg_len])
        else:
            seg = b""

        target = bytearray()
        near = [0, 0, 0, 0]
        same = [0] * 768
        next_slot = 0
        ip = ap = dp = 0
        while ip < len(inst):
            first, second = CODE_TABLE[inst[ip]][:3], CODE_TABLE[inst[ip]][3:]
            ip += 1
            for kind, size, mode in (first, second):
                if kind is None:
                    continue
                if size == 0 and kind in ("ADD", "COPY", "RUN"):
                    size, ip = _varint(inst, ip)
                if kind == "RUN":
                    target += add[dp:dp + 1] * size
                    dp += 1
                elif kind == "ADD":
                    target += add[dp:dp + size]
                    dp += size
                else:
                    here = len(seg) + len(target)
                    if mode == 0:
                        a, ap = _varint(addr, ap)
                    elif mode == 1:
                        v, ap = _varint(addr, ap)
                        a = here - v
                    elif mode < 6:
                        v, ap = _varint(addr, ap)
                        a = near[mode - 2] + v
                    else:
                        a = same[(mode - 6) * 256 + addr[ap]]
                        ap += 1
                    near[next_slot] = a
                    next_slot = (next_slot + 1) % 4
                    same[a % 768] = a
                    if a < 0 or (size and a >= here):
                        raise PatchError("the patch has a bad copy address")
                    for i in range(size):          # byte by byte: a copy may read what it just wrote
                        x = a + i
                        target.append(seg[x] if x < len(seg) else target[x - len(seg)])
        if len(target) != target_len:
            raise PatchError(f"a patch window came out {len(target)} bytes instead of {target_len}")
        if verify and checksum is not None and zlib.adler32(bytes(target)) != checksum:
            raise PatchError("the checksum of the result does not match: the original file is not the one this patch was made for")
        out += target
        pos = end
    return bytes(out)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 3:
        print(__doc__)
        return 2
    src, pat, dst = argv
    try:
        with open(src, "rb") as f:
            source = f.read()
        with open(pat, "rb") as f:
            patch = f.read()
        result = apply_patch(source, patch)
    except (OSError, PatchError) as e:
        print(f"apply_xdelta: {e}", file=sys.stderr)
        return 1
    tmp = dst + ".part"          # source and output may be the same file
    with open(tmp, "wb") as f:
        f.write(result)
    os.replace(tmp, dst)
    return 0


if __name__ == "__main__":
    sys.exit(main())
