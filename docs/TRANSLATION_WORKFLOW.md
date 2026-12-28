# Translation workflow (Toro)

## Layers and precedence

`pool_build.py` applies Toro's patch files in this order. **Later wins** when two files patch the same offset.

| Order | Files | Origin |
|-------|-------|--------|
| 1 (lowest) | `patches/pool_base/`, `patches/pool_base_long/` | Machine-translated base for the rest of Toro (about 8,800 entries). `pool_base_long` is the part that makes `NEKO.KSC` larger. **Unreviewed.** |
| 2 | `patches/toro_messages.txt`, `toro_excel.txt`, `toro_diary.txt` | Developer's hand-written and spreadsheet patches (unchanged, except one byte; see below) |
| 3 | `patches/pool/toro_*.txt`, A to Z | Lines the extractor missed (`toro_batch01-16`, chat, prompts, replies, signs, menus, misc), diary trims, wrapping fixes. **Mostly unreviewed machine translation.** |

So a reviewed line is applied by putting it in a later file (or in the developer's files). Nothing needs deleting from the base layers.

## How the lines were produced

1. Messages and string-table text were found by walking `NEKO.KSC` (messages after `0x48`/`0x8E`, strings via data pointers and `0x88`) and listing everything not covered by the developer's patches.
2. The Japanese was translated in batches by an AI assistant (Claude) as `OFFSET|English` lines, with the character's voice, `[LR]` breaks and control codes kept. `scripts/gen_msg_block.py` turns them into patch blocks and **checks that opcodes and control-code counts (`[WORDn]`, `[VARn]`, `[NYA]`) match the Japanese**.
3. `scripts/fix_msgs.py` re-wraps to the bubble width, max four rows.
4. `scripts/check_patches.py` lints length, overlap and codes.
5. Final scans looked for any remaining Japanese in Toro's script, string table and word list.

## Review status

Per `AI_POLICY.md`: these are **machine translations and are not reviewed by a native Japanese speaker or a proofreader**. Every file produced this way is headed "Draft machine translation, unreviewed", and the base layers say so too. Known weakness: lines were translated mostly without scene context, so a line with a numeric `[VARn]` slot or an ambiguous pronoun may read wrongly. Please review before treating them as final, and see the spreadsheet workflow for reviewed text.

## Changes to the developer's files

Only `patches/toro_messages.txt` line 1985: `#JMP($6E11)` to `#JMP($6E10)` (confirmed by the author as an off-by-one). Everything else is added files.

## Format reminders

- Patch files under `patches/` need CRLF (`.gitattributes` handles it).
- Atlas ignores plain line breaks; use `[LR]`. A message ends at the first `0x00` outside a code. Some end with a `0x04` byte, written `<$04>`.
- Characters outside `shiftjis.tbl` fail the build; use `^`, `-`, `～`.
- `[WORDn]` = `16 14 n 00 16`, `[VARn]` = `14 n 00`, `[NYA]` = `17 17 00`, `[LR]` = `0A`.

## Tools

`scripts/ksc_pool.py` (pool engine), `pool_build.py` (build step), `fix_msgs.py` (wrapping), `gen_msg_block.py` (block generator and checks), `check_patches.py` (lint), `verify_ksc_pool.py` (emulation check, needs `unicorn`, optional).
