#!/usr/bin/env python3
"""Make a patches/pool/*.txt file from 'offset|English' lines for string-table entries.

  python3 scripts/gen_pool_block.py NEKO.KSC translations.txt patches/pool/out.txt "header comment"
Entries already present in another patch file are skipped.
"""
import glob
import re
import sys


def main():
    ksc, tr, out, head = sys.argv[1:5]
    with open(ksc, "rb") as f:
        d = f.read()
    done = set()
    for path in glob.glob("patches/*.txt") + glob.glob("patches/pool/*.txt"):
        if path != out:
            with open(path, encoding="utf-8", errors="replace") as f:
                done |= {int(x, 16) for x in re.findall(r"#JMP\(\$([0-9A-Fa-f]+)\)", f.read())}
    lines = [f"// {head}", "// Draft machine translation, unreviewed.", ""]
    n = 0
    with open(tr, encoding="utf-8") as f:
        tr_lines = f.read().strip().split("\n")
    for line in tr_lines:
        if not line:
            continue
        o, e = line.split("|", 1)
        off = int(o, 16)
        if off in done:
            print("skip (already patched)", o)
            continue
        e0 = d.find(b"\0", off)
        jp = d[off:e0].decode("shift_jis")
        lines += [f"//{jp}", f"#FIXEDLENGTH({e0 - off},0)", f"#JMP(${o})", e + "<END>", ""]
        n += 1
    with open(out, "w", encoding="utf-8", newline="") as f:
        f.write("\r\n".join(lines))
    print(n, "entries written to", out)


if __name__ == "__main__":
    main()

