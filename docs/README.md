# Documentation

## Playing

| Page | What it covers |
|---|---|
| [Playing](PLAYING.md) | Applying the patch, emulators and real consoles, controls, typing in English, fixing problems |
| [Game manual](GAME_MANUAL.md) | The original instruction booklet, machine-translated |
| [Known issues](KNOWN_ISSUES.md) | What is translated, what is broken and what has not been tested |
| [Character models](../models/README.md) | Optional replacement models and how to install them |

## Working on the project

| Page | What it covers |
|---|---|
| [Where things go](../CONTRIBUTING.md#where-things-go) | Which place to use for tasks, guides, translations and chat |
| [Roadmap](ROADMAP.md) | What is left before 1.0, and who each kind of work suits |
| [Building](BUILDING.md) | Running the build scripts, making an ISO or xdelta file, fixing build errors |
| [Translating](TRANSLATION_WORKFLOW.md) | Where the text lives, how to change a line, control codes, length limits, review status |
| [Scripts](SCRIPTS.md) | Every helper script, what it needs and how to run it |
| [Weblate setup](../translation/README.md) | For maintainers: the translation CSV files and the Weblate project |

## How the game works

| Page | What it covers |
|---|---|
| [File formats](FILE_FORMATS.md) | DATA.BP, KSC scripts, word lists, images, models, and useful addresses in BOOT.BIN |
| [Long text](LONG_TEXT_POOL.md) | How English lines can be longer than the Japanese |
| [Typed-word limit](TYPED_WORD_LIMIT.md) | How the limit was raised from 8 to 16 characters |
| [KSC research notes](../scripts/KSC_TEXT_POOL.md) | The original long-text investigation, with test results. Partly out of date |

Also in the repository: [CONTRIBUTING.md](../CONTRIBUTING.md), [AI_POLICY.md](../AI_POLICY.md), and [AGENTS.md](../AGENTS.md) for AI coding agents.

## Words used in these docs

- **Pokepi**: the pocket-sized characters you live with: Toro, Suzuki, Jun, Pierre and Ricky.
- **Atlas**: the program that writes translated text into game files. An *Atlas script* is a text file listing where each line goes.
- **Offset**: a position in a file, counted in bytes from the start. Written in hexadecimal, for example `$8E1C8` or `0x8E1C8`.
- **Slot**: the space the original Japanese line takes up in the file.
- **Pool**: extra space added to the end of Toro's script for English lines that do not fit their slot.
