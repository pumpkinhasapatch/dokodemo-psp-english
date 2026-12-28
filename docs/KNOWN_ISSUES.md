# Known issues and untested areas

## Testing

Tested in **PPSSPP v1.20.4 on Windows** only. Not tested on real PSP hardware or other emulators. A long play-through of every scene has not been done.


## English IME patch (`patches/ime/`, added by the developer)

- It is applied before the text patches. The long-text fix and the 16-character limit were checked together with it in a test build (BOOT.BIN differs from the IME-only file only in the three word-limit bytes; the two dictionaries are still in `DATA.BP`; the long-text messages pass the emulation check). Not played in the game with both together yet.
- The IME delta comes from the Chinese release and also changes some Japanese strings in `BOOT.BIN` (for example `女`, `男`, `年`, `月`, `日`, `型`, `座` become other characters). Where `patches/boot.txt` translates the same string, Atlas overwrites it afterwards and it is fine. Strings that `boot.txt` does not cover (for example the blood type labels near `$D8370`) may show wrong characters. Worth a look in game by the developer.
- `build.cmd`: the IME block originally called `wine` and a relative `bpar` path, which do not work on Windows; it now uses `tools\xdelta3\xdelta3.exe` and absolute paths.
- Long text used to need two `BOOT.BIN` handlers that sat in the same padding as the IME code. It now uses the script's own jump opcode instead (see [LONG_TEXT_POOL.md](LONG_TEXT_POOL.md)), so nothing in `BOOT.BIN` conflicts. This uses about 53 KB more of `NEKO.KSC` (about 354 KB added in total). If the game ever crashes at start-up, try `--no-base-long` to see whether the size matters.

## Build integration

`build.cmd`/`build.sh` run `scripts/pool_build.py` as their last step, so Python 3.8+ is now a build requirement. A possible later cleanup is to move more of the Atlas patching into the pool tool, so Atlas is only needed for the menus and textures.
