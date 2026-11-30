# Ранги — Elyzium

[English](README.md) · **Українська**

Ранги й дозволи як LuckPerms, керування через меню, підтримка платних підписок.

## Можливості
- Наслідування, вага, ранги на час
- Меню для рангів, гравців і дозволів
- Синхронізація з Donatello (за бажанням)

## Встановлення
1. Відкрийте **Releases** праворуч і завантажте **`endstone_ranks-1.0.0-py3-none-any.whl`** з останнього релізу.
2. Скопіюйте файл `.whl` у папку `plugins/` вашого сервера [Endstone](https://github.com/EndstoneMC/endstone).
3. Перезапустіть сервер. У консолі має з’явитися `Enabling ranks`.

**Вимоги:** Endstone 0.11 або новіший, Bedrock Dedicated Server 1.26.60+, Python 3.10+.

### Інші плагіни Elyzium
- Інші плагіни не потрібні.

## Команди
| Команда | Що робить | Використання |
|---|---|---|
| `/rank` | Ранги: меню, інформація, видача рангів | `/rank`<br>`/rank list`<br>`/rank info [player: str]`<br>`/rank set <player: str> <rank: str> [days: int]`<br>`/rank reset <player: str>`<br>`/rank donatello <action: str> [nick: str] [card: message]` |

## Дозволи
| Дозвіл | Що дає | За замовчуванням |
|---|---|---|
| `ranks.command` | Перегляд свого рангу і списку рангів | усі |
| `ranks.admin` | Керування рангами, дозволами і гравцями | ніхто (видати окремо) |

Дозволи видаються будь-яким плагіном дозволів (на Elyzium — [elyzium-ranks](https://github.com/Maxim6321ua/elyzium-ranks), `/rank`).

## Налаштування
Стандартний конфіг — `src/endstone_ranks/config.toml`; під час першого запуску він копіюється в `plugins/ranks/config.toml` у папці сервера (правити там, потім перезапуск). Розділи/опції верхнього рівня: `default_rank`, `nametag`, `expiry_check_seconds`, `database`, `donatello`.

## Мови
Усі тексти — ключі `ely.*`: гравець з українською мовою гри бачить українську, решта — англійську. Серверні тексти беруться з `lang.json`, вшитого у wheel. Форми й перекладні повідомлення чату перекладає клієнт, тож встановіть пак ресурсів **Elyzium Texts** з [elyzium-i18n](https://github.com/Maxim6321ua/elyzium-i18n) (без нього гравці бачитимуть сирі ключі на кшталт `ely.arena.title`).

## Примітки
Токен Donatello вписуйте в конфіг у папці даних плагіна, ніколи не в репозиторій.

## Збірка з вихідників
```bash
pip install build
python -m build --wheel   # wheel з’явиться в dist/
```

---
Приватний репозиторій Timoxa Craft Studio (TCS). Частина набору плагінів Elyzium Network.
