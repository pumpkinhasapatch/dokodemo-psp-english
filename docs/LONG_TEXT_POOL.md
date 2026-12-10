# Long-text fix

## The problem

Atlas overwrites Japanese text in place, so an English line cannot be longer than its Japanese original (`#FIXEDLENGTH`). English is usually longer, so hundreds of lines were cut off or could not be written at all.

## How the fix works

A script message in `NEKO.KSC` is `48 <text> 00` (opcode `0x48` = speech bubble; `0x8E` = prompt/answer text). Nothing after it can move, because other opcodes point into the file by absolute position.

1. English too long for its slot is **appended to the end of the file** (the pool). The game loads the whole file, so it can read there.
2. The old slot is rewritten as `4B <3-byte pool position> 00 00 ...`. The trailing zero bytes are no-ops, so the slot keeps its length and nothing moves. (`0x4C` for the `0x8E` case.)
3. Two new handlers in `BOOT.BIN` (and `EBOOT.BIN`) implement `0x4B` and `0x4C`. They read the position, point the script stream at the pool text, call the game's own string reader, then restore the stream and finish like the original opcode. They are position-independent because `BOOT.BIN` is relocated at load.
4. String-table text (item names, diary bodies, answers) has no opcode. Each is referenced by a tagged pointer (`0x50000000 | offset`) in the data section or by opcode `0x88`. Those pointers are changed to point at the pool copy.
5. The pool is padded to a multiple of 16 bytes so `DATA.BP` stays aligned.

Details, addresses and test results: [../scripts/KSC_TEXT_POOL.md](../scripts/KSC_TEXT_POOL.md). Implementation: `scripts/ksc_pool.py`, `scripts/pool_build.py`.

## Line wrapping

The game breaks lines by pixel width (about 124 px per bubble row, not at word boundaries) and a bubble holds about four rows. `scripts/fix_msgs.py` re-wraps bubble messages at spaces with `[LR]` and writes `patches/pool/toro_msgfix.txt`; rerun it after editing messages. It only touches `0x48` bubbles. Diary pages and inventory boxes have other widths ([KNOWN_ISSUES.md](KNOWN_ISSUES.md)).

## Why not in `build.sh`/`build.cmd`?

That would make Python a requirement of both scripts and they must stay in sync (see `AGENTS.md`). That is a maintainer decision, so step 2 is a separate command for now.
