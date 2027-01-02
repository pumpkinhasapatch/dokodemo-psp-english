# Translating

This page explains where the text lives, how to change a line, and the rules the game puts on it. You do not need to know how to program.

If you want to help and are not sure where to start, ask in the [Discord server](https://pumpkin.moe/discord). Reviewing is the most useful job right now: Toro has thousands of machine-translated lines that nobody has checked.

## Where the text lives

The project is moving from a Google spreadsheet to CSV files that are edited in [Weblate](https://hosted.weblate.org/engage/dokodemo-psp-english/). That move is not finished, so there are three places to know about.

| Place | What it is for | Does an edit reach the game? |
|---|---|---|
| `patches/*.txt`, `patches/pool/*.txt` | The text the build puts into the game | **Yes** |
| [Google spreadsheet](https://docs.google.com/spreadsheets/d/1eM4XHKByXav0P1vemQgKbA8GmEHsp4smZ-cXVcdBuAc/edit?usp=sharing) | Older working text. Source of the `*_excel.txt` files | Only after someone exports it |
| `translation/<character>/en.csv` | The future source of truth, for Weblate | **Not yet.** Nothing converts these to patches, and every translation in them is still empty |

Each character's files use the Japanese word for their animal:

| Character | Animal | Script | CSV folder | Patch files | Lines in CSV |
|---|---|---|---|---|---|
| Toro | Cat | `NEKO.KSC` | `translation/neko` | `toro_*.txt` | 13,902 |
| Suzuki | Robot | `ROBO.KSC` | `translation/robo` | `suzuki_*.txt` | 9,120 |
| Jun | Rabbit | `USAGI.KSC` | `translation/usagi` | `jun_*.txt` | 9,928 |
| Pierre | Dog | `INU.KSC` | `translation/inu` | `pierre_*.txt` | 10,822 |
| Ricky | Frog | `KAERU.KSC` | `translation/kaeru` | `ricky_*.txt` (none yet) | 10,213 |

The CSV files do not have every line yet, and they contain some false matches. See [known issues](KNOWN_ISSUES.md#text-extraction).

Menu text is in `patches/boot.txt`. Text drawn as part of an image is in `textures/`.

## Changing a line

A line in a patch file looks like this:

```
//昨日は よく 眠れた？
#FIXEDLENGTH(20,0)
#JMP($82452)
Did you sleep[LR]well last night?<END>
```

- `//` is a comment. It holds the original Japanese so a reviewer can check the translation. Keep it.
- `#FIXEDLENGTH(20,0)` is the size of the Japanese line in bytes.
- `#JMP($82452)` is where the line is in the game file. **Never change it.** A wrong number overwrites something else.
- The last line is the English. `<END>` marks where it stops.

### Toro

1. Search `patches/` for the English or Japanese line. The same `#JMP` number can appear in several files, and **the last file in the list below wins**.
2. Change the line in the hand-written file it belongs to. If it only exists in a base file, copy the whole block into a file in `patches/pool/` and edit it there.
3. If you changed a speech bubble, run `python scripts/fix_msgs.py`. This rewrites `toro_msgfix.txt`, which can otherwise hold an old version of your line. It needs `extract/NEKO.KSC`, so build the game once first.
4. Run `python scripts/pool_build.py`, then check the line in the game.

| Order | Files | What they are |
|---|---|---|
| 1 | `patches/pool_base/`, `patches/pool_base_long/` | About 8,800 lines of machine translation. **Unreviewed.** Used only where nothing better exists |
| 2 | `patches/toro_messages.txt`, then `toro_excel.txt`, then `toro_diary.txt` | Written by hand or exported from the spreadsheet |
| 3 | `patches/pool/toro_*.txt`, in alphabetical order | Lines the first extraction missed, shorter diary entries and wrapping fixes. **Mostly unreviewed** |

`toro_msgfix.txt` comes after `toro_batch`, `toro_chat`, `toro_diary_trim`, `toro_leftover`, `toro_menu_words` and `toro_misc`. Only `toro_nya`, `toro_prompts`, `toro_replies`, `toro_signs` and `toro_winter` come after it.

Toro's word list has its own files: `patches/toro_dictionary.txt`, `patches/pool/dic/` and `patches/pool/dic_merge.txt`.

### Suzuki, Jun, Pierre and Ricky

Add or edit lines in `patches/<name>_messages.txt`, then run the full build. The build picks up every file whose name starts with the character's name. English that is longer than the Japanese is cut off, because the long-text system only works for Toro so far.

### Files you should not edit

If a file starts with `//This file was automatically generated`, your changes will be lost the next time it is exported. That applies to `toro_excel.txt` and `pierre_excel.txt`. Edit the spreadsheet instead. `toro_msgfix.txt` is also generated, by `scripts/fix_msgs.py`.

## Control codes

Codes in square brackets are instructions to the game, not text. **Keep every `[WORDn]` and `[VARn]` from the Japanese line, with the same numbers.** You can move them to where they fit in the English sentence. Leaving one out or changing its number can show the wrong word or crash the game.

| Code | Meaning | Bytes |
|---|---|---|
| `[LR]` | New line | 1 |
| `[WORDn]` | A word, such as one the player taught. `n` is the slot number | 5 |
| `[VARn]` | Another inserted value, such as a name or number | 3 |
| `[NYA]` | The character's sound, such as Toro's "meow" | 3 |
| `[KERO]` | Ricky's "ribbit". Only in his script | 3 |
| `[TIC18]`, `[TIC19]`, `[TIC1B]` | Other speech habits. The exact meaning is a guess | 3 |
| `[WORDNYA]` | `[NYA]` wrapped the way `[WORDn]` is | 5 |
| `♥` | Heart | 2 |
| `<$04>` | Written before `<END>` when the Japanese line ends with that byte | 1 |

Pressing Enter in a patch file does not make a new line in the game. Use `[LR]`.

You can use any character in `shiftjis.tbl`. Not included: `<`, `>`, dashes longer than a hyphen (– and —), `〜` and accented letters such as é. Use `^`, `-` or `～`, or reword the line.

## Length limits

The game stores text as Shift-JIS. An English letter, space or full stop takes 1 byte, and a Japanese character takes 2. So the English can have about twice as many characters as the Japanese before it runs out of room.

| Text | Limit |
|---|---|
| Toro's dialogue, diary and items | No byte limit. Longer lines go into [the pool](LONG_TEXT_POOL.md) |
| Everyone else's dialogue | The size of the Japanese line |
| Menus in `boot.txt` | The size of the Japanese line |
| Toro's word list | The size of the Japanese word |

**The CSV files count one byte more than the patches.** `Byte limit: 21` in a CSV includes the invisible end marker, so the same line is `#FIXEDLENGTH(20,0)` in a patch.

### What fits on screen

Every line also has to fit its box, whatever its size in bytes.

- **Speech bubbles** are about 124 pixels wide and hold four rows. The game breaks lines in the middle of words, so put `[LR]` where a line should break. `fix_msgs.py` does this for you.
- **Diary pages** are about 18 characters wide and hold about eight rows.
- **Item boxes** are narrower than speech bubbles. Their exact width has not been measured.

`scripts/char_widths.txt` lists the width of each character in pixels.

## Writing for the characters

- Toro, Suzuki, Jun, Pierre and Ricky do not sound alike. Read a few reviewed lines for a character before writing new ones.
- Follow the names and terms the project already uses. Ask in Discord if you are unsure.
- Lines are stored without context, so pronouns and who is speaking are easy to get wrong. If you cannot tell what a line means, leave it and ask.
- The number in a line's `Emotion/expression value` is the face or animation shown with it. Lines with the same number tend to share a mood, which can help.

[Jisho](https://jisho.org) and [Yomitan](https://github.com/themoeway/yomitan) are good for looking up words.

## Review status

Lines in `pool_base`, `pool_base_long` and most of `patches/pool/` were translated in batches by an AI assistant (Claude) in December 2026. Scripts checked the control codes. **No native Japanese speaker or proofreader has checked the translations.** Most of these files say so at the top.

When you review a line, put the corrected version in a hand-written file so it is clear a person has checked it. [AI_POLICY.md](../AI_POLICY.md) explains how the project uses machine translation. If you send in translated text, say where it came from and how it was checked.

## Checking your work

This finds lines that are too long, overlap or are missing codes. It does not need the game:

```
python scripts/check_patches.py patches/toro_messages.txt
python scripts/check_patches.py --pool patches/pool/*.txt
```

Use `--pool` for files in the `pool` folders, where long lines are fine. In Command Prompt and PowerShell, write the file names out instead of using `*`. The script lists existing problems too, so compare the result from before and after your change.

Then look at the line in the game. A build can finish without errors and still show broken text.

## Adding many lines at once

Write one `OFFSET|English` line for each message, then turn the list into a patch file. You need the original script from `extract/`, so build the game once first.

```
python scripts/gen_msg_block.py extract/NEKO.KSC my_lines.txt patches/pool/toro_batch17.txt "Short description"
python scripts/fix_msgs.py
```

`gen_msg_block.py` is for speech bubbles and prompts. Use `gen_pool_block.py` in the same way for the diary, items and other text in the string table. It skips lines that another patch file already covers. The message tool warns you if a `[WORDn]` or `[VARn]` code is missing. Name the file so it sorts before `toro_msgfix.txt`, or your unwrapped lines will replace the wrapped ones. Both tools add a "Draft machine translation, unreviewed" note to the file, so remove it if that is not true.
