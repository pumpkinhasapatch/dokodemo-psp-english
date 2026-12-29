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
| `build.py` | The build script for Windows, Linux and macOS (Python 3.8+, standard library only). The only place the build steps live. |
| `build.cmd`, `build.sh` | Thin wrappers that find Python and run `build.py`. Keep them that small. |
| `patches/` | Atlas text scripts. `boot.txt` and per-character message files. |
| `translation/` | Weblate CSV files for the `.KSC` message scripts. The **source of truth** for translated text. See "Translation CSVs and Weblate". |
| `weblate/` | Weblate setup script and the optional byte-limit check. Not part of the build. |
| `textures/GUI/` | English UI textures as `.png`, in per-menu folders. Exported from private vector sources, not edited in place. |
| `xmb/` | Game icon and background shown in the XMB / PPSSPP menu. |
| `patches/pool/` | Toro's extra lines, applied by `scripts/pool_build.py` (not Atlas). Highest priority of the pool layers, `toro_*.txt` A-Z, later wins. |
| `patches/pool_base/`, `patches/pool_base_long/` | Lowest-priority base layer: unreviewed machine translation for the rest of Toro. Replace entries by putting reviewed text in `patches/pool/`. |
| `scripts/pool_build.py` | Last build step, run by `build.py`: long-text pool, `NEKO.DIC` words, 16-character word limit. Python 3 standard library only, no new dependencies. |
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
   pngquant, 7-Zip and Wine. If a change seems to need something else, that is a
   signal the approach is wrong. (Weblate is a hosting service for the
   translation CSVs, not a build dependency. `scripts/ksc_extract.py` needs
   `openpyxl` only when writing `.xlsx`; CSV output needs nothing extra.)

6. **Never commit game data.** No ISOs, no `.KSC`/`.DIC`/`.GIM` files, no
   `build/`, `extract/` or `insert/` contents. `.gitignore` covers these; do not
   weaken it. The game is copyrighted and the project does not distribute it.
   The CSVs in `translation/` hold only the text strings, which is intentional.
   Do not add raw bytes, whole script dumps or other extracted files next to them.

## One build script

`build.py` does the whole build on every platform. `build.cmd` and `build.sh` only
start it, so a change to the build is made once, in `build.py`. Programs are started
only through `scripts/run_tool.py` (argument lists, no shell, an allowlist of programs).
Windows runs the bundled `.exe` tools directly; Linux and macOS run them with Wine.

`build.py`, in order:

1. Verify the ISO's MD5 against `a7d8ff8050ac0d1fd6b0d5970eecbd8d`.
2. Clear `build/` and extract the ISO into it with 7-Zip.
3. Copy the three `xmb/` files over the game's icon and background.
4. Apply the English IME patch: `patches/ime/boot_ime_patch.asm` to `BOOT.BIN` with
   armips, then insert the two dictionaries from `patches/ime/GUI/DIC/` into `DATA.BP`
   with bpar. (bpar needs the name as `./GUI/DIC/NAME`; without the `./` it hangs on Windows.)
5. Apply `patches/boot.txt` to `BOOT.BIN` with Atlas.
6. Generate `patches/param.txt` with the build date and apply it to `PARAM.SFO`.
7. Make the game load the modified boot file: copy `BOOT.BIN` over `EBOOT.BIN`.
8. Extract the `.KSC`/`.DIC` text files from `DATA.BP` with bpar, into `extract/`.
9. Copy them to `insert/`, apply the per-character Atlas patches, write them back.
10. Convert `textures/**/*.png` to `.GIM`: pngquant to 8-bit alpha PNG first, then
    GimConv with `-bpp4 -N`, then insert with bpar and delete the temporary files.
11. Run `scripts/pool_build.py` (long text, 16-character typed words, extra translations).

The old scripts also started PPSSPP when it was installed; `build.py` does not.

### Character name mapping

The game's internal filenames are the animal in Japanese; the patch files use
the character's English name. `build.py` hardcodes this mapping (`CHARACTERS`):

| Patch file prefix | Game file | Character |
|---|---|---|
| `toro` | `NEKO.KSC` | Toro (cat) |
| `suzuki` | `ROBO.KSC` | Suzuki (robot) |
| `jun` | `USAGI.KSC` | Jun (rabbit) |
| `pierre` | `INU.KSC` | Pierre (dog) |
| `ricky` | `KAERU.KSC` | Ricky (frog) |

`toro_dictionary.txt` is special: it patches `NEKO.DIC`, not `NEKO.KSC`.

## Script conventions (`build.py`)

- Python 3.8+, standard library only. No new dependencies.
- Check for missing programs up front (`check_tools`) and list everything missing in one
  message, before `build/` is touched.
- A failed step raises `BuildError` with a message the user can act on.
- `build.sh` stays POSIX `sh`, not bash: validate with both `sh -n build.sh` and `dash -n build.sh`.
- Pass paths as list items, never build shell strings. Game folders and ISO filenames can contain spaces.

**You probably cannot run a full build.** It needs a copy of the game, plus Wine
with 32-bit support for Atlas and GimConv. State clearly what you did and did not
verify rather than implying a change is tested.

What you can always do:

```sh
sh -n build.sh && dash -n build.sh    # POSIX syntax check of the wrapper
python3 -m py_compile build.py        # syntax check of the build script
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
- Translation text now lives in `translation/*.csv`. Edit it through Weblate where
  possible. If you submit text directly, see [AI_POLICY.md](./AI_POLICY.md).
- Do not add yourself to the README credits in the same PR as a code change;
  ask the repository owner.

## Tone

This is a hobby project about a game where a cat asks you how your day was. The
README and comments are friendly and plain-spoken. Match that. Explain things
the way you would to a contributor who is good at Japanese but new to romhacking,
or good at C but new to Japanese, because both show up here.
