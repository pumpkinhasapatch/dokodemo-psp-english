# Doko Demo Issyo (UCJS10002) — English IME Patch

Turns the game's Japanese kana input method into an **English word input method**:
type a word (or just its first few letters) on the on-screen keyboard and the
candidate list shows matching English words.

The word list comes from a public-domain style, child / all-ages friendly English
word list (12,889 raw lines).

**No patched font is required.** All candidates are plain ASCII, and the game's
original font already contains upper- and lower-case Latin glyphs — so this patch
works on an unmodified Japanese release.

---

## 1. Files

The four files in `payload/` **must be installed together**. Any one missing and
the patch will not work.

| File | Size | SHA-256 (first 16) | Notes |
| --- | ---: | --- | --- |
| `NJBASE_EN.A` → rename to `NJBASE.A` | 629,989 | `e67a0a6ccb62bb30` | words + prefix index |
| `NJLEARN_EN.A` → rename to `NJLEARN.A` | 52,116 | `887e001df8f6c3e7` | prediction container (placeholder only — see §4) |
| `BOOT.BIN` | 1,341,110 | `5ed8499db1c063f9` | code patch — **identical to the Chinese build, unmodified** |
| `EBOOT.BIN` | 1,341,110 | `5ed8499db1c063f9` | same as above (BOOT and EBOOT ship as one identical file) |

Both dictionaries are **byte-for-byte identical in size** to the originals
(629,989 / 52,116 bytes), so they can be dropped into the matching offsets inside
the game archive without rebuilding anything.

---

## 2. Installation

### 2.1 Dictionaries

The dictionaries the game actually loads live **inside the data archive**
(`USRDIR/data/DATA.BP`), at these offsets:

| Dictionary | Offset inside DATA.BP | Length |
| --- | --- | ---: |
| `NJBASE.A` | `0x016C0170` | 629,989 |
| `NJLEARN.A` | `0x17602B0` | 52,116 |

You can also locate them by searching the archive for the signatures
`4E4A44430001000000000000` (NJBASE) and `4E4A44430001000000020001` (NJLEARN) —
each should match exactly once.

> **Replacing only a loose dictionary file next to the archive will have no
> effect.** The copy inside DATA.BP is the one that is read.

### 2.2 Code

Copy `payload/BOOT.BIN` and `payload/EBOOT.BIN` over the existing files in
`PSP_GAME/SYSDIR/`.

### 2.3 Launch

Fully close and restart the emulator / game process, then boot from the patched
copy.

> **Do not load an old PPSSPP save state** — it will restore the old code and the
> old dictionaries along with it.

---

## 3. Input rules

| Input | Result |
| --- | --- |
| Lower-case or upper-case letters, any length | Accepted, case-insensitive |
| Space, ASCII apostrophe | Silently ignored (`he'llo` behaves as `hello`) |
| Digits, punctuation, kana, kanji | Rejected — 0 candidates returned. This is enforced by the game's code, not by the dictionary. |
| A single letter, e.g. `s` | Up to 200 candidates (engine limit) |
| `sc` / `sch` / `scho` | All words starting with `sc` / `sch` / `scho` |
| A fully spelled word, e.g. `school` | Exact hit, and it is the first candidate |

Maximum input length is 40 ASCII bytes; the candidate list is capped at 200 entries.

---

## 4. How the predictions work (key difference from the Chinese build)

The engine looks words up in **two stages**:

1. **Stage 1** — `NJBASE`, **exact** match on the search key.
2. **Stage 2** — `NJLEARN`, **prefix** match.

`NJLEARN` has a hard-coded capacity of **1,530 entries**, while this word list has
12,775 distinct words. Using only `NJLEARN` for prefix prediction means inputs
such as `sch`, `comp` or `wat` return **0 candidates** (measured, not assumed).
On top of that, the native code does **not** de-duplicate across the two stages,
so putting words in `NJLEARN` makes shallow prefixes (e.g. a single `x`) show
duplicated candidates.

This build therefore takes a different route:

> **Each prefix is itself registered as a search key in `NJBASE`**, and its
> candidate list is every word under that prefix.
> `NJBASE`'s candidate pool had ~315 KB of unused slack, which was enough — no new
> trie nodes were needed, only new pool entries.

Coverage:

| Prefix length | Coverage |
| --- | --- |
| 1 letter | 26/26 — all of them, up to 200 candidates each |
| 2 letters | 277/277 — **every** word under that prefix |
| 3 letters | 1,826/1,826 — **every** word under that prefix |
| 4 letters | at least 3 representatives per prefix (limited by remaining container space) |
| 5+ letters | not indexed — but at that point you are one or two keystrokes from a full match, which always resolves |

`NJLEARN` consequently holds a single placeholder entry (its key is numeric, so it
can never be reached by an a-z input). The container keeps its original size and
header layout.

**Accepted side effect:** for prefix entries the word's "reading" field is the
prefix string itself. The English input screen never displays readings — only the
typed text and the candidate words — so this is not visible in play. Each
candidate is still selected once and inserts its text once, exactly like a normal
candidate.

---

## 5. Word list source and cleaning

Source: a 12,889-line UTF-8 text file, SHA-256
`2175b4a6f362c55e…` — a child / all-ages English common-word list obtained from a
public open-source project. (The original file name is non-ASCII; the hash above
is the authoritative identifier.)

Cleaning rules (the code layer only lets a-z through):

1. Strip parenthetical glosses: `a.m. (morning)` → `am`
2. Remove everything outside `A-Za-z` and space: `x-ray` → `xray`
3. Collapse runs of spaces
4. Search key = lower-case with spaces removed; **display text keeps its original
   case and spacing** (so `a lot` displays as `a lot` but is typed as `alot`)

Result: 12,889 lines → **12,802 valid entries, 12,775 distinct search keys**,
0 entries dropped for length or characters. 27 keys have two case variants
(`in` / `IN`, `march` / `March`, …); both are kept as parallel candidates.

---

## 6. Verification results

Verification uses the same pipeline as the Chinese delivery: load a real save
state, write back only the bytes the patch changed plus the two dictionaries, and
then run **the game's own NJD lookup, candidate-decode and word-select code under
Unicorn** — not a self-written reimplementation of the rules.

| Check | Result |
| --- | --- |
| All 12,775 word search keys | **12,775 / 12,775 retrieved**, 0 missing |
| All 4,674 prefix index keys | 4,674 / 4,674 return candidates |
| Mixed case `HeLLo` | → `hello` |
| Apostrophe `he'llo` | → `hello` |
| Digits / punctuation / kana / kanji | all return 0 (as expected) |
| Dictionary bytes after all queries | unchanged |

Full listings: `prefix_candidates.txt`, `typing_walkthrough.txt`.

**Not yet verified:** the real PSP / PPSSPP UI, cold boot, keyboard mode switching,
text submission, save read/write, and loading from a real rebuilt archive. Those
need the finished game. Suggested first manual checks: `cai` (should return 200
candidates), `sch`, `hello`, `school`.

---

## 7. Known limitations

- **Intermediate 5+ letter prefixes** have no prediction (container space is
  exhausted). Spelling the word out still always resolves.
- **4-letter prefixes** carry only 3 representative candidates — e.g. `comp`
  returns `compel / comply / compact`, which does not include `computer`. Keep
  typing to `compute` or `computer` and it resolves.
- The word list has no frequency data. Candidates are ordered "full word entries
  first, then shorter words first" — **not** by real-world usage frequency, and
  the list has not been linguistically reviewed by a native speaker.
- **This package contains no font.** If the game's font has already been replaced
  by someone else, please confirm ASCII upper/lower-case glyphs render correctly.

---

## 8. Reverting

Overwrite with the original `DATA.BP` and the original `SYSDIR/BOOT.BIN` and
`EBOOT.BIN`. The patch modifies no source files, and this package ships no
installer script.

---

## 9. Other files in this folder

| File | Purpose |
| --- | --- |
| `prefix_candidates.txt` | Which candidates each prefix actually returns (real engine output) |
| `typing_walkthrough.txt` | 50 common words typed one letter at a time, showing the candidate list at every step |
| `lexicon_en.json` | All 48,854 candidate entries: key / display text / priority |
| `build_report.json` | Build parameters, container space usage, file hashes |

---

## 10. Notes for the English translation team

- **Everything here is purely additive to the input method.** No dialogue text is
  touched, so this patch can be combined with your own translation work. The only
  shared file is `DATA.BP`, and only the two dictionary blocks inside it are
  written.
- **The code patch (`BOOT.BIN` / `EBOOT.BIN`) is not in this package's payload by
  accident** — the input logic has to be changed in code, not only in the data.
  It is byte-identical to the build used for the Chinese input method, which has
  already been verified on hardware.
- **If you want your own word list** (e.g. your translated terms, proper nouns, or
  a frequency-ordered list), the two dictionaries have to be regenerated. The
  container format is fixed-size: `NJBASE.A` must stay exactly 629,989 bytes and
  `NJLEARN.A` exactly 52,116 bytes, and the prefix index must be rebuilt alongside
  the word entries. Get in touch with the contact who sent you this package rather
  than editing the `.A` files by hand — a hand edit will almost certainly desync
  the trie from the candidate pool.
- **Lexicon JSON is provided for review.** If you spot entries you want removed or
  reworded, note the key from `lexicon_en.json` and pass it back; regenerating is
  cheap.
