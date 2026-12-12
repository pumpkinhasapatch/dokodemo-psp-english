# Long-text fix

## The problem

Atlas overwrites Japanese text in place, so an English line cannot be longer than its Japanese original (`#FIXEDLENGTH`). English is usually longer, so hundreds of lines were cut off or could not be written at all.

## How the fix works

A script message in `NEKO.KSC` is `48 <text> 00` (opcode `0x48` = speech bubble; `0x8E` = prompt/answer text). Nothing after it can move, because other opcodes point into the file by absolute position.

1. English too long for its slot is **appended to the end of the file** (the pool). The game loads the whole file, so it can read there.
2. The old slot is rewritten as `10 <3-byte pool position> 00 00 ...`. Opcode `0x10` is the game's own unconditional **jump** (`BOOT.BIN` handler `0x6BB78`: new position = the 3 bytes that follow). The trailing zero bytes are no-ops, so the slot keeps its length and nothing moves.
3. In the pool the entry is `<48 or 8E> <text> 00 10 <3-byte position after the old slot>`. The game's normal message opcode shows the text, then the script jumps back to where it was.
4. String-table text (item names, diary bodies, answers) has no opcode. Each is referenced by a tagged pointer (`0x50000000 | offset`) in the data section or by opcode `0x88`. Those pointers are changed to point at the pool copy.
5. The pool is padded to a multiple of 16 bytes so `DATA.BP` stays aligned.

**No `BOOT.BIN` change is needed**, so this works together with other `BOOT.BIN` patches such as the English IME. The cost is five more bytes per pooled message (the jump back). Checked by emulating the game's own handlers: `python3 scripts/verify_ksc_pool.py BOOT.BIN original/NEKO.KSC new/NEKO.KSC` (needs `pip install unicorn`).

*Older method (`pool_build.py --hooks`, not used any more):* two new opcodes `0x4B`/`0x4C` with handlers written into zero padding at the end of `BOOT.BIN`. The English IME patch writes its code into the same padding, so the two cannot be combined.

Details, addresses and test results: [../scripts/KSC_TEXT_POOL.md](../scripts/KSC_TEXT_POOL.md). Implementation: `scripts/ksc_pool.py`, `scripts/pool_build.py`.

## Line wrapping

The game breaks lines by pixel width (about 124 px per bubble row, not at word boundaries) and a bubble holds about four rows. `scripts/fix_msgs.py` re-wraps bubble messages at spaces with `[LR]` and writes `patches/pool/toro_msgfix.txt`; rerun it after editing messages. It only touches `0x48` bubbles. Diary pages and inventory boxes have other widths ([KNOWN_ISSUES.md](KNOWN_ISSUES.md)).

## How it is run

`build.cmd` and `build.sh` call `scripts/pool_build.py` as their last step (after the textures), and check for Python at the start. The two scripts are kept in sync (see `AGENTS.md`).
