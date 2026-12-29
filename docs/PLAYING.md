# Playing the translation

## What you need

- An original Japanese copy of Doko Demo Issyo for PSP (2004), dumped as an `.iso`. The [README](../README.md#installation) lists the serial numbers and checksums.
- The latest `.xdelta` patch from the [Releases page](https://github.com/pumpkinhasapatch/dokodemo-psp-english/releases).
- [PPSSPP](https://www.ppsspp.org), or a PSP or PS Vita that can run homebrew.

If you own the UMD, a PSP with custom firmware can dump it to an ISO. See the [ConsoleMods PSP wiki](https://consolemods.org/wiki/PSP:PSP_Mods_Wiki). PS Vita owners should start with [vita.hacks.guide](https://vita.hacks.guide/) or the [Vita mods wiki](https://consolemods.org/wiki/Vita:Vita_Mods_Wiki).

## Applying the patch

An xdelta patch contains only the differences between the original game and the translated one. You combine it with your own ISO to get the English version.

| Program | Works on |
|---|---|
| [Online xdelta patcher](https://kotcrab.github.io/xdelta-wasm/) | Any web browser |
| [Delta Patcher](https://github.com/marco-calautti/DeltaPatcher) | Windows, macOS, Linux |
| [xdelta UI](https://www.romhacking.net/utilities/598/) | Windows |

1. Choose your original ISO as the source (or original) file.
2. Choose the `.xdelta` file as the patch.
3. Apply the patch and save the result as a new file.

**If you use Delta Patcher,** click the settings icon and turn on "Backup original file" first. Otherwise it overwrites your original ISO. Every new release is applied to the original game, not to the previous translation, so you need to keep it.

If the patch will not apply, your ISO is probably a different version or has already been modified. Compare its checksum with the one in the README. If you cannot get a matching copy, try [building the game](BUILDING.md) instead.

## Starting the game

- **PPSSPP:** open the translated ISO, or the project's `build` folder if you built it yourself.
- **PSP or PS Vita:** copy the translated ISO to your console the way you would any other game backup.

**After updating to a new version, do not load an old PPSSPP save state.** A save state brings back the old game code and text. Use the game's own save instead.

## Controls

| Button | PPSSPP keyboard default | What it does |
|---|---|---|
| Circle | X | Select, talk |
| Cross | Z | Cancel |
| D-pad | Arrow keys | Choose a letter or option |
| D-pad right, when nothing is happening | Right arrow | Open the main menu |

As in most Japanese PSP games, Circle confirms and Cross cancels.

The [game manual](GAME_MANUAL.md) explains the menus, the notebook, going out, friends and items.

## Typing in English

The keyboard suggests English words as you type. For example, `sch` lists words that start with "sch".

- Capital and small letters are treated the same. Spaces and apostrophes are ignored when it looks up words.
- After four letters the list is short, so keep typing if you do not see your word. A complete word that is in the list always comes up.
- Digits and punctuation do not give any suggestions.
- Words you teach a Pokepi can be up to 16 characters long. The original game allowed 8.

These features were added in December 2026. Older releases do not have them.

## Problems while playing

**Some text is still in Japanese.**
This is expected. See [what is translated](KNOWN_ISSUES.md#what-is-translated).

**The game works in PPSSPP but not on a real PSP or Vita.**
Release v0.1.0 had no `EBOOT.BIN`, which real consoles need. Use v0.1.0-fixed or newer. If you built the game yourself, follow [Making an ISO](BUILDING.md#making-an-iso), including the relinking step.

**The menus are in Japanese on a real console, but the dialogue is in English.**
The console is loading the original `EBOOT.BIN`. Follow the same relinking step.

**The game freezes on a black screen when it starts.**
The game files are damaged. Apply the patch to a clean ISO again. If you built the game yourself, delete the `build` folder and rebuild.

**The game freezes or crashes while a Pokepi is talking.**
A translated line is probably broken. Please [open an issue](https://github.com/pumpkinhasapatch/dokodemo-psp-english/issues/new) with a screenshot, a save state if you have one, and roughly what was happening.

If you are still stuck, ask in the [Discord server](https://pumpkin.moe/discord).
