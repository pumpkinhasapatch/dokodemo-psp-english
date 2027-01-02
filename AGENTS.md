# AGENTS.md

Instructions for AI coding agents working in this repository.

Read [AI_POLICY.md](./AI_POLICY.md) as well. It explains how the project uses
machine translation, where the translated text actually lives, and why the
artwork is not AI-generated. This file covers the technical details of working
in the codebase.

## What this project is

A fan translation patch for **Doko Demo Issyo** on the PlayStation Portable
(PSP, 2004, Japan-only). It does not contain the game. It is a build system that
takes an original Japanese game ISO the user already owns, extracts it, patches
English text and images into the original game files, and writes the result to a
`build/` folder.

This means **the build cannot be run or verified without a copy of the game.**
Do not assume you can test end-to-end. See "Testing" below.

## Repository layout

| Path | What it is |
|------|-----------|
| `build.py` | Cross-platform build script (Python 3.8+, stdlib only). Calls the toolchain in `scripts/` directly in-process. |
| `build.cmd` / `build.sh` | Thin Windows batch / POSIX `sh` wrappers that check for Python 3.8+ and run `build.py`. |
| `patches/` | Atlas-format text scripts (`boot.txt`, per-character message files) and `patches/ime/boot_ime_patch.asm`. |
| `translation/` | Weblate CSV files for the `.KSC` message scripts. The **source of truth** for translated text. See "Translation CSVs and Weblate". |
| `weblate/` | Weblate setup script and the optional byte-limit check. Not part of the build. |
| `textures/GUI/` | English UI textures as `.png`, in per-menu folders. Exported from private vector sources, not edited in place. |
| `xmb/` | Game icon and background shown in the XMB / PPSSPP menu. |
| `patches/pool/` | Toro's extra lines, applied by `scripts/pool_build.py` (not fixed-length Atlas patching). Highest priority of the pool layers, `toro_*.txt` A-Z, later wins. |
| `patches/pool_base/`, `patches/pool_base_long/` | Lowest-priority base layer: unreviewed machine translation for the rest of Toro. Replace entries by putting reviewed text in `patches/pool/`. |
| `scripts/` | Pure-Python (3.8+ stdlib only) build toolchain (`iso_extract.py`, `bpar_tool.py`, `atlas_patch.py`, `armips_patch.py`, `png_to_gim.py`, `pool_build.py`, `extract_all.py`), their `test_*.py` suites, and translation helpers. **All project-written Python goes here.** |
| `shiftjis.tbl` | Shift-JIS character table used by `scripts/atlas_patch.py` and `scripts/ksc_pool.py` for text encoding. |
| `build/`, `extract/`, `insert/` | Generated at build time. Gitignored. |

`textures/GUI/README.txt` maps the cryptic folder names to the menus they belong
to (`ENIKKI` = Diary, `SOFTKEY` = on-screen keyboard, and so on).

## Hard rules

These cause real breakage. Check them before changing anything.

1. **Line endings are load-bearing.** `.gitattributes` enforces CRLF for
   `patches/*.txt`, `*.cmd`, `*.bat`, and `shiftjis.tbl`, and LF for
   `*.sh`. If you generate a file in `patches/`, write `\r\n`.

2. **Filenames inside `build/` are case-sensitive on Linux.** The game files are
   uppercase (`PSP_GAME/SYSDIR/BOOT.BIN`, `ICON0.PNG`). Note that `xmb/ICON0.png`
   is lowercase in the repo and becomes `ICON0.PNG` when copied. Do not
   "normalise" these.

3. **GIM images must keep the original width, height, and index4 normal layout.**
   `scripts/png_to_gim.py` writes 16-color indexed PSP GIMs matching Sony
   GimConv `-bpp4 -N` (exact size `0x110 + pitch * height`). `scripts/bpar_tool.py`
   also safely handles size changes with 16-byte inner / 2048-byte outer alignment
   when needed (such as `NEKO.KSC`).

4. **Do not add new dependencies.** The sole build requirement is **Python 3.8+
   (standard library only)** — no `pip` packages or external binaries. If a
   change seems to need a third-party binary or package, rethink the approach.
   (Weblate is a hosting service for the translation CSVs, not a build
   dependency. `scripts/ksc_extract.py` needs `openpyxl` only when writing
   `.xlsx`; CSV output needs nothing extra.)

5. **Never commit game data.** No ISOs, no `.KSC`/`.DIC`/`.GIM` files, no
   `build/`, `extract/` or `insert/` contents. `.gitignore` covers these; do not
   weaken it. The game is copyrighted and the project does not distribute it.
   The CSVs in `translation/` hold only the text strings, which is intentional.
   Do not add raw bytes, whole script dumps or other extracted files next to them.

## Build pipeline (`build.py`)

`build.py` owns the build steps on all platforms; `build.sh` (POSIX `sh`) and
`build.cmd` (Windows batch) are thin wrappers that locate Python 3.8+ and
forward arguments to `build.py`.

In order, `build.py`:

1. Locates the `.iso` (passed on the command line or found in the repo root) and
   verifies its MD5 against `a7d8ff8050ac0d1fd6b0d5970eecbd8d` before clearing
   `build/` and extracting with `scripts/iso_extract.py`.
2. Copies the three `xmb/` files over the game's icon and background.
3. Applies the English IME patch (`scripts/armips_patch.py` on
   `patches/ime/boot_ime_patch.asm` and `scripts/bpar_tool.py` for
   `NJBASE.A` / `NJLEARN.A`).
4. Patches `BOOT.BIN` with `patches/boot.txt` and updates `PARAM.SFO` with the
   build date via `scripts/atlas_patch.py`, then copies `BOOT.BIN` to `EBOOT.BIN`.
5. Extracts original `.KSC`/`.DIC` files from `KS*.BPM` into `extract/` (if
   missing), copies them to `insert/`, applies per-character patches with
   `scripts/atlas_patch.py`, and injects them back into `DATA.BP` in one pass.
6. Converts `textures/**/*.png` into a temporary directory with
   `scripts/png_to_gim.py` and batch-injects them into `DATA.BP`.
7. Runs `scripts/pool_build.py` in-process (Toro's long-text pool, `NEKO.DIC`,
   and the 16-character typed-word limit).
8. Launches `build/` in PPSSPP if installed (unless `--no-launch` is passed).

### Character name mapping

The game's internal filenames are the animal in Japanese; the patch files use
the character's English name. `build.py` maps them as:

| Patch file prefix | Game file | Character |
|---|---|---|
| `toro` | `NEKO.KSC` | Toro (cat) |
| `suzuki` | `ROBO.KSC` | Suzuki (robot) |
| `jun` | `USAGI.KSC` | Jun (rabbit) |
| `pierre` | `INU.KSC` | Pierre (dog) |
| `ricky` | `KAERU.KSC` | Ricky (frog) |

`toro_dictionary.txt` is special: it patches `NEKO.DIC`, not `NEKO.KSC`.

## Shell script conventions (`build.sh`)

- **POSIX `sh`, not bash.** The shebang is `#!/bin/sh`. No arrays, no `[[ ]]`,
  no `local`, no `${var,,}`, no `source`. Validate with both
  `sh -n build.sh` and `dash -n build.sh`.
- Keep `build.sh` and `build.cmd` thin wrappers around `build.py`; put build
  logic in `build.py`. Quote all paths and forward `"$@"`.

## Atlas script conventions (`patches/*.txt`)

Atlas is a text insertion tool with its own scripting language. A patch file
looks like:

```
#SETTARGETFILE("build/PSP_GAME/SYSDIR/BOOT.BIN")
#VAR(Table, TABLE)
#ADDTBL("shiftjis.tbl", Table)
#ACTIVETBL(Table)

// Comment describing the menu this text appears in
#JMP($D8194)
#FIXEDLENGTH(3,0)
Text goes here<END>
```

- `#JMP($hex)` is the byte offset in the target file. Getting it wrong writes
  over unrelated game data.
- `#FIXEDLENGTH(n,0)` is the space available in bytes. **English text must fit
  the original Japanese text's byte length.** Japanese characters are two bytes
  in Shift-JIS, so there is often less room than it looks.
- `<END>` terminates a string. `[LR]` is a line return.
- Keep the `//` comment with the original Japanese where it exists. It is how
  reviewers check the translation.
- `scripts/atlas_patch.py build/PSP_GAME/PARAM.SFO --param-sfo` updates the
  build-dated game title in memory (no generated `patches/param.txt` is needed;
  `patches/param.txt` stays gitignored for backwards compatibility).

### Generated patch files

Some patch files are exported from translation data and start with a header
saying so:

```
//This file was automatically generated.
//Do not edit this file as changes will be lost.
```

`patches/toro_excel.txt` and `patches/pierre_excel.txt` are currently like this.
**Do not hand-edit any file carrying that header**, and do not "fix" translated
text in them; the next export will overwrite it. `scripts/atlas_to_excel.py` and
`scripts/excel_to_atlas.py` convert between Atlas and spreadsheet formats.

Files without that header, such as `patches/boot.txt` and
`patches/toro_messages.txt`, are maintained by hand and can be edited directly.

**The project is moving from the Google spreadsheet to the CSV files in
`translation/` (edited through Weblate) as the source of truth.** Until
a CSV-to-Atlas exporter exists in `scripts/`, the `*_excel.txt` files still come
from the spreadsheet. Do not assume a CSV edit reaches the build. If you write
that exporter, keep the generated-file header on its output.

## Translation CSVs and Weblate

`translation/<character>/<lang>.csv` holds one row per message in a `.KSC`
script (currently `neko`, `kaeru`, `usagi`, `robo` and `inu`). Columns are Weblate's bilingual CSV
format: `location, source, target, context, developer_comments, flags`.

- The `context` column is the string's hex offset in the `.KSC` file. It is the
  row's identity. Never renumber, reorder-by-text or deduplicate rows.
- `developer_comments` carries the byte limit and the emotion value.
- `translation/templates/*.csv` are the empty copies Weblate uses when a new
  language is started. Regenerate them rather than editing by hand.
- `weblate/setup_weblate.py` creates the Weblate project through the API. It is a
  dry run unless given `--apply`. It needs a server URL and an API token, so you
  usually cannot run it for real.
- `weblate/ksc_bytes_check.py` is an optional check (self-hosted Weblate only)
  that flags a translation longer than the original's byte size.
- Regenerate the CSVs from a `.KSC` file with `scripts/ksc_extract.py` and
  `scripts/build_weblate_csv.py`. Both need the original game file, so you
  usually cannot.

## KSC file notes

Findings from reverse engineering the `.KSC` scripts. The PSP files use the same
container as the 2003 mobile (J2ME) release of the engine, and
`scripts/ksc_dis.py` disassembles them completely. Treat the opcode meanings as
working knowledge: the instruction *lengths* are well checked, what each opcode
*does* mostly is not.

**Layout** (little-endian):

```
"KSC\0"  version 0x20030204  entry  code size  data size
u16 temp-var count, u16 bss count, u16 global count, u16 shared count   (28-byte header)
code      bytecode
data      NUL-terminated Shift-JIS strings (and arrays)
u32[bss], u32[shared], u32[global]   initial variable values, type in the top 4 bits
```

A value's type is its top 4 bits (`7` = function, payload is a code offset;
`5`/`6` = string, payload is a data offset). Jumps and calls use **absolute
24-bit code offsets**, relative to the start of the code (file offset - 28).

**What we checked.** With the opcode table in `ksc_dis.py`, `NEKO.KSC` and
`KAERU.KSC` decode from start to end with every jump and call landing on an
instruction boundary. All 1,348 (NEKO) and 1,337 (KAERU) function values in the
variable tables land on instruction boundaries, and every `push_str` operand
lands on the start of a string in the data segment. That is very unlikely by
chance, but it does not prove what each opcode does. The game was not run.

**Where text lives.**
- *Inline messages*: opcode `0x48` (`talk`) and `0x8E` (`push_expstr`) are followed
  by the message bytes and a `00`. This is the text in the `translation/` CSVs.
- *Data strings*: `push_str` (`0x88`) points into the data segment. Some of the
  text is here, in other places, and our CSVs have not listed all of it yet.
- Inside a message, a few bytes are escape codes: `14 nn 00` is `[VARn]`
  (escape 20, 16-bit operand), `16` is a bare escape (wrapped around `[WORDn]`
  and some `[NYA]`), `17 xx 00` is escape 23 with operand `xx` (`[NYA]`=`17`,
  `[KERO]`=`1A`, `[TICxx]` for `18`, `19`, `1B`). Escape 27 (`1B`, 16-bit
  operand) appears once per file, in the message ending `個 覚えたんだ` ("I learned
  N things"): probably a number placeholder, with a different operand in each
  file, and `ksc_extract.py` does not handle it. Escapes 21 and 24-26 were not seen.
  The J2ME engine uses some escapes for text size and colour; the PSP game has none
  of that.

**What precedes a message.** The common "emotion" pattern is
`push_i8 NN; push_nil; yield 0x22, 2; talk "..."`. So `NN` is the first argument
of a built-in call (id `0x22`), most likely an animation or expression id, which
matches the `ANM_xxx;` lines in the source of a related game. Other built-ins
use `yield <id>, <argc>`; for example `yield 0x11, 1` takes one argument.

**PSP differences from the 2003 table.** Opcode `0x25` (`callgroup2`) takes a
24-bit operand that is *not* an address: it is repeated (one value 29 times in
`NEKO.KSC`) and often points into the middle of an instruction. Opcode `0x71`
takes a 16-bit operand. Opcodes `0x03` and `0x7d` exist and take none. Opcode `0xd8` (`ROBO.KSC` only, once) takes a 16-bit operand. Everything
else matches the 2003 table. All five scripts (NEKO, KAERU, USAGI, ROBO, INU) disassemble with 0 decode errors and 0 validation problems; the game itself was not run.

**Lengthening text.** Possible in principle, not built. Every code address would
have to be relocated: the operands of `jmp`, `jz`, `jnz`, `foreach`, `frame_push`,
`call`, `jsr`, `push_func` and `call_wh`, the destinations in `switch` chains,
the function values in the variable tables, and the entry point. Data-segment
strings need the data offsets in `push_str` and in string values fixed too, and
the data segment may hold arrays of values (not checked). Do not patch text
longer than its original until a rebuilder exists and has been tested in a
running game.

**Known gaps.**
- `scripts/ksc_extract.py` still finds strings by scanning bytes. Compared with
  the disassembly it lists about 1,200 false starts inside data strings (per
  file), misses 398 (NEKO) and 690 (KAERU) inline messages, and misses about 290
  referenced data strings in NEKO. Moving it onto `ksc_dis.py` would give an exact
  list. Until then the CSV row set is incomplete and has some duplicates.
- Only `NEKO.KSC` and `KAERU.KSC` were tested. `ROBO`, `USAGI` and `INU` are untested.
- `BOOT.BIN` is a PSP relocatable PRX (Allegrex MIPS) loaded at `0x08804000`.
  Addresses from a Ghidra project based at 0 map to `0x08804000 + address`. The KSC
  object constructor is at `0x0881B7F8`; it stores the virtual path
  `/PSP_GAME/USRDIR/data/ksc/neko.ksc` (`DATA.BP` is mounted as that folder) and the
  object in a global at `0x08910DC4`. A function at `0x08820184` dispatches 81
  host commands through a jump table at `0x088DCF48`. The loop that reads
  KSC bytes in `BOOT.BIN` has not been found, and is no longer needed to read the format.

## Text formatting for in-game display

The PSP screen is narrow and the font is proportional. `scripts/char_widths.txt`
has per-character pixel widths and `scripts/word_wrap.py` wraps text to fit.
Control codes that appear in extracted text must be preserved exactly; they are
byte sequences the game interprets, not literal text.

| Placeholder | Bytes | Size | Meaning |
|---|---|---|---|
| `[WORDn]` | `16 14 nn 00 16` | 5 | Inserted word (n = slot) |
| `[VARn]` | `14 nn 00` | 3 | Inserted value (n = slot) |
| `[NYA]` | `17 17 00` | 3 | Toro's catchphrase (meow). Other pets use their own sound. |
| `[KERO]` | `17 1A 00` | 3 | Ricky's catchphrase (ribbit), `KAERU.KSC` only |
| `[TICxx]` | `17 xx 00` | 3 | Speech tic or verbal-ending variant. Ricky uses `18`, `19` and `1B`; the `xx` is the hex operand. The meaning is a guess from context. |
| `[LR]` | `0A` | 1 | Line return |
| `♥` | `85 40` | 2 | Heart |
| `[WORDNYA]` | `16 17 17 00 16` | 5 | `[NYA]` wrapped in the `16 ... 16` pair, same shape as `[WORDn]`. The name is a guess. |
| `<16>` | `16` | 1 | Not a code. `16` is the open/close half of a wrapper (`[WORDn]`, `[WORDNYA]`). The decompiler also names `16 17 18 00 16` (INU, twice) `[WORDTIC18]` and would name a wrapped `[KERO]` `[WORDKERO]`; those two are not in the table or extractor yet. A few unpaired `16` bytes exist (1 in NEKO near offset 0x184CA, 3 in INU); they stay `<16>`. |

`04` is not a code either. It only appears as the last byte of a string, so `04 00` is a terminator variant. The CSVs leave it out and note "Ends with the 04 00 terminator variant" in `developer_comments`; the exporter must write it back.

`scripts/extract_ksc_strings.py` is the older extractor and documents the first
codes. `scripts/ksc_extract.py` is the newer one: it also writes spreadsheets
with byte-length formulas and handles the codes above. `scripts/ksc_dis.py` is a
disassembler: `python3 scripts/ksc_dis.py NEKO.KSC -o NEKO.kasm` writes a listing
and reports any decode or jump-target problems. `scripts/ksc_decompile.py` turns the
listing into readable KS-style pseudo code (`say "...";`, `sys_22(52, nil);`, `goto`), or with `--dialogue` just the spoken lines grouped by function. Control flow is not rebuilt into if/else. Five names are guesses from how they are used: `emotion(n)` (built-in `0x22`), `choose(...)` (`0x21`), `wait_key()` (`0x23`), `random(n)` (`0x11`) and `wait(n)` (the `div` opcode with one operand). All other built-ins print as `sys_XX(...)`. `result` holds the return value of the previous call (it was called `acc` in earlier output; `push_acc` is still the disassembler's opcode name). The game's own glyphs `85 40` (♥) and `85 43` (©) are not valid cp932, so decode text with `ksc_dis.decode_sj()`, not a plain `.decode('cp932')`.

`shiftjis.tbl` defines the bracket codes for Atlas: `[LR]`, `[NYA]`, `[KERO]`, `[TIC18]`, `[TIC19]`, `[TIC1B]`, `[WORDNYA]`, `[WORD0]`-`[WORD15]`, `[VAR0]`-`[VAR15]`. `16` and `04` have no table entries (see above). If a script uses a code that is not in the table, add it there (keep CRLF) and in `scripts/ksc_extract.py`. `[VARn]` above 12 and escape 27 (`1B nn nn`) were not seen in the scripts we have.

## Testing

**You probably cannot run a full end-to-end build without a copy of the game.**
State clearly what you did and did not verify rather than implying a change is
tested against the real ISO.

What you can always run without the game (only Python 3.8+ and POSIX `sh`/`dash` needed):

```sh
sh -n build.sh && dash -n build.sh                          # POSIX syntax check
python3 -m unittest discover -s scripts -p "test_*.py" -v   # Pure-Python toolchain tests
python3 weblate/test_ksc_bytes_check.py                     # Weblate byte-limit check
```

If you have the original Japanese ISO locally, you can also run the optional
real-game texture cross-check and a full `python3 build.py path/to/game.iso --no-launch`
build (clean up `build/`, `extract/`, `insert/` afterwards and never commit game data):

```sh
DDI_ISO_PATH="/path/to/Doko Demo Issho (Japan).iso" python3 scripts/test_png_to_gim.py -v
```

Clean up any temporary directories you create.

## Pull requests

- Keep changes focused. Build system, translations and textures are separate
  concerns and separate PRs.
- Say what you tested and what you could not test.
- Translation text now lives in `translation/*.csv`. Edit it through Weblate where
  possible. If you submit text directly, see [AI_POLICY.md](./AI_POLICY.md).
- Do not add yourself to the README credits in the same PR as a code change;
  ask the repository owner.

## Tone

This is a hobby project about a game where a cat asks you how your day was. The
README and comments are friendly and plain-spoken. Match that. Explain things
the way you would to a contributor who is good at Japanese but new to romhacking,
or good at C but new to Japanese, because both show up here.
