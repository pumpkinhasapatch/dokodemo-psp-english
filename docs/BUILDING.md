# Building

`build.cmd` / `build.sh` do everything in one go. The build has two parts:

1. **Atlas and textures** (the original build): extracts the game, runs Atlas with the hand-written patches, converts textures, repacks `DATA.BP`. Atlas can only write text that is **no longer than the Japanese original**.
2. **`scripts/pool_build.py`**, run automatically at the end: adds what Atlas cannot do: lines longer than the original, the string-table and word-list text, and the 16-character typed-word limit.

The scripts check for Python before they start, so a missing Python is reported at the beginning, not after the long part.

## Requirements

Everything the README lists, plus **Python 3.8+**. `pool_build.py` uses only the standard library. Nothing is installed with pip. You need your own copy of the game; no game data is in this repository.

## Windows

```
git clone https://github.com/pumpkinhasapatch/dokodemo-psp-english.git
cd dokodemo-psp-english
:: put your original game .iso in this folder
.\build.cmd
```

## Linux

```
./build.sh path/to/game.iso
```

Then open the `build` folder in PPSSPP (Load Directory), or `build/PSP_GAME/SYSDIR/EBOOT.BIN`. Start a new game or a save made with the patched build, not an old save state.

To run only the last step again (for example after editing a patch file), use `python scripts/pool_build.py` (close PPSSPP first).

## What `pool_build.py` does

1. Raises the typed-word limit and the player/pet name limit in `BOOT.BIN` and copies it to `EBOOT.BIN` (see [TYPED_WORD_LIMIT.md](TYPED_WORD_LIMIT.md) and [NAME_LIMIT.md](NAME_LIMIT.md)). Nothing else in `BOOT.BIN` is touched, so it works on top of the English IME patch.
2. Rebuilds Toro's `NEKO.KSC` from the **original** (`extract/NEKO.KSC`) with all of Toro's patch files, moving long lines into the pool (see [LONG_TEXT_POOL.md](LONG_TEXT_POOL.md)), and writes it back into `DATA.BP`.
3. Rebuilds `NEKO.DIC` (Toro's word list) from the original with the English words.

It is safe to run twice: it always starts from the original files, never from its own output. `DATA.BP` is backed up first and restored if anything fails, and the result is read back and checked.

## Options

| Option | Effect |
|--------|--------|
| `--word-max N` | Typed-word limit, 8 to 16. Default 16 (the original game: 8). |
| `--name-max N` | Player and pet name limit, 8 to 15 (English letters; Japanese characters count as two). Default 15. 4 keeps the original game's limit. |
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
- **`bpar` errors:** run `build.cmd`/`build.sh` first; `pool_build.py` needs `build/` and `extract/` from it.

## Security scanners

Starting other programs goes through one helper, `scripts/run_tool.py`. It runs argument lists only (no shell) and refuses anything except the running Python, `sh`, or a program inside `tools/` or `scripts/`. Static analysers (Codacy, Bandit, Semgrep) flag any subprocess call; the remaining ones are false positives for that reason and are marked in the code.

## Checking patch files

```
python3 scripts/check_patches.py patches/*.txt --summary
python3 scripts/check_patches.py --pool patches/pool/*.txt patches/pool_base*/*.txt --summary
```

The first checks Atlas files (length overflow, overlap, dropped `[WORDn]` codes). `--pool` is for files used by `pool_build.py`, where long text is expected and only the other checks apply.
