# Contributing

Thanks for your interest in helping with the Doko Demo Issyo PSP English translation! This is a community hobby project, and there are several ways to contribute—whether you’re interested in Japanese, programming, testing, or helping players.

## Find a way to help

- **Translation:** The game has thousands of messages, and there’s plenty to review and translate. The working text is in a public spreadsheet. To get access to edit it, ask in the project’s Discord server.
- **Reviewing text:** If you spot a line that seems inaccurate, out of character, or unfinished, please point out the specific line in an issue or in Discord. Reports from players help us find things that are easy to miss.
- **Programming:** Fixes and improvements to the build scripts or helper scripts are welcome. Please read `AGENTS.md` before making changes; it covers the repository layout, important file-format requirements, and testing.
- **Documentation:** Clear, accurate documentation helps new contributors find their way around. The project wiki contains game help and development information; check it before adding or changing material that may already be covered there.
- **Artwork:** If you think the game needs new artwork, including artwork for another language, ask pumpkinhasapatch in Discord. The project has existing vector sources that are used to make its artwork.

## Before you start

The [README](./README.md) is the best place to get an overview of the project and find the main links. For game help and development information, see the [project wiki](https://github.com/pumpkinhasapatch/dokodemo-psp-english/wiki). If you’re not sure where your contribution fits, start a conversation in the [Discord server](https://pumpkin.moe/discord).

For code contributions, clone the repository and make a focused change on a branch. A full build requires an original Japanese copy of the PSP game, which the project does not provide. The build scripts check the game image before building. Please don’t share or commit game files, extracted data, or build output.

## Translation contributions

The public translation spreadsheet is the source of truth for working text. Ask in Discord if you’d like access to contribute there. If you submit text through a pull request instead, explain where it came from and how it was checked so reviewers have useful context.

Please preserve the game’s control codes and follow the existing decisions about character names, voice, and terminology. Some patch files are generated from the spreadsheet; don’t edit files marked as automatically generated, because those edits will be overwritten. `AI_POLICY.md` explains the project’s translation and review process in more detail.

## Code contributions

Read `AGENTS.md` before editing build scripts, Atlas patches, or helper scripts. It describes important requirements, including line endings, filenames, image formats, and files that must not be changed.

The Windows and Linux build scripts do the same job, so check both when changing build behavior. If you can’t run a full build, you can still check the Linux script’s syntax:

```sh
sh -n build.sh
dash -n build.sh
```

In your pull request, say what you tested and what you couldn’t test. A syntax check or a test using temporary stub programs is useful, but it does not verify that the finished game works.

## Opening a pull request

- Keep the change focused and explain why it helps the project.
- Say what you tested and what you couldn’t test.
- Don’t include game data, extracted files, or build output.
- For translation text submitted through a pull request, explain its source and how it was reviewed.
- Don’t add yourself to the README credits in the same pull request as a code change; ask the repository owner.

Thanks for lending your time and skills to the project.
