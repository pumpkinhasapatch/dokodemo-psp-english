# Character models

Optional replacement models for the Pokepi. Each folder is one model, laid out
the same way as the files inside `DATA.BP`.

| Character | Folder | Replaces | In-game name | Screenshot | Source model |
|---|---|---|---|---|---|
| [Koneko Toro](https://dokodemo.fandom.com/wiki/Koneko_mo_Issho) | `koneko_toro` | Toro | Toro | <img width="240" src="https://github.com/user-attachments/assets/a3855dc8-44d4-4bee-b2f9-4d0af2f09d37" /> | [Koneko mo Issho: Koneko by Mihna-Cohrvenn (DeviantArt)](https://www.deviantart.com/mihna-cohrvenn/art/1198218548) |
| [Sora](https://dokodemo.fandom.com/wiki/Sora) | `sora_over_toro` | Toro | Sora | <img width="480" height="272" alt="UCJS10002_00018" src="https://github.com/user-attachments/assets/952ff29b-9a62-47b4-9f3b-54249231fc51" /> | [Sora, Toro and Friends: Onsen Town (The Models Resource)](https://models.spriters-resource.com/mobile/toroandfriendsonsentown/asset/327150/) |
| [L. Suzuki](https://dokodemo.fandom.com/wiki/L._Suzuki) (purple robot) | `L_suzuki` | Suzuki | LSuzuki | <img width="480" height="272" alt="UCJS10002_00020" src="https://github.com/user-attachments/assets/1a816efd-2d11-4cfc-82dc-e63466ae6015" /> | Made for this project from the game's Suzuki model and a reference picture from Suzuki's diary (`L_suzuki/purple_robot.glb`) |
| [Jake](https://adventuretime.fandom.com/wiki/Jake) | `jake_pierre` | Pierre | Jake | <img width="240" src="https://github.com/user-attachments/assets/119b5b71-1340-4aee-9989-5cfa21658c28" /> | [Jake, Bloons Adventure Time TD (The Models Resource)](https://models.spriters-resource.com/pc_computer/bloonsadventuretimetd/asset/347594/) |

## Installing

Build the game first (`python3 build.py`, or `build.cmd` on Windows / `build.sh` on Linux/macOS), then run
these from the top folder of the repository. Use `python3` instead of `py` on
Linux/macOS.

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
