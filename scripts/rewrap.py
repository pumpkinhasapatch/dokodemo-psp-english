#!/usr/bin/env python3
"""Re-wrap [LR]-separated English lines in patch files so every line fits the bubble.

Only entries that already contain [LR] and have a too-wide line are touched.
The byte length never grows (a break replaces a space); otherwise the entry is left alone.

  python3 scripts/rewrap.py [--max-width 124] patches/pool/toro_chat1.txt ...
"""
import argparse, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_patches as cp

WORD_PX = 30  # a [WORDn] has unknown width; assume this much

def width(s, widths):
    n = len(re.findall(r"\[WORD\d+\]", s))
    return cp.line_width(s, widths) + n * WORD_PX

def rewrap(body, widths, limit):
    segs = body.split("[LR]")
    if len(segs) < 2:
        return body
    if all(width(s, widths) <= limit for s in segs):
        return body
    trailing = segs[-1] == ""
    words = " ".join(s.strip() for s in segs if s.strip()).split(" ")
    lines, cur = [], ""
    for w in words:
        t = (cur + " " + w) if cur else w
        if cur and width(t, widths) > limit:
            lines.append(cur); cur = w
        else:
            cur = t
    lines.append(cur)
    return "[LR]".join(lines) + ("[LR]" if trailing else "")

def process(path, widths, limit):
    raw = open(path, encoding="utf-8", newline="").read()
    nl = "\r\n" if "\r\n" in raw else "\n"
    out, changed, kept = [], 0, 0
    for line in raw.split(nl):
        if line.endswith("<END>") and "[LR]" in line and not line.lstrip().startswith(("//", "#")):
            body = line[:-5]
            new = rewrap(body, widths, limit)
            if new != body:
                if cp.byte_len(new) <= cp.byte_len(body):
                    line = new + "<END>"; changed += 1
                else:
                    kept += 1
        out.append(line)
    open(path, "w", encoding="utf-8", newline="").write(nl.join(out))
    print(f"{path}: rewrapped {changed}, left {kept} (would grow)")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--max-width", type=int, default=124)
    a = ap.parse_args()
    widths = cp.load_widths(os.path.join(cp.ROOT, "scripts", "char_widths.txt"))
    for f in a.files:
        process(f, widths, a.max_width)
