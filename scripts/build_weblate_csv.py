#!/usr/bin/env python3
"""
Build the Weblate CSV files from the spreadsheets made by ksc_extract.py.

    python scripts/build_weblate_csv.py NEKO_text.xlsx  neko  NEKO.KSC
    python scripts/build_weblate_csv.py KAERU_text.xlsx kaeru KAERU.KSC   (same for USAGI, ROBO, INU)

Writes (relative to the repo root):
  translation/exports/<name>_text.csv   plain export of the spreadsheet (Excel-friendly, UTF-8 BOM)
  translation/<name>/en.csv             Weblate "CSV file" (header-defined) - English, targets empty
  translation/templates/<name>.csv      same, used by Weblate as the template for NEW languages

Weblate CSV columns used:
  location            "<file>:<hex offset>"
  source              Japanese text with placeholders ([WORD1], [LR], [NYA] ...)
  target              translation (empty = untranslated)
  context             hex offset - makes every string unique (many Japanese lines repeat)
  developer_comments  shown to translators: byte limit + emotion value
"""
import csv, sys, pathlib
from openpyxl import load_workbook

FIELDS = ['location', 'source', 'target', 'ID', 'fuzzy', 'context', 'translator_comments', 'developer_comments']

def main(xlsx, name, ksc, root='.'):
    root = pathlib.Path(root)
    rows = list(load_workbook(xlsx, read_only=True).active.iter_rows(min_row=2, max_col=4, values_only=True))
    # 1) plain export of the spreadsheet (translation columns are formulas, so only the data columns)
    p = root / 'translation' / 'exports' / f'{name}_text.csv'
    with open(p, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f); w.writerow(['Location (hex)', 'Length in bytes', 'Emotion (hex)', 'Japanese text (with placeholder variables)'])
        for loc, ln, emo, ja in rows: w.writerow([loc, ln, emo or '', ja])
    # 2) Weblate files (UTF-8, no BOM, LF line endings)
    for dest in (root / 'translation' / name / 'en.csv', root / 'translation' / 'templates' / f'{name}.csv'):
        with open(dest, 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, FIELDS, lineterminator='\n'); w.writeheader()
            for loc, ln, emo, ja in rows:
                ja = ja.replace('<16>[NYA]<16>', '[WORDNYA]')
                note = f'Byte limit: {ln} (including the terminator).'
                if ja.endswith('<04>'):   # 04 00 is a terminator variant, not text
                    ja = ja[:-4]; note += ' Ends with the 04 00 terminator variant (added automatically; do not type it).'
                if emo: note += f' Emotion/expression value: {emo}.'
                w.writerow({'location': f'{ksc}:{loc}', 'source': ja, 'target': '', 'ID': '', 'fuzzy': '',
                            'context': loc, 'translator_comments': '', 'developer_comments': note})
    print(name, len(rows), 'strings')

if __name__ == '__main__':
    main(*sys.argv[1:4])
