# Documentation

| Page | What it covers |
|------|----------------|
| [BUILDING.md](BUILDING.md) | Build instructions, including the `pool_build.py` step, its options, and troubleshooting |
| [LONG_TEXT_POOL.md](LONG_TEXT_POOL.md) | The long-text fix: how English lines longer than the Japanese fit, and how the game reads them |
| [TYPED_WORD_LIMIT.md](TYPED_WORD_LIMIT.md) | The typed-word limit raised from 8 to 16 characters |
| [NAME_LIMIT.md](NAME_LIMIT.md) | The player and pet name limit raised from 4 to 15 letters |
| [TRANSLATION_WORKFLOW.md](TRANSLATION_WORKFLOW.md) | How Toro's text was translated, patch layers and precedence, tools, review status |
| [KNOWN_ISSUES.md](KNOWN_ISSUES.md) | What is not done, what is untested, what needs a human look |
| [../scripts/KSC_TEXT_POOL.md](../scripts/KSC_TEXT_POOL.md) | Low-level research notes (opcodes, BOOT.BIN addresses, test results) |

Status in one paragraph: with the full build, Toro's script, string table, menus, signs and word list are translated into English, long lines display, and typed words can be up to 16 characters. It was tested in PPSSPP v1.20.4 on Windows only. A large part of the text is **unreviewed machine translation**; see [TRANSLATION_WORKFLOW.md](TRANSLATION_WORKFLOW.md) and `AI_POLICY.md`.
