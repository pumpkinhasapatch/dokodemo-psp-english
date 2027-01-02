# Scripts

Every helper script in `scripts/` and `weblate/`. Run them from the project folder unless it says otherwise. On Linux, use `python3` instead of `python`.

"Needs the game" means the script reads files the build extracts from your ISO, such as `extract/NEKO.KSC`.

## Building

| Script | What it does | Needs |
|---|---|---|
| `pool_build.py` | Last step of the build. Adds Toro's long lines and word list, and raises the typed-word limit. [Options](BUILDING.md#the-last-step-pool_buildpy) | A finished build |
| `ksc_pool.py` | The long-text engine used by `pool_build.py` | The game |
| `run_tool.py` | Starts other programs for the scripts above. It only runs Python, `sh`, and programs in `tools/` or `scripts/`. Not run directly | |

## Editing and checking text

| Script | What it does | Needs |
|---|---|---|
| `check_patches.py` | Finds lines that are too long, overlap or have missing codes | |
| `fix_msgs.py` | Wraps Toro's speech bubbles and writes `patches/pool/toro_msgfix.txt` | The game |
| `rewrap.py` | Wraps lines in the files you name, without making them longer | |
| `gen_msg_block.py` | Turns `OFFSET\|English` lines into a patch file, for bubbles and prompts | The game |
| `gen_pool_block.py` | The same, for string-table text such as the diary and items | The game |
| `excel_to_atlas.py` | Converts a spreadsheet to an Atlas script | `pandas`, `openpyxl` |
| `atlas_to_excel.py` | Converts an Atlas script to a spreadsheet | `openpyxl` |

`check_patches.py` reports these problems:

| Code | Meaning |
|---|---|
| `OVERFLOW` | The English is longer than its slot |
| `OVERLAP` | The line runs into the next one |
| `CODES` | `[WORDn]` or `[VARn]` codes differ from the Japanese |
| `JAPANESE` | There is still Japanese in the text |
| `WIDTH` | A row is wider than the box. Measured against speech bubbles, so expect false alarms for other text |
| `LENGTH?` | `#FIXEDLENGTH` does not match the Japanese comment |
| `NYAKERO` | `[NYA]` or `[KERO]` is in one language but not the other. For information only |

Add `--summary` for totals only, or `--csv report.csv` to save the list. It exits with an error if it finds `OVERFLOW`, `OVERLAP` or `CODES`.

## Reading KSC scripts

| Script | What it does | Needs |
|---|---|---|
| `ksc_dis.py` | Lists every instruction in a script and checks that all jumps are valid | The game |
| `ksc_decompile.py` | Turns a script into something closer to readable code. `--dialogue` prints only the spoken lines | The game |
| `ksc_extract.py` | Exports the text to a spreadsheet or CSV | The game. `openpyxl` for `.xlsx` |

```
python scripts/ksc_dis.py extract/NEKO.KSC -o NEKO.kasm
python scripts/ksc_decompile.py extract/NEKO.KSC --dialogue -o NEKO.dialogue.txt
python scripts/ksc_extract.py extract/NEKO.KSC -o NEKO_text.xlsx
```

The output contains the game's script, so do not commit it.

## Character models

| Script | What it does | Needs |
|---|---|---|
| `insert_models.py` | Puts models from `models/` into a finished build. [How to use it](../models/README.md) | A finished build |
| `dvs_tool.py` | Converts DVS models to GLB, OBJ, PLY or STL, and puts edited ones back | `numpy` |

Some folders in `models/` have their own, newer `dvs_tool.py`. It can also replace whole meshes, convert GIM textures and read Blender and FBX files. It needs `numpy` and `Pillow`, and `bpy` for Blender and FBX files. The copy in `models/jake_pierre` is the newest. It changes the direction of joint rotations to match the game, and the other copies do not have that change yet.

The other scripts in `models/` were each written to build one particular model.

## Weblate

| Script | What it does | Needs |
|---|---|---|
| `scripts/build_weblate_csv.py` | Turns a `ksc_extract.py` spreadsheet into the CSV files in `translation/` | `openpyxl`, and a folder named `translation/exports` |
| `weblate/setup_weblate.py` | Creates the Weblate project. Only shows what it would do unless you add `--apply` | A Weblate server and API token |
| `weblate/ksc_bytes_check.py` | Adds a length check to a self-hosted Weblate server | Weblate |
| `weblate/test_ksc_bytes_check.py` | Tests that length check | |

**`build_weblate_csv.py` writes every translation as empty.** Do not run it over CSV files that already have translations in them.

## Testing the long-text system

| Script | What it does | Needs |
|---|---|---|
| `make_pool_test.py` | Builds a small test version of the game with some very long lines | An ISO |
| `verify_ksc_pool.py` | Runs the game's own code in an emulator and compares long lines with normal ones | The game, `unicorn` |

## Scripts with problems

| Script | Problem | Use instead |
|---|---|---|
| `extract_ksc_strings.py` | Does not start in Python 3 | `ksc_extract.py` |
| `extract_all.cmd` | Puts its folder paths together wrongly, so it cannot find bpar or `DATA.BP`. It also does nothing if `extract/NEKO.KSC` already exists, which is the case after any build | [bpar](FILE_FORMATS.md#using-bpar) |
| `models/L_suzuki/purple_robot.py` | Stops straight away, because it expects a `dvs_tool.py` in `models/` and there is none | Copy `models/jake_pierre/dvs_tool.py` there first (not tested) |
| `convert_tsv.cmd` | Passes text to `word_wrap.py` in a way it no longer reads | `excel_to_atlas.py` |
| `word_wrap.py` | Only works from inside `scripts/`, and breaks some lines earlier than it needs to | `fix_msgs.py` or `rewrap.py` |
| `width_check.cmd` | An unfinished experiment with sample text | `check_patches.py` |
