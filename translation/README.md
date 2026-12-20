# Crowdsourced translation with Weblate

Japanese → English (and other languages) for the NEKO and KAERU `.KSC` scripts.

```
translation/neko/en.csv          Weblate CSV, English, targets empty   (one file per language: de.csv, es.csv ...)
translation/kaeru/en.csv
translation/usagi/en.csv, translation/robo/en.csv, translation/inu/en.csv   (same layout; templates in translation/templates/)
translation/templates/*.csv      template Weblate copies when someone starts a new language
weblate/setup_weblate.py         creates the project + one component per script through the API
weblate/ksc_bytes_check.py       optional check: translation must fit the original's byte size
scripts/ksc_extract.py             .KSC -> spreadsheet;   scripts/build_weblate_csv.py  spreadsheet -> these CSVs
```

Each string is identified by its hex file offset (`context` column). Translators see the byte limit and the
emotion value under "Source string description" (`developer_comments`). Keep control codes such as `[WORD1]`,
`[VAR0]`, `[NYA]`, `[LR]` exactly as in the source; the `placeholders` check enforces it.

## 1. The CSV files are the source of truth
These files replace the Google spreadsheet. Edit translations in Weblate (or in the CSVs directly) and commit;
nothing else needs to be exported. `scripts/ksc_extract.py` and `scripts/build_weblate_csv.py` are only needed to
regenerate the CSVs from a `.KSC` file.

## 2. Create the Weblate project (needs a Weblate server and an API token)
```
WEBLATE_TOKEN=... python weblate/setup_weblate.py --url https://YOUR-WEBLATE            # dry run
WEBLATE_TOKEN=... python weblate/setup_weblate.py --url https://YOUR-WEBLATE --apply
```
Same thing in the web UI (per the migration guide): **+ → Add new translation project**, then
**Add new translation component → From version control** for each script with:

| Setting | NEKO | KAERU |
|---|---|---|
| Repository URL | the git URL above | `weblate://dokodemo-psp-english/neko` (shares the checkout) |
| File format | CSV file | CSV file |
| File mask | `translation/neko/*.csv` | `translation/kaeru/*.csv` |
| Template for new translations | `translation/templates/neko.csv` | `translation/templates/kaeru.csv` |
| Monolingual base language file | *(empty)* | *(empty)* |
| Source language | Japanese | Japanese |
| Translation flags | see `FLAGS` in `setup_weblate.py` | same |

## 3. Continuous localization
- **Weblate → repo:** give Weblate push access (deploy key with write access, or a GitHub token via the GitHub
  integration so it opens pull requests), then enable *Push on commit* with a commit interval.
- **Repo → Weblate:** add the webhook `https://YOUR-WEBLATE/hooks/github/` to the GitHub repository.
- Before reinserting text into the game, merge the translated `en.csv` back into the spreadsheet / your own tool.

## 4. Optional: enforce the byte limit (self-hosted Weblate only)
Copy `weblate/ksc_bytes_check.py` onto Weblate's Python path and add
`CHECK_LIST += ("ksc_bytes_check.KscByteLimitCheck",)` to its settings. Test locally: `python weblate/test_ksc_bytes_check.py`.

## Heads-up
The CSVs contain the full game script. Keep the repository and the Weblate project private (or restricted to
invited translators) unless you are sure you may publish the text.
