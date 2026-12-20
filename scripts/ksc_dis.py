#!/usr/bin/env python3
"""KSC disassembler (Python port of the b2ksc v2003 disassembler).

The PSP game's scripts use the 2003 layout: little-endian header, absolute 24-bit
jump targets and inline `talk` messages. The opcode table below comes from the
decompiled J2ME interpreter. Operand kinds:
  b/B 1 byte signed/unsigned   h/H 2 bytes   t 3 bytes signed   T data offset (3)
  J absolute code offset (3)   U unsigned 24-bit immediate   i 4 bytes     S switch head       M inline message
  R rand-deref

Usage: python3 ksc_dis.py NEKO.KSC [-o out.kasm] [--check]
"""
import argparse, struct, sys

OPS = {
    1: ('abort', ''), 2: ('trace_on', ''), 4: ('dump_sp', ''), 5: ('dump_vs', ''), 6: ('dump_hash', ''),
    7: ('check_sp', ''), 8: ('dump_trace', ''), 11: ('push_result', ''), 12: ('pop_result', ''),
    13: ('loop_inc', ''), 14: ('loop_dec', ''), 15: ('end', ''), 16: ('jmp', 'J'), 17: ('jz', 'J'),
    18: ('jnz', 'J'), 19: ('switch', 'S'), 20: ('array_index', ''), 21: ('foreach', 'J'),
    24: ('frame_push', 'J'), 25: ('op_19', ''), 26: ('frame_pop', ''), 27: ('frame_unwind', ''),
    28: ('frame_unwind_ret', ''), 32: ('call', 'BJ'), 33: ('jsr', 'J'), 34: ('call_ind', 'B'),
    35: ('jsr_ind', ''), 36: ('callgroup', ''), 37: ('callgroup2', ''), 40: ('fork', ''),
    41: ('fork_woa', ''), 44: ('call_wh', 'BHBJ'), 45: ('call_wh_woa', ''), 46: ('callsp_wh', ''),
    48: ('enter', 'B'), 49: ('ret', ''), 50: ('ret2', ''), 56: ('halt', ''), 58: ('mode58', ''),
    59: ('mode59', ''), 64: ('add', ''), 65: ('sub', ''), 67: ('mul', ''), 68: ('div', ''),
    72: ('talk', 'M'), 73: ('talk73', 'M'), 74: ('talk74', 'M'), 78: ('tv_dim', 'HH'),
    79: ('op_4f', ''), 80: ('op_50', ''), 81: ('let', ''), 82: ('inc', ''), 83: ('inc2', ''),
    84: ('dec', ''), 85: ('dec2', ''), 86: ('let_array', ''), 87: ('let_array2', ''),
    112: ('pop_acc', ''), 113: ('op_71', ''), 114: ('op_72', ''), 115: ('op_73', ''), 117: ('op_75', ''),
    120: ('swap', ''), 128: ('push_i8', 'b'), 129: ('push_i16', 'h'), 130: ('push_i24', 't'),
    131: ('push_i32', 'i'), 132: ('push_nil', ''), 133: ('push_0', ''), 134: ('push_false', ''),
    135: ('push_true', ''), 136: ('push_str', 'T'), 137: ('push_acc', ''), 138: ('push_func', 'J'),
    139: ('yield', 'BB'), 140: ('push_tid', ''), 141: ('push_argc', ''), 142: ('push_expstr', 'M'),
    143: ('push_newhash', ''), 144: ('push_local', 'H'), 145: ('push_local_ref', 'H'),
    146: ('push_bss', 'H'), 147: ('push_bss_ref', 'H'), 148: ('push_global', 'H'),
    149: ('push_global_ref', 'H'), 150: ('push_bss2', 'H'), 151: ('push_bss2_ref', 'H'),
    152: ('push_shared', 'H'), 153: ('push_shared_ref', 'H'), 154: ('push_fc', ''), 160: ('ext', 'B'),
    176: ('neg', ''), 177: ('not', ''), 178: ('is_nil', ''), 179: ('is_not_nil', ''), 180: ('bnot', ''),
    184: ('eqz', ''), 185: ('nez', ''), 186: ('gtz', ''), 187: ('gez', ''), 188: ('ltz', ''),
    189: ('lez', ''), 192: ('eq', ''), 193: ('ne', ''), 194: ('lt', ''), 195: ('le', ''),
    196: ('gt', ''), 197: ('ge', ''), 200: ('and', ''), 201: ('or', ''), 208: ('mod_p', ''),
    209: ('div_i', ''), 210: ('mod_i', ''), 212: ('band', ''), 213: ('bor', ''), 214: ('bxor', ''),
    215: ('bornot', ''), 224: ('add_p', ''), 225: ('sub_p', ''), 226: ('shr', ''), 227: ('shl', ''),
    240: ('deref', ''), 244: ('deref_array', ''), 245: ('deref_array_ref', ''), 246: ('deref_rand', 'R'),
    247: ('deref_rand_ref', 'R'), 252: ('hash', ''), 253: ('hash_ref', ''),
}
for _i in range(0x5a, 0x6e):
    OPS[_i] = (f'ref_let_{_i:02x}', '')

# Differences found in the PSP scripts. Operand widths were solved by trying each width until
# every code segment decoded with all jumps landing on instruction boundaries and every
# function pointer in the variable tables landing on an instruction. 0x25 and 0x71 take
# operands here (the PS3 table also gives 0x71 a 16-bit operand). The names of the new
# opcodes are placeholders: what they do is unknown.
OPS.update({
    0x03: ('op_03', ''),
    0x25: ('callgroup2', 'U'),   # 24-bit id; not a code or data address (checked on both files)
    0x71: ('op_71', 'H'),
    0x7d: ('op_7d', ''),
    0xd8: ('op_d8', 'H'),   # only ROBO.KSC (code offset 0x66fc0 onward); width solved the same way
})

MSG_U16 = (20, 21, 23, 24, 25, 26, 27, 28)   # message escapes that carry a u16 operand
MSG_BARE = 22


CUSTOM_GLYPHS = {b'\x85\x40': '\u2665', b'\x85\x43': '\u00a9'}   # the game's own heart and copyright glyphs (see shiftjis.tbl)


def decode_sj(buf):
    """cp932 decode that keeps the game's custom two-byte glyphs (85 40 = heart, 85 43 = copyright)."""
    out = []; i = 0
    while i < len(buf):
        c = buf[i]
        if (0x81 <= c <= 0x9F or 0xE0 <= c <= 0xFC) and i + 1 < len(buf):
            pair = bytes(buf[i:i + 2])
            out.append(CUSTOM_GLYPHS.get(pair) or pair.decode('cp932', 'replace')); i += 2
        else:
            out.append(bytes(buf[i:i + 1]).decode('cp932', 'replace')); i += 1
    return ''.join(out)


class Ksc:
    def __init__(self, b):
        if b[:3] != b'KSC':
            raise ValueError('not a KSC file')
        (self.version, self.entry, code_n, data_n, self.temp, bss, glob, shared) = struct.unpack_from('<IIIIHHHH', b, 4)
        pos = 28
        self.code = b[pos:pos + code_n]; pos += code_n
        self.data = b[pos:pos + data_n]; pos += data_n
        rd = lambda n: [struct.unpack_from('<I', b, pos + 4 * i)[0] for i in range(n)]
        self.bss = rd(bss); pos += 4 * bss
        self.shared = rd(shared); pos += 4 * shared
        self.glob = rd(glob); pos += 4 * glob
        self.rest = b[pos:]          # anything after the three tables (should be empty)


def disassemble(k):
    """Linear sweep. Returns (items, bounds, errors). items: (pc, kind, name, operands)."""
    code = k.code; n = len(code); pc = 0
    items = []; bounds = set(); pending = set(); errors = []

    def u8():
        nonlocal pc
        v = code[pc]; pc += 1; return v
    def u16():
        nonlocal pc
        v = code[pc] | code[pc + 1] << 8; pc += 2; return v
    def u24():
        nonlocal pc
        v = code[pc] | code[pc + 1] << 8 | code[pc + 2] << 16; pc += 3; return v

    while pc < n:
        start = pc
        try:
            if start in pending:
                pending.discard(start)
                val = struct.unpack_from('<I', code, pc)[0]; pc += 4
                dest = None
                if val >> 28:
                    dest = u24(); pending.add(dest)
                bounds.add(start); items.append((start, 'case', 'case', (val, dest))); continue
            op = u8()
            if op not in OPS:
                if op == 0 and not any(code[start:]):
                    bounds.add(start); items.append((start, 'pad', 'pad', (n - start,))); break
                errors.append((start, f'unknown opcode {op:#04x}')); break
            name, kinds = OPS[op]
            args = []
            for c in kinds:
                if c == 'b': v = u8(); args.append(v - 256 if v > 127 else v)
                elif c == 'B': args.append(u8())
                elif c == 'h': v = u16(); args.append(v - 65536 if v > 32767 else v)
                elif c == 'H': args.append(u16())
                elif c == 't': v = u24(); args.append(v - (1 << 24) if v & 0x800000 else v)
                elif c in 'TJ': args.append(('D' if c == 'T' else 'C', u24()))
                elif c == 'U': args.append(u24())
                elif c == 'i': args.append(struct.unpack('<i', bytes(code[pc:pc + 4]))[0]); pc += 4
                elif c == 'S':
                    val = struct.unpack_from('<I', code, pc)[0]; pc += 4
                    dest = None
                    if val >> 28:
                        dest = u24(); pending.add(dest)
                    args.append(('S', val, dest))
                elif c == 'R':
                    scope = u8(); args.append(('R', scope, u16() if scope else None))
                elif c == 'M':
                    ms = pc
                    while True:
                        ch = u8()
                        if ch == 0: break
                        if ch in MSG_U16: pc += 2
                    args.append(('M', bytes(code[ms:pc - 1])))
            bounds.add(start); items.append((start, 'op', name, tuple(args)))
        except IndexError:
            errors.append((start, 'ran off the end of the code')); break
    return items, bounds, errors


def validate(k, items, bounds):
    problems = []
    for pc, kind, name, args in items:
        if kind == 'case' and args[1] is not None and args[1] not in bounds:
            problems.append((pc, f'case target {args[1]:#x} is not an instruction boundary'))
        for a in args if kind == 'op' else ():
            if isinstance(a, tuple):
                if a[0] == 'C' and a[1] not in bounds:
                    problems.append((pc, f'{name} target {a[1]:#x} is not an instruction boundary'))
                elif a[0] == 'D' and a[1] >= len(k.data):
                    problems.append((pc, f'{name} data offset {a[1]:#x} beyond the data segment'))
                elif a[0] == 'S' and a[2] is not None and a[2] not in bounds:
                    problems.append((pc, f'switch target {a[2]:#x} is not an instruction boundary'))
    if k.entry not in bounds:
        problems.append((k.entry, 'entry point is not an instruction boundary'))
    return problems


def msg_text(payload):
    out = []; lit = bytearray(); i = 0
    def flush():
        if lit:
            out.append(decode_sj(bytes(lit)).replace('\n', '\\n')); lit.clear()
    while i < len(payload):
        c = payload[i]
        if c in MSG_U16 and i + 2 < len(payload) + 0:
            flush(); out.append('{%d:%d}' % (c, payload[i + 1] | payload[i + 2] << 8)); i += 3
        elif c == MSG_BARE:
            flush(); out.append('{22}'); i += 1
        else:
            lit.append(c); i += 1
    flush()
    return ''.join(out)


def render(k, items):
    lines = []
    for pc, kind, name, args in items:
        if kind == 'case':
            lines.append(f'{pc:06x}:   .case {args[0]:#010x}' + (f' -> {args[1]:06x}' if args[1] is not None else ' (end)'))
            continue
        if kind == 'pad':
            lines.append(f'{pc:06x}:   .pad {args[0]:#x}'); continue
        parts = []; note = ''
        for a in args:
            if isinstance(a, tuple):
                if a[0] == 'C': parts.append(f'L{a[1]:06x}')
                elif a[0] == 'D':
                    parts.append(f'data+{a[1]:#x}')
                    end = k.data.find(b'\0', a[1]); note = decode_sj(k.data[a[1]:end]) if end >= 0 else ''
                elif a[0] == 'S': parts.append(f'{a[1]:#010x}' + (f' -> L{a[2]:06x}' if a[2] is not None else ' default'))
                elif a[0] == 'R': parts.append(f'{a[1]:#x}' + (f',{a[2]:#x}' if a[2] is not None else ''))
                elif a[0] == 'M': parts.append('m"%s"' % a[1].hex()); note = msg_text(a[1])
            else:
                parts.append(f'{a:#x}' if a >= 0 else f'-{-a:#x}')
        lines.append(f'{pc:06x}:   {name} ' + ', '.join(parts) + (f'   ; {note}' if note else ''))
    return '\n'.join(lines) + '\n'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('ksc'); ap.add_argument('-o', '--output'); ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    k = Ksc(open(a.ksc, 'rb').read())
    items, bounds, errors = disassemble(k)
    problems = validate(k, items, bounds)
    print(f'version {k.version:#010x} entry {k.entry:#x} code {len(k.code):#x} data {len(k.data):#x} '
          f'vars bss={len(k.bss)} shared={len(k.shared)} global={len(k.glob)} leftover={len(k.rest)}')
    print(f'{len(items)} items decoded; decode errors: {errors[:3]}; validation problems: {len(problems)}')
    for p in problems[:10]:
        print('  ', hex(p[0]), p[1])
    if a.output:
        open(a.output, 'w', encoding='utf-8').write(render(k, items))
    return 1 if errors or problems else 0


if __name__ == '__main__':
    sys.exit(main())
