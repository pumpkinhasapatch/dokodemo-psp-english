# Toro: long-text pool, 16-character typed words, and the rest of Toro's text

## Summary

This adds a second build step, `scripts/pool_build.py`, that removes the "English must be no longer than the Japanese" limit for Toro, raises the typed-word limit from 8 to 16 characters, and brings in English for the rest of Toro's text. Previously draft work, all of this now works in PPSSPP and is the default in the build (no flags).

## What changed

- **Long-text pool.** Lines that do not fit their Japanese slot are appended to `NEKO.KSC` and reached through two new script opcodes (`0x4B` bubble, `0x4C` prompt) added to `BOOT.BIN`/`EBOOT.BIN`. String-table text (diary, items, answers, signs) is repointed to the pool. How it works: `docs/LONG_TEXT_POOL.md`.
- **Typed words 8 to 16 characters** (`--word-max`, default 16, range 8 to 16). It raises the cap in three places in `BOOT.BIN`. 16 is the safe maximum because words are stored in 16-byte fields. `docs/TYPED_WORD_LIMIT.md`.
- **Toro's remaining text translated:** script messages missed by the extractor (batches 1-16), prompts and answers, shop signs, menus, string-table entries, and the `NEKO.DIC` word list (`dic_merge.txt` handles one-kanji words). A final scan found no remaining Japanese in Toro's script, string table or word list.
- **Layers.** `patches/pool_base*` is a lowest-priority base layer; `patches/toro_*.txt` and `patches/pool/*.txt` override it. Reviewed text goes in a later file and wins. `docs/TRANSLATION_WORKFLOW.md`.
- **Wrapping.** `fix_msgs.py` re-wraps bubble messages at spaces, max 4 rows. Long diary entries were trimmed to about 100 characters.
- **Bug fix:** `patches/toro_messages.txt` line 1985, `#JMP($6E11)` to `#JMP($6E10)`. This was a one-byte offset error that left a stray `0x16` before a `[WORDn]` and showed numbers ("164", "291") instead of the taught word (confirmed by the author).
- **Docs and tooling:** `docs/`, README build steps, `AGENTS.md` layout, `check_patches.py --pool`.

## Building

```
.\build.cmd                         (or ./build.sh game.iso)
```

Following the review suggestion, `build.cmd` and `build.sh` now run `scripts/pool_build.py` as their last step, after the textures, and check for Python at the start (so a missing Python is reported before the long part). Python 3.8+ (standard library only, no new dependencies) is now needed. The step can also be run alone: `python scripts/pool_build.py` (close PPSSPP first). The Atlas patching is unchanged; moving more of it into the pool tool would be a later cleanup. See `docs/BUILDING.md`.

## AI disclosure (AI_POLICY.md)

The pool tool, the scripts, the docs and the translations in `patches/pool*/` were produced with an AI assistant (Claude), directed and tested by a contributor. **The added English text is machine translation and has not been reviewed by a native speaker.** Every such file is headed "Draft machine translation, unreviewed." The base layers can be left out with `--no-base`, and any line can be replaced by reviewed text in a later file. Please treat it as a draft for review, not final.

## Testing

- PPSSPP v1.20.4, Windows only: long lines display, prompts and word-slot messages show the right word, typed words work up to 16 characters, the default build equals the earlier flagged build byte for byte, reruns are idempotent, `--word-max 8` and `--no-base` work.
- Not tested: real PSP hardware, other emulators, a full play-through.
- The opcodes `0x4B`/`0x4C` being unused by the existing scripts is verified by search and emulation, not by exhaustive play.

## Known issues

See `docs/KNOWN_ISSUES.md`. Main ones: your `word_wrap.py` wraps at 140 px, which overflows diary and inventory boxes (per-box widths needed); some machine lines lack context; the other four characters are untranslated; a few code-index differences in `toro_messages.txt` (`$54A2`, `$6CF9`, `$7069`, `$851C6`, `$8513B`, `$85213`, `$85273`) need an in-game check.

## Notes for merging

Based on e056011; later changes to `patches/toro_messages.txt` may conflict at line 1985 (the `$6E10` fix may already be there). No game data is included.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01BnkB2YVXkvBfXzt5xev8fq
