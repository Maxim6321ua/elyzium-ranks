import time
from datetime import datetime
from pathlib import Path

from endstone import GameMode, Player
from endstone.command import Command, CommandSender
from endstone.event import (
    EventPriority,
    PlayerGameModeChangeEvent,
    PlayerJoinEvent,
    PlayerQuitEvent,
    event_handler,
)
from endstone.form import ActionForm
from endstone.plugin import Plugin

from . import ui
from .db import Storage
from .donatello import DonatelloSync
from .operators import ensure_member, operator_xuids, server_root
from .service import RankService, expiry_label, player_id
from .i18n import T, tr  # noqa: F401

__all__ = ["RanksPlugin"]

ADMIN_PERMISSION = "ranks.admin"
# Co-founders choose on every join whether they play as admin or as an ordinary player.
COFOUNDER_RANK = "developer"


class RanksPlugin(Plugin):
    prefix = "Ranks"
    api_version = "0.11"

    commands = {
        "rank": {
            "description": "ely.cmd.rank",
            "usages": [
                "/rank",
                "/rank list",
                "/rank info [player: str]",
                "/rank set <player: str> <rank: str> [days: int]",
                "/rank reset <player: str>",
                # One overload: two "/rank donatello ..." lines made a duplicate enum (RankDonatello_1).
                "/rank donatello <action: str> [nick: str] [card: message]",
            ],
            "permissions": ["ranks.command"],
        }
    }

    permissions = {
        "ranks.command": {
            "description": "Перегляд свого рангу і списку рангів",
            "default": True,
        },
        "ranks.admin": {
            "description": "Керування рангами, дозволами і гравцями",
            "default": False,
            "children": {"ranks.command": True},
        },
    }

    def on_enable(self) -> None:
        self.save_default_config()
        config = self.config
        database = dict(config.get("database") or {})
        self.storage = Storage(Path(self.data_folder) / str(database.get("file", "ranks.db")))
        self.ranks = RankService(
            self,
            self.storage,
            str(config.get("default_rank", "player")),
            bool(config.get("nametag", True)),
        )
        self.register_events(self)
        self.get_command("rank").executor = self

        interval = max(5, int(config.get("expiry_check_seconds", 30))) * 20
        self.server.scheduler.run_task(self, self.ranks.check_expired, delay=interval, period=interval)
        self._operators: set[str] | None = None
        self._operators_known = False
        self._stripped: set[str] = set()
        self._reload_operators()
        # Endstone вважає оператором кожного, у кого командний рівень вищий за звичайний.
        # З увімкненими чітами це вмикається на вході, і клієнт відкриває креатив. Знімаємо це.
        self.server.scheduler.run_task(self, self._lock_players, delay=20, period=40)
        for player in self.server.online_players:
            self.ranks.on_join(player)
        self._lock_players()

        self.donatello = None
        donatello_config = dict(config.get("donatello") or {})
        if donatello_config.get("enabled", False):
            sync = DonatelloSync(self, donatello_config)
            if sync.configured:
                self.donatello = sync
                self.server.scheduler.run_task(self, sync.tick, delay=20, period=20)
                self.logger.info(f"Автодонат Donatello увімкнено (кожні {sync.poll_seconds} с).")
            else:
                self.logger.warning("Donatello увімкнено, але token не заданий у config.toml.")
        self.logger.info(f"Рангів: {len(self.storage.groups)}, гравців у базі: {len(self.storage.users)}")

    def on_disable(self) -> None:
        self.server.scheduler.cancel_tasks(self)
        storage = getattr(self, "storage", None)
        if storage is not None:
            storage.close()

    # ---- API for other plugins (chat, autodonate) ----

    def open_activation(self, player: Player) -> None:
        """Menu 'Активувати підписку' (used by the ranks menu and the main menu plugin)."""
        from .activation import open_activation

        open_activation(self, player)

    def chat_prefix(self, player: Player) -> str:
        return self.ranks.chat_prefix(player)

    def grant(self, name: str, rank: str, days: int | None = None, source: str = "api") -> str:
        return self.ranks.grant(name, rank, days, source)

    # ---- events ----

    @event_handler(priority=EventPriority.LOWEST)
    def on_join(self, event: PlayerJoinEvent) -> None:
        player = event.player
        user = self.storage.users.get(player_id(player)) or self.storage.find_user(player.name)
        if user is not None and user.group_id == COFOUNDER_RANK:
            # Safe default until they pick: ordinary player, no rights, no operator crown.
            self.ranks.player_mode.add(user.id)
            self.server.scheduler.run_task(self, lambda p=player: self._ask_mode(p), delay=60)
        self.ranks.on_join(player)
        # Новий вхід інколи піднімає командний рівень і тим, хто вже онлайн.
        self._lock_players()
        for delay in (1, 20, 100):
            self.server.scheduler.run_task(self, self._lock_players, delay=delay)

    # ---- co-founder mode ----

    def _ask_mode(self, player: Player, attempt: int = 0) -> None:
        if not player.is_valid or player_id(player) not in self.ranks.player_mode:
            return
        sent_at = time.monotonic()
        chosen = {"done": False}

        def as_admin(p: Player) -> None:
            chosen["done"] = True
            self._set_admin_mode(p)

        def as_player(p: Player) -> None:
            chosen["done"] = True
            p.send_message(
                tr(p, 'ely.ranks.__init__.as_player.1')
            )

        def closed(p: Player, *_args) -> None:
            if chosen["done"]:
                return
            # Closed right away = the client was still loading; ask again a few times.
            if time.monotonic() - sent_at < 2.0 and attempt < 3:
                self.server.scheduler.run_task(self, lambda: self._ask_mode(p, attempt + 1), delay=40)
                return
            as_player(p)

        form = ActionForm(
            title=T('ely.ranks.__init__.ask_mode.1'),
            content=T('ely.ranks.__init__.ask_mode.2'),
            on_close=closed,
        )
        form.add_button(T('ely.ranks.__init__.ask_mode.3'), icon="textures/ui/op", on_click=as_admin)
        form.add_button(T('ely.ranks.__init__.ask_mode.4'), icon="textures/ui/icon_steve", on_click=as_player)
        player.send_form(form)

    def _set_admin_mode(self, player: Player) -> None:
        self.ranks.player_mode.discard(player_id(player))
        self.ranks.apply(player)
        if self._xuid(player) in (self._operators or set()):
            try:
                player.is_op = True
            except Exception:
                self.logger.exception(f"Не вдалося повернути оператора {player.name}")
        player.send_message(tr(player, 'ely.ranks.__init__.set_admin_mode.1'))
        self.logger.info(f"{player.name} увійшов як адміністратор.")

    @event_handler
    def on_quit(self, event: PlayerQuitEvent) -> None:
        self._stripped.discard(self._xuid(event.player))
        self.ranks.forget(event.player)

    @event_handler(priority=EventPriority.HIGHEST, ignore_cancelled=True)
    def on_gamemode(self, event: PlayerGameModeChangeEvent) -> None:
        if self._can_change_mode(event.player):
            return
        if event.new_game_mode != GameMode.SURVIVAL:
            event.cancel()

    def _reload_operators(self) -> None:
        found = operator_xuids(server_root(Path(self.data_folder)) / "permissions.json")
        if found is None:
            if not self._operators_known:
                self.logger.warning("permissions.json не прочитано, операторів не чіпаю.")
                self._operators_known = True
            return
        self._operators = found
        self._operators_known = True

    def _xuid(self, player: Player) -> str:
        try:
            return str(player.xuid or "")
        except Exception:
            return ""

    def _can_change_mode(self, player: Player) -> bool:
        if player_id(player) in self.ranks.player_mode:
            return False
        ops = self._operators
        if ops is None:
            try:
                return bool(player.is_op)
            except Exception:
                return False
        return self._xuid(player) in ops

    def _lock_players(self) -> None:
        self._reload_operators()
        if self._operators is None:
            return
        for player in list(self.server.online_players):
            xuid = self._xuid(player)
            in_player_mode = player_id(player) in self.ranks.player_mode
            if xuid and xuid in self._operators and not in_player_mode:
                continue
            # Players without a known XUID (everyone new since the proxy) are never operators:
            # skipping them left every newcomer with the crown and all op-default permissions.
            try:
                if player.is_op:
                    player.is_op = False
                if in_player_mode or not xuid:
                    pass  # do not touch permissions.json: the crown is only removed for this session
                elif xuid not in self._stripped:
                    self._stripped.add(xuid)
                    ensure_member(server_root(Path(self.data_folder)) / "permissions.json", xuid, self._operators)
                    self.server.dispatch_command(self.server.command_sender, f'deop "{player.name}"')
                    self.logger.info(f"Знято корону оператора з {player.name}.")
            except Exception:
                self.logger.exception(f"Не вдалося зняти оператора з {player.name}")
            try:
                if player.game_mode != GameMode.SURVIVAL:
                    player.game_mode = GameMode.SURVIVAL
                if not self._platform_flight(player):
                    if player.allow_flight:
                        player.allow_flight = False
                    if player.is_flying:
                        player.is_flying = False
            except Exception:
                self.logger.exception(f"Не вдалося повернути {player.name} у виживання")

    def _platform_flight(self, player: Player) -> bool:
        try:
            privates = self.server.plugin_manager.get_plugin("privates")
        except Exception:
            return False
        if privates is None or not privates.is_enabled:
            return False
        try:
            from endstone_privates.region import player_id
        except Exception:
            return False
        return player_id(player) in getattr(privates.protection, "_flight", ())

    # ---- command ----

    def on_command(self, sender: CommandSender, command: Command, args: list[str]) -> bool:
        sub = args[0].lower() if args else ""
        is_player = isinstance(sender, Player)

        if sub == "":
            if is_player:
                ui.open_main(self, sender)
            else:
                self._list(sender)
            return True
        if sub == "list":
            self._list(sender)
            return True
        if sub == "info":
            target = args[1] if len(args) > 1 else (sender.name if is_player else "")
            if target and target.lower() != sender.name.lower() and not sender.has_permission(ADMIN_PERMISSION):
                sender.send_message(tr(sender, 'ely.ranks.__init__.on_command.2'))
                return True
            self._info(sender, target)
            return True

        if sub == "donatello":
            if not sender.has_permission(ADMIN_PERMISSION):
                sender.send_message(tr(sender, 'ely.ranks.__init__.on_command.2'))
                return True
            self._donatello(sender, args[1].lower() if len(args) > 1 else "status", args[2:])
            return True

        if sub in ("set", "reset"):
            if not sender.has_permission(ADMIN_PERMISSION):
                sender.send_message(tr(sender, 'ely.ranks.__init__.on_command.2'))
                return True
            source = f"admin:{sender.name}" if is_player else "console"
            if sub == "set":
                if len(args) < 3:
                    return False
                days = None
                if len(args) > 3:
                    try:
                        days = int(args[3])
                    except ValueError:
                        sender.send_message(tr(sender, 'ely.ranks.__init__.on_command.4'))
                        return True
                sender.send_message(self.ranks.grant(args[1], args[2].lower(), days, source))
            else:
                user = self.storage.find_user(args[1]) if len(args) > 1 else None
                if user is None:
                    sender.send_message(tr(sender, 'ely.ranks.__init__.info.1'))
                    return True
                self.ranks.reset(user, source)
                sender.send_message(tr(sender, 'ely.ranks.__init__.on_command.3', user.name))
            return True

        sender.send_message(tr(sender, 'ely.ranks.__init__.on_command.1'))
        return True

    def _donatello(self, sender: CommandSender, action: str, rest: list[str] | None = None) -> None:
        rest = rest or []
        sync = self.donatello
        if sync is None:
            sender.send_message(tr(sender, 'ely.ranks.__init__.donatello.1'))
            return
        if action == "sync":
            started = sync.start_fetch()
            sender.send_message(tr(sender, 'ely.ranks.__init__.donatello.4') if started else tr(sender, 'ely.ranks.__init__.donatello.5'))
        elif action == "status":
            when = datetime.fromtimestamp(sync.last_sync).strftime("%d.%m.%Y %H:%M:%S") if sync.last_sync else tr(sender, 'ely.ranks.__init__.donatello.6')
            sender.send_message(
                tr(sender, 'ely.ranks.__init__.donatello.7', when, sync.last_count)
                + (tr(sender, 'ely.ranks.__init__.donatello.8', sync.last_error) if sync.last_error else "")
            )
        elif action == "unlinked":
            names = [str(s.get("clientName") or "?") for s in sync.unlinked()]
            sender.send_message(tr(sender, 'ely.ranks.__init__.donatello.9') + (", ".join(names) if names else tr(sender, 'ely.ranks.__init__.donatello.10')))
        elif action == "bind" and len(rest) >= 2:
            sender.send_message("§a" + sync.link(" ".join(rest[1:]), rest[0], force=True))
        elif action == "unbind" and rest:
            sender.send_message(tr(sender, 'ely.ranks.__init__.donatello.2', sync.unbind(rest[0])))
        else:
            sender.send_message(
                tr(sender, 'ely.ranks.__init__.donatello.3')
            )

    def _list(self, sender: CommandSender) -> None:
        lines = [tr(sender, 'ely.ranks.__init__.list.1')]
        for group in self.storage.sorted_groups():
            lines.append(tr(sender, 'ely.ranks.__init__.list.2', group.id, group.prefix or group.name, group.weight))
        sender.send_message("\n".join(lines))

    def _info(self, sender: CommandSender, name: str) -> None:
        user = self.storage.find_user(name) if name else None
        if user is None:
            sender.send_message(tr(sender, 'ely.ranks.__init__.info.1'))
            return
        group = self.ranks.group_of(user)
        sender.send_message(f"§f{user.name}§7: {group.prefix or group.name} §r§7({expiry_label(self.storage, user)})")
