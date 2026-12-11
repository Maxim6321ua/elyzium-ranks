# Ranks — Elyzium

**English** · [Українська](README.uk.md)

Ranks and permissions like LuckPerms, managed through menus, with paid subscription support.

## Features
- Inheritance, weights, timed ranks
- Menu for groups, players, permissions
- Donatello auto-donation sync (optional)

## Installation
1. Open **Releases** on the right and download **`endstone_ranks-1.0.0-py3-none-any.whl`** from the latest release.
2. Copy the `.whl` file into the `plugins/` folder of your [Endstone](https://github.com/EndstoneMC/endstone) server.
3. Restart the server. In the console you should see `Enabling ranks`.

**Requirements:** Endstone 0.11 or newer, Bedrock Dedicated Server 1.26.60+, Python 3.10+.

### Other Elyzium plugins
- No other plugins needed.

## Commands
| Command | What it does | Usage |
|---|---|---|
| `/rank` | Ranks: menu, info, granting | `/rank`<br>`/rank list`<br>`/rank info [player: str]`<br>`/rank set <player: str> <rank: str> [days: int]`<br>`/rank reset <player: str>`<br>`/rank donatello <action: str> [nick: str] [card: message]` |

## Permissions
| Permission | Gives | Default |
|---|---|---|
| `ranks.command` | See your rank and the rank list | everyone |
| `ranks.admin` | Manage ranks, permissions and players | nobody (grant it) |

Grant permissions with any permission plugin (on Elyzium: [elyzium-ranks](https://github.com/Maxim6321ua/elyzium-ranks), `/rank`).

## Configuration
The default config is `src/endstone_ranks/config.toml`; on first start it is copied to `plugins/ranks/config.toml` in the server folder (edit it there, then restart). Comments in the file are in Ukrainian. Top-level sections/options: `default_rank`, `nametag`, `expiry_check_seconds`, `database`, `donatello`.

## Languages
Every text is a lang key `ely.*`: players whose game is in Ukrainian see Ukrainian, everyone else sees English. Server-side texts use the `lang.json` bundled in the wheel. Forms and translatable chat messages are translated by the client, so install the **Elyzium Texts** resource pack — **`elyzium-texts.mcpack`** is attached to every release of this plugin (unzip it into `resource_packs/`, add it to `world_resource_packs.json` and set `texturepack-required=true`; without it players see raw keys like `ely.arena.title`).

## Notes
Set the Donatello token in the plugin data config, never in the repo.

## Building from source
```bash
pip install build
python -m build --wheel   # the wheel appears in dist/
```

## Author & license
Made by **[Maxim6321ua](https://github.com/Maxim6321ua)** — **[Timoxa Craft Studio (TCS)](https://timoxacraft.com)**.

Released under the [MIT License](LICENSE): you may use, change and share this plugin, also on servers with donations, as long as you keep the copyright notice with the author's name. If you fork it or build on it, please credit Timoxa Craft Studio and link back to this repository.

---

## 💬 Community

Beta builds, bug reports and voting on new features:

[![Discord](https://discord.com/api/guilds/1461404933600444530/widget.png?style=banner2)](https://discord.gg/xTBa3JYG8n) [![Telegram](https://timoxacraft.com/live/telegram.png)](https://t.me/addonsmaxim)

[![YouTube](https://timoxacraft.com/live/youtube.png)](https://www.youtube.com/@TimoxaCraftStudio) [![TikTok](https://timoxacraft.com/live/tiktok.png)](https://www.tiktok.com/@timoxacraftstudio)

[![Website](https://timoxacraft.com/live/site.png)](https://timoxacraft.com)

Found a bug or have an idea? Leave a comment — updates are driven by your feedback.

Made by **Timoxa Craft Studio (TCS)** · part of the Elyzium Network plugin set.
