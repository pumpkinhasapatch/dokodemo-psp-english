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

## Skipped entries

Entries whose `#FIXEDLENGTH` does not match the game file are skipped (`$986A`, `$B70B`, `$89FF4`, `$C7F7`; some are translated elsewhere), as are 7 scan fragments with junk prefixes. `pool_build.py` lists skipped entries when it runs.

## Build integration

`build.cmd`/`build.sh` run `scripts/pool_build.py` as their last step, so Python 3.8+ is now a build requirement. A possible later cleanup is to move more of the Atlas patching into the pool tool, so Atlas is only needed for the menus and textures.
