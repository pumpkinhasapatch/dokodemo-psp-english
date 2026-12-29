# AGENTS.md

Instructions for AI coding agents working in this repository.

Read [AI_POLICY.md](./AI_POLICY.md) as well. It explains how the project uses
machine translation, where the translated text actually lives, and why the
artwork is not AI-generated. This file covers the technical details of working
in the codebase.

The guides for people are in [docs/](./docs/README.md). When you change how something
works, update the page that describes it.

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
| `build.cmd` | Windows build script (batch). The reference implementation. |
| `build.sh` | Linux build script (POSIX `sh`). Should match `build.cmd` in behaviour. |
| `patches/` | Atlas text scripts. `boot.txt` and per-character message files. |
| `patches/ime/` | English keyboard patch: `boot_ime_patch.asm` (Windows, armips), `boot_ime_patch.xdelta` (Linux) and two dictionaries for `DATA.BP`. |
| `docs/` | Guides for players, translators and developers. |
| `translation/` | Weblate CSV files for the `.KSC` message scripts. The planned **source of truth** for translated text; they do not reach the build yet. See "Translation CSVs and Weblate". |
| `weblate/` | Weblate setup script and the optional byte-limit check. Not part of the build. |
| `textures/GUI/` | English UI textures as `.png`, in per-menu folders. Exported from private vector sources, not edited in place. |
| `xmb/` | Game icon and background shown in the XMB / PPSSPP menu. |
| `patches/pool/` | Toro's extra lines, applied by `scripts/pool_build.py` (not Atlas). Highest priority of the pool layers, `toro_*.txt` A-Z, later wins. |
| `patches/pool_base/`, `patches/pool_base_long/` | Lowest-priority base layer: unreviewed machine translation for the rest of Toro. Replace entries by putting reviewed text in `patches/pool/`. |
| `scripts/pool_build.py` | Last build step, run by `build.sh`/`build.cmd`: long-text pool, `NEKO.DIC` words, 16-character word limit. Python 3 standard library only, no new dependencies. |
| `scripts/` | Python and batch helpers (`ksc_pool.py`, `fix_msgs.py`, `gen_msg_block.py`, `check_patches.py`, ...). See `docs/`. **All project-written Python goes here.** |
| `tools/` | Third-party programs. Vendored, licensed separately, do not modify. Never put project scripts here. |
| `shiftjis.tbl` | Shift-JIS character table used by Atlas for text encoding. |
| `build/`, `extract/`, `insert/` | Generated at build time. Gitignored. |

`textures/GUI/README.txt` maps the cryptic folder names to the menus they belong
to (`ENIKKI` = Diary, `SOFTKEY` = on-screen keyboard, and so on).

## Hard rules

These cause real breakage. Check them before changing anything.

1. **Line endings are load-bearing.** `.gitattributes` enforces CRLF for
   `patches/*.txt`, `*.cmd`, `*.bat`, `*.cfg` and `shiftjis.tbl`, and LF for
   `*.sh`. Atlas versions before 1.12 hang on LF table files. If you generate a
   file in `patches/`, write `\r\n`.

2. **Filenames inside `build/` are case-sensitive on Linux.** The game files are
   uppercase (`PSP_GAME/SYSDIR/BOOT.BIN`, `ICON0.PNG`). Note that `xmb/ICON0.png`
   is lowercase in the repo and becomes `ICON0.PNG` when copied. Do not
   "normalise" these.

3. **GIM images must keep the original width, height and file size.** The game
   and the `bpar` archiver both assume this. `bpar` has known bugs that corrupt
   DATA.BP when a replacement file changes size. See `tools/bpar/README.md`.

4. **Do not modify anything in `tools/`.** It is vendored third-party code under
   separate licenses, marked `linguist-vendored`. GimConv in particular is
   proprietary Sony freeware. Python helpers belong in `scripts/`, not here.

5. **Do not add new dependencies.** The toolchain is fixed: Atlas, bpar, GimConv,
   pngquant, 7-Zip, armips, xdelta3, Python 3.8+ (standard library only) and Wine. If a change seems to need something else, that is a
   signal the approach is wrong. (Weblate is a hosting service for the
   translation CSVs, not a build dependency. `scripts/ksc_extract.py` needs
   `openpyxl` only when writing `.xlsx`; CSV output needs nothing extra.)

6. **Never commit game data.** No ISOs, no `.KSC`/`.DIC`/`.GIM` files, no
   `build/`, `extract/` or `insert/` contents. `.gitignore` covers these; do not
   weaken it. The game is copyrighted and the project does not distribute it.
   The CSVs in `translation/` hold only the text strings, which is intentional.
   Do not add raw bytes, whole script dumps or other extracted files next to them.

## The two build scripts must stay in sync

`build.cmd` (Windows) and `build.sh` (Linux) do the same job. `build.cmd` is the
reference. If you change one, check whether the other needs the same change, and
say so if you deliberately leave them different.

Both scripts do these steps. The order of steps 3 to 6 differs slightly between them.

1. Verify the ISO's MD5 against `a7d8ff8050ac0d1fd6b0d5970eecbd8d`.
2. Extract the ISO into an empty `build/` with 7-Zip. `build.cmd` always clears
   `build/` first. `build.sh` clears it only when it has an ISO; without one it
   patches the files already there.
3. Copy the three `xmb/` files over the game's icon and background.
4. Apply the English keyboard patch to `BOOT.BIN` and insert its two dictionaries
   into `DATA.BP`. **The two scripts use different patches here:** armips with the
   `.asm` file on Windows, xdelta3 with the `.xdelta` file on Linux. They do not
   change exactly the same bytes (see "Star signs" in `docs/KNOWN_ISSUES.md`).
5. Apply `patches/boot.txt` to `BOOT.BIN` with Atlas, after the keyboard patch.
   Generate `patches/param.txt` with the build date and apply it to `PARAM.SFO`.
6. Copy `BOOT.BIN` over `EBOOT.BIN`. Do not delete `EBOOT.BIN`: real consoles need it.
7. Extract the `.KSC`/`.DIC` text files from `DATA.BP` with bpar into `extract/`,
   unless they are already there.
8. Copy them to `insert/`, apply the per-character Atlas patches, write them back.
9. Convert `textures/**/*.png` to `.GIM`: pngquant to 8-bit alpha PNG first, then
   GimConv with `-bpp4 -N`, then insert with bpar and delete the temporary files.
10. Run `scripts/pool_build.py`: long text, `NEKO.DIC` and the typed-word limit.
11. Launch the `build/` folder in PPSSPP if it is installed.

### Character name mapping

The game's internal filenames are the animal in Japanese; the patch files use
the character's English name. Both scripts hardcode this mapping:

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
- `set -e` is on. Commands that may fail need explicit handling.
- Check for missing programs with `command -v`, accumulate into `error=1`, and
  exit before touching `build/` so the user gets one complete list.
- Quote all paths. Game folders and ISO filenames can contain spaces.
- Use `printf` rather than `echo` for anything with escapes or variables.
- `find ... -exec sh -c '...' sh {} +` is the established pattern for batch work.
  Variables used inside those subshells must be `export`ed.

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
- `#FIXEDLENGTH(n,0)` is the space available in bytes, not counting the terminator.
  **English text must fit the original Japanese text's byte length**, except in
  Toro's files, where `scripts/pool_build.py` handles longer lines. The
  `Byte limit` in the CSVs does count the terminator, so it is one higher.
- `<END>` terminates a string. `[LR]` is a line return.
- Keep the `//` comment with the original Japanese where it exists. It is how
  reviewers check the translation.
- `patches/param.txt` is **generated by the build scripts on every run** and is
  gitignored. Do not edit it or commit it.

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

`patches/pool/toro_msgfix.txt` is generated too, by `scripts/fix_msgs.py`. Rerun that
script after editing Toro's speech bubbles.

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

**What we checked.** With the opcode table in `ksc_dis.py`, all five scripts
decode from start to end with every jump and call landing on an instruction
boundary. All 1,348 (NEKO) and 1,337 (KAERU) function values in the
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
else matches the 2003 table.

**Lengthening text.** Inserting bytes would move every code address after them, so
nothing does that. Instead `scripts/ksc_pool.py` appends long text to the end of
the file and jumps to it with opcode `0x10`, or repoints the string reference. The
build does this for `NEKO.KSC` only. For the other scripts, do not write text
longer than the original. See `docs/LONG_TEXT_POOL.md`.

**Known gaps.**
- `scripts/ksc_extract.py` still finds strings by scanning bytes. Compared with
  the disassembly it lists about 1,200 false starts inside data strings (per
  file), misses 398 (NEKO) and 690 (KAERU) inline messages, and misses about 290
  referenced data strings in NEKO. Moving it onto `ksc_dis.py` would give an exact
  list. Until then the CSV row set is incomplete and has some duplicates.
- That comparison was only done for `NEKO.KSC` and `KAERU.KSC`.
- `BOOT.BIN` is a PSP relocatable PRX (Allegrex MIPS) loaded at `0x08804000`.
  Addresses from a Ghidra project based at 0 map to `0x08804000 + address`. The KSC
  object constructor is at `0x0881B7F8`; it stores the virtual path
  `/PSP_GAME/USRDIR/data/ksc/neko.ksc` (`DATA.BP` is mounted as that folder) and the
  object in a global at `0x08910DC4`. A function at `0x08820184` dispatches 81
  host commands through a jump table at `0x088DCF48`. The loop that reads
  KSC bytes in `BOOT.BIN` has not been found, and is no longer needed to read the format.

## Text formatting for in-game display

The PSP screen is narrow and the font is proportional. `scripts/char_widths.txt`
has per-character pixel widths and `scripts/fix_msgs.py` wraps
Toro's speech bubbles to fit (124 px). `scripts/word_wrap.py` is an older version.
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

`scripts/extract_ksc_strings.py` is the older extractor. It documents the first
codes but does not run on Python 3. `scripts/ksc_extract.py` is the newer one: it also writes spreadsheets
with byte-length formulas and handles the codes above. `scripts/ksc_dis.py` is a
disassembler: `python3 scripts/ksc_dis.py NEKO.KSC -o NEKO.kasm` writes a listing
and reports any decode or jump-target problems. `scripts/ksc_decompile.py` turns the
listing into readable KS-style pseudo code (`say "...";`, `sys_22(52, nil);`, `goto`), or with `--dialogue` just the spoken lines grouped by function. Control flow is not rebuilt into if/else. Five names are guesses from how they are used: `emotion(n)` (built-in `0x22`), `choose(...)` (`0x21`), `wait_key()` (`0x23`), `random(n)` (`0x11`) and `wait(n)` (the `div` opcode with one operand). All other built-ins print as `sys_XX(...)`. `result` holds the return value of the previous call (it was called `acc` in earlier output; `push_acc` is still the disassembler's opcode name). The game's own glyphs `85 40` (♥) and `85 43` (©) are not valid cp932, so decode text with `ksc_dis.decode_sj()`, not a plain `.decode('cp932')`.

`shiftjis.tbl` defines the bracket codes for Atlas: `[LR]`, `[NYA]`, `[KERO]`, `[TIC18]`, `[TIC19]`, `[TIC1B]`, `[WORDNYA]`, `[WORD0]`-`[WORD15]`, `[VAR0]`-`[VAR15]`. `16` and `04` have no table entries (see above). If a script uses a code that is not in the table, add it there (keep CRLF) and in `scripts/ksc_extract.py`. `[VARn]` above 12 and escape 27 (`1B nn nn`) were not seen in the scripts we have.

## Testing

**You probably cannot run a full build.** It needs a copy of the game, plus Wine
with 32-bit support for Atlas and GimConv. State clearly what you did and did not
verify rather than implying a change is tested.

What you can always do:

```sh
sh -n build.sh && dash -n build.sh    # POSIX syntax check
```

What you can do without the game: exercise the script's logic in a temporary
directory with stub executables on `PATH` in place of `wine`, `bpar` and `7zz`.
This verifies control flow, error handling and cleanup. It does **not** verify
that the resulting game works.

`pngquant` can be tested for real against the repo's own textures, since they
are committed:

```sh
pngquant --force 16 -o /tmp/out.png textures/GUI/MAIN_MENU/MENU1.png
file /tmp/out.png     # expect a paletted PNG
```

The Weblate byte-limit check has its own test. It reads the committed CSVs, so
it runs without the game. Run it from the repo root:

```sh
python3 weblate/test_ksc_bytes_check.py
```

Clean up any temporary directories you create.

## Pull requests

- Keep changes focused. Build system, translations and textures are separate
  concerns and separate PRs.
- Say what you tested and what you could not test.
- Text that should appear in the game now has to go in `patches/`. An edit to
  `translation/*.csv` alone does not reach the build yet. If you submit text directly, see [AI_POLICY.md](./AI_POLICY.md).
- Do not add yourself to the README credits in the same PR as a code change;
  ask the repository owner.

## Tone

This is a hobby project about a game where a cat asks you how your day was. The
README and comments are friendly and plain-spoken. Match that. Explain things
the way you would to a contributor who is good at Japanese but new to romhacking,
or good at C but new to Japanese, because both show up here.
