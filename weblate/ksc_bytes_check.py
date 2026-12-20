"""
Weblate custom check: translation must fit the original string's byte budget.

The limit is simply the size of the Japanese *source* string in the .KSC file (verified equal to the
"Length in bytes" column for all 24,115 strings), so no per-string settings are needed.

Sizes (from the project table file): 1 byte per ASCII char / half-width kana / ¥, 2 bytes for every
other character, [WORDn]=5, [WORDNYA]=5, [VARn]=3, [NYA]=3, [KERO]=3, [LR]=1, [TICxx]=3, <16>=1, <04>=2 (04 00),
plus 1 byte for the terminator.

Self-hosted Weblate only (hosted.weblate.org does not allow custom checks):
  1. copy this file somewhere importable by Weblate (e.g. next to settings.py or into a package)
  2. in settings: CHECK_LIST += ("ksc_bytes_check.KscByteLimitCheck",)
  3. give the component the translation flag  ksc-bytes  (setup_weblate.py does this)
"""
import re

_PLACEHOLDER = re.compile(r'\[WORD\d+\]|\[WORDNYA\]|\[VAR\d+\]|\[NYA\]|\[KERO\]|\[LR\]|\[TIC[0-9A-Fa-f]{2}\]|<16>|<04>')
_SIZE = {'[NYA]': 3, '[KERO]': 3, '[LR]': 1, '<16>': 1, '<04>': 1}   # <04>: the plain terminator is counted separately


def _char_bytes(c):
    o = ord(c)
    return 1 if o <= 0x7F or o == 0xA5 or 0xFF61 <= o <= 0xFF9F else 2


def ksc_bytes(text):
    """Bytes the text occupies in the script file, including its terminator."""
    total, pos = 1, 0
    for m in _PLACEHOLDER.finditer(text):
        total += sum(_char_bytes(c) for c in text[pos:m.start()])
        t = m.group()
        total += 5 if t.startswith('[WORD') else 3 if t.startswith(('[VAR', '[TIC')) else _SIZE[t]
        pos = m.end()
    return total + sum(_char_bytes(c) for c in text[pos:])


try:  # only importable inside Weblate; the functions above work (and are tested) without it
    from django.utils.translation import gettext_lazy
    from weblate.checks.base import TargetCheck

    class KscByteLimitCheck(TargetCheck):
        check_id = 'ksc_bytes'
        name = gettext_lazy('Exceeds the script byte limit')
        description = gettext_lazy('The translation is larger (in bytes) than the original string in the game script.')

        def check_single(self, source, target, unit):
            try:
                if 'ksc-bytes' not in unit.all_flags:   # only components that opt in via the flag
                    return False
            except Exception:
                pass
            return bool(target) and ksc_bytes(target) > ksc_bytes(source)
except ImportError:
    pass
