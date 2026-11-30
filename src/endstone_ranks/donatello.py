import json
from datetime import datetime
import queue
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from .i18n import T, tr  # noqa: F401

API_URL = "https://donatello.to/api/v1/subscribers"


class DonatelloError(Exception):
    pass


def fetch_subscribers(token: str, timeout: float = 15.0, page_size: int = 100) -> list[dict]:
    """Downloads all active subscribers (all pages). Blocking - call from a background thread."""
    result: list[dict] = []
    page = 0
    while True:
        query = urllib.parse.urlencode({"isActive": "true", "page": page, "size": page_size})
        request = urllib.request.Request(
            f"{API_URL}?{query}", headers={"X-Token": token, "User-Agent": "endstone-ranks/0.1"}
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise DonatelloError("401: помилка авторизації, перевірте token") from e
            if e.code == 429:
                raise DonatelloError("429: забагато запитів, збільшіть poll_seconds") from e
            raise DonatelloError(f"HTTP {e.code}") from e
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            raise DonatelloError(f"мережева помилка: {e}") from e

        result.extend(data.get("subscribers") or [])
        pages = int(data.get("pages") or 1)
        page += 1
        if data.get("last", True) or page >= pages:
            break
    return result


class DonatelloSync:
    """Polls Donatello in a background thread; applies results on the main thread."""

    def __init__(self, plugin, config: dict) -> None:
        self.plugin = plugin
        self.token = str(config.get("token", "")).strip()
        self.poll_seconds = max(30, int(config.get("poll_seconds", 60)))
        # Rank lives while the subscription is active; this is only a safety margin after the last poll.
        self.grace_days = max(1, int(config.get("grace_days", 3)))
        self.tiers = {str(k).strip().lower(): str(v).lower() for k, v in dict(config.get("tiers") or {}).items()}
        self.announce = bool(config.get("announce", True))
        # optional, cosmetic only: lets the announcement say "на рік" (amount >= 6x monthly price) or "на місяць"
        self.monthly_prices = {str(k).lower(): float(v) for k, v in dict(config.get("monthly_prices") or {}).items()}
        # true: only subscriptions linked via /rank link get a rank (clientName is never trusted as a nick)
        self.require_link = bool(config.get("require_link", True))
        self._missing: dict[str, int] = {}
        self.month_days = int(config.get("month_days", 30))
        self.month_margin_days = int(config.get("month_margin_days", 2))
        self.year_days = int(config.get("year_days", 426))  # 12 months + 2 months as a gift
        self._attempts: dict[str, tuple[int, float]] = {}
        self.subscribers: list[dict] = []
        self._warned: set[str] = set()
        self._links: dict[str, str] = dict(plugin.storage.donatello_links())
        self._payers: dict[str, str] = dict(plugin.storage.donatello_payers())
        self._failures = 0  # consecutive failed polls -> exponential backoff (x2, x4, x8)
        self._results: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._last_start = 0.0
        self._last_error_log = 0.0
        self.last_sync: float | None = None
        self.last_error: str | None = None
        self.last_count = 0

    @property
    def configured(self) -> bool:
        return bool(self.token) and self.token != "CHANGE_ME"

    def tick(self) -> None:
        """Runs every second on the main thread."""
        while True:
            try:
                kind, payload = self._results.get_nowait()
            except queue.Empty:
                break
            if kind == "ok":
                self._apply(payload)
            else:
                self._report_error(payload)
        if self._thread is None or not self._thread.is_alive():
            if time.time() - self._last_start >= self.poll_seconds * (2 ** min(self._failures, 3)):
                self.start_fetch()

    def start_fetch(self) -> bool:
        if not self.configured or (self._thread is not None and self._thread.is_alive()):
            return False
        self._last_start = time.time()
        self._thread = threading.Thread(target=self._worker, name="donatello-sync", daemon=True)
        self._thread.start()
        return True

    def _worker(self) -> None:
        try:
            self._results.put(("ok", fetch_subscribers(self.token)))
        except DonatelloError as e:
            self._results.put(("error", str(e)))
        except Exception as e:  # never let the thread die silently
            self._results.put(("error", f"{type(e).__name__}: {e}"))

    def _report_error(self, message: str) -> None:
        self.last_error = message
        self._failures += 1
        if time.time() - self._last_error_log > 600:
            self._last_error_log = time.time()
            self.plugin.logger.warning(f"Donatello: {message}")

    def _period_label(self, rank: str, amount) -> str:
        monthly = self.monthly_prices.get(rank)
        try:
            value = float(str(amount).replace(",", "."))
        except (TypeError, ValueError):
            return ""
        if not monthly:
            return ""
        return " на рік" if value >= monthly * 6 else " на місяць"

    def _announce_payments(self, subscribers: list[dict]) -> None:
        """Announces every new successful payment (new subscription or renewal) in chat."""
        storage = self.plugin.storage
        # baseline: the very first sync only records existing subscribers without announcing them
        first_run = storage.get_donatello_payments("__baseline__") == 0
        if first_run:
            storage.set_donatello_payments("__baseline__", 1)
        for sub in subscribers:
            order_id = str(sub.get("mainPubOrderId") or "")
            if not order_id:
                continue
            payments = int(sub.get("successPayments") or 0)
            if payments <= storage.get_donatello_payments(order_id):
                continue
            storage.set_donatello_payments(order_id, payments)
            if first_run or not self.announce or not sub.get("isActive", True):
                continue
            nick = self.resolve_nick(sub)  # never announce a card holder's real name
            rank = self.tiers.get(str(sub.get("tierName") or "").strip().lower())
            if not nick or rank is None or rank not in storage.groups:
                continue
            group = storage.groups[rank]
            amount = str(sub.get("amount") or "").strip()
            currency = str(sub.get("currency") or "").strip()
            price = f" за §a{amount} {currency}§f".rstrip() if amount else ""
            kind = "оформив підписку" if payments <= 1 else "продовжив підписку"
            self.plugin.server.broadcast_message(
                T('ely.ranks.donatello.announce_payments.1', nick, kind, group.prefix, self._period_label(rank, amount), price)
            )

    # ---- nick resolution: for subscriptions clientName is the card holder, not a Minecraft nick ----

    @staticmethod
    def _norm(text: str) -> str:
        return " ".join(str(text or "").lower().split())

    def resolve_nick(self, sub: dict) -> str | None:
        """Linked nick if the player bound this subscription, else clientName when it looks like a nick."""
        link = self._links.get(str(sub.get("mainPubOrderId") or ""))
        if link:
            return link
        name = str(sub.get("clientName") or "").strip()
        if not name:
            return None
        if self.require_link:
            return None
        # "Ivan Petrenko" is almost surely a card holder name: wait for /rank link instead of guessing
        if len(name.split()) > 1 and self.plugin.storage.find_user(name) is None:
            return None
        return name

    def unlinked(self) -> list[dict]:
        return [s for s in self.subscribers if s.get("isActive", True) and self.resolve_nick(s) is None]

    # ---- activation menu: player picks a subscription from the list and proves the card holder name ----

    TIME_KEYS = ("lastPaymentDate", "lastPaymentAt", "lastPayment", "updatedAt", "createdAt", "createdDate", "startDate")
    MAX_ATTEMPTS = 5
    LOCK_SECONDS = 600

    @staticmethod
    def mask(name: str) -> str:
        """'Максим Різник' -> 'М****м Р****к': enough to recognise your own name, not to read someone else's."""
        words = []
        for word in str(name or "").split():
            words.append(word[0] + "*" * (len(word) - 2) + word[-1] if len(word) > 2 else word[:1] + "*" * (len(word) - 1))
        return " ".join(words) or "?"

    def rank_of(self, sub: dict) -> str | None:
        rank = self.tiers.get(str(sub.get("tierName") or "").strip().lower())
        return rank if rank in self.plugin.storage.groups else None

    def activatable(self) -> list[dict]:
        """Active subscriptions with a known tier that nobody has linked yet."""
        return [s for s in self.unlinked() if s.get("mainPubOrderId") and self.rank_of(s) is not None]

    def sub_by_order(self, order_id: str) -> dict | None:
        return next((s for s in self.subscribers if str(s.get("mainPubOrderId") or "") == order_id), None)

    def describe(self, sub: dict) -> str:
        """Two dark lines (buttons have a light background): rank + amount, then date + masked holder name."""
        group = self.plugin.storage.groups[self.rank_of(sub)]
        amount = str(sub.get("amount") or "").strip()
        currency = str(sub.get("currency") or "").strip()
        second = []
        for key in self.TIME_KEYS:
            value = str(sub.get(key) or "")
            if value:
                day, _, rest = value.partition("T")
                parts = day.split("-")
                shown = ".".join(reversed(parts)) if len(parts) == 3 else day
                second.append(f"{shown} {rest[:5]}".strip())
                break
        second.append(self.mask(sub.get("clientName")))
        return f"{group.prefix or group.name}§r §0{amount} {currency}\n§8" + " §0|§8 ".join(second)

    def locked_for(self, player_key: str) -> int:
        """Seconds the player must still wait after too many failed attempts (0 = may try)."""
        _fails, until = self._attempts.get(player_key, (0, 0.0))
        return max(0, int(until - time.time()))

    def check_card_name(self, player_key: str, order_id: str, typed: str, relink: bool = False) -> str | None:
        """Returns an error text or None when the typed holder name matches this subscription."""
        wait = self.locked_for(player_key)
        if wait:
            return f"Забагато невдалих спроб. Спробуйте через {wait // 60 + 1} хв."
        sub = self.sub_by_order(order_id)
        if sub is None or not sub.get("isActive", True) or (order_id in self._links) != relink:
            return "Ця підписка вже недоступна. Оновіть список."
        if self._norm(typed) != self._norm(sub.get("clientName")) or not self._norm(typed):
            fails, until = self._attempts.get(player_key, (0, 0.0))
            if until and until <= time.time():
                fails = 0
            fails += 1
            if fails >= self.MAX_ATTEMPTS:
                self._attempts[player_key] = (0, time.time() + self.LOCK_SECONDS)
                return "Забагато невдалих спроб. Спробуйте через 10 хв."
            self._attempts[player_key] = (fails, 0.0)
            return f"Ім'я не збігається з платежем. Залишилось спроб: {self.MAX_ATTEMPTS - fails}."
        self._attempts.pop(player_key, None)
        return None

    def managed_by(self, payer_id: str) -> list[dict]:
        """Active subscriptions this player activated (and may therefore re-point to another recipient)."""
        return [
            s
            for s in self.subscribers
            if s.get("isActive", True)
            and self._payers.get(str(s.get("mainPubOrderId") or "")) == payer_id
            and self.rank_of(s) is not None
        ]

    def link_order(self, order_id: str, nick: str, payer_id: str, payer_name: str, relink: bool = False) -> str:
        """Binds the (already verified) subscription to a nick; with relink=True moves it from the old recipient."""
        sub = self.sub_by_order(order_id)
        if sub is None or (order_id in self._links) != relink:
            return "Ця підписка вже недоступна."
        if relink and self._payers.get(order_id) != payer_id:
            return "Змінювати отримувача може лише той, хто активував підписку."
        rank = self.rank_of(sub)
        old = self._links.get(order_id)
        self.plugin.storage.set_donatello_link(order_id, nick, str(sub.get("clientName") or ""), payer_id)
        self._links[order_id] = nick
        self._payers[order_id] = payer_id
        if old and old.lower() != nick.lower():
            self._release(old, rank)
        self._apply(self.subscribers, silent=True)
        if self.announce and rank and not relink:
            group = self.plugin.storage.groups[rank]
            gift = f" (подарунок від §e{payer_name}§f)" if payer_name.lower() != nick.lower() else ""
            self.plugin.server.broadcast_message(
                T('ely.ranks.donatello.link_order.1', nick, group.prefix, gift)
            )
        return f"Підписку {'перенесено на' if relink else 'активовано для'} {nick}."

    def _release(self, nick: str, rank: str | None) -> None:
        """The old recipient loses the rank right away unless another active subscription still gives it."""
        user = self.plugin.storage.find_user(nick)
        if user is None or rank is None or user.group_id != rank or user.expires_at is None:
            return  # permanent or different rank: not ours to take away
        for other in self.subscribers:
            if other.get("isActive", True) and self.rank_of(other) == rank:
                resolved = self.resolve_nick(other)
                if resolved and resolved.lower() == nick.lower():
                    return
        self.plugin.ranks.reset(user, "donatello:перенесено")

    def link(self, card_name: str, nick: str, force: bool = False) -> str:
        """Admin helper: binds an active unlinked subscription found by card holder name to a nick."""
        wanted = self._norm(card_name)
        matches = [s for s in self.subscribers if s.get("isActive", True) and self._norm(s.get("clientName")) == wanted]
        free = [s for s in matches if str(s.get("mainPubOrderId") or "") not in self._links]
        if not matches:
            return "Активну підписку з таким ім'ям не знайдено."
        if not free and not force:
            return "Ця підписка вже прив'язана до іншого гравця."
        for sub in free or matches:
            order_id = str(sub.get("mainPubOrderId") or "")
            if order_id:
                self.plugin.storage.set_donatello_link(order_id, nick, str(sub.get("clientName") or ""))
                self._links[order_id] = nick
        self._apply(self.subscribers, silent=True)
        return f"Підписку прив'язано до {nick}."

    def unbind(self, nick: str) -> int:
        removed = self.plugin.storage.remove_donatello_links(nick)
        self._links = dict(self.plugin.storage.donatello_links())
        return removed

    def _apply(self, subscribers: list[dict], silent: bool = False) -> None:
        storage = self.plugin.storage
        self.subscribers = subscribers
        if not silent:
            self.last_sync = time.time()
            self.last_error = None
            self._failures = 0
            self.last_count = len(subscribers)
            self._announce_payments(subscribers)
        waiting = {str(s.get("mainPubOrderId")) for s in self.unlinked()}
        if waiting - self._warned:
            self._warned |= waiting
            self.plugin.logger.warning(
                f"Donatello: підписок без прив'язки до ніку: {len(waiting)}. Гравець має активувати їх у меню (Ранги -> Активувати підписку)."
            )
        active_orders = {str(s.get("mainPubOrderId") or "") for s in subscribers if s.get("isActive", True)}
        if not silent:
            self._revoke_cancelled(active_orders)
        best: dict[str, tuple[str, str, int | None]] = {}
        for sub in subscribers:
            if not sub.get("isActive", True):
                continue
            nick = self.resolve_nick(sub)
            if not nick:
                continue
            rank = self.tiers.get(str(sub.get("tierName") or "").strip().lower())
            if rank is None or rank not in storage.groups:
                self.plugin.logger.warning(f"Donatello: невідомий тариф '{sub.get('tierName')}' ({nick})")
                continue
            paid = self.paid_until(sub, rank)
            current = best.get(nick.lower())
            if (
                current is None
                or storage.groups[rank].weight > storage.groups[current[1]].weight
                or (rank == current[1] and (paid or 0) > (current[2] or 0))
            ):
                best[nick.lower()] = (nick, rank, paid)
        for nick, rank, paid in best.values():
            message = self.plugin.ranks.keep_active(nick, rank, self.grace_days, "donatello", paid)
            if message:
                self.plugin.logger.info(f"Donatello: {message}")

    # ---- paid period: rank lasts as long as the payments cover, cancelled subscription loses it at once ----

    def is_yearly(self, rank: str, amount) -> bool:
        monthly = self.monthly_prices.get(rank)
        try:
            value = float(str(amount).replace(",", "."))
        except (TypeError, ValueError):
            return False
        return bool(monthly) and value >= monthly * 6

    def paid_until(self, sub: dict, rank: str) -> int | None:
        """createdAt + payments x period. Monthly: 30 days per payment + 2 days margin; yearly: 14 months per payment."""
        raw = str(sub.get("createdAt") or "")
        try:
            if raw.isdigit():
                created = int(raw) / (1000 if len(raw) > 11 else 1)
            else:
                created = datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
        payments = max(1, int(sub.get("successPayments") or 1))
        if self.is_yearly(rank, sub.get("amount")):
            end = created + payments * self.year_days * 86400
        else:
            end = created + payments * self.month_days * 86400 + self.month_margin_days * 86400
        # an active subscription is never cut short just because a charge is late
        return int(max(end, time.time() + 86400))

    def _revoke_cancelled(self, active_orders: set[str]) -> None:
        """Linked subscriptions that vanished from the active list (2 polls in a row) lose the rank immediately."""
        gone = {o for o in self._links if o not in active_orders}
        for order_id in list(self._missing):
            if order_id not in gone:
                del self._missing[order_id]
        for order_id in gone:
            self._missing[order_id] = self._missing.get(order_id, 0) + 1
            if self._missing[order_id] != 2:
                continue
            nick = self._links[order_id]
            user = self.plugin.storage.find_user(nick)
            if user is None or not str(self.plugin.storage.last_source(user)).startswith("donatello"):
                continue
            still = any(
                (self.resolve_nick(s) or "").lower() == nick.lower() and self.rank_of(s) == user.group_id
                for s in self.subscribers
                if s.get("isActive", True)
            )
            if not still and user.group_id != self.plugin.ranks.default_rank:
                self.plugin.ranks.reset(user, "donatello:підписку скасовано")
                self.plugin.logger.info(f"Donatello: підписку {nick} скасовано, ранг знято.")
