#!/usr/bin/env python3
"""Make a patches/pool/*.txt file from 'offset|English' lines for script messages (bubbles / prompts).

  python3 scripts/gen_msg_block.py ORIGINAL_NEKO.KSC translations.txt patches/pool/out.txt "header"

Checks that each offset really follows a 0x48 (bubble) or 0x8E (prompt) opcode and that the
[WORDn]/[VARn] codes match the Japanese.  Then run  python3 scripts/fix_msgs.py  to wrap the lines.
"""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ksc_pool

def dec(b):
    out, i = "", 0
    while i < len(b):
        c = b[i]
        if c == 0x16 and b[i+1:i+2] == b"\x14" and i + 4 < len(b) and b[i+4] == 0x16:
            out += "[WORD%d]" % b[i+2]; i += 5
        elif c == 0x14 and i + 2 < len(b) and b[i+2] == 0:
            out += "[VAR%d]" % b[i+1]; i += 3
        elif c == 0x0a: out += "[LR]"; i += 1
        elif c == 0x17 and i + 2 < len(b) and b[i+2] == 0:
            out += "[NYA]" if b[i+1] == 0x17 else "[KERO]"; i += 3
        elif 0x81 <= c <= 0x9f or 0xe0 <= c <= 0xfc:
            out += b[i:i+2].decode("shift_jis", "replace"); i += 2
        else: out += chr(c); i += 1
    return out

def main():
    ksc, tr, out, head = sys.argv[1:5]
    d = open(ksc, "rb").read()
    lines = [f"// {head}", "// Draft machine translation, unreviewed.", ""]
    n = 0
    for l in open(tr, encoding="utf-8").read().strip().split("\n"):
        o, e = l.split("|", 1); off = int(o, 16)
        if d[off-1] not in (0x48, 0x8e):
            print("NOT a message start, skipped:", o); continue
        sl = ksc_pool.slot_len(d, off)
        jp = dec(d[off:off+sl])
        code = lambda s: sorted(re.findall(r"\[(?:WORD|VAR)\d+\]", s))
        if code(jp) != code(e):
            print("CODES differ:", o, jp, "|", e)
        lines += [f"//{jp}", f"#FIXEDLENGTH({sl},0)", f"#JMP(${o})", e + "<END>", ""]; n += 1
    open(out, "w", encoding="utf-8", newline="").write("\r\n".join(lines))
    print(n, "entries written to", out)

if __name__ == "__main__":
    main()
