# Building

`build.py` (or the `build.cmd` / `build.sh` wrappers) does everything in one go. The build has two parts:

1. **Base patch and textures:** extracts the ISO, applies the English IME patch and fixed-length text scripts, converts PNG textures to PSP GIM, and writes everything into `DATA.BP`. Fixed-length Atlas scripts can only write text that is **no longer than the Japanese original**.
2. **`scripts/pool_build.py`**, run automatically at the end: adds what fixed-length patching cannot do — lines longer than the original, Toro's string-table and word-list text, and the 16-character typed-word limit.

## Requirements

**Python 3.8+** (standard library only — nothing is installed with `pip`) and your own copy of the original Japanese PSP `.iso`. No game data is in this repository.

## Running the build

```sh
git clone https://github.com/pumpkinhasapatch/dokodemo-psp-english.git
cd dokodemo-psp-english
python3 build.py path/to/game.iso
```

Or use the platform wrappers:
- **Windows:** put your `.iso` in the project folder and run `.\build.cmd` (or double-click it).
- **Linux / macOS:** `./build.sh path/to/game.iso` (pass `--no-launch` to skip opening PPSSPP).

Then open the `build` folder in PPSSPP (Load Directory), or `build/PSP_GAME/SYSDIR/EBOOT.BIN`. Start a new game or a save made with the patched build, not an old save state.

To run only the last step again (for example after editing a patch file in `patches/pool/`), use `python3 scripts/pool_build.py` (close PPSSPP first).

## What `pool_build.py` does

1. Raises the typed-word limit in `BOOT.BIN` and copies it to `EBOOT.BIN` (see [TYPED_WORD_LIMIT.md](TYPED_WORD_LIMIT.md)). Nothing else in `BOOT.BIN` is touched, so it works on top of the English IME patch.
2. Rebuilds Toro's `NEKO.KSC` from the **original** (`extract/NEKO.KSC`) with all of Toro's patch files, moving long lines into the pool (see [LONG_TEXT_POOL.md](LONG_TEXT_POOL.md)), and writes it back into `DATA.BP`.
3. Rebuilds `NEKO.DIC` (Toro's word list) from the original with the English words.

It is safe to run twice: it always starts from the original files, never from its own output. `DATA.BP` is backed up first and restored if anything fails, and the result is read back and checked.

## Options

| Option | Effect |
|--------|--------|
| `--word-max N` | Typed-word limit, 8 to 16. Default 16 (the original game: 8). |
| `--no-base` | Leave out both machine-translated base layers (untranslated Japanese remains where only they cover it). |
| `--no-base-long` | Leave out only the base layer that makes `NEKO.KSC` larger. |
| `--no-dic` | Do not touch `NEKO.DIC`. |
| `--hooks` | Old long-text method with two `BOOT.BIN` handlers. Do not combine with the IME patch. |
| `--build DIR`, `--extract DIR` | Use other folders than `build/` and `extract/`. |

Run `python scripts/pool_build.py --help` for the full list.

## Troubleshooting

- **`PermissionError` / WinError 32:** PPSSPP (or Explorer preview) has the files open. Close it and run again.
- **`character 'X' is not in shiftjis.tbl`:** a patch line uses a character the game font table lacks (`>`, `<`, the em dash, `〜`). Use `^`, `-`, `～` or reword. The message names the file.
- **Old text still shows:** build from a fresh clone. Stale files in `patches/` or `build/` from an older checkout are picked up.
- **`DATA.BP` / missing file errors:** run `build.py` (`build.cmd` / `build.sh`) first; `pool_build.py` needs `build/` and `extract/` from it.

## Security scanners

Starting other programs goes through one helper, `scripts/run_tool.py`. It runs argument lists only (no shell) and restricts `run()` to the running Python or scripts inside `scripts/` (plus launching an installed PPSSPP binary if requested). Static analysers (Codacy, Bandit, Semgrep) flag any subprocess call; those calls are audited and marked in `scripts/run_tool.py`.

## Checking patch files

```
python3 scripts/check_patches.py patches/*.txt --summary
python3 scripts/check_patches.py --pool patches/pool/*.txt patches/pool_base*/*.txt --summary
```

The first checks Atlas files (length overflow, overlap, dropped `[WORDn]` codes). `--pool` is for files used by `pool_build.py`, where long text is expected and only the other checks apply.
