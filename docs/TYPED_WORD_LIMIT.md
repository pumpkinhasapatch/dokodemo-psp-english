# Typed-word limit

The original game lets you teach a Pokepi words of up to 8 characters. That is plenty in Japanese but not in English, so the build raises it to 16.

## How it works

The on-screen keyboard compares the word's length with a number that appears in three places in `BOOT.BIN`:

| Program address | Position in the file |
|---|---|
| `0x1F418` | `0x1F498` |
| `0x1F8E0` | `0x1F960` |
| `0x200A4` | `0x20124` |

Each is the instruction `addiu $v0, $zero, 8`, stored as `08 00 02 24`. `pool_build.py` changes the `08`. If the bytes are not what it expects, it stops without changing anything.

**16 is the most it can be**, because the game stores each word in a 16-byte space. To choose a lower limit, run `python scripts/pool_build.py --word-max N` with a number from 8 to 16.

This has only been tested in PPSSPP v1.20.4.
