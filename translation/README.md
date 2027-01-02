# Translation files and Weblate

This folder holds the text of all five character scripts as CSV files, ready to be translated in [our Weblate project](https://hosted.weblate.org/engage/dokodemo-psp-english/).

**Translations made here do not reach the game yet.** Every translation is still empty, and nothing converts these files to patches. To change text in the game today, see [Translating](../docs/TRANSLATION_WORKFLOW.md). The plan is for these files to replace the Google spreadsheet as the source of truth.

## The files

```
translation/<character>/en.csv         English. Other languages go next to it: de.csv, es.csv
translation/templates/<character>.csv  Empty copies Weblate uses to start a new language
```

The folders are `neko` (Toro), `robo` (Suzuki), `usagi` (Jun), `inu` (Pierre) and `kaeru` (Ricky).

| Column | Contents |
|---|---|
| `location` | Script name and offset, such as `NEKO.KSC:004932` |
| `source` | Japanese text |
| `target` | The translation |
| `context` | Offset in the script, in hexadecimal. **This identifies the line** |
| `developer_comments` | Byte limit, and the expression shown with the line if known |

`ID`, `fuzzy` and `translator_comments` are part of Weblate's format and are empty.

- Do not change `context`, and do not remove lines that look like duplicates. The same Japanese often appears in different places.
- Keep [control codes](../docs/TRANSLATION_WORKFLOW.md#control-codes) such as `[WORD1]` and `[LR]`.
- The byte limit includes the end marker, so it is one more than `#FIXEDLENGTH` in a patch file.
- If a comment says a line ends with `04 00`, do not type it. Whatever writes the text back to the game has to add it.

## Setting up Weblate

This is for maintainers, in case the project has to be set up again. You need a Weblate server and an API token from someone allowed to create projects.

1. Push the CSV files to GitHub first, because Weblate clones the repository.
2. See what the script would do:
   ```
   python weblate/setup_weblate.py --url https://YOUR-WEBLATE
   ```
3. Set `WEBLATE_TOKEN` to your token, and run it again with `--apply`.

It creates one project with a component for each of the five scripts. To do it by hand, use **Add new translation component > From version control** with these settings:

| Setting | Value |
|---|---|
| Repository | The GitHub URL for the first component, then `weblate://dokodemo-psp-english/neko` for the others |
| File format | CSV file |
| File mask | `translation/neko/*.csv` |
| Template for new translations | `translation/templates/neko.csv` |
| Monolingual base language file | Leave empty |
| Source language | Japanese |
| Translation flags | See `FLAGS` in `weblate/setup_weblate.py` |

### Keeping GitHub and Weblate in sync

- **Weblate to GitHub:** give Weblate a deploy key with write access, or a GitHub token if you want it to open pull requests. Then turn on **Push on commit**.
- **GitHub to Weblate:** add `https://YOUR-WEBLATE/hooks/github/` as a webhook on the repository.

### Checking the length

`weblate/ksc_bytes_check.py` warns translators when a line is longer than the Japanese. Custom checks only work on a server you host yourself, so **it does not run on hosted.weblate.org**. Translators there have to follow the byte limit in each line's comment. Copy the file to Weblate's Python path and add this to its settings:

```python
CHECK_LIST += ("ksc_bytes_check.KscByteLimitCheck",)
```

To test it, run `python weblate/test_ksc_bytes_check.py` from the project folder.

## Making the CSV files again

**This empties every translation.** Only do it before translating starts, or merge the old translations back in by `context`.

```
mkdir translation/exports
python scripts/ksc_extract.py extract/NEKO.KSC -o NEKO_text.xlsx
python scripts/build_weblate_csv.py NEKO_text.xlsx neko NEKO.KSC
```

Both scripts need `openpyxl`. The files in `translation/exports` do not need to be committed.

## Before you invite translators

These files contain the game's complete Japanese dialogue. Think about who should be able to see them before you make a Weblate project public.
