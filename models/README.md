# Character models

Optional replacement models for the Pokepi. Each folder is one model, laid out
the same way as the files inside `DATA.BP`.

| Model | Folder | Replaces | In-game name | Source model |
|---|---|---|---|---|---|
| Koneko | `koneko_toro` | Toro | Toro | [Koneko mo Issho: Koneko by Mihna-Cohrvenn (DeviantArt)](https://www.deviantart.com/mihna-cohrvenn/art/1198218548) (`koneko_toro/source/Koneko.blend`) |
| Sora | `sora_over_toro` | Toro | Sora | [Sora, Toro and Friends: Onsen Town (The Models Resource)](https://models.spriters-resource.com/mobile/toroandfriendsonsentown/asset/327150/) |
| Jake | `jake_pierre` | Pierre | Jake | [Jake, Bloons Adventure Time TD (The Models Resource)](https://models.spriters-resource.com/pc_computer/bloonsadventuretimetd/asset/347594/) |
| L. Suzuki (purple robot) | `L_suzuki` | Suzuki | LSuzuki | Main game and title screen | No download: made for this project from the game's Suzuki model and a reference picture (`L_suzuki/purple_robot.py`) |

## Installing

Build the game first (`build.cmd` on Windows, `build.sh` on Linux), then run
these from the top folder of the repository. Use `python3` instead of `py` on
Linux.

```
py scripts\insert_models.py koneko_toro
py scripts\insert_models.py sora_over_toro
py scripts\insert_models.py jake_pierre
py scripts\insert_models.py L_suzuki
```

Several at once:

```
py scripts\insert_models.py sora_over_toro jake_pierre L_suzuki
```

Other options:

```
py scripts\insert_models.py                    (asks which models to install)
py scripts\insert_models.py --list             (shows what each model replaces)
py scripts\insert_models.py --dry-run L_suzuki (checks only, changes nothing)
```

- `koneko_toro` and `sora_over_toro` both replace Toro, so choose only one.
- Building the game again removes the models.
- The title screen has its own copy of each model. The script copies the main
  model files it needs into the model's `CHARMODEL_TITLE` folder and inserts
  them. A different file already there is replaced, so edit the main folder
  (`NEKO`, `ROBO`, `INU`), not the copy.

## Names

The in-game name is read from `name.txt` in each model folder. Names use plain
English characters: up to 7 for Toro, Suzuki and Jun, and up to 11 for Pierre,
Ricky and Kuro.
