# File formats

What we know about the files inside Doko Demo Issyo PSP. The developer, BeXide, never published any of this. It comes from reading the files, the game's code, and the source of our own tools.

Names such as "BeXide Package" are guesses based on the file extension. Where something has not been confirmed, this page says so.

All numbers are little-endian (lowest byte first) unless noted.

| Format | What it holds | Can we read it? | Can we change it? |
|---|---|---|---|
| [BP, BPM](#bp-and-bpm-archives) | Archives with most of the game's data | Yes | Yes, with limits |
| [KSC](#ksc-character-scripts) | Dialogue and the logic behind it | Yes | Text only |
| [DIC](#dic-word-lists) | Each character's built-in words | Partly | Yes, in place |
| [NJBASE.A, NJLEARN.A](#njbasea-and-njlearna-keyboard-dictionaries) | Keyboard word suggestions | Partly | Only by regenerating them |
| [GIM](#gim-images) | Images and textures | Yes | Yes, at the same size |
| [DVS](#dvs-models) | 3D models | Mostly | Yes |
| [DAK](#dak-animations) | Animations for the models | Partly | Yes, with a script |
| [SGD](#other-files) | Sound | No | No |
| [BOOT.BIN](#bootbin) | The game's program, including menu text | Partly | Yes, with care |

## Where everything is

```
UMD_DATA.BIN
PSP_GAME/
  PARAM.SFO              game title shown in the PSP menu
  ICON0.PNG  ICON1.PMF   icon and animated icon
  PIC0.PNG               background
  SYSDIR/
    BOOT.BIN             the game's program, not encrypted
    EBOOT.BIN            the version the console loads
  USRDIR/
    data/DATA.BP         almost everything else
    data/sound/          SGD sound files
    prx/                 PRX code libraries
```

The game keeps its Japanese file names for things. The most common ones:

| Name | Means | | Name | Means |
|---|---|---|---|---|
| `NEKO` | Cat (Toro) | | `ENIKKI` | Picture diary |
| `ROBO` | Robot (Suzuki) | | `KOTOBA_MEMO` | Word notes |
| `USAGI` | Rabbit (Jun) | | `MOCHIMONO` | Belongings, the item menu |
| `INU` | Dog (Pierre) | | `MEISHI` | Name card |
| `KAERU` | Frog (Ricky) | | `TOMODACHI_NOTE` | Friends notebook |

[`textures/GUI/README.txt`](../textures/GUI/README.txt) lists which menu each image folder belongs to.

## BP and BPM archives

`DATA.BP` is an archive, like a zip file without compression or encryption. It contains 731 smaller archives with the extension `.BPM`, and those contain the actual files. Both use the same layout.

**Header, 16 bytes**

| Offset | Size | Meaning |
|---|---|---|
| `0x00` | 4 | Number of files |
| `0x04` | 4 | Number of entries in the table, including empty ones |
| `0x08` | 4 | Length of the file name block |
| `0x0C` | 4 | Header size: where the file data starts, counted from the start of the archive |

**File table, 16 bytes per entry**

| Offset | Size | Meaning |
|---|---|---|
| `0x00` | 4 | Position of the name in the file name block |
| `0x04` | 4 | Position of the data, counted from the end of the header |
| `0x08` | 4 | Size of the data |
| `0x0C` | 4 | Unknown. `bpar` ignores it |

An entry that starts with `FF FF` is empty and should be skipped. After the table comes the file name block, with each name ending in a zero byte. Names are full paths with backslashes, such as `GUI\DIC\NJBASE.A`. Then comes the data.

There is no signature at the start, so a program cannot tell from the first bytes that a file is a BP archive. Every BPM in `DATA.BP` has a size that divides by 16, so keep it that way when you change one.

Some BPM names:

- `KSNEKO.BPM` holds Toro's script, `NEKO.KSC`. The build finds the other scripts and word lists by extracting everything that matches `KS*.BPM`.
- `F000.BPM` to `F999.BPM` is the range the build skips. They are font images, and there are thousands of files in them.

Other BeXide games use similar archives, but with some differences. `bpar`'s source mentions Let's Gakkou storing some files directly and using forward slashes.

### Using bpar

[bpar](../tools/bpar/README.md) extracts and replaces files. It is built with [Cosmopolitan](https://github.com/jart/cosmopolitan), so one program runs on both Windows and Linux without Wine. `bpar` and `bpar_cosmo.com` in `tools/bpar` are the same file under two names. On Windows, use `bpar_cosmo.com`.

To extract every original file at once on Windows, run `scripts\extract_all.cmd`.

```sh
bpar -x DATA.BP                    # extract the BPM archives into the current folder
bpar -x KSNEKO.BPM                 # extract the files inside one of them
bpar id DATA.BP insert/NEKO.KSC    # replace a file, looking inside every BPM
```

Things to watch out for:

- **Everything goes into the current folder.** Make an empty one first.
- **"UNKNOWN MAGIC HEADER" is normal.** It means bpar does not recognise a file type.
- **bpar finds a file by its path inside the archive.** On Linux it removes the first folder from the path you give it. So `insert/NEKO.KSC` finds `NEKO.KSC`, but `work/insert/NEKO.KSC` finds nothing and shows no error.
- **On Windows, put `.\` in front of paths**, as in `.\GUI\DIC\NJBASE.A`. Without it, bpar can wait forever for the answer to a question it does not show.
- **Replacing a file with a smaller one works** since January 2027. bpar fills the leftover space with zeros and updates the size, so nothing else moves. Older versions damaged the archive.
- **Replacing a file with a bigger one works too**, but everything after it moves. The build does it only for `NEKO.KSC`, and checks the result.
- **Add `t` to see how long it took**, as in `bpar -xt DATA.BP`. On Windows, `tools\bpar\bpar.bat` does this for you.
- **It cannot create archives.** The `-c` option only prints a joke.

[bextract](https://github.com/archive-station/bextract) is a Python program that can also extract these archives.

## KSC: character scripts

A KSC file is a compiled program. It holds a character's dialogue together with the instructions that decide when to say it. The same script engine was used in a 2003 mobile phone version, which is how most of the instructions were identified.

**Header, 28 (`0x1C`) bytes**

| Offset | Size | Meaning |
|---|---|---|
| `0x00` | 4 | `KSC` and a zero byte |
| `0x04` | 4 | Version, `0x20030204` |
| `0x08` | 4 | Entry point: where the program starts, counted from the start of the code |
| `0x0C` | 4 | Size of the code |
| `0x10` | 4 | Size of the data |
| `0x14` | 2 | Number of temporary variables |
| `0x16` | 2 | Number of BSS variables |
| `0x18` | 2 | Number of global variables |
| `0x1A` | 2 | Number of shared variables |

**The rest of the file, in order**

| Part | Contents |
|---|---|
| Code | Instructions, with most of the dialogue mixed in |
| Data | Diary entries, item names and other strings, each ending in a zero byte |
| Variables | Starting values, 4 bytes each: BSS, then shared, then global |

In `NEKO.KSC`, the data part starts at file offset `0x8E1C8`.

**Two ways to count positions.** Patch files count from the start of the file. The script's own jumps count from the start of the code. To convert, file offset = code position + `0x1C`.

### Instructions

Each instruction is a one-byte opcode, usually followed by its values. The full list is at the top of [`scripts/ksc_dis.py`](../scripts/ksc_dis.py). These are the ones that matter for text:

| Opcode | Followed by | What it does |
|---|---|---|
| `48` | Text, then `00` | Shows a speech bubble |
| `8E` | Text, then `00` | Puts text aside for a prompt or an answer |
| `88` | 3-byte position in the data | Refers to a string in the data part |
| `10` | 3-byte code position | Jumps there |
| `11`, `12` | 3-byte code position | Jumps there if a value is zero, or is not zero |
| `8B` | Function number, number of values | Calls a function built into the game |
| `00` | | Does nothing |

Dialogue has no length stored with it and nothing points to it. Making one line longer would push everything after it out of place and break the jumps. That is why English normally has to fit the Japanese slot, and why [the long-text system](LONG_TEXT_POOL.md) exists.

A line of dialogue often looks like this:

```
80 NN 84 8B 22 02 48 <text> 00
```

`8B 22 02` calls function `0x22` with two values, and `NN` is the first one. It seems to choose the character's expression or animation, because lines with the same number have a similar mood.

All five scripts can be read from start to end this way, with every jump landing on a valid instruction. So the *lengths* of the instructions are reliable. What many of them *do* is still a guess.

### Variables and string references

The top four bits of a variable's value give its type. The rest is the value.

| Top bits | Type | Value |
|---|---|---|
| `5`, `6` | String | Position in the data part |
| `7` | Function | Position in the code |

For example, `0x500005C6` points to the string `0x5C6` bytes into the data. In `NEKO.KSC` that is the first diary entry. This is why diary and item text is easier to make longer than dialogue: you can move the string and change the reference.

### Text and control codes

Text is Shift-JIS and ends with a zero byte. Some strings end with `04 00` instead.

| Bytes | In patch files | Meaning |
|---|---|---|
| `0A` | `[LR]` | New line |
| `14 nn 00` | `[VARn]` | Inserted value |
| `16 14 nn 00 16` | `[WORDn]` | Inserted word |
| `17 17 00` | `[NYA]` | The character's sound |
| `17 1A 00` | `[KERO]` | Ricky's "ribbit" |
| `17 18 00`, `17 19 00`, `17 1B 00` | `[TIC18]`, `[TIC19]`, `[TIC1B]` | Speech habits, meaning not confirmed |
| `16 17 17 00 16` | `[WORDNYA]` | `[NYA]` inside the same `16` pair as `[WORDn]` |
| `85 40`, `85 43` | `♥`, `©` | Symbols the game added |

- `14`, `15` and `17` to `1C` are all followed by a two-byte value. That value can contain a zero byte, so a program that stops at the first zero will cut messages short.
- `16` has no value. It appears in pairs around other codes.
- `1B` as a code of its own appears once per script, in a line meaning "I learned N things". It is probably a number. Our extraction script does not handle it.
- Normal Shift-JIS decoders do not know `85 40` and `85 43`. Use `decode_sj()` in `ksc_dis.py`.

`shiftjis.tbl` tells Atlas how to turn each of these, and every other character, into bytes.

If you want to look at a script in a hex editor, choose one that supports Shift-JIS, such as [Hexinator](https://hexinator.com). Many others show garbled text.

## DIC: word lists

Each list holds words a character already knows. They fill in `[WORDn]` when the player has not taught enough words.

`NEKO.DIC` has 162 records. The file starts with `A2 00 00 90`, and `0xA2` is 162, so the first value is probably the record count.

Each word has two strings next to each other: how it is displayed, and how it is read in kana. References to them use the same system as KSC, with `6` as the top bits, but count from the start of the file.

The strings are changed in place. Some Japanese words are a single character, which leaves room for only two English letters. For those, `patches/pool/dic_merge.txt` writes the English across both strings and points both references at it.

## NJBASE.A and NJLEARN.A: keyboard dictionaries

These supply the word suggestions on the on-screen keyboard. They are in `GUI\DIC\` inside `DATA.BP`. Our build replaces both with English versions.

- **Numbers are big-endian**, unlike the rest of the game.
- They start with `NJDC`.
- The value at `0x0C` is the size of the data and the value at `0x1C` is the size of the header. Together they make the file size.
- Text is stored as 16-bit characters, not Shift-JIS.

`NJBASE.A` holds the words. The game looks for an exact match there, then for words that start the same way in `NJLEARN.A`, which has room for only 1,530 entries. The English version gets around that by adding the beginnings of words to `NJBASE.A` as if they were words themselves.

Both files must keep their exact sizes, 629,989 and 52,116 bytes. Do not edit them by hand. [`patches/ime/README.md`](../patches/ime/README.md) has the details.

## GIM: images

Sony's image format for the PSP. GimConv converts both ways:

```
GimConv.exe FILE.GIM -o FILE.png
GimConv.exe FILE-fs8.png -o FILE.GIM -bpp4 -N
```

Images for the game's menus need to be 16-colour indexed images (`-bpp4`) stored in normal pixel order (`-N`). The build runs `pngquant` first to reduce the colours. Images outside the `GUI` folder may use a different colour depth.

**Keep the width and height the same as the original.**

`textures/` copies the folder layout inside `DATA.BP`, so `textures/GUI/TITLE/TITLE.png` replaces `GUI\TITLE\TITLE.GIM`. To replace another image, put a PNG at the matching path. Before you make new artwork, ask in Discord: the project has vector originals for most of it.

GIM files are also used as textures on the 3D models.

## DVS: models

A DVS file holds a character's 3D model: its skeleton, its meshes, and a table of materials that name the GIM textures to use. Most of the layout has been worked out from sample files, and the project has built working replacement models with it.

The file starts with `44 56 53 00 FD B8 73 77` ("DVS", then a value that DAK files also have).

**The parts of the file, in order**

| Part | What is in it |
|---|---|
| Material table | The number of materials is at `0x14`. Our tools copy the table unchanged |
| Bounding box, then the number of nodes | |
| Nodes | Joints and meshes, one after another |

**Each node** has the position of the next node divided by 4 (4 bytes), a kind (2 bytes: `1` is a mesh, `3` is a joint), whether it has a parent (2 bytes) and the parent's number (2 bytes). After that come its position, two rotations, its scale, and its mesh if it has one.

**Each mesh** contains:

| Data | Stored as |
|---|---|
| Flags | `0x1000`: each vertex has its own colour. `0x0004`: the mesh bends with the skeleton |
| Vertex positions | Three 2-byte numbers. Multiply by the mesh's scale and divide by 32767 |
| Normals | Three 1-byte numbers |
| Colours | Red, green, blue and alpha, one byte each. An alpha of `0x80` is fully opaque |
| Texture coordinates | Two 4-byte floats. Not every mesh has them, and no flag says so |
| Bones and weights | Up to four bones for each vertex |
| Faces | Triangle strips and triangle lists |

Still unknown: two of the flags, the edge or outline lists, and one type of face group. The full layout is at the top of [`scripts/dvs_tool.py`](../scripts/dvs_tool.py).

To look at a model in Blender, convert it to GLB:

```
python scripts/dvs_tool.py info TORO.DVS
python scripts/dvs_tool.py export TORO.DVS toro.glb
python scripts/dvs_tool.py import TORO.DVS edited.glb NEW.DVS
```

`import` is for moving and recolouring what is already there. You cannot add or remove vertices or faces with it. The versions of `dvs_tool.py` inside the `models/` folders can also replace a whole mesh. See [Scripts](SCRIPTS.md#character-models).

The title screen has its own copy of each model, in the `CHARMODEL_TITLE` folder.

## DAK: animations

A DAK file is one animation for a DVS model, such as walking or dancing. This layout correctly reads all 206 of Pierre's animations that are in `models/jake_pierre`. Other characters have not been checked.

The file starts with `44 41 4B 00 FD B8 73 77`. The animation data starts at `0x20`, as a list of records, one for each part of the skeleton that moves.

**Each record**

| Offset | Size | Meaning |
|---|---|---|
| `0x00` | 4 | Position of the next record, divided by 4 |
| `0x04` | 2 | Number of the node in the DVS that it moves |
| `0x06` | 2 | Number of tracks |
| `0x08` | 64 | Unknown |
| `0x48` | | The tracks |

**Each track** starts with a kind (1 byte), a mode (1 byte) and a count (2 bytes):

| Kind | Mode | Size of the data after that | What it is |
|---|---|---|---|
| `1` | `1` | 28 bytes | Position that does not change. It starts with X, Y and Z as floats |
| `1` | Others | 16 bytes, plus 40 for each key | Position that changes over time |
| `2` | `1` | 12 bytes for each key | Probably rotation |
| `2` | `2` | 16 bytes for each key | Probably rotation |
| Others | | 8 bytes for each key | Unknown |

There is no converter for DAK files yet. `models/jake_pierre/tweak_daks.py` shows how to change positions in them.

## BOOT.BIN

The game's program: a decrypted, relocatable MIPS executable. It also holds the text for menus, settings and the keyboard, which `patches/boot.txt` replaces.

`EBOOT.BIN` is the copy real consoles load. In the original game it is encrypted, so the build replaces it with the translated `BOOT.BIN`.

**Converting addresses:**

| To get | From an address in the program |
|---|---|
| Position in the file | Add `0x80` |
| Address in PPSSPP's memory | Add `0x08804000` |

The addresses below are program addresses.

| Address | What is there |
|---|---|
| `0x66FDC` | Loads a KSC file |
| `0x67B54` | Reads a message from a script |
| `0x6B95C` | Main loop of the script engine |
| `0x6BB78` | Jump instruction (`10`) |
| `0x6E7B4` | Speech bubble instruction (`48`) |
| `0x71050` | Prompt instruction (`8E`) |
| `0xE01B8` | Table of all instructions: 254 entries, 4 bytes each |
| `0xD8F48` | Table of 81 built-in functions |
| `0x1F418`, `0x1F8E0`, `0x200A4` | [Typed-word limit](TYPED_WORD_LIMIT.md) |
| `0x98B8C` | Keyboard dictionary search, replaced by the English keyboard patch |
| `0xE37F4` | Empty space, now used by the English keyboard patch |

If you use Ghidra and load the program at 0, its addresses match this table.

## Other files

| Format | What it is |
|---|---|
| `SGD` | Sound, in `USRDIR/data/sound/`. No known way to open them |
| `PRX` | Code libraries in `USRDIR/prx/`. Mostly audio and wireless play |
| `PMF` | Sony video. Ours was made with PSMF Stream Composer Suite |
| `SFO` | The game's title and settings. The title is at `0x158` and has 128 bytes |

`bpar` recognises a few more file types by their first bytes, but nobody has identified them: `ASC` followed by `00 10`, `XFT1`, and `B2A0`.

## Where this came from

- [ddi-tools](https://github.com/pumpkinhasapatch/ddi-tools) by swagtoy: the archive format, `bpar`, and the first notes on KSC
- `scripts/ksc_dis.py` and the notes in [AGENTS.md](../AGENTS.md): the KSC layout and instructions
- [KSC research notes](../scripts/KSC_TEXT_POOL.md): how the game reads and stores text
- [`patches/ime/README.md`](../patches/ime/README.md): the keyboard dictionaries

If you find something new, please add it here and say how you checked it.
