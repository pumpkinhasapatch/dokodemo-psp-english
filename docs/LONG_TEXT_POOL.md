# How long text works

English usually takes more room than Japanese, but the game's scripts leave no space for it. This page explains how Toro's lines get around that. You do not need to read it to translate.

It works for `NEKO.KSC` (Toro) only. The same method should work for the other characters, but the build does not do it yet.

## The problem

Dialogue sits in the middle of the script's instructions:

```
... 48 <text> 00 <next instruction> ...
```

Other instructions jump to fixed positions in the file. If a line gets longer, everything after it moves and those jumps land in the wrong place. Atlas therefore writes English over the Japanese, in the same space, and cuts off what does not fit.

## The fix for dialogue

The game loads the whole script file, so there is room at the end. That extra space is called the **pool**.

1. The English line goes in the pool, followed by a jump back to where the script left off:
   ```
   48 <English text> 00 10 <position after the old line>
   ```
2. The old line is replaced with a jump to the pool, and filled up with zeros:
   ```
   10 <position in the pool> 00 00 00 ...
   ```

`10` is the script engine's own jump instruction, and `00` does nothing. The old line keeps its size, so nothing else moves. Prompts and answers work the same way, with `8E` instead of `48`.

A slot needs at least two bytes of text to have room for the jump.

## The fix for diary entries, items and other strings

These are in a separate part of the file and are found through references. The English goes in the pool, and every reference to the old string is changed to point there. The references are in the variable table at the end of the file, or in the script as opcode `88`.

Strings referred to by opcode `8A` are skipped. The build lists every line it skips.

## Size

The pool is filled up to a multiple of 16 bytes, because every file in `DATA.BP` is that size. The current translation adds about 354 KB to `NEKO.KSC`.

If the game crashes when it starts, run `python scripts/pool_build.py --no-base-long`, which makes the file much smaller. If that helps, please tell us.

## Testing

- Long speech bubbles and a long diary entry have been shown correctly in PPSSPP v1.20.4 on Windows.
- `verify_ksc_pool.py` runs the game's own code in an emulator and checks that a moved line gives the same result as a normal one. It cannot check lines with `[WORDn]` or `[VARn]`.

```
pip install unicorn
python scripts/verify_ksc_pool.py BOOT.BIN original/NEKO.KSC new/NEKO.KSC
```

## The old method

The first version added two new instructions, `4B` and `4C`, to `BOOT.BIN`. It is still available as `pool_build.py --hooks`, but it uses the same empty space in `BOOT.BIN` as the English keyboard patch, so you cannot have both.

The code is in `scripts/ksc_pool.py`. The [research notes](../scripts/KSC_TEXT_POOL.md) have the original investigation.
