# Pooled message text for KSC scripts

> **This is a research log, kept for its test results.** For how things work now, read
> [File formats](../docs/FILE_FORMATS.md) and [How long text works](../docs/LONG_TEXT_POOL.md).

> **Update:** the build no longer uses the `0x4B`/`0x4C` BOOT.BIN handlers described below. A pooled message is now `10 <pool pos>` (the game's own JMP) with `<48|8E> text 00 10 <back>` in the pool, so BOOT.BIN needs no change and the English IME patch can be used too (`ksc_pool.py apply --hooks` is the old way). The rest of this file describes the old way; the bytecode facts still hold.
>
> **Update:** the long-text pool and the word limit are now part of the project build (`scripts/pool_build.py`).
> User-facing docs are in [`docs/`](../docs/README.md). Where this file says "would" or "untested",
> `docs/KNOWN_ISSUES.md` is current. Toro's string-table text, prompts (`0x8E`), `NEKO.DIC` and the base layers
> (`patches/pool_base*`) are handled by `pool_build.py`; see its docstring and `docs/`.


**Status: experimental, but confirmed working in PPSSPP for ordinary speech bubbles.**

This note explains how the game stores its dialogue, why English text has to fit the Japanese
byte length, and a tool that removes that limit for speech-bubble messages. It also lists what has
and has not been tested, so nobody has to guess.

Contents: [Summary](#summary) · [How KSC scripts work](#how-ksc-scripts-work) ·
[The fix](#the-fix) · [Using it](#using-it) · [What was tested](#what-was-tested) ·
[Limits](#limits-and-untested-areas) · [Problems found in current patches](#problems-found-in-the-current-patches) ·
[BOOT.BIN reference](#bootbin-reference) · [Next steps](#next-steps) ·
[String-table text](#string-table-text) ·
[Reproducing the analysis](#reproducing-the-analysis) · [How this was made](#how-this-was-made)

---

## Summary

- Speech-bubble text in the `.KSC` scripts is stored **inline** in the script's bytecode, with no
  pointer and no length field. Making one string longer would move everything after it, so until
  now English had to fit inside the Japanese string's bytes.
- `scripts/ksc_pool.py` puts over-long English at the **end of the `.KSC` file** (a "pool") and
  replaces the old slot with a 4-byte stub. Nothing before the pool moves, so no address changes.
- Two small handlers added to `BOOT.BIN` make the game read the pooled text.
- Tested in PPSSPP v1.20.4 on Windows: a line about five times longer than its Japanese slot
  displays in full, and the script carries on correctly afterwards.
- **String-table text (diary, items, words)** is handled by a second, different method: the long text
  is appended to the file and the one pointer to the old string in the data section at the end of
  the file is changed. **Confirmed in PPSSPP for the first diary entry**: a body 129 bytes long
  (the Japanese slot was 118) displays in full. In Toro's patches the method covers 117 of
  about 150 over-long entries.

---

## How KSC scripts work

Everything here comes from reading the game's code (`BOOT.BIN`, disassembled as little-endian MIPS)
and from the files themselves. "Confirmed" means seen in the disassembly or in the game;
"inferred" means it fits the data but was not proven.

### File layout (partly inferred)

| Part | Where | Notes |
|---|---|---|
| Header | file offset `0x00` | Starts with `KS` plus a variant byte. A loader at `0x66FDC` reads fields from it. |
| Script stream | from file offset `0x1C` | Opcode bytes with inline operands. Stream positions ("pc") are counted **from `0x1C`**. (confirmed) |
| Data / string table | from `0x1C + header[0xC]` | For `NEKO.KSC` that is `0x8E1C8`, where the diary and item text start. (inferred from the loader and the known patch offsets) |
| Tables and the rest | after the data | Pointer tables the loader fixes up. Layout not fully mapped. |

### The script engine (confirmed)

- A stack machine. The main loop is at `0x6B95C`. It reads **one opcode byte**, then jumps through a
  254-entry table at `0xE01B8`.
- 112 of the 254 table entries point at a do-nothing handler (`0x6B9B8`). That includes `0x00`.
  A byte with one of those values costs one byte and does nothing.
- Message opcode **`0x48`** (`H` in ASCII) calls the string reader at `0x67B54`. The reader copies
  bytes straight from the instruction stream into a buffer in the script context until it hits a
  `0x00`, then the script continues with the next opcode.
- Opcode **`0x8E`** does the same read, then pushes the text on the VM stack instead of opening a
  speech bubble.
- Some bytes inside text are control codes handled by the reader: `0x14` and `0x15`, and
  `0x17` to `0x1C`. A `[VARn]` is `14 n 00`, `[NYA]` is `17 17 00`. A `[WORDn]` is
  `16 14 n 00 16`: a `[VARn]` between two literal `0x16` bytes.
- Other opcodes carry 3-byte operands that are absolute positions in the file (for example `0x88`
  and `0x8A`). This is why a longer string cannot just be dropped in: every position after it
  would be wrong.

> **Correction:** `0x11` is an opcode of its own: jump if zero, followed by a 3-byte position. An earlier
> version of this note said it was not a jump. `scripts/ksc_dis.py` has the full opcode table.

### What "inline" means for the byte limit

A message in the file looks like `48 <text bytes> 00`. Atlas overwrites the text bytes in place, so
the English must be no longer than the Japanese (`#FIXEDLENGTH`). There is no runtime buffer limit
in the part of the reader that was read, and a 100-byte English line displayed fine. The limit is
purely the file layout.

---

## The fix

1. English text that is too long is **appended to the end of the `.KSC`**. The game loads the
   whole file, so the pool is readable at a stream position counted from `0x1C` like any other.
2. The old slot `48 <text> 00` is rewritten as
   `4B <3-byte pool position> 00 00 …`. The trailing `0x00` bytes are no-ops, so the slot's length
   stays the same and nothing moves. A slot needs at least 4 bytes (opcode plus 2 text bytes plus
   terminator).
3. `BOOT.BIN` gets two handlers for two unused opcodes:

   | New opcode | Behaves like | Handler (link address) |
   |---|---|---|
   | `0x4B` | `0x48` (speech bubble) | `0xE37F4` |
   | `0x4C` | `0x8E` (text to stack) | `0xE38F4` |

   Each handler reads the 3-byte position, points the stream at the pool text, calls the game's
   own reader `0x67B54`, restores the stream position to just after the stub, and jumps into the
   tail of the original opcode. They sit in zero padding at the end of `.rodata`. The jump table
   entries for `0x4B` and `0x4C` are set to the handler addresses.
4. The handler code is **position-independent** (`bal`/`jalr`, no absolute `j`/`jal`), because
   `BOOT.BIN` is relocated when loaded and no relocation entries were added for it. The jump table
   entries already had relocation entries, so they are relocated normally.
5. The pool is padded to a multiple of 16 bytes. Every member of `DATA.BP` has a size divisible
   by 16 and `bpar` does no padding, so this keeps the archive aligned.

Opcodes `0x4B`/`0x4C` were chosen because they are do-nothing entries in a gap in the opcode
numbering, next to the message opcodes. **That they are never used by the existing scripts is an
assumption.** The scripts ran normally through the opening scene with them replaced, which is
encouraging but not proof. The numbers are set at the top of `ksc_pool.py` if one needs changing.

---

## Using it

All of this needs the original game. Nothing in the repository contains game data.

### Quick test

`make_pool_test.py` builds a small test version from your own ISO and opens in PPSSPP:

```
python scripts/make_pool_test.py "path\to\Doko Demo Issho (Japan).iso"
```

It checks the ISO MD5, extracts the game to `ddi_test_build`, patches `BOOT.BIN`, pools a few long
test lines, writes the new `NEKO.KSC` back into `DATA.BP`, and checks that it reads back. The game
is renamed "DDI POOL TEST" in PPSSPP so you can tell it from the original. In PPSSPP use
**File > Load** and pick `ddi_test_build\PSP_GAME\SYSDIR\EBOOT.BIN`, or **Load Directory** and pick
`ddi_test_build` (not `PSP_GAME`). Start fresh, not from a save state.

For a quick look at Toro's real translation without Atlas, the test builder can apply the real
patches itself (long entries are pooled, the rest are written in place with `--inplace`):

```
python scripts/make_pool_test.py "path\to\game.iso" --with-real --real-only
```

### Tool commands

```
python3 scripts/ksc_pool.py patch-boot BOOT.BIN [--out FILE]
python3 scripts/ksc_pool.py apply insert/NEKO.KSC --out insert/NEKO.KSC \
        --residual-dir insert/resid patches/toro_messages.txt patches/toro_excel.txt
python3 scripts/verify_ksc_pool.py BOOT_patched.BIN original/NEKO.KSC new/NEKO.KSC
python3 scripts/check_patches.py [--summary] [--csv report.csv]
```

- `patch-boot` writes the two handlers and jump table entries. It refuses to run if the target
  bytes are not what the original game has, so it cannot be applied twice or to the wrong file.
- `apply` moves every over-long message entry into the pool and writes the entries that still
  fit to `--residual-dir`, **in the same Atlas format**, for Atlas to apply as normal. Entries it
  cannot pool are listed with the reason.
- `verify_ksc_pool.py` re-checks the hook by emulation (needs `pip install unicorn`).
- `check_patches.py` lints the Atlas scripts (needs nothing). See the next sections.

### Where it would fit in the build

`apply` has to run **before** Atlas, on the extracted copy in `insert/`, and Atlas then uses the
residual files instead of the originals. `patch-boot` runs after `BOOT.BIN` is extracted. `bpar`
inserts the larger `.KSC` as usual.

This would make **Python 3 a build requirement**, which the README says it is not today. That is a
decision for the maintainer. Alternatives are shipping the pooled `.KSC` changes as pre-made
patches, or porting the tool. `build.sh` and `build.cmd` were **not changed**.

### Tool pitfalls found on the way

- `bpar id` strips only the **first** path component and silently inserts nothing otherwise. Run
  it as `bpar id <DATA.BP> insert/NEKO.KSC` from the folder that contains `insert/`, exactly as
  `build.sh` does. A deeper path such as `work/insert/NEKO.KSC` is ignored without an error.
- `scripts/extract_ksc_strings.py` does not run on Python 3 (`b'♥'` is a syntax error; it should
  be `b'\x85\x40'`). It also silently drops control bytes `0x11`, `0x12`, `0x13` and `0x15`, so
  text extracted with it and reinserted would lose them.

---

## What was tested

| Check | How | Result |
|---|---|---|
| Hook equals the original opcode | Emulated the game's real `BOOT.BIN` code (Unicorn) on 6,000 real `0x48` messages | 5,137 identical, **0 different**. 863 use name placeholders and could not run in the bare emulator (both versions failed the same way). |
| Real patch entries | `ksc_pool.py apply` on Toro (21 entries) and Pierre (7), replayed through the patched `BOOT.BIN` | 18 identical, 0 different, the rest not runnable. |
| Real patches, from the repo | `make_pool_test.py --with-real` run from the repository layout (`patches/toro_messages.txt` and `toro_excel.txt` plus the test lines), outputs replayed through the patched `BOOT.BIN` | 29 entries pooled (1,120 bytes), 411 still fit in place, 9 skipped. 21 identical, 0 different, 8 not runnable. Not played in the game. |
| Archive handling | `bpar id` with the larger `NEKO.KSC` and `INU.KSC`; re-extracted `DATA.BP` | The exact new file came back. All 730 other members byte-identical. Also confirmed on Windows with `bpar_cosmo.com`. |
| **In the game** | PPSSPP v1.20.4, Windows, patched build, Toro's opening speech | A pooled line about 5x its slot length displayed; the next (original) message followed correctly. |
| Opcode `0x4B` in use | Test build with 10 pooled lines, played the opening scene | Game booted and ran the opening scene with the test lines in place, with no crash. |

The emulation check does **not** prove the game works, which is why the in-game test matters. It
shows the hook gives the same message buffer and stream position as the original opcode.

---

## Limits and untested areas

**Not covered by the fix**

- **String-table entries that are also referenced from the script stream** (about eight in Toro's
  patches, including the first entry of `toro_excel.txt` at `$8E1C8`) and the two entries in
  `toro_messages.txt` at `$9EBC4` and `$9EBD5`, which have no pointer in the data section. See
  [String-table text](#string-table-text).
- Entries whose slot is shorter than 4 bytes.
- Text that is not right after a `0x48` or `0x8E`. `apply` reports and skips these.

**Not tested yet**

- The string-table method for other entries (item names, word lists), and diary bodies much longer
  than the 129 bytes tried so far. Only the first diary entry has been played.
- Messages with name placeholders (`[WORDn]` / `[VARn]`) in the game, and the `0x8E` opcode. The
  emulator could not run them. `make_pool_test.py --with-real` pools some of these (it builds and passes
  the emulation check) but nobody has played it in the game yet. That is the next thing to try.
- Real PSP hardware. PPSSPP relocates the module when it loads it and the handlers worked there,
  so the position-independent code is confirmed in the emulator; real hardware is untested.
- That no existing script uses opcodes `0x4B` or `0x4C` (see above).
- Atlas applying the generated "residual" patch files. It could not be run in the test setup.

---

## Problems found in the current patches

`check_patches.py` measures every Atlas entry. On the patches as they stand (Toro 423 + 438 + 7,
Pierre 29, Suzuki 17, Jun 13, boot 90, dictionary 4):

- About **160 entries are longer than their `#FIXEDLENGTH`**, so they are cut off in the game.
  122 of them are in the Toro diary, 23 in `toro_messages.txt`, 8 in `pierre_excel.txt`,
  5 in `toro_excel.txt`.
- About 26 entries have a `[WORDn]`/`[VARn]` code in the Japanese that the English dropped or
  changed. These can misbehave or crash, not just look wrong.
- Some `#FIXEDLENGTH` values do not match the real string in the game file. `ksc_pool.py` skips
  these: `toro_messages.txt` `$B70B` (7, real 21) and `$89FF4` (19, real 20), `toro_excel.txt`
  `$C7F7` (6, real 7), `pierre_excel.txt` `$639FF` (22, real 32). The `*_excel` files are
  generated from the spreadsheet, so those have to be fixed there.
- Counting strings the extractor finds against the offsets the patches touch: Toro has about
  10,700 strings and about 840 patched. The other characters have 7,000 to 8,000 each and 0 to 30
  patched. The extractor over-matches somewhat, so treat those as rough figures.

---

## BOOT.BIN reference

Addresses are link-time addresses in the `BOOT.BIN` ELF. **File offset = address + `0x80`.**
`BOOT.BIN` is a decrypted relocatable PRX-type ELF, so these are not final runtime addresses.

| What | Address |
|---|---|
| KSC loader (checks the `KS` magic, sets up the stream) | `0x66FDC` |
| Fix-up pass over the tagged pointer tables | `0x66DD0` |
| Script main loop (fetch, dispatch) | `0x6B95C` (loop tail `0x6B9B8`) |
| Opcode jump table (254 × 4 bytes) | `0xE01B8` (file offset `0xE0238`) |
| Opcode `0x48` handler, and its tail after the reader call | `0x6E7B4`, `0x6E7C0` |
| Opcode `0x8E` handler, and its tail | `0x71050`, `0x7105C` |
| String reader `reader(ctx, stream)` | `0x67B54` |
| Opcodes `0x88` / `0x8A` (3-byte operands, tagged pointers) | `0x70E60`, `0x70F24` |
| New handlers (zero padding at the end of `.rodata`) | `0xE37F4`, `0xE38F4` |
| Jump table entries changed | `0x4B` at file offset `0xE0364`, `0x4C` at `0xE0368` |

---

## Next steps

1. **Test with `--with-real`** to cover placeholder lines in the game.
2. **Play-test the string-table method.** `make_pool_test.py` includes a test line, "POOL TEST 7",
   for the first diary entry. See [String-table text](#string-table-text).
3. Decide whether to adopt Python in the build or ship the changes another way, and update both
   `build.cmd` and `build.sh` together (see `AGENTS.md`).
4. Fix the `#FIXEDLENGTH` mismatches and the dropped `[WORDn]` codes listed above in the patches
   and the spreadsheet.
5. Fix `extract_ksc_strings.py` (the `♥` byte literal and the dropped control bytes).

---

## String-table text

Found with the PPSSPP debugger and by reading the file. Play-tested once: the first diary entry,
replaced with a 129-byte English text (Japanese slot 118 bytes), displays in full in PPSSPP v1.20.4.
What that test also showed about the diary page: the game wraps lines **by character**, not by
word, at about 18 characters of this proportional font (the test's "pointer was moved." broke as
"move" / "d."), and the page holds about eight ruled lines, because a ninth line ran into the
Back button. So wrap English with `word_wrap.py` and keep it to about eight lines.

- The string table starts at file offset `0x8E1C8` (header word `0xC` plus `0x1C`). In memory the
  game keeps the address of its start in the script context at offset `0x474`.
- A diary body is not reached through an opcode in the script. Each body has **one 32-bit pointer** in
  a data section at the very end of the file: the top four bits are `5` (the game's tag for a string
  pointer, the same tag opcode `0x88` pushes) and the rest is the offset from the table start. For
  the first diary body (table offset `0x5C6`) the word is `0x500005C6`. Of 123 over-long diary
  entries, 120 have exactly one such pointer, the others have two or three.
- When a script starts, the game fills its variables from that data section. For a string it
  allocates a heap buffer of the string's real length plus one and copies the text with `strcpy`
  (function at `0x088793E0`, called from `0x08880BF4`). So **this step has no fixed size limit**.
- The tool therefore appends the English text to the file and changes the pointer to the new
  offset. Entries that are also reached by an opcode `0x88`/`0x8A` operand in the script (about
  eight in Toro's patches) are skipped for now, because the operands cannot be found safely
  without an opcode parser.

Not known yet: whether the diary page, the item list and so on copy the text into smaller
buffers when they draw it. Earlier in the debugging a different code path was seen copying
strings into 41-byte fields of an on-screen object, so a second limit is possible. The play-test
will show it. The diary page also has a fixed number of lines, so English has to be wrapped to the
page's width (`word_wrap.py`), but that is a layout limit, not a byte limit.

Useful debugger facts (PPSSPP v1.20.4): the game module is loaded at `0x08804000`, so
RAM address = link address (the address used in this note's reference table) + `0x08804000`. The
script file is loaded at a different address each time the menu changes, so addresses of text in
it cannot be reused between screens. Breaking on `strcpy` (`0x088C79F4`) with a condition on the
source bytes, for example `[a1] == 0xB682CD82`, is address-independent.

---

## Reproducing the analysis

The analysis used `pip`-installable Python libraries; none are needed to *use* the tool except as
noted above.

- `capstone` to disassemble the MIPS text segment of `BOOT.BIN`.
- `keystone-engine` to assemble the handlers (a precompiled copy is built into `ksc_pool.py`).
- `unicorn` to run the game's real code and compare the original opcode against the hook
  (`scripts/verify_ksc_pool.py`).

Start from the loader at `0x66FDC` and the dispatch loop at `0x6B95C` and read the handlers from
the jump table. The ISO file listing can be read with any ISO9660 reader; the DATA.BP contents with
`bpar -x` (once for `DATA.BP`, again for each `KS*.BPM`).

---

## How this was made

The analysis, the tool and these notes were produced with the help of an AI assistant (Claude,
by Anthropic), directed and tested by a project contributor. The in-game test above was run by a
person in PPSSPP. In keeping with `AI_POLICY.md`: the code is meant to be read, understood and
tested by a human before it is adopted, and any text the tool is given should come from the
project's reviewed spreadsheet, not from a machine pass.

## Full build with the long lines (`pool_build.py`)

`build.sh` / `build.cmd` apply Toro's patches with Atlas, which cannot lengthen a string.
`scripts/pool_build.py` is a second step that runs on the finished `build/` folder:

    ./build.sh game.iso          # or .\build.cmd game.iso   (everything as usual)
    python scripts/pool_build.py # then Toro's long lines

It adds the pool handlers to `BOOT.BIN`/`EBOOT.BIN`, redoes `NEKO.KSC` from the original
(`extract/NEKO.KSC`) with `toro_messages/excel/diary.txt` plus `patches/pool/*.txt`, and replaces
the copy Atlas wrote in `DATA.BP`. Menus, textures, BOOT.BIN text, the other characters and
`NEKO.DIC` stay as the normal build made them. Entries the tool must skip are listed when it runs.
Tested only against an unpatched extract of the ISO (it gives a byte-identical `DATA.BP` to
`make_pool_test.py --with-real --real-only`); not yet run on top of a real Atlas build.
