"""Apply the Atlas text scripts in patches/ without Atlas.exe.

Only the commands this project uses are supported: #JMP, #FIXEDLENGTH, and the four setup
lines at the top of every script, which are accepted and ignored (the caller says which
file to patch, and the table is always shiftjis.tbl). Anything else is an error.

Works like Atlas 1.12: the text between two commands is one block. With #FIXEDLENGTH the
block is cut off or padded to that length, and the length stays set until the next
#FIXEDLENGTH. <END> is only a 00 byte. Standard library only.
"""
import os
import re

import ksc_pool

IGNORED = ("#SETTARGETFILE", "#VAR", "#ADDTBL", "#ACTIVETBL")
JMP = re.compile(r"#JMP\(\s*\$([0-9A-Fa-f]+)\s*\)")
FIXED = re.compile(r"#FIXEDLENGTH\(\s*(\d+)\s*,\s*(\d+)\s*\)")


class AtlasError(Exception):
    pass


def apply_text(script, target, table, name="script"):
    """Write the text of `script` into the bytearray `target`.

    Returns a list of warnings about text that did not fit and was cut off."""
    warnings = []
    block, block_line = bytearray(), 0
    pos, length, pad = 0, None, 0

    def flush():
        nonlocal pos
        if not block:
            return
        out = bytes(block)
        if length is not None:
            # A missing 00 at the end is normal: the byte behind the text is already 00
            if len(out.rstrip(b"\0")) > length:
                warnings.append(f"{name}:{block_line}: text is {len(out.rstrip(bytes(1)))} bytes, cut off at {length}")
            out = out[:length] + bytes([pad]) * (length - len(out))
        if pos + len(out) > len(target):
            raise AtlasError(f"{name}:{block_line}: ${pos:X} is past the end of the file")
        target[pos:pos + len(out)] = out
        pos += len(out)
        block.clear()

    for number, line in enumerate(script.lstrip("\ufeff").split("\n"), 1):
        line = line.rstrip("\r")
        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue
        if stripped.startswith("#"):
            flush()
            if m := JMP.match(stripped):
                pos = int(m[1], 16)
            elif m := FIXED.match(stripped):
                length, pad = int(m[1]), int(m[2])
            elif not stripped.startswith(IGNORED):
                raise AtlasError(f"{name}:{number}: unsupported command {stripped}")
            continue
        if not block:
            block_line = number
        try:
            block += ksc_pool.encode(line, table)
        except ValueError as e:
            raise AtlasError(f"{name}:{number}: {e}") from None
    flush()
    return warnings


def apply_file(path, target, table):
    with open(path, encoding="utf-8", newline="") as f:
        return apply_text(f.read(), target, table, os.path.basename(path))
