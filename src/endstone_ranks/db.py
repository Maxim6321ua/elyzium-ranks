import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS groups (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    prefix      TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    weight      INTEGER NOT NULL DEFAULT 0,
    parent      TEXT
);
CREATE TABLE IF NOT EXISTS group_permissions (
    group_id    TEXT NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    permission  TEXT NOT NULL,
    value       INTEGER NOT NULL,
    PRIMARY KEY (group_id, permission)
);
CREATE TABLE IF NOT EXISTS users (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    name_lower  TEXT NOT NULL,
    group_id    TEXT NOT NULL,
    expires_at  INTEGER,
    last_seen   INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS users_name_lower ON users(name_lower);
CREATE TABLE IF NOT EXISTS user_permissions (
    user_id     TEXT NOT NULL,
    permission  TEXT NOT NULL,
    value       INTEGER NOT NULL,
    PRIMARY KEY (user_id, permission)
);
CREATE TABLE IF NOT EXISTS pending (
    name_lower  TEXT PRIMARY KEY,
    group_id    TEXT NOT NULL,
    days        INTEGER,
    source      TEXT NOT NULL,
    created_at  INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     TEXT,
    name        TEXT NOT NULL,
    group_id    TEXT NOT NULL,
    expires_at  INTEGER,
    source      TEXT NOT NULL,
    at          INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS donatello_payments (
    order_id    TEXT PRIMARY KEY,
    payments    INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS donatello_links (
    order_id    TEXT PRIMARY KEY,
    nick        TEXT NOT NULL,
    card_name   TEXT NOT NULL,
    at          INTEGER NOT NULL
);
"""

COFOUNDER_PERMISSIONS = (
    "moderation.use", "moderation.ban", "moderation.kick", "moderation.mute", "moderation.warn",
    "moderation.tp", "moderation.freeze", "moderation.vanish", "moderation.reports", "moderation.admin",
    "ranks.admin", "promo.admin", "economy.admin", "shops.admin", "platforms.admin", "territory.admin",
    "mines.admin", "local_chat.color", "local_chat.spy", "accessories.bypass",
    "world_border.admin", "auth.admin", "endweave.admin", "arena.admin",
)

DEFAULT_GROUPS = [
    ("player", "Гравець", "§7[Гравець]", "Базовий ранг кожного гравця", 0, None),
    ("gladiator", "Гладіатор", "§c[Гладіатор]", "", 10, "player"),
    ("content_maker", "Контент мейкер", "§d[Контент мейкер]", "Ті самі можливості, що в Гладіатора. Видається за заявкою на сайті", 11, "gladiator"),
    ("champion", "Чемпіон", "§6[Чемпіон]", "", 20, "gladiator"),
    ("legend", "Легенда", "§5[Легенда]", "", 30, "champion"),
    ("king", "Білий король", "§e§l[Білий король]§r", "", 40, "legend"),
]


@dataclass
class Group:
    id: str
    name: str
    prefix: str = ""
    description: str = ""
    weight: int = 0
    parent: str | None = None
    permissions: dict[str, bool] = field(default_factory=dict)


@dataclass
class User:
    id: str
    name: str
    group_id: str
    expires_at: int | None = None
    permissions: dict[str, bool] = field(default_factory=dict)


class Storage:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.executescript(SCHEMA)
        if self._db.execute("SELECT COUNT(*) FROM groups").fetchone()[0] == 0:
            self._db.executemany(
                "INSERT INTO groups(id, name, prefix, description, weight, parent) VALUES (?, ?, ?, ?, ?, ?)",
                DEFAULT_GROUPS,
            )
        # migration: rank 'king' was renamed from "Король світла" to "Білий король"
        self._db.execute(
            "UPDATE groups SET name = ?, prefix = ? WHERE id = 'king' AND name = ?",
            ("Білий король", "§e§l[Білий король]§r", "Король світла"),
        )
        self._migrate_staff_ranks()
        self._migrate_economy_admin()
        self._migrate_platforms_admin()
        self._migrate_territory_admin()
        self._migrate_shops_admin()
        self._migrate_mines_admin()
        self._migrate_operator_without_developer()
        self._migrate_cofounder_name()
        self._migrate_cofounders_equal()
        self._migrate_arena_admin()
        self._migrate_content_maker()
        self._db.commit()

        self.groups: dict[str, Group] = {}
        self.users: dict[str, User] = {}
        self._by_name: dict[str, str] = {}
        self._load()

    def _migrate_staff_ranks(self) -> None:
        """One-time: adds the staff ranks (moderator, developer) above the donor ranks."""
        if self._db.execute("PRAGMA user_version").fetchone()[0] >= 1:
            return
        moderation = [
            "moderation.use", "moderation.ban", "moderation.kick", "moderation.mute", "moderation.warn",
            "moderation.tp", "moderation.freeze", "moderation.vanish", "moderation.reports",
        ]
        staff = [
            ("moderator", "Модератор", "§9[Модератор]", "Персонал сервера: модерація та скарги", 50, "king", moderation),
            (
                "developer", "Співзасновник", "§b[Співзасновник]", "Співзасновник сервера", 60, "moderator",
                ["moderation.admin", "ranks.admin", "promo.admin"],
            ),
        ]
        for gid, name, prefix, desc, weight, parent, perms in staff:
            self._db.execute(
                "INSERT OR IGNORE INTO groups(id, name, prefix, description, weight, parent) VALUES (?, ?, ?, ?, ?, ?)",
                (gid, name, prefix, desc, weight, parent),
            )
            for perm in perms:
                self._db.execute(
                    "INSERT OR IGNORE INTO group_permissions(group_id, permission, value) VALUES (?, ?, 1)",
                    (gid, perm),
                )
        self._db.execute("PRAGMA user_version = 1")

    def _migrate_economy_admin(self) -> None:
        """One-time: the developer rank gets the economy admin permission."""
        if self._db.execute("PRAGMA user_version").fetchone()[0] >= 2:
            return
        if self._db.execute("SELECT 1 FROM groups WHERE id = 'developer'").fetchone():
            self._db.execute(
                "INSERT OR IGNORE INTO group_permissions(group_id, permission, value) VALUES ('developer', 'economy.admin', 1)"
            )
        self._db.execute("PRAGMA user_version = 2")

    def _migrate_platforms_admin(self) -> None:
        """One-time: platform admin/bypass is no longer granted by the 'op' default, only by the developer rank."""
        if self._db.execute("PRAGMA user_version").fetchone()[0] >= 4:
            return
        if self._db.execute("SELECT 1 FROM groups WHERE id = 'developer'").fetchone():
            for permission in ("platforms.admin", "local_chat.color"):
                self._db.execute(
                    "INSERT OR IGNORE INTO group_permissions(group_id, permission, value) VALUES ('developer', ?, 1)",
                    (permission,),
                )
        self._db.execute("PRAGMA user_version = 4")

    def _migrate_territory_admin(self) -> None:
        """One-time: the developer rank can create and remove capture points."""
        if self._db.execute("PRAGMA user_version").fetchone()[0] >= 5:
            return
        if self._db.execute("SELECT 1 FROM groups WHERE id = 'developer'").fetchone():
            self._db.execute(
                "INSERT OR IGNORE INTO group_permissions(group_id, permission, value) "
                "VALUES ('developer', 'territory.admin', 1)"
            )
        self._db.execute("PRAGMA user_version = 5")

    def _migrate_shops_admin(self) -> None:
        """One-time: the developer rank can reload the shop catalog."""
        if self._db.execute("PRAGMA user_version").fetchone()[0] >= 6:
            return
        if self._db.execute("SELECT 1 FROM groups WHERE id = 'developer'").fetchone():
            self._db.execute(
                "INSERT OR IGNORE INTO group_permissions(group_id, permission, value) "
                "VALUES ('developer', 'shops.admin', 1)"
            )
        self._db.execute("PRAGMA user_version = 6")

    def _migrate_mines_admin(self) -> None:
        """One-time: the developer rank can build and remove the mine."""
        if self._db.execute("PRAGMA user_version").fetchone()[0] >= 7:
            return
        if self._db.execute("SELECT 1 FROM groups WHERE id = 'developer'").fetchone():
            self._db.execute(
                "INSERT OR IGNORE INTO group_permissions(group_id, permission, value) "
                "VALUES ('developer', 'mines.admin', 1)"
            )
        self._db.execute("PRAGMA user_version = 7")

    def _migrate_operator_without_developer(self) -> None:
        """Оператор не отримує команди рангу розробника. Їх лишаємо лише рангу developer."""
        if self._db.execute("PRAGMA user_version").fetchone()[0] >= 8:
            return
        if self._db.execute("SELECT 1 FROM groups WHERE id = 'developer'").fetchone():
            for permission in ("world_border.admin", "auth.admin"):
                self._db.execute(
                    "INSERT OR IGNORE INTO group_permissions(group_id, permission, value) VALUES ('developer', ?, 1)",
                    (permission,),
                )
        denied = (
            "ranks.admin",
            "promo.admin",
            "economy.admin",
            "shops.admin",
            "platforms.admin",
            "territory.admin",
            "mines.admin",
            "moderation.admin",
            "local_chat.color",
            "world_border.admin",
            "auth.admin",
            "endweave.admin",
        )
        row = self._db.execute("SELECT id FROM users WHERE name_lower = ?", ("npabit",)).fetchone()
        if row is not None:
            for permission in denied:
                self._db.execute(
                    "INSERT INTO user_permissions(user_id, permission, value) VALUES (?, ?, 0) "
                    "ON CONFLICT(user_id, permission) DO UPDATE SET value = 0",
                    (row["id"], permission),
                )
        self._db.execute("PRAGMA user_version = 8")

    def _migrate_cofounder_name(self) -> None:
        """Показувана назва рангу developer: Співзасновник. Ідентифікатор лишається developer."""
        if self._db.execute("PRAGMA user_version").fetchone()[0] >= 9:
            return
        self._db.execute(
            "UPDATE groups SET name = ?, prefix = ?, description = ? WHERE id = ?",
            ("Співзасновник", "§b[Співзасновник]", "Співзасновник сервера", "developer"),
        )
        self._db.execute("PRAGMA user_version = 9")

    def _migrate_cofounders_equal(self) -> None:
        """Усі співзасновники рівні: одна й та сама група прав, без персональних заборон."""
        if self._db.execute("PRAGMA user_version").fetchone()[0] >= 10:
            return
        if self._db.execute("SELECT 1 FROM groups WHERE id = 'developer'").fetchone():
            for permission in COFOUNDER_PERMISSIONS:
                self._db.execute(
                    "INSERT INTO group_permissions(group_id, permission, value) VALUES ('developer', ?, 1) "
                    "ON CONFLICT(group_id, permission) DO UPDATE SET value = 1",
                    (permission,),
                )
            marks = ",".join("?" for _ in COFOUNDER_PERMISSIONS)
            self._db.execute(
                "DELETE FROM user_permissions WHERE value = 0 AND permission IN (" + marks + ") "
                "AND user_id IN (SELECT id FROM users WHERE group_id = 'developer')",
                COFOUNDER_PERMISSIONS,
            )
        self._db.execute("PRAGMA user_version = 10")

    def _migrate_arena_admin(self) -> None:
        """Співзасновник ставить і зносить моб-арени."""
        if self._db.execute("PRAGMA user_version").fetchone()[0] >= 11:
            return
        if self._db.execute("SELECT 1 FROM groups WHERE id = 'developer'").fetchone():
            self._db.execute(
                "INSERT INTO group_permissions(group_id, permission, value) VALUES ('developer', 'arena.admin', 1) "
                "ON CONFLICT(group_id, permission) DO UPDATE SET value = 1"
            )
            self._db.execute(
                "DELETE FROM user_permissions WHERE value = 0 AND permission = 'arena.admin' "
                "AND user_id IN (SELECT id FROM users WHERE group_id = 'developer')"
            )
        self._db.execute("PRAGMA user_version = 11")

    def _migrate_content_maker(self) -> None:
        """Контент мейкер: ті самі можливості, що в Гладіатора, без оплати."""
        if self._db.execute("PRAGMA user_version").fetchone()[0] >= 12:
            return
        self._db.execute(
            "INSERT INTO groups(id, name, prefix, description, weight, parent) VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET name = excluded.name, prefix = excluded.prefix, "
            "description = excluded.description, weight = excluded.weight, parent = excluded.parent",
            (
                "content_maker",
                "Контент мейкер",
                "§d[Контент мейкер]",
                "Ті самі можливості, що в Гладіатора. Видається за заявкою на сайті",
                11,
                "gladiator",
            ),
        )
        self._db.execute("PRAGMA user_version = 12")

    def close(self) -> None:
        self._db.commit()
        self._db.close()

    def _load(self) -> None:
        for row in self._db.execute("SELECT * FROM groups"):
            self.groups[row["id"]] = Group(
                row["id"], row["name"], row["prefix"], row["description"], row["weight"], row["parent"]
            )
        for row in self._db.execute("SELECT * FROM group_permissions"):
            group = self.groups.get(row["group_id"])
            if group:
                group.permissions[row["permission"]] = bool(row["value"])
        for row in self._db.execute("SELECT * FROM users"):
            self.users[row["id"]] = User(row["id"], row["name"], row["group_id"], row["expires_at"])
            self._by_name[row["name_lower"]] = row["id"]
        for row in self._db.execute("SELECT * FROM user_permissions"):
            user = self.users.get(row["user_id"])
            if user:
                user.permissions[row["permission"]] = bool(row["value"])

    # ---- groups ----

    def sorted_groups(self) -> list[Group]:
        return sorted(self.groups.values(), key=lambda g: (g.weight, g.id))

    def save_group(self, group: Group) -> None:
        self._db.execute(
            "INSERT INTO groups(id, name, prefix, description, weight, parent) VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET name = excluded.name, prefix = excluded.prefix, "
            "description = excluded.description, weight = excluded.weight, parent = excluded.parent",
            (group.id, group.name, group.prefix, group.description, group.weight, group.parent),
        )
        self._db.commit()
        self.groups[group.id] = group

    def delete_group(self, group: Group, fallback: str) -> list[str]:
        """Deletes a group; its children inherit from its parent, its users move to fallback."""
        moved = [u.id for u in self.users.values() if u.group_id == group.id]
        self._db.execute("UPDATE groups SET parent = ? WHERE parent = ?", (group.parent, group.id))
        self._db.execute("UPDATE users SET group_id = ?, expires_at = NULL WHERE group_id = ?", (fallback, group.id))
        self._db.execute("DELETE FROM pending WHERE group_id = ?", (group.id,))
        self._db.execute("DELETE FROM groups WHERE id = ?", (group.id,))
        self._db.commit()
        for other in self.groups.values():
            if other.parent == group.id:
                other.parent = group.parent
        for uid in moved:
            self.users[uid].group_id = fallback
            self.users[uid].expires_at = None
        del self.groups[group.id]
        return moved

    def set_group_permission(self, group: Group, permission: str, value: bool | None) -> None:
        if value is None:
            self._db.execute(
                "DELETE FROM group_permissions WHERE group_id = ? AND permission = ?", (group.id, permission)
            )
            group.permissions.pop(permission, None)
        else:
            self._db.execute(
                "INSERT INTO group_permissions(group_id, permission, value) VALUES (?, ?, ?) "
                "ON CONFLICT(group_id, permission) DO UPDATE SET value = excluded.value",
                (group.id, permission, int(value)),
            )
            group.permissions[permission] = value
        self._db.commit()

    # ---- users ----

    def touch_user(self, user_id: str, name: str, default_group: str) -> User:
        now = int(time.time())
        user = self.users.get(user_id)
        if user is None:
            existing_id = self._by_name.get(name.lower())
            if existing_id and existing_id in self.users:
                user = self.users[existing_id]
                user.name = name
                self._db.execute(
                    "UPDATE users SET name = ?, name_lower = ?, last_seen = ? WHERE id = ?",
                    (name, name.lower(), now, existing_id),
                )
                self._db.commit()
                return user

            user = User(user_id, name, default_group)
            self.users[user_id] = user
            self._db.execute(
                "INSERT INTO users(id, name, name_lower, group_id, last_seen) VALUES (?, ?, ?, ?, ?)",
                (user_id, name, name.lower(), default_group, now),
            )
        else:
            self._by_name.pop(user.name.lower(), None)
            user.name = name
            self._db.execute(
                "UPDATE users SET name = ?, name_lower = ?, last_seen = ? WHERE id = ?",
                (name, name.lower(), now, user_id),
            )
        self._by_name[name.lower()] = user_id
        self._db.commit()
        return user

    def find_user(self, name: str) -> User | None:
        uid = self._by_name.get(name.strip().lower())
        return self.users.get(uid) if uid else None

    def last_source(self, user: User) -> str:
        row = self._db.execute("SELECT source FROM history WHERE user_id = ? ORDER BY id DESC LIMIT 1", (user.id,)).fetchone()
        return row["source"] if row else ""

    def set_user_group(self, user: User, group_id: str, expires_at: int | None, source: str) -> None:
        user.group_id = group_id
        user.expires_at = expires_at
        self._db.execute("UPDATE users SET group_id = ?, expires_at = ? WHERE id = ?", (group_id, expires_at, user.id))
        self._db.execute(
            "INSERT INTO history(user_id, name, group_id, expires_at, source, at) VALUES (?, ?, ?, ?, ?, ?)",
            (user.id, user.name, group_id, expires_at, source, int(time.time())),
        )
        self._db.commit()

    def set_user_permission(self, user: User, permission: str, value: bool | None) -> None:
        if value is None:
            self._db.execute(
                "DELETE FROM user_permissions WHERE user_id = ? AND permission = ?", (user.id, permission)
            )
            user.permissions.pop(permission, None)
        else:
            self._db.execute(
                "INSERT INTO user_permissions(user_id, permission, value) VALUES (?, ?, ?) "
                "ON CONFLICT(user_id, permission) DO UPDATE SET value = excluded.value",
                (user.id, permission, int(value)),
            )
            user.permissions[permission] = value
        self._db.commit()

    def expired_users(self, now: int) -> list[User]:
        return [u for u in self.users.values() if u.expires_at is not None and u.expires_at <= now]

    # ---- donatello subscription payments already rewarded ----

    def get_donatello_payments(self, order_id: str) -> int:
        row = self._db.execute("SELECT payments FROM donatello_payments WHERE order_id = ?", (order_id,)).fetchone()
        return row["payments"] if row else 0

    def has_donatello_payments(self) -> bool:
        return self._db.execute("SELECT 1 FROM donatello_payments LIMIT 1").fetchone() is not None

    def set_donatello_payments(self, order_id: str, payments: int) -> None:
        self._db.execute(
            "INSERT INTO donatello_payments(order_id, payments) VALUES (?, ?) "
            "ON CONFLICT(order_id) DO UPDATE SET payments = excluded.payments",
            (order_id, payments),
        )
        self._db.commit()

    # ---- subscription -> Minecraft nick links (card holder name is not a nick) ----

    def donatello_links(self) -> dict[str, str]:
        return {row["order_id"]: row["nick"] for row in self._db.execute("SELECT order_id, nick FROM donatello_links")}

    def donatello_payers(self) -> dict[str, str]:
        """order_id -> player id (xuid) of the person who activated the subscription."""
        self._ensure_payer_column()
        return {
            row["order_id"]: row["payer"]
            for row in self._db.execute("SELECT order_id, payer FROM donatello_links WHERE payer != ''")
        }

    def _ensure_payer_column(self) -> None:
        columns = {row["name"] for row in self._db.execute("PRAGMA table_info(donatello_links)")}
        if "payer" not in columns:
            self._db.execute("ALTER TABLE donatello_links ADD COLUMN payer TEXT NOT NULL DEFAULT ''")
            self._db.commit()

    def set_donatello_link(self, order_id: str, nick: str, card_name: str, payer: str | None = None) -> None:
        """payer=None keeps the stored payer (used when an admin or a re-link changes only the nick)."""
        self._ensure_payer_column()
        old = self._db.execute("SELECT payer FROM donatello_links WHERE order_id = ?", (order_id,)).fetchone()
        stored = payer if payer is not None else (old["payer"] if old else "")
        self._db.execute(
            "INSERT INTO donatello_links(order_id, nick, card_name, at, payer) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(order_id) DO UPDATE SET nick = excluded.nick, card_name = excluded.card_name, "
            "at = excluded.at, payer = excluded.payer",
            (order_id, nick, card_name, int(time.time()), stored),
        )
        self._db.commit()

    def remove_donatello_links(self, nick: str) -> int:
        cursor = self._db.execute("DELETE FROM donatello_links WHERE lower(nick) = ?", (nick.strip().lower(),))
        self._db.commit()
        return cursor.rowcount

    # ---- ranks granted before the player first joined ----

    def add_pending(self, name: str, group_id: str, days: int | None, source: str) -> None:
        self._db.execute(
            "INSERT INTO pending(name_lower, group_id, days, source, created_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(name_lower) DO UPDATE SET group_id = excluded.group_id, days = excluded.days, "
            "source = excluded.source, created_at = excluded.created_at",
            (name.strip().lower(), group_id, days, source, int(time.time())),
        )
        self._db.execute(
            "INSERT INTO history(user_id, name, group_id, expires_at, source, at) VALUES (NULL, ?, ?, NULL, ?, ?)",
            (name, group_id, f"{source} (очікує входу)", int(time.time())),
        )
        self._db.commit()

    def has_pending(self, name: str, group_id: str) -> bool:
        return (
            self._db.execute(
                "SELECT 1 FROM pending WHERE name_lower = ? AND group_id = ?", (name.strip().lower(), group_id)
            ).fetchone()
            is not None
        )

    def pop_pending(self, name: str) -> tuple[str, int | None, str] | None:
        row = self._db.execute(
            "SELECT group_id, days, source FROM pending WHERE name_lower = ?", (name.lower(),)
        ).fetchone()
        if row is None:
            return None
        self._db.execute("DELETE FROM pending WHERE name_lower = ?", (name.lower(),))
        self._db.commit()
        return row["group_id"], row["days"], row["source"]
