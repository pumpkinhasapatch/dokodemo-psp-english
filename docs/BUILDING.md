# Building

The build scripts take your original ISO, extract it into the `build` folder, and put the English text and images into the extracted files. Your ISO is not changed.

You need your own copy of the game. This repository does not contain it.

## Windows

You need Windows 10 or 11 and [Python 3.8 or newer](https://www.python.org/downloads). Tick "Add python.exe to PATH" when you install it. Everything else is in the `tools` folder.

1. Download the source code from GitHub, or clone it:
   ```
   git clone https://github.com/pumpkinhasapatch/dokodemo-psp-english.git
   cd dokodemo-psp-english
   ```
2. Put your original, unmodified ISO in the project folder.
3. Close PPSSPP if it is open. It locks the files.
4. Run the script in Command Prompt or PowerShell:
   ```
   .\build.cmd
   ```

If PPSSPP is installed in `C:\Program Files\PPSSPP`, the game starts by itself at the end. Otherwise, open the `build` folder in PPSSPP.

**`build.cmd` deletes the `build` folder every time it starts.** Do not keep anything of your own in there.

## Linux

You need Wine, Python 3.8 or newer, `curl`, `tar` and `xz`. Atlas and GimConv are 32-bit Windows programs, so Wine needs 32-bit support. On Debian or Ubuntu:

```sh
sudo dpkg --add-architecture i386
sudo apt update
sudo apt install wine wine32:i386 python3 curl xz-utils
```

Then:

```sh
git clone https://github.com/pumpkinhasapatch/dokodemo-psp-english.git
cd dokodemo-psp-english
./build.sh path/to/game.iso
```

If you downloaded a zip instead of using git, the scripts may not be allowed to run yet. Fix that with `chmod +x build.sh tools/bpar/bpar`.

You can leave out the path if the ISO is in the project folder. If there is no ISO at all, the script patches the files already in `build`. That is meant for a game you extracted by hand, not for running a finished build through the script again.

The script checks for every program it needs before it changes anything, and lists all the missing ones together. The only program it normally downloads is 7-Zip.

## macOS

Nobody has tested this. `build.sh` might work with Wine, but it downloads the Linux version of 7-Zip and the included `bpar` is a Linux program, so you would have to supply 7-Zip and compile `tools/bpar/bpar.c` yourself. If you get it working, please open a pull request.

## The tools

| Program | What it does | Windows | Linux |
|---|---|---|---|
| [Atlas](https://github.com/stevemonaco/Atlas) | Writes text into game files | Included | Included, runs in Wine |
| [bpar](../tools/bpar/README.md) | Reads and writes `DATA.BP` | Included | Included. Built from source if missing |
| [GimConv](../tools/GimConv/README.md) | Converts PNG to GIM | Included | Included, runs in Wine |
| [pngquant](https://pngquant.org) | Reduces images to 16 colours | Included | Uses yours if installed, otherwise the included Windows version in Wine |
| [7-Zip](https://www.7-zip.org) | Extracts the ISO | Included | Downloaded |
| [armips](https://github.com/Kingcom/armips) | Applies the English keyboard patch | Included | Included, runs in Wine |
| Python 3.8+ | Runs `scripts/pool_build.py` | Install it | Install it |

You do not need to install anything with pip to build the game.

## What the scripts do

`build.cmd` and `build.sh` do the same job, with small differences in order.

1. Check the ISO's MD5 checksum, then extract it into `build`.
2. Replace the icon and background from `xmb/`, and write the build date into the game title.
3. Apply the English keyboard patch from `patches/ime/` to `BOOT.BIN`, and put its two dictionaries into `DATA.BP`.
4. Apply the menu text in `patches/boot.txt` to `BOOT.BIN`.
5. Copy `BOOT.BIN` over `EBOOT.BIN`, so the game loads the translated version.
6. Extract the original scripts and word lists from `DATA.BP` into `extract/`. This only happens the first time.
7. Copy them to `insert/`, apply each character's text patches with Atlas, and write them back.
8. Convert every PNG in `textures/` to GIM and write them into `DATA.BP`. This is the slow part.
9. Run `scripts/pool_build.py`, which finishes Toro's text.

### The last step: `pool_build.py`

Atlas can only write a line that is no longer than the Japanese one. `pool_build.py` gets around that for Toro. It:

- raises the typed-word limit to 16 characters ([how](TYPED_WORD_LIMIT.md))
- rebuilds `NEKO.KSC` from the original with all of Toro's patches, moving long lines to the end of the file ([how](LONG_TEXT_POOL.md))
- rebuilds Toro's word list, `NEKO.DIC`

It backs up `DATA.BP` while it inserts Toro's script, restores it if that fails, and reads the script back to check it.

**If you only changed Toro's text, run this step alone** instead of rebuilding everything:

```
python scripts/pool_build.py
```

It always starts from the original script in `extract/`, so running it again is safe. Keep that folder. Delete it only if you think it was made from a modified game, and then rebuild from a clean ISO.

| Option | What it does |
|---|---|
| `--word-max N` | Sets the typed-word limit, from 8 to 16. The default is 16. |
| `--no-base` | Leaves out both layers of unreviewed base translation. Lines that only they cover stay Japanese. |
| `--no-base-long` | Leaves out only the base lines that make the script file bigger. |
| `--no-dic` | Leaves the word list as Atlas made it. |
| `--no-op-rewrite` | For troubleshooting. Does not move strings that the script refers to directly, so some choices stay untranslated. |
| `--hooks` | Uses the old long-text method. It conflicts with the English keyboard patch, so do not use it in a normal build. |
| `--build DIR`, `--extract DIR` | Uses other folders instead of `build` and `extract`. |

## Adding character models

Building the game again removes any replacement models, so install them last. See [Character models](../models/README.md).

## Making an ISO

PPSSPP can run the `build` folder directly. You only need an ISO to play on a real console or to make an xdelta patch.

[UMDGen](https://www.gamebrew.org/wiki/UMDGen_PSP) is a Windows program for editing PSP disc images.

1. In UMDGen, choose **File > Open Disk Image** and open your original, unmodified ISO.

   <img width="775" alt="The original game opened in UMDGen" src="https://github.com/user-attachments/assets/8cf28917-4ae0-4025-a1ff-29de72e56965" />

2. Right-click the empty space below `UMD_DATA.BIN` and choose **Add > Existing folder**. Pick the `PSP_GAME` folder inside `build`, and answer **Yes to all** to replace the files.
3. Go to `PSP_GAME/SYSDIR`. Right-click `BOOT.BIN` and choose **File Relinker > Use Selected File as Source**. Then right-click `EBOOT.BIN` and choose **File Relinker > Relink To '/PSP_GAME/SYSDIR/BOOT.BIN'**.
4. Press **Ctrl+S** and save as an uncompressed ISO.

Step 3 makes both names point to the translated file. Without it, v0.1.0 crashed on real consoles. The build now copies `BOOT.BIN` over `EBOOT.BIN`, so the step may no longer be needed, but nobody has tested a build on real hardware without it. Do it for any ISO you share.

## Making an xdelta patch

Never share an ISO or the `build` folder. Share an xdelta patch, which contains only our changes.

1. Open [Delta Patcher](https://github.com/marco-calautti/DeltaPatcher) and click the arrow button to switch to patch creation.
2. Set the original file to your untouched ISO, and the modified file to the ISO you made in UMDGen.
3. Choose where to save the patch, and create it.
4. Test the patch on a clean copy of the original ISO before you share it.

## Fixing build errors

**The checksum is incorrect.**
The ISO is a different game, a different version, or has already been patched. See the [README](../README.md#installation) for the right one. You can continue anyway, but text may be written to the wrong places.

**A program is missing.**
Check that the `tools` folder is complete. Antivirus software sometimes removes these programs.

**Game files are missing from the `build` folder.**
The script could not find an ISO, or the ISO did not extract. If yours is inside a zip, 7z or rar file, extract it first. On Linux, some programs extract the game with lowercase file names, which does not work.

**`Length of string exceeded size specified by #FIXEDLENGTH!`**
An English line is longer than its Japanese slot. For Toro this is only a warning: `pool_build.py` applies the full line later. For everyone else, shorten the line. See [length limits](TRANSLATION_WORKFLOW.md#length-limits).

**`character 'X' is not in shiftjis.tbl`**
A line uses a character the game cannot show, such as `<`, `>` or a long dash. Use `^`, `-` or `～`, or reword it.

**`WARNING : index-color conversion not supported.`**
GimConv was given an image that is not in 8-bit indexed format. The build runs pngquant first to prevent this, so check that pngquant works.

**`Filesize too large! Archive corrupt, aborting...`**
`DATA.BP` is damaged. Older versions of bpar caused this when a replacement file was smaller than the original, so make sure your copy of the project is up to date. Check that new textures have the same width and height as the originals, then rebuild from the ISO.

**`PermissionError` or `WinError 32`**
Another program has the files open. Close PPSSPP and any Explorer window showing the folder, then run the script again.

**The build seems to hang while inserting a file.**
bpar may be waiting for the answer to a question it does not show. See the [bpar notes](FILE_FORMATS.md#using-bpar).

**Old text still shows up in the game.**
Make sure you are not loading an old save state. If that is not it, look for leftover files in `patches/`: every `toro*.txt` file in there is applied.
