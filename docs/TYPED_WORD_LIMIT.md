# Typed-word limit: 8 to 16 characters

The original game lets the player teach Toro words of up to **8 characters** (that is characters, not bits; Japanese words are short). English words are longer, so it is raised to **16**.

## How it works

- The on-screen keyboard counts characters and stops at the cap. The cap is an immediate in three places in `BOOT.BIN`: `addiu $v0,$zero,8` at link addresses `0x1F418`, `0x1F8E0` and `0x200A4` (file offset = address + `0x80`; bytes `08 00 02 24`). `pool_build.py` changes the `08` to the chosen value.
- Words are stored in 16-byte fields and the receiving buffer (struct + `0x120`) is 82 bytes, so 16 fits without overflowing anything. That is why 16 is the maximum (`--word-max` accepts 8 to 16).
- The patch refuses to run if the bytes are not what the original game has.

## Related fixes

- `NEKO.DIC` (Toro's word list, 162 records): one-kanji words are too short in place for English, so `patches/pool/dic_merge.txt` writes the English over the display and reading bytes and points the reading pointer at the display string.
- The `[WORDn]` number bug: a hand-written patch jumped one byte off (`$6E11`, now `$6E10`), leaving a stray `0x16` before a word slot, which printed as a number ("164", "291") instead of the taught word.
- A leading space in the "meow" suffix so "Cya" + "meow" is not "Cyameow" (`patches/pool/toro_nya.txt`).

Tested in PPSSPP v1.20.4 only.
