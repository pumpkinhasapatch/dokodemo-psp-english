# Contributing

Thanks for your interest in helping with the Doko Demo Issyo PSP English translation! This is a community hobby project, and you do not need to know both Japanese and programming to be useful.

The easiest way to start is to say hello in the [Discord server](https://pumpkin.moe/discord).

## Ways to help

| If you... | You could... | Start with |
|---|---|---|
| Read Japanese | Check Toro's machine-translated lines, or translate the other characters | [Translating](docs/TRANSLATION_WORKFLOW.md) |
| Write good English | Fix lines that sound stiff, or do not sound like the character | [Translating](docs/TRANSLATION_WORKFLOW.md) |
| Want to play | Report wrong, cut-off or Japanese text. Testing on a real PSP or Vita is especially useful | [Playing](docs/PLAYING.md) |
| Write code | Pick something from the list of jobs, or improve the build | [Jobs that would help](docs/KNOWN_ISSUES.md#jobs-that-would-help) |
| Like taking files apart | Help work out the 3D model and sound formats | [File formats](docs/FILE_FORMATS.md) |
| Make artwork | Ask pumpkinhasapatch in Discord first. Most of the art already exists as vector files that can be exported for other languages | |

## Reporting a problem

[Open an issue](https://github.com/pumpkinhasapatch/dokodemo-psp-english/issues/new) or post in Discord. Include:

- a screenshot, or the exact text
- which character you were playing with, and roughly what was happening
- the build date shown in the game's title, or the release you used
- whether you played on PPSSPP, PSP or Vita
- a save state, if the game froze

Check [known issues](docs/KNOWN_ISSUES.md) first if you can, but do not worry about reporting something twice.

## Translations

You can edit the patch files and send a pull request, or ask in Discord for access to the spreadsheet. [Translating](docs/TRANSLATION_WORKFLOW.md) explains where each kind of text lives.

- Keep the control codes, and follow the names and terms the project already uses.
- Say where the text came from and how it was checked. Machine translation is fine as a first pass, but tell us if nobody has reviewed it. See [AI_POLICY.md](AI_POLICY.md).
- Do not edit files that say they were automatically generated.

## Code

[Building](docs/BUILDING.md) explains how the build works, and [AGENTS.md](AGENTS.md) has the detailed rules. It is written for AI coding agents, but the rules are the same for everyone. The ones that catch people out:

- **`build.cmd` and `build.sh` do the same job.** If you change one, check whether the other needs it too.
- **Line endings matter.** Patch files and `shiftjis.tbl` use CRLF, and `.sh` files use LF. Git handles this for you, but a script that writes patch files must do it too.
- **Do not change anything in `tools/`** or add new dependencies.

If you cannot run a full build, you can still check the Linux script and the patch files:

```sh
sh -n build.sh
dash -n build.sh
python3 scripts/check_patches.py --summary
```

## Pull requests

- Keep each one about a single thing, and explain why it helps.
- Say what you tested and what you could not. A syntax check is useful, but it does not show that the game works.
- **Never include game files.** That means ISOs, extracted files, and anything from `build`, `extract` or `insert`.
- Do not add yourself to the credits in the same pull request. Ask the repository owner.

Thanks for lending your time and skills to the project.
