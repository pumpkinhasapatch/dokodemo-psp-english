# Known issues

Something not listed here? Please [open an issue](https://github.com/pumpkinhasapatch/dokodemo-psp-english/issues/new). A screenshot helps a lot.

Last checked against the source code on 29 December 2026.

## What is translated

| Part of the game | Status |
|---|---|
| Toro | Dialogue, diary, items and word list are in English. About 8,800 of 14,600 lines come only from the unreviewed base translation, and many of the others are unreviewed too |
| Suzuki, Jun, Pierre | A few lines each: 17, 13 and 29 |
| Ricky | Nothing yet |
| Menus and settings | Mostly English |
| Menu images | The ones in `textures/GUI/` |
| On-screen keyboard | English letters and word suggestions |

The 3D models and most images outside the menus are unchanged, so some Japanese will be left even when the text is finished.

## What has been tested

The full build has been tested in **PPSSPP v1.20.4 on Windows** only. These have not been tested:

- A build with the long text and typed-word limit on a real PSP or PS Vita
- The Linux build with the long text
- The English keyboard and long text played together for any length of time
- A complete playthrough

## Bugs

### Star signs are probably wrong in Windows builds

Two patches write the star sign names to the same place. On Windows, `patches/ime/boot_ime_patch.asm` moves the names closer together and updates the game's references to them. Then `patches/boot.txt` writes them again at their old positions.

Simulating both patches on that part of the file gives this result: Aries is right, Taurus, Leo, Sagittarius, Capricorn and Aquarius are blank, and the others show a different or partial name. It has not been checked in the game. The Linux build uses an older version of the keyboard patch that does not move the names, so it should not be affected.

Removing the star signs from `boot.txt` would fix Windows but leave Linux without them, so both builds need to use the same keyboard patch first.

### Some star signs are cut short

"Sagittarius" and "Capricorn" do not fit in the 7 bytes `boot.txt` has for each.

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
- One keyboard patch for both Windows and Linux.
- The exact width of the diary page and item boxes.
- Working out the [DVS and DAK formats](FILE_FORMATS.md#dvs-models-and-dak-animations).
- Fixing the [old scripts](SCRIPTS.md#old-scripts-with-problems), or removing them.
