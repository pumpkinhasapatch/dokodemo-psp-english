# Known issues

Something not listed here? Please [open an issue](https://github.com/pumpkinhasapatch/dokodemo-psp-english/issues/new). A screenshot helps a lot.

Last checked against the source code on 2 January 2027.

## What is translated

| Part of the game | Status |
|---|---|
| Toro | Dialogue, diary, items and word list are in English. About 8,800 of 14,600 lines come only from the unreviewed base translation, and many of the others are unreviewed too |
| Suzuki, Jun, Pierre | A few lines each: 17, 13 and 29 |
| Ricky | Nothing yet |
| Menus and settings | Mostly English |
| Menu images | The ones in `textures/GUI/` |
| On-screen keyboard | English letters and word suggestions |

The original 3D models and most images outside the menus are unchanged, so some Japanese will be left even when the text is finished.

## What has been tested

The full build has been tested in **PPSSPP v1.20.4 on Windows** only. These have not been tested:

- A build with the long text and typed-word limit on a real PSP or PS Vita
- The Linux build with the long text, and with the keyboard patch now that it uses armips
- The English keyboard and long text played together for any length of time
- A complete playthrough

## Bugs

### Blood types may show wrong characters

The keyboard patch comes from the Chinese version and changes some Japanese characters in `BOOT.BIN`. `boot.txt` replaces the blood type labels afterwards, but other text it does not cover may still show the wrong characters.

### Text runs out of its box

Lines are wrapped for speech bubbles. Diary pages and item boxes are narrower, so text there can run past the edge. Diary entries were shortened to about 100 characters to help with this.

### Some dates are still in Japanese

The date at the top of a diary page was still shown as `12月3日` when it was last checked.

### Pierre's lines are cut off

8 of the lines in `pierre_excel.txt` are longer than their slots, and only Toro has the long-text system.

### Word slots that need checking

In these lines of `toro_messages.txt`, the English uses a different word slot from the Japanese. They may be right, but nobody has confirmed it in the game.

| Japanese has | English has | Lines |
|---|---|---|
| `[WORD1]` | `[WORD0]` | `$54A2`, `$6CF9`, `$7069`, `$851C6` |
| `[WORD0]` | `[WORD1]` | `$8513B`, `$85213`, `$85273` |

### Lines the build skips

These have a `#FIXEDLENGTH` that does not match the game: `$986A`, `$B70B`, `$89FF4` and `$C7F7`. Some are translated in another file. Seven others start with stray bytes. `pool_build.py` lists every line it skips.

## Text extraction

`ksc_extract.py`, which made the CSV files, finds text by searching for things that look like Japanese. The disassembler, `ksc_dis.py`, gives an exact list. Comparing the two shows that the CSV files:

- are missing 398 lines of dialogue for Toro and 690 for Ricky
- are missing about 290 of Toro's strings
- contain about 1,200 entries per script that start partway through a string

Suzuki, Jun and Pierre have not been compared.

Changing `ksc_extract.py` to use `ksc_dis.py` would fix this. It is best done before people start translating in Weblate, because it changes the list of lines.

## Jobs that would help

- A script that turns `translation/*.csv` into patch files. Without it, Weblate translations cannot reach the game.
- Long text for the other four characters.
- Choosing one Python build script to replace `build.cmd` and `build.sh` ([issue #16](https://github.com/pumpkinhasapatch/dokodemo-psp-english/issues/16)).
- One `dvs_tool.py` in `scripts/`, instead of several copies that do not match.
- The exact width of the diary page and item boxes.
- Filling in the unknown parts of the [DVS](FILE_FORMATS.md#dvs-models) and [DAK](FILE_FORMATS.md#dak-animations) formats, and a converter for DAK.
- Fixing the [scripts with problems](SCRIPTS.md#scripts-with-problems), or removing them.
