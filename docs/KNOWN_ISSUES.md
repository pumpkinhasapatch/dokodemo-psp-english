# Known issues and untested areas

## Testing

Tested in **PPSSPP v1.20.4 on Windows** only. Not tested on real PSP hardware or other emulators. A long play-through of every scene has not been done.

## Translation quality

- Large parts are unreviewed machine translation ([TRANSLATION_WORKFLOW.md](TRANSLATION_WORKFLOW.md)).
- Some lines lack context (numeric `[VARn]` slots, pronouns).
- The diary date header (`12月3日`) is still Japanese.
- Only Toro is translated. INU, KAERU, ROBO and USAGI are not.
- Text drawn inside images and some menus is not covered by the text patches.

## Layout

- The developer's `word_wrap.py` wraps at 140 px, the speech-bubble width. Diary pages and inventory boxes are narrower, so text can run past the edge. Per-box widths are needed for a proper fix (`word_wrap.py --width` is the planned option). Diary entries were shortened to about 100 characters as a stopgap (`toro_diary_trim.txt`).
- Bubbles hold about four rows; lines were wrapped to that.

## For the developer to check in game

Code-index differences between the original script and `toro_messages.txt`: `$54A2`, `$6CF9`, `$7069`, `$851C6` (original `[WORD1]`, patch `[WORD0]`) and `$8513B`, `$85213`, `$85273` (original `[WORD0]`, patch `[WORD1]`). They may be correct; they were not verified.

## English IME patch (`patches/ime/`, added by the developer)

- It is applied before the text patches. The long-text fix and the 16-character limit were checked together with it in a test build (BOOT.BIN differs from the IME-only file only in the three word-limit bytes; the two dictionaries are still in `DATA.BP`; the long-text messages pass the emulation check). Not played in the game with both together yet.
- The IME delta comes from the Chinese release and also changes some Japanese strings in `BOOT.BIN` (for example `女`, `男`, `年`, `月`, `日`, `型`, `座` become other characters). Where `patches/boot.txt` translates the same string, Atlas overwrites it afterwards and it is fine. Strings that `boot.txt` does not cover (for example the blood type labels near `$D8370`) may show wrong characters. Worth a look in game by the developer.
- The IME step used to call `wine` and a relative `bpar` path, which do not work on Windows. `build.py` now applies it with the bundled `tools/armips` (through Wine on Linux and macOS) and gives bpar the name as `./GUI/DIC/NAME`; without the `./`, `bpar_cosmo.com` hangs silently on Windows.
- Long text used to need two `BOOT.BIN` handlers that sat in the same padding as the IME code. It now uses the script's own jump opcode instead (see [LONG_TEXT_POOL.md](LONG_TEXT_POOL.md)), so nothing in `BOOT.BIN` conflicts. This uses about 53 KB more of `NEKO.KSC` (about 354 KB added in total). If the game ever crashes at start-up, try `--no-base-long` to see whether the size matters.

## Skipped entries

Entries whose `#FIXEDLENGTH` does not match the game file are skipped (`$986A`, `$B70B`, `$89FF4`, `$C7F7`; some are translated elsewhere), as are 7 scan fragments with junk prefixes. `pool_build.py` lists skipped entries when it runs.

## Build integration

`build.py` runs `scripts/pool_build.py` as its last step, so Python 3.8+ is a build requirement. `build.cmd`/`build.sh` are thin wrappers around it. A possible later cleanup is to move more of the Atlas patching into the pool tool, so Atlas is only needed for the menus and textures, and to replace the bundled `.exe` tools (see issue #16).
