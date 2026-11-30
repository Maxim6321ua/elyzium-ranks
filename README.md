# Ranks — Elyzium

Ranks and permissions like LuckPerms, managed through menus, with paid subscription support.

> 🇺🇦 Ранги і дозволи як LuckPerms, з керуванням через меню

Part of the **Elyzium Network** plugin set by Timoxa Craft Studio (Minecraft Bedrock, [Endstone](https://github.com/EndstoneMC/endstone)).

## Features
- Inheritance, weights, timed ranks
- Menu for groups, players, permissions
- Donatello auto-donation sync (optional)

## Install
1. Download `endstone_ranks-1.0.0-py3-none-any.whl` from the latest **Release** of this repo.
2. Put the `.whl` file into the `plugins/` folder of your Endstone server.
3. Restart the server. The config appears in `plugins/ranks/config.toml` (the plugin data folder) on first start.

Requirements: Endstone 0.11+, Bedrock Dedicated Server 1.26.60+, Python 3.10+.

### Works with
- none

## Commands
- `/rank`
- `/rank list`
- `/rank info [player: str]`
- `/rank set <player: str> <rank: str> [days: int]`
- `/rank reset <player: str>`
- `/rank donatello <action: str> [nick: str] [card: message]`

## Permissions
| Permission | Description | Default |
|---|---|---|
| `ranks.command` | Перегляд свого рангу і списку рангів | True |
| `ranks.admin` | Керування рангами, дозволами і гравцями | False |

## Languages
Texts are lang keys `ely.*`: Ukrainian for players whose game is in Ukrainian, English for everyone else. Server-side texts come from the bundled `lang.json`; forms and chat texts sent as translatable keys need the **Elyzium Texts** resource pack (repo `elyzium-i18n`, or the `elyzium-leaderboards-pack` RP).
## Notes
Set the Donatello token in the plugin data config, never in the repo.

## Build from source
```bash
pip install build
python -m build --wheel
```
The wheel is written to `dist/`.

---
Private repository of Timoxa Craft Studio. Version 1.0.0.
