#!/usr/bin/env python3
"""
ksc_decompile.py - turn a PSP .KSC script into readable, KS-style pseudo code.

Usage:
    python3 ksc_decompile.py NEKO.KSC [-o NEKO.ks.txt]
    python3 ksc_decompile.py NEKO.KSC --dialogue [-o NEKO.dialogue.txt]

What you get (default mode):
    * one `func f_xxxxxx { ... }` block per function, named by its code offset
    * stack code folded into expressions: `emotion(52);`, `l0 = (l1 + 1);`
    * dialogue as `say "text";` with the game's codes in brackets ([VAR1], [WORD2], [NYA], [TIC19])
    * jumps as `goto L_xxxxxx;` / `if (!cond) goto L_xxxxxx;` with labels where something jumps to
    * `switch` chains as `switch (value)` followed by `case ...:` lines in file order

--dialogue prints only the spoken lines, grouped by function, with the `emotion(n)` id the
game sets just before the line.

This is a readable listing, not a compiler. Control flow is NOT rebuilt into
if/else/while, the meaning of most opcodes and built-in call ids is unknown, and
anything the folder cannot explain is printed as `asm op_xx ...;` so no byte is
hidden. The game was not run to check any of this.

Names: l = local, b = bss, g = global, s = shared variable (index in decimal),
`result` = the return value of the previous call.
"""
import argparse, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ksc_dis as K

BIN = {'add': '+', 'sub': '-', 'mul': '*', 'div': '/', 'eq': '==', 'ne': '!=', 'lt': '<', 'le': '<=',
       'gt': '>', 'ge': '>=', 'and': '&&', 'or': '||', 'band': '&', 'bor': '|', 'bxor': '^',
       'shl': '<<', 'shr': '>>', 'mod_p': '%', 'mod_i': '%', 'div_i': '/', 'add_p': '+', 'sub_p': '-'}
UN = {'neg': '-%s', 'not': '!%s', 'bnot': '~%s', 'eqz': '(%s == 0)', 'nez': '(%s != 0)',
      'gtz': '(%s > 0)', 'gez': '(%s >= 0)', 'ltz': '(%s < 0)', 'lez': '(%s <= 0)',
      'is_nil': '(%s == nil)', 'is_not_nil': '(%s != nil)'}
VARS = {'push_local': 'l', 'push_local_ref': 'l', 'push_bss': 'b', 'push_bss_ref': 'b',
        'push_global': 'g', 'push_global_ref': 'g', 'push_shared': 's', 'push_shared_ref': 's',
        'push_bss2': 'b2_', 'push_bss2_ref': 'b2_'}
TYPES = ['NIL', 'BOOL', 'INT', 'TIME', 'COORD', 'STR', 'VARSTR', 'FUNC', 'THREAD', 'ARRAY', 'HASH', 'REFERENCE']


# Readable names for built-in calls. These are GUESSES from how the calls are used, not from the engine:
#   emotion  sys_22: called 7,383 times in NEKO, 90% right before a spoken line; its first argument is the
#            id that the notes call the "emotion" (probably an expression/animation). 2nd argument is nil or unknown.
#   choose   sys_21: takes a list of strings, follows a line, and its return value (`result`) is tested with `if`.
#   wait_key sys_23: no arguments, 92% of calls directly follow a spoken line (wait for the button?).
#   random   sys_11: `random(5)` is followed by a 5-way switch whose cases are alternate phrasings of one line.
#   wait     the `div` opcode with a single operand (30, 60, 15 or 1 in nearly every case), always between lines.
# Everything else stays sys_XX(...), where XX is the built-in id in hex.
BUILTINS = {0x22: 'emotion', 0x21: 'choose', 0x23: 'wait_key', 0x11: 'random'}


def quote(s):
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n') + '"'


def message(payload):
    """Inline message -> text with the bracket names used in shiftjis.tbl."""
    out, lit, i = [], bytearray(), 0
    def flush():
        if lit:
            out.append(K.decode_sj(bytes(lit))); lit.clear()
    while i < len(payload):
        c = payload[i]
        if c == 22 and payload[i + 1:i + 2] == b'\x14' and payload[i + 4:i + 5] == b'\x16' and i + 4 < len(payload):
            flush(); out.append('[WORD%d]' % (payload[i + 2] | payload[i + 3] << 8)); i += 5   # 16 14 nn 00 16
        elif c == 22 and payload[i + 1:i + 2] == b'\x17' and payload[i + 3:i + 5] == b'\x00\x16':
            v = payload[i + 2]   # 16 17 vv 00 16: an escape-23 code wrapped in the 16 ... 16 pair, like [WORDn]
            flush(); out.append('[WORD%s]' % {0x17: 'NYA', 0x1a: 'KERO'}.get(v, 'TIC%02X' % v)); i += 5
        elif c in K.MSG_U16 and i + 2 < len(payload) + 0:
            v = payload[i + 1] | payload[i + 2] << 8
            flush()
            if c == 20: out.append('[VAR%d]' % v)
            elif c == 23: out.append({0x17: '[NYA]', 0x1a: '[KERO]'}.get(v, '[TIC%02X]' % v))
            else: out.append('[ESC%d:%d]' % (c, v))
            i += 3
        elif c == 22:
            flush(); out.append('<16>'); i += 1
        elif c == 10:
            flush(); out.append('\n'); i += 1
        elif c == 4:
            flush(); out.append('<04>'); i += 1
        else:
            lit.append(c); i += 1
    flush()
    return ''.join(out)


def tagged(k, v):
    t, p = v >> 28, v & 0x0FFFFFFF
    if t == 2: return 'INT %d' % (p - (1 << 28) if p & (1 << 27) else p)
    if t == 5:
        e = k.data.find(b'\0', p); return 'STR ' + quote(K.decode_sj(k.data[p:e]))
    if t == 7: return 'FUNC f_%06x' % p
    return '%s %#x' % (TYPES[t] if t < len(TYPES) else '?', p)


def dstr(k, off):
    e = k.data.find(b'\0', off)
    return quote(K.decode_sj(k.data[off:e])) if e >= 0 else '"?"'


class Out:
    def __init__(self): self.lines = []
    def add(self, ind, s): self.lines.append('    ' * ind + s)


def decompile(k):
    items, bounds, errors = K.disassemble(k)
    if errors: raise SystemExit('cannot decompile: disassembly stopped: %s' % (errors[0],))
    labels = set()
    func_starts = {k.entry} | {v & 0xFFFFFFF for v in k.bss + k.shared + k.glob if v >> 28 == 7}
    for pc, kind, name, args in items:
        if kind == 'case' and args[1] is not None: labels.add(args[1])
        for a in (args if kind == 'op' else ()):
            if isinstance(a, tuple):
                if a[0] == 'C':
                    (func_starts if name in ('call', 'jsr', 'push_func', 'call_wh', 'frame_push') and name != 'frame_push'
                     else labels).add(a[1])
                elif a[0] == 'S' and a[2] is not None: labels.add(a[2])
    out = Out(); stack = []; result = [None]; in_func = [False]; ind = 1
    dialogue = []   # (func, face, text)
    cur = ['(top)']; face = [None]

    def pending():
        for e in stack: out.add(ind, 'push %s;' % e)
        stack.clear()

    def pop(n=1):
        r = []
        for _ in range(n):
            r.append(stack.pop() if stack else '<empty>')
        return r[::-1] if n > 1 else r[0]

    def start_func(pc, enter=None):
        nonlocal ind
        if in_func[0]: pending(); out.add(0, '}\n')
        out.add(0, 'func f_%06x {%s' % (pc, ('   // %s' % enter) if enter else ''))
        in_func[0] = True; cur[0] = 'f_%06x' % pc; face[0] = None; result[0] = None; ind = 1

    n_asm = 0
    for idx, (pc, kind, name, args) in enumerate(items):
        if kind == 'pad': continue
        if kind == 'case':
            val, dest = args
            pending()
            out.add(ind, ('case %s:' % tagged(k, val)) if dest is not None else 'default:   // chain end %#010x' % val)
            continue
        if name == 'enter' or (pc in func_starts and name != 'enter' and not (idx and items[idx - 1][2] == 'enter')):
            if name == 'enter' and idx and False: pass
            start_func(pc, 'enter %d locals' % args[0] if name == 'enter' else None)
            if name == 'enter': continue
        elif not in_func[0]:
            start_func(pc)
        if pc in labels:
            pending(); out.add(0, 'L_%06x:' % pc)
        a0 = args[0] if args else None
        if name in ('push_i8', 'push_i16', 'push_i24', 'push_i32'):
            stack.append('%d' % a0 if -10 <= a0 <= 99 else ('%#x' % a0 if a0 >= 0 else '-%#x' % -a0))
        elif name == 'push_nil': stack.append('nil')
        elif name == 'push_0': stack.append('0')
        elif name == 'push_false': stack.append('false')
        elif name == 'push_true': stack.append('true')
        elif name == 'push_str': stack.append(dstr(k, a0[1]))
        elif name == 'push_expstr': stack.append(quote(message(a0[1])))
        elif name == 'push_func': stack.append('&f_%06x' % a0[1])
        elif name == 'push_acc': stack.append('result')
        elif name in VARS:
            stack.append(('&' if name.endswith('_ref') else '') + '%s%d' % (VARS[name], a0))
        elif name == 'deref':
            stack.append(stack.pop().lstrip('&') if stack else '<empty>')
        elif name in ('deref_array', 'deref_array_ref') and len(stack) >= 2:
            i, arr = pop(), pop()
            stack.append(('&' if name.endswith('_ref') else '') + '%s[%s]' % (arr.lstrip('&'), i))
        elif name in BIN and len(stack) >= 2:
            b, a = pop(), pop(); stack.append('(%s %s %s)' % (a, BIN[name], b))
        elif name in BIN and stack:
            # only one operand on the stack, e.g. `push 30; div` (3,000+ times in NEKO): shown as a call
            out.add(ind, '%s(%s);' % ('wait' if name == 'div' else name, pop()))
        elif name in UN and stack:
            stack.append(UN[name] % pop())
        elif name == 'let' and len(stack) >= 2:
            v, t = pop(), pop(); out.add(ind, '%s = %s;' % (t.lstrip('&'), v))
        elif name == 'pop_acc':
            result[0] = pop() if stack else None
            nxt = items[idx + 1][2] if idx + 1 < len(items) else ''
            if nxt != 'ret': out.add(ind, 'result = %s;' % result[0]); result[0] = None
        elif name in ('ret', 'ret2'):
            pending()
            out.add(ind, 'return %s;' % result[0] if result[0] is not None else 'return;'); result[0] = None
        elif name == 'yield':
            fid, argc = args
            av = pop(argc) if argc > 1 else ([pop()] if argc == 1 else [])
            av = av if isinstance(av, list) else [av]
            if fid == 0x22 and av: face[0] = av[0]
            if fid == 0x22 and len(av) == 2 and av[1] == 'nil': av = av[:1]
            out.add(ind, '%s(%s);' % (BUILTINS.get(fid, 'sys_%02x' % fid), ', '.join(av)))
        elif name == 'call':
            argc, tgt = args
            av = pop(argc) if argc > 1 else ([pop()] if argc == 1 else [])
            av = av if isinstance(av, list) else [av]
            out.add(ind, 'f_%06x(%s);' % (tgt[1], ', '.join(av)))
        elif name == 'jsr':
            pending(); out.add(ind, 'gosub f_%06x;' % a0[1])
        elif name == 'jmp':
            pending(); out.add(ind, 'goto L_%06x;' % a0[1])
        elif name in ('jz', 'jnz'):
            c = pop(); out.add(ind, ('if (!%s) goto L_%06x;' if name == 'jz' else 'if (%s) goto L_%06x;') % (c, a0[1]))
        elif name in ('talk', 'talk73', 'talk74'):
            t = message(a0[1])
            kw = 'say' if name == 'talk' else name
            out.add(ind, '%s %s;' % (kw, quote(t)))
            dialogue.append((cur[0], face[0], t))
        elif name == 'switch':
            v = pop() if stack else 'result'
            val, dest = a0[1], a0[2]
            out.add(ind, 'switch (%s)' % v)
            out.add(ind, ('case %s:' % tagged(k, val)) if dest is not None else 'default:   // %#010x' % val)
        elif name == 'callgroup2':
            out.add(ind, 'callgroup2(%#x);' % a0)
        else:
            pending(); n_asm += 1
            ops = []
            for a in args:
                if isinstance(a, tuple):
                    if a[0] == 'C': ops.append('L_%06x' % a[1])
                    elif a[0] == 'D': ops.append('data+%#x' % a[1])
                    elif a[0] == 'M': ops.append(quote(message(a[1])))
                    elif a[0] == 'S': ops.append(tagged(k, a[1]))
                    else: ops.append(str(a))
                else: ops.append('%#x' % a if a >= 0 else '-%#x' % -a)
            out.add(ind, 'asm %s%s;' % (name, (' ' + ', '.join(ops)) if ops else ''))
    pending()
    if in_func[0]: out.add(0, '}')
    return out.lines, dialogue, n_asm


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('ksc'); ap.add_argument('-o', '--out'); ap.add_argument('--dialogue', action='store_true')
    a = ap.parse_args()
    k = K.Ksc(open(a.ksc, 'rb').read())
    lines, dialogue, n_asm = decompile(k)
    header = ['// Pseudo code generated by ksc_decompile.py from ' + os.path.basename(a.ksc),
              '// Names emotion/choose/wait_key/random/wait are guesses from usage; other built-ins stay sys_XX (XX = hex id).',
              '// result = return value of the previous call. Control flow is goto-style. See scripts/ksc_decompile.py.', '']
    lines = header + lines
    if a.dialogue:
        txt = []; last = None
        for fn, face, t in dialogue:
            if fn != last: txt.append('\n== %s' % fn); last = fn
            txt.append('[%s] %s' % (face if face is not None else '-', t.replace('\n', '\\n')))
        text = '// [n] = the emotion(n) value set before the line; [-] = none. \\n = line break.\n' + '\n'.join(txt) + '\n'
    else:
        text = '\n'.join(lines) + '\n'
    if a.out: open(a.out, 'w', encoding='utf-8').write(text)
    else: sys.stdout.write(text)
    print('%d lines, %d dialogue lines, %d instructions left as `asm`' % (len(lines), len(dialogue), n_asm), file=sys.stderr)


if __name__ == '__main__':
    main()
