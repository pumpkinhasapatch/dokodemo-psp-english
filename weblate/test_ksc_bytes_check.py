"""Run: python weblate/test_ksc_bytes_check.py   (from the repo root; needs no Weblate)"""
import csv, glob, sys, os, random, importlib.util
sys.path.insert(0, os.path.dirname(__file__))
from ksc_bytes_check import ksc_bytes

import re
n = 0
for path in sorted(glob.glob('translation/*/en.csv')):
    for row in csv.DictReader(open(path, encoding='utf-8-sig', newline='')):
        limit = int(re.search(r'Byte limit: (\d+)', row['developer_comments']).group(1))
        extra = 1 if 'Ends with the 04 00' in row['developer_comments'] else 0
        assert ksc_bytes(row['source']) + extra == limit, (path, row)
        n += 1
print(f'ok: source byte count matches the stated limit for all {n} strings')

# cross-check against the spreadsheet formula's reference implementation
spec = importlib.util.spec_from_file_location('k', 'scripts/ksc_extract.py'); k = importlib.util.module_from_spec(spec); spec.loader.exec_module(k)
codes = k.build_codes(None)
random.seed(1)
parts = ['abc', 'x y', '[WORD{}]', '[VAR{}]', '[NYA]', '[WORDNYA]', '[KERO]', '[LR]', '[TIC19]', '<16>', '♥', 'テスト', 'ｱｲ', '¥', '.,!? ']
for _ in range(2000):
    t = ''.join(random.choice(parts).format(random.randint(0, 15)) for _ in range(random.randint(0, 9)))
    if random.random() < .2: t += '<04>'
    assert ksc_bytes(t) == k.translation_bytes(t, codes), t
print('ok: matches the spreadsheet formula on 2000 random strings')
