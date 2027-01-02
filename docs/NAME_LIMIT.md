# Player and pet name limit: 4 to 15 letters

The original game allows names of up to **4 characters**. That suits Japanese, but not many English names, so `pool_build.py` raises it to **15 English letters** (or 7 Japanese characters).

## How it works

- Names and taught words use the same on-screen keyboard, opened in different modes. Name mode has its own limit in `BOOT.BIN`: `addiu $v0,$zero,4` at link address `0x200B4` (file offset = address + `0x80`; bytes `04 00 02 24`). The word limit in [TYPED_WORD_LIMIT.md](TYPED_WORD_LIMIT.md) does not affect it.
- A name is stored in 16 bytes, including the end marker, both on the new game screen and in the save data. That leaves 15 bytes of text. An English letter takes one byte and a Japanese character takes two.
- The keyboard counts characters, not bytes. With only the limit changed to 15, a Japanese name could take 30 bytes and overwrite the data after it. So the function that cuts the text to length (`0x20A30`) is rewritten to count **bytes** in name mode. In the other modes it still counts characters, as before.
- The new function fits in the space of the old one, so it does not use the padding where the English IME patch keeps its code.
- The patch refuses to run if the bytes are not what it expects. It can be run again on the same build.

Use `--name-max N` to choose another limit: 8 to 15, or 4 for the original game's code.

## Default pet names

The default names in `patches/boot.txt` (Toro, Suzuki, ...) are not typed, so this limit does not apply to them. They still have to fit their own text slots in `BOOT.BIN`: 7 letters for Toro, Suzuki and Jun, 11 for Pierre, Ricky and Kuro.

## Testing

Checked by running the game's own code from a built `BOOT.BIN` in an emulated CPU and PPSSPP:

- In the other keyboard modes, the new function gave the same result as the original on 6,000 random texts.
- In name mode it never went over the limit or cut a Japanese character in half, also on 6,000 random texts.
- Typing and deleting English, Japanese and mixed names worked through the keyboard's own functions.

Please check:

- typing a 15-letter player name and pet name on the new game screen, and whether they fit there
- name cards, menus and speech bubbles that show a name (line wrapping)
- saving, closing the game and loading again
- teaching Toro a word, to confirm words still work
- ad hoc play, including with an unpatched game
