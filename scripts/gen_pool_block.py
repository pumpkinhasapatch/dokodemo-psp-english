#!/usr/bin/env python3
"""Make a patches/pool/*.txt file from 'offset|English' lines for string-table entries.

  python3 scripts/gen_pool_block.py NEKO.KSC translations.txt patches/pool/out.txt "header comment"
Entries already present in another patch file are skipped.
"""
import re, glob, sys
ksc, tr, out, head = sys.argv[1:5]
d = open(ksc, 'rb').read()
done = set()
for f in glob.glob('patches/*.txt') + glob.glob('patches/pool/*.txt'):
    if f != out:
        done |= {int(x, 16) for x in re.findall(r'#JMP\(\$([0-9A-Fa-f]+)\)', open(f, encoding='utf-8', errors='replace').read())}
lines = [f"// {head}", "// Draft machine translation, unreviewed.", ""]
n = 0
for l in open(tr, encoding='utf-8').read().strip().split('\n'):
    o, e = l.split('|', 1)
    off = int(o, 16)
    if off in done:
        print('skip (already patched)', o); continue
    e0 = d.find(b'\0', off)
    jp = d[off:e0].decode('shift_jis')
    lines += [f"//{jp}", f"#FIXEDLENGTH({e0 - off},0)", f"#JMP(${o})", e + "<END>", ""]
    n += 1
open(out, 'w', encoding='utf-8', newline='').write('\r\n'.join(lines))
print(n, 'entries written to', out)
