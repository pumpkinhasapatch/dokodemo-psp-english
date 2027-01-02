<h1 align="center">
  <br>
  <img src="textures/GUI/TITLE/TITLE.png" alt="Doko Demo Issyo PSP English Translation Project">
  <br>
</h1>

<h4 align="center">A work-in-progress <a href="https://en.wikipedia.org/wiki/Fan_translation_of_video_games">English translation</a> <a href="https://en.wikipedia.org/wiki/Patch_(computing)">patch</a> for <a href="https://www.ign.com/games/doko-demo-issyo-psp">Doko Demo Issyo</a> on the PlayStation Portable.</h4>

<p align="center">
  <a href="#installation">Installation</a> -
  <a href="docs/README.md">Documentation</a> -
  <a href="#building">Building</a> -
  <a href="#contributing">Contributing</a> -
  <a href="#credits">Credits</a> -
  <a href="#license">License</a>
</p>

<p align="center">
  <a href="https://pumpkin.moe/discord"><img src="https://img.shields.io/discord/1454051443559497822?logo=discord&logoColor=white&color=5865F2&label=Fan%20Translation%20chat" alt="Discord"></a>
  <a href="https://discord.gg/3EYqGKpqNG"><img src="https://img.shields.io/discord/824319065773441045?logo=discord&logoColor=white&color=5865F2&label=Toro's%20Friend%20Dungeon" alt="Discord"></a><br>
  <a href="https://github.com/pumpkinhasapatch/dokodemo-psp-english/releases"><img src="https://img.shields.io/github/downloads/pumpkinhasapatch/dokodemo-psp-english/total" alt="Releases"></a>
  <a href="https://github.com/pumpkinhasapatch/dokodemo-psp-english/issues"><img src="https://img.shields.io/github/issues/pumpkinhasapatch/dokodemo-psp-english" alt="Issues"></a>
  <a href="https://github.com/pumpkinhasapatch/dokodemo-psp-english/commits/main"><img src="https://img.shields.io/github/last-commit/pumpkinhasapatch/dokodemo-psp-english/main" alt="Commits"></a>
  <a href="https://hosted.weblate.org/engage/dokodemo-psp-english/"><img src="https://hosted.weblate.org/widget/dokodemo-psp-english/svg-badge.svg" alt="Translation status"></a>
  <a href="https://ko-fi.com/pumpkinhasapatch"><img src="https://img.shields.io/badge/support_me_on-ko_fi-red?logo=ko-fi" alt="Ko-Fi"></a>
</p>

<div align="center">
  <img src="https://github.com/user-attachments/assets/fbbbe89f-6f7c-42e3-9df7-bc4bd4d1acdf" width=49%>
  <img src="https://github.com/user-attachments/assets/75d22216-744a-4f1c-b305-76a6cebd77cb" width=49%>
</div>

Doko Demo Issyo is a 2004 life sim about living with a Pokepi, a pocket-sized friend who learns the words you teach them and uses them in conversation. It was only released in Japan, which makes it hard for anyone else to enjoy. This project translates the PSP version into English.

> **This is a work in progress.** Toro is the only character whose script is translated so far, and most of his lines are **machine translation that nobody has reviewed yet**. Suzuki, Jun, Pierre and Ricky still mostly speak Japanese. See [what is translated](docs/KNOWN_ISSUES.md#what-is-translated) for details.

## Installation

You need your own copy of the original Japanese game, dumped as an `.iso` file. **It has to be the PlayStation Portable version from 2004.** The PS1 original, Rettsu Gakkou and other games in the series will not work.

| Game title | Doko Demo Issyo / Doko Demo Issho Portable (PSP, 2004) |
|------------|--------------------------------------------------------|
| Original box art | <img alt="どこでもいっしょ「PSP」" src="https://static.wikia.nocookie.net/dokodemo/images/d/d5/5052001-01.jpg" width="200px"><img width="200px" alt="dokodemo-umd-disc-hq" src="https://github.com/user-attachments/assets/8ea73365-10c3-4528-9087-1934d9d9d95a" /> |
| Serial | UCJS 10002, UCJS 18002 |
| Version | 1.01 |
| Edition | Original, PSP the Best |
| MD5 checksum |  a7d8ff8050ac0d1fd6b0d5970eecbd8d |
| SHA256 checksum | c78d0974f660cd92c1b10a1466ac278625d38e4dd93bfb48f66f090ff7a4c119 |

The checksums match [this disc on Redump](http://redump.org/disc/39834).

1. Download the latest `.xdelta` file from the [Releases page](https://github.com/pumpkinhasapatch/dokodemo-psp-english/releases).
2. Open the [online xdelta patcher](https://kotcrab.github.io/xdelta-wasm/) in your browser. Choose your original ISO as the source file and the `.xdelta` file as the patch.
3. Apply the patch and save the translated game. Keep your original ISO, because you will need it again for the next release.
4. Open the new ISO in [PPSSPP](https://www.ppsspp.org), or copy it to a modded PSP or PS Vita.

[Playing the translation](docs/PLAYING.md) covers other patching programs, real consoles, controls, typing in English and what to do if something goes wrong.

Releases can be older than the code in this repository. To play the newest version, [build it yourself](#building).

## Building

The build scripts extract your copy of the game into a `build` folder and put the English text and images into it.

**Windows:** install [Python 3.8 or newer](https://www.python.org/downloads) with "Add python.exe to PATH" ticked, put your original ISO in the project folder, then run:

```
.\build.cmd
```

**Linux:** install Wine (with 32-bit support) and Python 3.8 or newer, then run:

```sh
./build.sh path/to/game.iso
```

When it finishes, open the `build` folder in PPSSPP. [Building](docs/BUILDING.md) has the full instructions, including how to make your own ISO and xdelta files.

## Documentation

| I want to... | Read |
|---|---|
| Play the game in English | [Playing](docs/PLAYING.md) and the [game manual](docs/GAME_MANUAL.md) |
| Build the patch myself | [Building](docs/BUILDING.md) |
| Translate or review text | [Translating](docs/TRANSLATION_WORKFLOW.md) |
| Understand the game's files | [File formats](docs/FILE_FORMATS.md) |
| Use the helper scripts | [Scripts](docs/SCRIPTS.md) |
| Play as a different character model | [Character models](models/README.md) |
| See what is left to do | [Roadmap](docs/ROADMAP.md) |
| Check whether a bug is already known | [Known issues](docs/KNOWN_ISSUES.md) |

## Contributing

Doko Demo Issyo is a game about talking, with thousands of messages per character, so there is a lot to do. We need people who can read Japanese, people who can write natural English, people who like taking old games apart, and people who will play the game and tell us what looks wrong.

Start with [CONTRIBUTING.md](CONTRIBUTING.md) and say hello in the [Discord server](https://pumpkin.moe/discord). If you find a bug or a bad line, [open an issue](https://github.com/pumpkinhasapatch/dokodemo-psp-english/issues/new).

You can also support pumpkinhasapatch on Ko-fi. I spend a lot of time working on this game and writing documentation, and this allows me to keep going. Supporters get a special role in our Discord server, access to exclusive content and a personal thank you message.

[![ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/G2G21RWPXP)

## Credits

- **[pumpkinhasapatch](https://github.com/pumpkinhasapatch)** - Build script and Atlas script programming, project documentation, Toro's messages and dialogue, quality assurance.
- **cms7_** - Creator of the [Suzuki Station website](https://suzukistation.neocities.org) and translator of some of Suzuki and Jun's messages and diary entries from the game.
- **[swagtoy](https://swag.toys)** - Developed the [ddi-tools](https://github.com/pumpkinhasapatch/ddi-tools) set of scripts including the **bpar** archiving tool for the game's DATA.BP file, which made it possible to read and modify most of the game's data.
- **[verkkarscd](https://github.com/verkkarscd)** - IME word prediction patch and Chinese translation team

### Dependency programs used by build scripts:
The following programs are included in the `tools` folder or required for the `build.cmd` and `build.sh` scripts to work. They have their own licenses and are not covered by the GPL. All of them except GimConv are open source, and the source code can be found on the linked pages:

- [Atlas v1.12 by Steve Monaco "Klarth"](https://github.com/stevemonaco/Atlas) (older versions at [Romhacking.net](https://www.romhacking.net/utilities/224)) - A text patching tool and scripting language to insert new text over the Doko Demo Issyo game data.
- bpar by swagtoys - https://code.neko.rehab/ddi-tools/file (dead link, [archived](https://github.com/pumpkinhasapatch/ddi-tools)) - To extract and insert files from the game's proprietary DATA.BP archive.
- [GimConv](https://www.psdevwiki.com/ps3/GimConv) - Sony's freeware (proprietary) Windows program for converting PNG images to the GIM format the game uses. This project uses the version from [RCOMage](https://github.com/kakaroto/RCOMage/releases/tag/1.1.1).
- [armips](https://github.com/Kingcom/armips) - open-source MIPS/ARM assembler. Applies the English keyboard patch.
- [pngquant](https://pngquant.org) - reduces textures to a 16-colour palette before GimConv
- [7-Zip](https://www.7-zip.org) - extracts the game ISO

### Other people who indirectly helped:
- [Suzuki Log](https://suzukilog.jimdofree.com/) for transcribing some of Suzuki's text from the game into Japanese.
- [Jisho.org](https://jisho.org/about) and [Yomitan](https://github.com/themoeway/yomitan) developers for creating simple interfaces to browse digital Japanese-English dictionaries, used to look up tricky words and sentences when translating the game.
- [JMdict](https://www.edrdg.org/wiki/index.php/JMdict-EDICT_Dictionary_Project), [KANJIDIC](https://www.edrdg.org/wiki/index.php/KANJIDIC_Project) and others for providing the large databases of information on Japanese words powering software like Jisho and Yomitan.
- Clyde Mandelin "Tomato" for giving the world the [Mother 3 Fan Translation](https://mother3.fobby.net) and [Legends of Localization website](https://legendsoflocalization.com/), which laid the foundation of what good fan translation should be like.
- [RikuKH3](https://gbatemp.net/threads/steins-gate-anyone-familiar-with-this-game-engine.346275/page-2#post-5065600) for the [Stein's Gate PSP Translation](https://github.com/BASLQC/steins-gate-psp-patch/blob/master/data/shiftjis.tbl) which gave inspiration and the shiftjis.tbl file used by Atlas for text encoding. Some changes were made to it in our project to work with Doko Demo Issyo Portable.
- [baalzeebul on Reddit](https://www.reddit.com/r/PSP/comments/17op7f2/doko_demo_issho_psp_english_guide_pdf_part_1/) for some translations in their "Doko Demo Issho English Translation Guide" (mainly for the "Teach word" menus).

Please contact the repository owner if you have helped out and would like to be added to the credits or have your credit changed.

## License

The code, text and images in this repository (except contents of the `tools` folder) are available under the [GNU General Public License](./LICENSE-GPL.txt) version 3 or later.

### Disclaimer
This translation patch is a hobby project created from many hours of work by English-speaking fans of the Doko Demo Issyo series. It is not an official product developed by, associated with, approved, nor endorsed by Sony Interactive Entertainment or BeXide, Inc.

**We do not endorse piracy** - it hurts legitimate developers and puts us at risk of developing the translation project. If official Doko Demo Issyo games or merchandise are ever made available in your country, please support the original creators of the series by purchasing them.
