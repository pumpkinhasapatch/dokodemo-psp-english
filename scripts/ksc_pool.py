#!/usr/bin/env python3
"""
ksc_pool.py - lift the "English must fit the Japanese byte length" limit for
inline message text in .KSC files.   EXPERIMENTAL: see KSC_TEXT_POOL.md.

How it works
------------
Messages in a KSC file are inline in the script bytecode (`48 <text> 00`), so a
longer string would shift everything after it. Instead:

  * English text that is too long is appended to the END of the KSC file (the
    "pool"). Nothing before it moves, so no script address changes.
  * The old slot becomes   10 <3-byte pool position> 00 00 ...   (opcode 0x10 = the game's own
    JMP). Byte 0x00 is a one-byte no-op in the VM, so the padding is harmless.
  * In the pool the entry is   <48 or 8E> <text> 00 10 <3-byte position after the slot>
    so the game's normal message opcode shows the text and the script jumps back. This needs
    NO change to BOOT.BIN, so it works together with other BOOT.BIN patches (the IME).
  * Older method (apply --hooks): BOOT.BIN gets two tiny handlers (in padding at the end of
    .rodata, see patch-boot) for the two unused opcodes 0x4B/0x4C. Not used by the build any
    more because the English IME patch uses the same padding.

Commands
--------
  patch-boot BOOT.BIN [--out FILE]
        install the two handlers + jump table entries into a copy of BOOT.BIN
  apply KSC --out NEW.KSC --residual-dir DIR PATCH.txt [PATCH.txt ...]
        move over-long entries for this KSC into the pool. Entries that still fit
        are written to DIR/<patch>.txt so Atlas can apply them as before.

Entries that sit right after opcode 0x48 or 0x8E are pooled with the stub described
above. Entries in the string table (diary, items, words) are pooled differently: the
long text is appended to the file and the one 32-bit pointer to the old string in the
data section at the end of the file is changed (type 5, offset from the table start).
EXPERIMENTAL; confirmed in PPSSPP for one diary entry (see KSC_TEXT_POOL.md). Entries that are also reached by an
opcode 0x88/0x8A operand in the script are skipped.

Standard library only; `patch-boot` uses `keystone-engine` if installed
(pip install keystone-engine) to rebuild the handlers; a precompiled copy is built in.
"""
import argparse
import importlib.util
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# opcode used -> (opcode it behaves like, link address of handler, address of the tail to jump to)
HOOKS = {
    0x4B: (0x48, 0xE37F4, 0x6E7C0),
    0x4C: (0x8E, 0xE38F4, 0x7105C),
}
READER = 0x67B54          # BOOT.BIN string reader(ctx, stream)
JUMP_TABLE = 0xE01B8      # opcode jump table (link address); file offset = +0x80
TEXT_OFFSET = 0x80        # file offset = link address + 0x80
KSC_STREAM_BASE = 0x1C    # stream offsets are relative to file offset 0x1C
OP_JMP = 0x10             # script opcode: jump to the 3-byte absolute stream position that follows (BOOT.BIN handler 0x6BB78)
MSG_BUBBLE, MSG_PROMPT = 0x48, 0x8E


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- BOOT.BIN
def build_handler(cave, tail):
    from keystone import Ks, KS_ARCH_MIPS, KS_MODE_MIPS32, KS_MODE_LITTLE_ENDIAN
    ks = Ks(KS_ARCH_MIPS, KS_MODE_MIPS32 | KS_MODE_LITTLE_ENDIAN)

    def A(line):
        enc, _ = ks.asm(line, 0)
        if len(enc) != 4:
            raise ValueError(f"expected 4-byte MIPS instruction, got {len(enc)} bytes for: {line}")
        return int.from_bytes(bytes(enc), "little")

    def hi_lo(v):
        v &= 0xFFFFFFFF
        return v >> 16, v & 0xFFFF

    L0 = cave + 14 * 4  # address of "move $s1,$ra" - $ra after the bal
    h1, l1 = hi_lo(READER - L0)
    h2, l2 = hi_lo(tail - L0)
    BAL_PLUS8, JALR_T0, JR_T0, NOP = 0x04110001, 0x0100F809, 0x01000008, 0
    # Position-independent on purpose: BOOT.BIN is relocated when loaded, and we
    # add no relocation entries, so no absolute j/jal here.
    w = [
        A("lw $v0, 4($s2)"), A("lw $v1, 0($s2)"), A("addu $a0, $v1, $v0"),  # a0 = &operand
        A("lbu $a1, 0($a0)"), A("lbu $a2, 1($a0)"), A("lbu $a3, 2($a0)"),
        A("sll $a2, $a2, 8"), A("sll $a3, $a3, 16"),
        A("or $a1, $a1, $a2"), A("or $a1, $a1, $a3"),                     # a1 = pool offset
        A("addiu $s0, $v0, 3"),                                            # s0 = pc after operand
        A("sw $a1, 4($s2)"),                                               # pc = pool string
        BAL_PLUS8, NOP,
        A("move $s1, $ra"),                                                # s1 = runtime address of this slot
        A(f"lui $t0, {h1}"), A(f"ori $t0, $t0, {l1}"), A("addu $t0, $s1, $t0"),
        A("move $a0, $s3"), A("lw $a1, 0x10($s3)"),
        JALR_T0, NOP,                                                      # reader(ctx, stream)
        A("sw $s0, 4($s2)"),                                               # pc = after operand
        A(f"lui $t0, {h2}"), A(f"ori $t0, $t0, {l2}"), A("addu $t0, $s1, $t0"),
        JR_T0, NOP,                                                        # continue like the original opcode
    ]
    return b"".join(struct.pack("<I", x) for x in w)


# Output of build_handler(), so Windows users do not need keystone. Regenerate with
#   python3 -c "import ksc_pool as k; print({o: k.build_handler(c, t).hex() for o, (_, c, t) in k.HOOKS.items()})"
PRECOMPILED = {75: '0400428e0000438e2120620000008590010086900200879000320600003c07002528a6002528a70003005024040045ae01001104000000002588e003f8ff083c2843083521402802252060021000658e09f8000100000000040050aef8ff083c94af0835214028020800000100000000', 76: '0400428e0000438e2120620000008590010086900200879000320600003c07002528a6002528a70003005024040045ae01001104000000002588e003f8ff083c2842083521402802252060021000658e09f8000100000000040050aef8ff083c30d70835214028020800000100000000'}


def get_handler(opc):
    _like, cave, tail = HOOKS[opc]
    try:
        return build_handler(cave, tail)
    except ImportError:
        return bytes.fromhex(PRECOMPILED[opc])


def hook_patches():
    """[(file_offset, bytes, what)] for BOOT.BIN."""
    out = []
    for opc, (_like, cave, tail) in sorted(HOOKS.items()):
        code = get_handler(opc)
        if len(code) > 128:
            raise ValueError(f"handler for opcode 0x{opc:02X} is {len(code)} bytes (max 128)")
        out.append((cave + TEXT_OFFSET, code, f"handler for opcode 0x{opc:02X}"))
        out.append((JUMP_TABLE + 4 * opc + TEXT_OFFSET, struct.pack("<I", cave), f"jump table entry 0x{opc:02X}"))
    return out


def cmd_patch_boot(a):
    data = bytearray(open(a.boot, "rb").read())
    for off, new, what in hook_patches():
        old = bytes(data[off:off + len(new)])
        expect = b"\0" * len(new) if what.startswith("handler") else struct.pack("<I", 0x6B9B8)
        if old != expect:
            sys.exit(f"refusing: {what} at 0x{off:X} is not what the original BOOT.BIN has (wrong file, or already patched?)")
        data[off:off + len(new)] = new
        print(f"patched {what} at file offset 0x{off:X} ({len(new)} bytes)")
    out = a.out or a.boot
    open(out, "wb").write(data)
    print("wrote", out)


# ---------------------------------------------------------------- text encoding
def load_table(path):
    """text token -> bytes, from shiftjis.tbl"""
    tbl = {}
    with open(path, encoding="utf-8", errors="replace", newline="") as f:
        for line in f:
            line = line.rstrip("\r\n")
            if "=" not in line:
                continue
            hx, _, tok = line.partition("=")
            try:
                tbl[tok] = bytes.fromhex(hx)
            except ValueError:
                continue
    return tbl


def encode(text, tbl):
    import re
    out = bytearray()
    i = 0
    longest = max(len(k) for k in tbl)
    while i < len(text):
        m = re.match(r"<\$([0-9A-Fa-f]{2})>", text[i:])
        if m:
            out.append(int(m.group(1), 16))
            i += m.end()
            continue
        for n in range(min(longest, len(text) - i), 0, -1):
            tok = text[i:i + n]
            if tok in tbl:
                out += tbl[tok]
                i += n
                break
        else:
            raise ValueError(f"character {text[i]!r} is not in shiftjis.tbl")
    return bytes(out)


# ---------------------------------------------------------------- KSC rewrite
def slot_len(data, off):
    """Bytes of text at `off` up to (not including) its terminating 0x00, or None if
    the text contains a control code whose operand size is unknown."""
    i = off
    while i < len(data):
        b = data[i]
        if b == 0:
            return i - off
        if b in (0x14, 0x17):          # [VARn] = 14 n 00, [NYA]/[KERO] = 17 xx 00
            i += 3
        elif b in (0x15, 0x18, 0x19, 0x1A, 0x1B, 0x1C):
            return None
        elif 0x81 <= b <= 0x9F or 0xE0 <= b <= 0xFC:
            i += 2
        else:
            i += 1
    return None


def table_refs(data, data_start, rel):
    """Find everything that points at the string-table string `rel` bytes from the table start.

    Returns (data_words, stream_ops):
      data_words  file offsets of 4-byte aligned words 0x5<rel> in the data section at the end
                  of the file (type 5 = string pointer, offset from the start of the table)
      stream_ops  file offsets of opcode 0x88/0x8A followed by the 3-byte offset in the script
                  stream (these are not rewritten yet)"""
    want = struct.pack("<I", 0x50000000 | rel)
    words, i = [], data.find(want, data_start)
    while i != -1:
        if i % 4 == 0:
            words.append(i)
        i = data.find(want, i + 1)
    ops = [i for i in range(KSC_STREAM_BASE, data_start - 3)
           if data[i] in (0x88, 0x8A) and int.from_bytes(data[i + 1:i + 4], "little") == rel]
    return words, ops


def cmd_apply(a):
    cp = _load("check_patches")
    tbl = load_table(os.path.join(ROOT, "shiftjis.tbl"))
    data = bytearray(open(a.ksc, "rb").read())
    if data[:2] != b"KS":
        sys.exit("not a KSC file")
    data_start = KSC_STREAM_BASE + struct.unpack_from("<I", data, 0xC)[0]
    hooks = getattr(a, "hooks", False)
    # Jump mode (default): a message opcode may be pooled when it is one of these. In hook mode the
    # BOOT.BIN handlers are needed and each opcode has its own hook opcode.
    like2opc = {v[0]: k for k, v in HOOKS.items()} if hooks else {MSG_BUBBLE: None, MSG_PROMPT: None}
    pool, pool_at = bytearray(), {}
    jump_at = {}   # jump mode: (opcode, text, return position) -> pool offset
    base_len = len(data)
    orig = bytes(data)   # untouched copy: slots are measured here, so a later patch can override an earlier one
    os.makedirs(a.residual_dir, exist_ok=True)
    pooled = kept = skipped = in_table = repointed = written = 0
    moved_table = set()   # table entries an earlier patch repointed to the pool

    for pf in a.patches:
        residual = []
        for e in cp.parse(pf):
            off, n = e["offset"], e["length"]
            raw = encode(e["text"], tbl)
            keep = True
            if off is not None and n is not None and e["explicit"] and len(raw) > n:
                prev = orig[off - 1] if off >= 1 else None
                if off >= data_start:
                    rel = off - data_start
                    words, ops = table_refs(orig, data_start, rel)
                    where = f"{os.path.basename(pf)}:{e['line']} ${off:X}"
                    if orig[off - 1] != 0 or slot_len(orig, off) != n:
                        skipped += 1
                        print(f"skip  {where}: #FIXEDLENGTH {n} does not match the {slot_len(orig, off)} bytes in the file, or the entry is not at the start of a string")
                    elif not words and not ops:
                        skipped += 1
                        in_table += 1
                        print(f"skip  {where}: no pointer to this string was found")
                    elif ops and a.no_op_rewrite:
                        skipped += 1
                        in_table += 1
                        print(f"skip  {where}: referenced by opcode 0x88 and --no-op-rewrite is on")
                    elif any(orig[o] == 0x8A for o in ops):
                        skipped += 1
                        in_table += 1
                        print(f"skip  {where}: referenced by an opcode 0x8A operand in the script (type differs, not rewritten)")
                    else:
                        if raw not in pool_at:
                            pool_at[raw] = base_len + len(pool)
                            pool += raw + b"\0"
                        word = struct.pack("<I", 0x50000000 | (pool_at[raw] - data_start))
                        for w in words:
                            data[w:w + 4] = word
                        for o in ops:   # opcode 0x88 pushes the string by the same table offset (3 bytes)
                            data[o + 1:o + 4] = (pool_at[raw] - data_start).to_bytes(3, "little")
                        repointed += 1
                        moved_table.add(off)
                        keep = False
                elif prev in like2opc and slot_len(orig, off) != n:
                    skipped += 1
                    print(f"skip  {os.path.basename(pf)}:{e['line']} ${off:X}: #FIXEDLENGTH {n} does not match the {slot_len(orig, off)} bytes in the file")
                elif prev in like2opc and n >= 2:
                    # slot = opcode + n text bytes + terminator; the stub needs 4 bytes
                    if hooks:
                        if raw not in pool_at:
                            pool_at[raw] = base_len + len(pool)
                            pool += raw + b"\0"
                        stream_off = pool_at[raw] - KSC_STREAM_BASE
                        slot = bytes([like2opc[prev]]) + stream_off.to_bytes(3, "little")
                    else:
                        # JMP to the pool; there the same message opcode runs, then JMP back to just after this slot
                        back = off + n + 1 - KSC_STREAM_BASE
                        key = (prev, raw, back)
                        if key not in jump_at:
                            jump_at[key] = base_len + len(pool)
                            pool += bytes([prev]) + raw + b"\0" + bytes([OP_JMP]) + back.to_bytes(3, "little")
                        slot = bytes([OP_JMP]) + (jump_at[key] - KSC_STREAM_BASE).to_bytes(3, "little")
                    slot += b"\0" * (1 + n + 1 - len(slot))   # 0x00 = no-op in the VM
                    data[off - 1:off + n + 1] = slot
                    pooled += 1
                    keep = False
                else:
                    skipped += 1
                    print(f"skip  {os.path.basename(pf)}:{e['line']} ${off:X}: not after 0x48/0x8E (byte before = {prev}) ({len(raw)} > {n})")
            if keep:
                kept += 1
                residual.append(e)
                if a.inplace and off is not None and off < len(data):
                    real = slot_len(orig, off)
                    limit = min(x for x in (n, real) if x is not None) if (n is not None or real is not None) else None
                    where = f"{os.path.basename(pf)}:{e['line']} ${off:X}"
                    if limit is None:
                        print(f"skip  {where}: cannot tell how long the slot is (in-place)")
                    elif len(raw) > limit:
                        print(f"skip  {where}: {len(raw)} bytes do not fit the {limit}-byte slot (in-place)")
                    else:
                        if off >= 1 and data[off - 1] != orig[off - 1]:
                            data[off - 1] = orig[off - 1]   # an earlier patch pooled this entry: put the opcode back
                        if off in moved_table:   # an earlier patch repointed it: point back at the original place
                            words, ops = table_refs(orig, data_start, off - data_start)
                            for w in words:
                                data[w:w + 4] = orig[w:w + 4]
                            for o in ops:
                                data[o + 1:o + 4] = orig[o + 1:o + 4]
                            moved_table.discard(off)
                        data[off:off + limit + 1] = raw + b"\0" * (limit + 1 - len(raw))
                        written += 1
        out = os.path.join(a.residual_dir, os.path.basename(pf))
        with open(out, "w", encoding="utf-8", newline="") as f:
            f.write("\r\n".join([
                "//This file was generated by scripts/ksc_pool.py: entries that still fit in place.",
                f'#SETTARGETFILE("insert/{os.path.basename(a.ksc)}")',
                "#VAR(Table, TABLE)", '#ADDTBL("shiftjis.tbl", Table)', "#ACTIVETBL(Table)", ""]) + "\r\n")
            for e in residual:
                if e["offset"] is not None:
                    f.write(f"#JMP(${e['offset']:X})\r\n")
                if e["length"] is not None and e["explicit"]:
                    f.write(f"#FIXEDLENGTH({e['length']},0)\r\n")
                if e["original"]:
                    f.write("//" + e["original"].replace("\r", "").replace("\n", "") + "\r\n")
                f.write(e["text"] + "<END>\r\n\r\n")
    # Keep the growth a multiple of 16: the game's archives store every member on a
    # 16-byte boundary (all 731 BPM sizes in DATA.BP are), and bpar does no padding.
    pool += b"\0" * (-len(pool) % 16)
    open(a.out, "wb").write(bytes(data) + bytes(pool))
    if in_table:
        print(f"{in_table} over-long string-table entries (diary/items/words) were left alone")
    print(f"{pooled} message entries and {repointed} string-table entries moved to the pool "
          f"({len(pool)} bytes appended), {kept} still fit in place, {skipped} skipped")
    if a.inplace:
        print(f"{written} of the entries that fit were written into the file directly (--inplace)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("patch-boot")
    p.add_argument("boot")
    p.add_argument("--out")
    p.set_defaults(fn=cmd_patch_boot)
    p = sub.add_parser("apply")
    p.add_argument("ksc")
    p.add_argument("patches", nargs="+")
    p.add_argument("--out", required=True)
    p.add_argument("--residual-dir", required=True)
    p.add_argument("--no-op-rewrite", action="store_true",
                   help="do not move strings that the script pushes with opcode 0x88 (they stay as they are unless they fit)")
    p.add_argument("--hooks", action="store_true",
                   help="use the two BOOT.BIN handlers (opcodes 0x4B/0x4C, see patch-boot) instead of script jumps. "
                        "Conflicts with other BOOT.BIN patches that use the same padding (the English IME patch does)")
    p.add_argument("--inplace", action="store_true",
                   help="also write the entries that still fit directly into the output (for test builds "
                        "made without Atlas); the normal build leaves this to Atlas")
    p.set_defaults(fn=cmd_apply)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
