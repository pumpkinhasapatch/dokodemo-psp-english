#!/usr/bin/env python3
"""
ksc_extract.py - dump all Shift-JIS text from a NEKO .KSC script to a spreadsheet.

Usage:
    python ksc_extract.py NEKO.KSC [-o out.xlsx] [--tbl shiftjis.tbl]

Columns:
    Location (hex)               file offset of the first byte of the string
    Length in bytes (integer)    bytes from that offset through the terminator
                                 (i.e. the space the string occupies in the file)
    Emotion (hex)                expression/animation ID found in the bytecode right
                                 before the text (see below); blank if none
    Japanese text                decoded text with placeholders such as [WORD1],
                                 [VAR0], [NYA], [LR]

Three more columns are added for translating (E-G):
    Translation                  type your translation here (placeholders typed the same way,
                                 e.g. [WORD1], [LR], [NYA])
    Translation bytes            live formula: size the translation will take in the file,
                                 using the byte sizes of the codes in the table
                                 (1 byte per ASCII char / half-width kana, 2 per other char,
                                 [WORDn]=5, [VARn]=3, [NYA]=3, [KERO]=3, [LR]=1 ...) + the terminator
    Fits?                        OK, or "TOO LONG (+N)" when Translation bytes > Length.
                                 Cells turn red when too long.

Placeholders are built in (they match the supplied table) and can be extended or
overridden with --tbl: any line of the form HEX=[NAME] whose bytes are not plain
text is used as a control code.

Notes / assumptions:
  * Text is null-terminated Shift-JIS (cp932) embedded in bytecode, so strings are
    located heuristically: a run of valid tokens that ends at a terminator and
    contains kana. A few bytecode fragments may slip through and a few very short
    strings may be missed.
  * Terminators: 00 (normal) and 04 00 (alternate; shown as <04> at end of text).
  * Unknown speech-tic codes 17 xx 00 are shown as [TICxx] (KAERU uses 18, 19, 1B).
  * 16 is not a code of its own: it is the opening/closing half of a pair that wraps another code
    (16 14 nn 00 16 = [WORDn], 16 17 17 00 16 = [WORDNYA]). Only an unpaired 16 (1 string in NEKO) is
    left as <16>.
  * Emotion: many strings are preceded by `80 NN 84 8B 22 02 48` (or ...02 8E);
    NN is reported as a 2-digit hex value. This is inferred from how NN correlates
    with the mood of the line, not confirmed against the engine. Strings without
    that exact lead-in (about half) get an empty cell.
  * 0x48 ('H') / 0x8E are print opcodes that precede text; they are not included, and
    the 2-byte operand before an 'H' (e.g. 89 51 48, which decodes as 渦H) is skipped too.
"""
import argparse, re, sys, collections

def build_codes(tbl_path=None):
    codes = {}
    for k in range(16):
        codes[bytes([0x16, 0x14, k, 0x00, 0x16])] = f'[WORD{k}]'
        codes[bytes([0x14, k, 0x00])] = f'[VAR{k}]'
    codes[b'\x17\x17\x00'] = '[NYA]'
    codes[b'\x16\x17\x17\x00\x16'] = '[WORDNYA]'   # [NYA] wrapped in the 16 ... 16 pair, like [WORDn] wraps [VARn]
    codes[b'\x17\x1a\x00'] = '[KERO]'
    codes[b'\x0a'] = '[LR]'
    codes[b'\x85\x40'] = '♥'   # heart
    codes[b'\x85\x43'] = '©'   # copyright
    if tbl_path:
        with open(tbl_path, encoding='utf-8') as f:
            for line in f:
                line = line.rstrip('\n')
                m = re.match(r'^([0-9A-Fa-f]+)=(.*)$', line)
                if not m or len(m.group(1)) % 2: continue
                raw, val = bytes.fromhex(m.group(1)), m.group(2)
                if val == '<END>': continue
                # only treat as a control code if it is a [BRACKETED] name
                if re.fullmatch(r'\[[^\]]+\]', val) or raw in (b'\x85\x40', b'\x85\x43'):
                    codes[raw] = val
    return sorted(codes.items(), key=lambda kv: -len(kv[0]))

CTRL_RE = re.compile(r'\[(?:VAR|WORD)\d+\]|\[WORDNYA\]|\[NYA\]|\[KERO\]|\[LR\]|\[TIC[0-9A-F]{2}\]|<16>')

def is_lead(x):
    return 0x81 <= x <= 0x9f or 0xe0 <= x <= 0xea

class Extractor:
    def __init__(self, data, codes):
        self.d, self.n, self.codes = data, len(data), codes

    def tok(self, i):
        d = self.d
        for raw, val in self.codes:
            if d.startswith(raw, i): return len(raw), val, 'c'
        b = d[i]
        # undocumented speech-tic codes 17 xx 00 (17 17 = [NYA], 17 1A = [KERO] are in the table);
        # unknown ones are shown as [TICxx]. Name them with --tbl, e.g. 171900=[NAME]
        if b == 0x17 and i + 2 < self.n and d[i + 2] == 0 and 0x10 <= d[i + 1] <= 0x2f:
            return 3, f'[TIC{d[i + 1]:02X}]', 'c'
        # lone 16 = style toggle that wraps other codes (16 14 nn 00 16 is [WORDn]); shown as <16>
        if b == 0x16: return 1, '<16>', 'c'
        if b == 0x5c: return 1, '¥', 'a'
        if 0x20 <= b <= 0x7e: return 1, chr(b), 'a'
        if 0xa1 <= b <= 0xdf: return 1, bytes([b]).decode('cp932'), 'k'
        if i + 1 < self.n and (0x81 <= b <= 0x84 or 0x87 <= b <= 0x9f or 0xe0 <= b <= 0xea):
            t = d[i + 1]
            if 0x40 <= t <= 0x7e or 0x80 <= t <= 0xfc:
                try: return 2, d[i:i + 2].decode('cp932'), 'j'
                except UnicodeDecodeError: pass
        return 0, None, None

    def run(self, i):
        """Parse tokens from i to a terminator. Returns (end, text, kinds) or None."""
        d, n, out, kinds, j = self.d, self.n, [], collections.Counter(), i
        while j < n:
            if d[j] == 0:
                return j + 1, ''.join(out), kinds
            if d[j] == 4 and j + 1 < n and d[j + 1] == 0:
                return j + 2, ''.join(out) + '<04>', kinds
            l, s, k = self.tok(j)
            if not l: return None
            out.append(s); kinds[k] += 1; j += l
        return None

    def emotion(self, start):
        """Hex expression ID from `80 NN 84 8B 22 02 <48|8E>` ending just before start."""
        d, p = self.d, start - 1
        if p >= 6 and d[p] in (0x48, 0x8e) and d[p - 3:p] == b'\x8b\x22\x02' \
                and d[p - 4] == 0x84 and d[p - 6] == 0x80:
            return f'{d[p - 5]:02X}'
        return ''

    @staticmethod
    def penalty(t):
        p = 0
        for ch in t:
            if '｡' <= ch <= 'ﾟ' or 'Ͱ' <= ch <= 'ӿ': p += 1; continue
            try: e = ch.encode('cp932')
            except UnicodeEncodeError: continue
            if len(e) == 2 and (e[0] >= 0x99 or (e[0] == 0x98 and e[1] >= 0x9f)): p += 1
        return p

    @classmethod
    def startpen(cls, t):
        """penalty() plus 1 when a non-ASCII first char is followed by an ASCII letter
        (a misread opcode byte swallowing the first byte of the real first character)."""
        p = cls.penalty(t)
        if len(t) > 1 and not t[0].isascii() and t[1].isascii() and t[1].isalpha(): p += 1
        return p

    @staticmethod
    def good(r):
        if not r: return False
        body = CTRL_RE.sub('', r[1])
        return bool(re.search(r'[぀-ヿ]', body)) and r[2]['j'] >= 2

    def extract(self):
        d, n, res, i = self.d, self.n, [], 0
        while i < n:
            b = d[i]
            # "p1 8E <text>" : skip the opcode bytes that precede some strings
            if d[i + 1:i + 4] == b'\x70\x31\x8e' and is_lead(b): i += 4; continue
            if d[i:i + 3] == b'\x70\x31\x8e': i += 3; continue
            # 8E is an opcode that often precedes text; prefer the cleaner parse
            if b == 0x8e and i >= 1:
                A = self.run(i)
                B = self.run(i + 1) if (is_lead(d[i + 1]) or d[i + 1] in (0x14, 0x16, 0x17)) else None
                if self.good(B) and (not self.good(A) or self.startpen(B[1]) < self.startpen(A[1])):
                    res.append((i + 1, B[0] - (i + 1), self.emotion(i + 1), B[1])); i = B[0]; continue
            # "<2 junk bytes> 48 <text>": a bytecode operand followed by the 'H' print opcode
            # would otherwise be read as a kanji + 'H' (e.g. 渦H). Text starts after the 48.
            if is_lead(b) and i + 3 < n and d[i + 2] == 0x48 and self.tok(i)[0] == 2:
                B = self.run(i + 3)
                if B and re.search(r'[\u3040-\u30ff]', CTRL_RE.sub('', B[1])):   # the 48 is a strong signal: 1 kana is enough
                    res.append((i + 3, B[0] - (i + 3), self.emotion(i + 3), B[1])); i = B[0]; continue
            if is_lead(b) or b in (0x14, 0x16, 0x17):
                r = self.run(i)
                if self.good(r):
                    end, s, _ = r
                    if re.search(r'[Ѐ-ӿ]', s): i += 1; continue
                    st = i   # leading digits belong to the text when preceded by a text opcode
                    while st >= 3 and 0x30 <= d[st - 1] <= 0x39: st -= 1
                    if st != i and d[st - 1] in (0x48, 0x44, 0x45, 0x55):
                        s = d[st:i].decode() + s
                    else:
                        st = i
                    res.append((st, end - st, self.emotion(st), s)); i = end; continue
            i += 1
        return sorted(res)

def code_sizes(codes):
    """Byte size of each placeholder family, taken from the table's codes."""
    size = {}
    for raw, val in codes:
        m = re.fullmatch(r'\[(WORD|VAR)(\d+)\]', val)
        if m: size.setdefault(m.group(1), len(raw))
        elif val in ('[NYA]', '[KERO]', '[LR]'): size[val] = len(raw)
    size.setdefault('WORD', 5); size.setdefault('VAR', 3); size.setdefault('WORDNYA', 5)
    size.setdefault('[NYA]', 3); size.setdefault('[KERO]', 3); size.setdefault('[LR]', 1)
    return size

PLACEHOLDER_RE = re.compile(r'\[(?:WORD|VAR)\d+\]|\[WORDNYA\]|\[NYA\]|\[KERO\]|\[LR\]|\[TIC[0-9A-Fa-f]{2}\]|<16>|<04>')

def translation_bytes(text, codes):
    """Reference implementation of the spreadsheet formula (used for testing)."""
    size = code_sizes(codes); total = 1            # terminator
    pos = 0
    for m in PLACEHOLDER_RE.finditer(text):
        total += sum(char_bytes(c) for c in text[pos:m.start()])
        t = m.group()
        if t == '[WORDNYA]': total += size['WORDNYA']
        elif t.startswith('[WORD'): total += size['WORD']
        elif t.startswith('[VAR'): total += size['VAR']
        elif t.startswith('[TIC'): total += 3
        elif t == '<16>': total += 1
        elif t == '<04>': total += 1               # 04 00 = 2 bytes; the plain terminator was counted above
        else: total += size[t]
        pos = m.end()
    total += sum(char_bytes(c) for c in text[pos:])
    return total

def char_bytes(c):
    o = ord(c)
    if o <= 0x7f or o == 0xa5 or 0xff61 <= o <= 0xff9f: return 1
    return 2

def length_formula(cell, size):
    """Excel/LibreOffice formula for the byte length of the translation in `cell`."""
    def cnt(sub):
        return f'(LEN({cell})-LEN(SUBSTITUTE({cell},"{sub}","")))/{len(sub)}'
    c = f'_xlfn.UNICODE(MID({cell},ROW(INDIRECT("1:"&LEN({cell}))),1))'
    wide = f'SUMPRODUCT(({c}>127)*({c}<>165)*(({c}<65377)+({c}>65439)))'
    w, v = size['WORD'], size['VAR']
    adj = [
        f'({w}-7)*(({cnt("[WORD")})-({cnt("[WORDNYA]")}))-(({cnt("[WORD1")})-({cnt("[WORD1]")}))',      # 1-digit: 7 chars, 2-digit: 8
        f'({size["WORDNYA"]}-9)*({cnt("[WORDNYA]")})',                          # [WORDNYA] is 9 chars
        f'({v}-6)*({cnt("[VAR")})-(({cnt("[VAR1")})-({cnt("[VAR1]")}))',          # 1-digit: 6 chars, 2-digit: 7
        f'({size["[NYA]"]}-5)*({cnt("[NYA]")})',
        f'({size["[KERO]"]}-6)*({cnt("[KERO]")})',
        f'({size["[LR]"]}-4)*({cnt("[LR]")})',
        f'(3-7)*({cnt("[TIC")})',
        f'(1-4)*({cnt("<16>")})',
        f'(1-4)*({cnt("<04>")})',
    ]
    return f'=IF({cell}="","",1+LEN({cell})+{wide}+' + '+'.join(adj) + ')'

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('ksc'); ap.add_argument('-o', '--out'); ap.add_argument('--tbl')
    a = ap.parse_args()
    data = open(a.ksc, 'rb').read()
    rows = Extractor(data, build_codes(a.tbl)).extract()
    out = a.out or re.sub(r'\.[^.]*$', '', a.ksc) + '_text.xlsx'
    header = ['Location (hex)', 'Length in bytes', 'Emotion (hex)', 'Japanese text (with placeholder variables)',
              'Translation (type here)', 'Translation bytes', 'Fits?']
    codes = build_codes(a.tbl); size = code_sizes(codes)
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, Alignment, PatternFill
        from openpyxl.formatting.rule import FormulaRule
    except ImportError:
        import csv
        out = re.sub(r'\.xlsx$', '', out) + '.csv'
        with open(out, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f); w.writerow(header)
            for o, l, e, s in rows: w.writerow([f'{o:06X}', l, e, s, '', '', ''])
        print(f'openpyxl not installed; wrote {len(rows)} rows to {out}'); return
    wb = Workbook(); ws = wb.active; ws.title = 'Text'
    ws.append(header)
    for c in ws[1]: c.font = Font(bold=True)
    for k, (o, l, e, s) in enumerate(rows):
        r = k + 2
        ws.append([f'{o:06X}', l, e, s, None,
                   length_formula(f'E{r}', size),
                   f'=IF(F{r}="","",IF(F{r}>B{r},"TOO LONG (+"&(F{r}-B{r})&")","OK"))'])
    ws.column_dimensions['A'].width = 16; ws.column_dimensions['B'].width = 16
    ws.column_dimensions['C'].width = 14; ws.column_dimensions['D'].width = 90
    for r in ws.iter_rows(min_row=2, min_col=3, max_col=3):
        r[0].alignment = Alignment(horizontal='center')
    for r in ws.iter_rows(min_row=2, min_col=4, max_col=4):
        r[0].alignment = Alignment(wrap_text=True, vertical='top')
        r[0].data_type = 's'   # never let text like "=..." be parsed as a formula
    ws.column_dimensions['E'].width = 70; ws.column_dimensions['F'].width = 12; ws.column_dimensions['G'].width = 16
    for r in ws.iter_rows(min_row=2, min_col=5, max_col=5):
        r[0].alignment = Alignment(wrap_text=True, vertical='top'); r[0].number_format = '@'
        r[0].fill = PatternFill('solid', fgColor='FFFBE6')          # input cells
    last = len(rows) + 1
    red = PatternFill('solid', bgColor='F8C9C9', fgColor='F8C9C9')
    ws.conditional_formatting.add(f'E2:G{last}', FormulaRule(formula=['LEFT($G2,3)="TOO"'], fill=red, font=Font(color='9C0006')))
    ws.freeze_panes = 'A2'; ws.auto_filter.ref = ws.dimensions
    wb.save(out)
    print(f'wrote {len(rows)} rows to {out}')

if __name__ == '__main__':
    main()
