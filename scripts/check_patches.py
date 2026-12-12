#!/usr/bin/env python3
"""
check_patches.py - lint the Atlas scripts in patches/ without needing the game.

For every  #JMP / #FIXEDLENGTH / text<END>  entry it reports:

  OVERFLOW   English is longer (in bytes) than #FIXEDLENGTH, so it gets cut off
             (OVERFLOW? = same, but the length was inherited from an earlier entry)
  OVERLAP    this entry's byte range runs into the next entry in the same file
  JAPANESE   Japanese characters are still in the text that will be inserted
  CODES      [WORDn] / [VARn] differ from the Japanese comment above the entry
  NYAKERO    [NYA]/[KERO] used in one but not the other (informational)
  WIDTH      a [LR]-separated line is wider than the text box (see --max-width)
  LENGTH?    #FIXEDLENGTH differs from the byte length of the Japanese comment
             (only checked when the comment looks like the full original string)

Usage:
    python3 scripts/check_patches.py                 # all of patches/*.txt
    python3 scripts/check_patches.py patches/toro_messages.txt --summary
    python3 scripts/check_patches.py --csv report.csv
    python3 scripts/check_patches.py --pool patches/pool/*.txt patches/pool_base*/*.txt   # files for pool_build.py

Byte counting follows shiftjis.tbl: [LR]=1, [NYA]/[KERO]=3, [WORDn]=5, [VARn]=3,
<$xx>=1, ASCII=1, every other character = 2 bytes (Shift-JIS).

Exit status is 1 if any OVERFLOW/OVERLAP/CODES problem is found, so it can be
used in CI. Standard library only.
"""
import argparse
import csv
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

TOKEN_RE = re.compile(
    r"\[LR\]|\[NYA\]|\[KERO\]|\[WORD\d+\]|\[VAR\d+\]|<\$[0-9A-Fa-f]{2}>|<END>"
)
CODE_RE = re.compile(r"\[(?:WORD|VAR)\d+\]")
NYAKERO_RE = re.compile(r"\[(?:NYA|KERO)\]")
JP_RE = re.compile(r"[぀-ヿ㐀-䶿一-鿿ｦ-ﾟ]")
SYMBOLS_OK = set("♥♪☆★…～")  # single glyphs that are legitimately in the table

TOKEN_BYTES = {"[LR]": 1, "[NYA]": 3, "[KERO]": 3}


def token_len(tok):
    if tok in TOKEN_BYTES:
        return TOKEN_BYTES[tok]
    if tok.startswith("[WORD"):
        return 5
    if tok.startswith("[VAR"):
        return 3
    if tok.startswith("<$"):
        return 1
    return 0  # <END>


def byte_len(s):
    """Length in bytes once inserted with shiftjis.tbl."""
    n, pos = 0, 0
    for m in TOKEN_RE.finditer(s):
        n += chars_len(s[pos:m.start()])
        n += token_len(m.group())
        pos = m.end()
    return n + chars_len(s[pos:])


def chars_len(s):
    return sum(1 if ord(c) < 0x80 else 2 for c in s)


def load_widths(path):
    w = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.rstrip("\r\n")
                if "=" in line:
                    ch, _, val = line.rpartition("=")
                    if val.strip().isdigit():
                        w[ch if ch else "="] = int(val)
    except OSError:
        pass
    return w


def line_width(line, widths):
    line = TOKEN_RE.sub("", line)
    return sum(widths.get(c, 10) for c in line)


def parse(path):
    """Yield dicts: offset, length, original, text, line."""
    entries = []
    cur_len = None
    cur_off = None
    explicit = False
    comments = []
    text = []
    start_line = None
    with open(path, encoding="utf-8", errors="replace", newline="") as f:
        lines = f.read().split("\n")
    for no, raw in enumerate(lines, 1):
        line = raw.rstrip("\r")
        s = line.strip()
        if not text:
            if s.startswith("//"):
                comments.append(line[2:])
                continue
            if s == "":
                comments = []   # a blank line ends a comment block (keeps file headers off the first entry)
                continue
            m = re.match(r"#JMP\(\$([0-9A-Fa-f]+)\s*\)", s)
            if m:
                cur_off = int(m.group(1), 16)
                start_line = no
                continue
            m = re.match(r"#FIXEDLENGTH\(\s*(\d+)", s)
            if m:
                cur_len = int(m.group(1))
                explicit = True
                continue
            if s.startswith("#"):
                continue
        text.append(line)
        if "<END>" in line:
            body = "".join(text)
            body = body[: body.index("<END>")]
            entries.append(
                dict(
                    file=os.path.basename(path),
                    line=start_line or no,
                    offset=cur_off,
                    length=cur_len,
                    explicit=explicit,
                    original="".join(c.rstrip("\r") for c in comments),
                    text=body,
                )
            )
            text, comments = [], []
            # Atlas FIXEDLENGTH is sticky, #JMP is not meaningfully reused
            cur_off = None
            explicit = False
    return entries


def check(entries, widths, max_width):
    problems = []

    def add(e, kind, msg):
        problems.append((kind, e, msg))

    ranged = []
    for e in entries:
        n = byte_len(e["text"])
        e["bytes"] = n
        if e["offset"] is None:
            add(e, "CONTINUES", "no #JMP: Atlas writes this right after the previous entry (not range-checked)")
            continue
        inh = "" if e["explicit"] else " (inherited from an earlier #FIXEDLENGTH, so may be wrong)"
        if e["length"] is not None and n > e["length"]:
            kind = "OVERFLOW" if e["explicit"] else "OVERFLOW?"
            add(e, kind, f"{n} bytes > {e['length']} allowed (+{n - e['length']}){inh}")
        if e["length"] is not None and e["explicit"]:
            ranged.append((e["offset"], e["offset"] + max(e["length"], n), e))

        stripped = TOKEN_RE.sub("", e["text"])
        jp = [c for c in stripped if JP_RE.match(c)]
        if jp:
            add(e, "JAPANESE", "".join(jp[:12]))

        orig = e["original"]
        if orig:
            a = sorted(CODE_RE.findall(orig))
            b = sorted(CODE_RE.findall(e["text"]))
            if a != b:
                add(e, "CODES", f"JP {a} vs EN {b}")
            na, nb = bool(NYAKERO_RE.search(orig)), bool(NYAKERO_RE.search(e["text"]))
            if na != nb:
                add(e, "NYAKERO", f"JP has={na} EN has={nb}")
            # the comment is "the original" only when it ends like a string
            if e["length"] is not None and not JP_RE.search(stripped) and "--" not in orig:
                ol = byte_len(orig.rstrip(" ")) if False else byte_len(orig)
                if ol != e["length"] and byte_len(orig.rstrip()) != e["length"]:
                    add(e, "LENGTH?", f"JP comment is {ol} bytes, FIXEDLENGTH {e['length']}")

        if widths:
            for part in e["text"].split("[LR]"):
                w = line_width(part, widths)
                if w > max_width:
                    add(e, "WIDTH", f"{w}px > {max_width}: {part.strip()[:40]}")
                    break

    ranged.sort(key=lambda t: t[0])
    for (a0, a1, ea), (b0, _b1, eb) in zip(ranged, ranged[1:]):
        if a1 > b0 and a0 != b0:
            add(ea, "OVERLAP", f"${a0:X}-${a1:X} runs into entry at ${b0:X} (line {eb['line']})")
        elif a0 == b0:
            add(ea, "OVERLAP", f"same offset ${a0:X} used twice (line {eb['line']})")
    return problems


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*")
    ap.add_argument("--summary", action="store_true", help="only print counts")
    ap.add_argument("--csv", help="write every problem to this CSV file")
    ap.add_argument("--max-width", type=int, default=124, help="text box width in px (default 124; measured in game)")
    ap.add_argument("--only", help="comma-separated problem kinds to show")
    ap.add_argument("--pool", action="store_true",
                    help="the files are meant for scripts/pool_build.py (patches/pool*/): over-long text is moved into a pool there, "
                         "so OVERFLOW and OVERLAP are expected and are not reported")
    args = ap.parse_args()

    files = args.files or sorted(glob.glob(os.path.join(ROOT, "patches", "*.txt")))
    widths = load_widths(os.path.join(ROOT, "scripts", "char_widths.txt"))
    only = set(args.only.split(",")) if args.only else None

    hard = 0
    rows = []
    for path in files:
        if os.path.basename(path) == "param.txt":
            continue
        entries = parse(path)
        probs = check(entries, widths, args.max_width)
        if args.pool:
            probs = [x for x in probs if x[0] not in ("OVERFLOW", "OVERFLOW?", "OVERLAP")]
        counts = {}
        for kind, e, msg in probs:
            counts[kind] = counts.get(kind, 0) + 1
            if kind in ("OVERFLOW", "OVERLAP", "CODES"):
                hard += 1
            rows.append((e["file"], e["line"], kind, e["offset"], e["length"], e["bytes"], msg, e["original"], e["text"]))
            if not args.summary and (only is None or kind in only):
                off = f"${e['offset']:X}" if e["offset"] is not None else "?"
                print(f"{e['file']}:{e['line']}: {kind} {off}: {msg}")
        tot = ", ".join(f"{k}={v}" for k, v in sorted(counts.items())) or "clean"
        print(f"== {os.path.basename(path)}: {len(entries)} entries; {tot}")

    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["file", "line", "kind", "offset", "fixedlength", "english_bytes", "detail", "japanese", "english"])
            for r in rows:
                r = list(r)
                r[3] = f"{r[3]:X}" if r[3] is not None else ""
                w.writerow(r)
    sys.exit(1 if hard else 0)


if __name__ == "__main__":
    main()
