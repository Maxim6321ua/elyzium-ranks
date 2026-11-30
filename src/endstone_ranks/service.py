import time
from datetime import datetime

from endstone import Player

from .db import COFOUNDER_PERMISSIONS, Group, Storage, User
from .i18n import T, lang_of, text, tr  # noqa: F401

DAY = 86400


def player_id(player: Player) -> str:
    return player.xuid or str(player.unique_id)


def format_expiry(expires_at: int | None, lang: str = "uk") -> str:
    if expires_at is None:
        return text(lang, "ely.ranks.expiry.forever")
    return text(lang, "ely.ranks.expiry.until", datetime.fromtimestamp(expires_at).strftime("%d.%m.%Y %H:%M"))


def expiry_label(storage, user, expires_at=None, source: str | None = None, lang: str = "uk") -> str:
    """Subscription ranks show the paid-until date; every successful payment moves it forward."""
    value = user.expires_at if expires_at is None else expires_at
    src = source if source is not None else storage.last_source(user)
    if value is not None and (str(src).startswith("donatello") or str(src).startswith("tebex")):
        return text(lang, "ely.ranks.expiry.renews", format_expiry(value, lang))
    return format_expiry(value, lang)


def group_name(group, lang: str = "uk") -> str:
    """Rank names are Ukrainian in the database; other languages read ely.ranks.group.<id>."""
    if lang == "uk":
        return group.name
    key = f"ely.ranks.group.{group.id}"
    value = text(lang, key)
    return group.name if value == key else value


def group_prefix(group, lang: str = "uk") -> str:
    prefix = group.prefix or group.name
    if lang == "uk" or not group.prefix:
        return group_name(group, lang) if not group.prefix else prefix
    return prefix.replace(group.name, group_name(group, lang))


def group_description(group, lang: str = "uk") -> str:
    if lang == "uk":
        return group.description
    key = f"ely.ranks.group.{group.id}.desc"
    value = text(lang, key)
    return group.description if value == key else value


class RankService:
    def __init__(self, plugin, storage: Storage, default_rank: str, nametag: bool) -> None:
        self.plugin = plugin
        self.storage = storage
        self.default_rank = default_rank if default_rank in storage.groups else "player"
        self.nametag = nametag
        self._attachments: dict[str, object] = {}
        # Co-founders who entered as ordinary players this session: they get the default rank
        # (permissions, prefix, cosmetics) until they leave. Cleared on quit.
        self.player_mode: set[str] = set()

    # ---- lookups ----

    def group_of(self, user: User) -> Group:
        if user.id in self.player_mode:
            return self.storage.groups[self.default_rank]
        return self.storage.groups.get(user.group_id) or self.storage.groups[self.default_rank]

    def chain(self, group: Group) -> list[Group]:
        """The group and all its ancestors, root first."""
        result, seen = [], set()
        current = group
        while current is not None and current.id not in seen:
            result.append(current)
            seen.add(current.id)
            current = self.storage.groups.get(current.parent) if current.parent else None
        return list(reversed(result))

    def effective_permissions(self, user: User) -> dict[str, bool]:
        permissions: dict[str, bool] = {}
        for group in self.chain(self.group_of(user)):
            permissions.update(group.permissions)
        if user.id in self.player_mode:
            return permissions  # personal grants do not apply in player mode
        cofounder = user.group_id == "developer"
        for permission, value in user.permissions.items():
            if cofounder and not value and permission in COFOUNDER_PERMISSIONS:
                continue  # співзасновники рівні: персональні заборони не діють
            permissions[permission] = value
        return permissions

    def find_online(self, user_id: str) -> Player | None:
        for player in self.plugin.server.online_players:
            if player_id(player) == user_id:
                return player
        return None

    def would_cycle(self, group: Group, parent_id: str | None) -> bool:
        current = parent_id
        seen = set()
        while current and current not in seen:
            if current == group.id:
                return True
            seen.add(current)
            parent = self.storage.groups.get(current)
            current = parent.parent if parent else None
        return False

    # ---- applying to players ----

    def apply(self, player: Player) -> None:
        pid = player_id(player)
        user = self.storage.users.get(pid) or self.storage.find_user(player.name)
        if user is None:
            return
        old = self._attachments.pop(pid, None)
        if old is not None:
            try:
                player.remove_attachment(old)
            except RuntimeError:
                pass
        attachment = player.add_attachment(self.plugin)
        for permission, value in self.effective_permissions(user).items():
            attachment.set_permission(permission, value)
        self._attachments[pid] = attachment
        player.recalculate_permissions()
        player.update_commands()
        if self.nametag:
            group = self.group_of(user)
            player.name_tag = f"{group.prefix} §r{player.name}" if group.prefix else player.name

    def apply_user(self, user: User) -> None:
        player = self.find_online(user.id)
        if player is not None:
            self.apply(player)

    def apply_group(self, group: Group) -> None:
        """Re-applies everyone whose group inherits from the changed one."""
        for player in self.plugin.server.online_players:
            user = self.storage.users.get(player_id(player))
            if user and any(g.id == group.id for g in self.chain(self.group_of(user))):
                self.apply(player)

    def forget(self, player: Player) -> None:
        self._attachments.pop(player_id(player), None)
        self.player_mode.discard(player_id(player))

    def on_join(self, player: Player) -> None:
        user = self.storage.touch_user(player_id(player), player.name, self.default_rank)
        pending = self.storage.pop_pending(player.name)
        if pending is not None:
            group_id, days, source = pending
            if group_id in self.storage.groups:
                self.set_rank(user, group_id, days, source)
        self.apply(player)

    # ---- changing ranks ----

    def set_rank(
        self,
        user: User,
        group_id: str,
        days: int | None,
        source: str,
        expires_at: int | None = None,
        quiet: bool = False,
    ) -> int | None:
        """Sets the rank. Buying the same timed rank again extends it instead of resetting the timer.

        An explicit expires_at overrides days; quiet suppresses the player notification.
        """
        now = int(time.time())
        if expires_at is not None:
            pass
        elif days and days > 0 and group_id != self.default_rank:
            start = now
            if user.group_id == group_id and user.expires_at and user.expires_at > now:
                start = user.expires_at
            expires_at = start + days * DAY
        self.storage.set_user_group(user, group_id, expires_at, source)
        player = self.find_online(user.id)
        if player is not None:
            if not quiet:
                self.apply(player)
                group = self.storage.groups[group_id]
                lang = lang_of(player)
                player.send_message(tr(player, 'ely.ranks.service.set_rank.1', group_prefix(group, lang),
                                       expiry_label(self.storage, user, expires_at, source, lang)))
                player.send_title(group_prefix(group, lang), tr(player, "ely.ranks.new_rank"), 10, 60, 20)
        return expires_at

    def grant(self, name: str, group_id: str, days: int | None = None, source: str = "api") -> str:
        """Entry point for other plugins (e.g. autodonate). Works for players who never joined yet."""
        if group_id not in self.storage.groups:
            return f"Ранг '{group_id}' не існує."
        user = self.storage.find_user(name)
        if user is None:
            self.storage.add_pending(name, group_id, days, source)
            return f"Гравця {name} ще не було на сервері — ранг видасться при першому вході."
        expires_at = self.set_rank(user, group_id, days, source)
        return f"{user.name}: ранг {self.storage.groups[group_id].name} ({format_expiry(expires_at)})."

    def keep_active(
        self, name: str, group_id: str, grace_days: int, source: str, paid_until: int | None = None
    ) -> str | None:
        """Called on every poll for an active subscriber: keeps the rank alive for grace_days after the last poll.

        Does not depend on prices or billing period - the rank ends shortly after the subscription stops being active.
        Returns a log message when something changed, otherwise None.
        """
        now = int(time.time())
        user = self.storage.find_user(name)
        if user is None:
            if self.storage.has_pending(name, group_id):
                return None
            self.storage.add_pending(name, group_id, grace_days, source)
            return f"{name} ще не заходив — ранг {group_id} видасться при першому вході."
        if user.group_id == group_id:
            if user.expires_at is None:
                return None  # permanent rank given by an admin - leave it alone
            if paid_until is not None:
                if abs(user.expires_at - paid_until) < 3600:
                    return None  # same paid period, avoid writing every poll
            elif user.expires_at - now > (grace_days - 1) * DAY:
                return None  # still fresh, avoid writing every poll
        elif user.group_id != self.default_rank:
            current, wanted = self.storage.groups.get(user.group_id), self.storage.groups[group_id]
            if current and current.weight > wanted.weight and (user.expires_at is None or user.expires_at > now):
                return None  # do not downgrade a higher rank
        changed = user.group_id != group_id
        self.set_rank(
            user, group_id, None, source, expires_at=paid_until or now + grace_days * DAY, quiet=not changed
        )
        return f"{user.name}: {self.storage.groups[group_id].name} (підписка активна)." if changed else None

    def reset(self, user: User, source: str) -> None:
        self.set_rank(user, self.default_rank, None, source)

    def check_expired(self) -> None:
        for user in self.storage.expired_users(int(time.time())):
            old = self.group_of(user)
            self.storage.set_user_group(user, self.default_rank, None, "expired")
            player = self.find_online(user.id)
            if player is not None:
                self.apply(player)
                player.send_message(tr(player, 'ely.ranks.service.check_expired.1', old.prefix))
            self.plugin.logger.info(f"Термін рангу {old.id} гравця {user.name} закінчився.")

    def chat_prefix(self, player: Player) -> str:
        user = self.storage.users.get(player_id(player))
        if user is None:
            return ""
        prefix = self.group_of(user).prefix
        return f"{prefix} §r" if prefix else ""
