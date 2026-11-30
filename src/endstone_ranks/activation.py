import re
import time

from endstone import Player
from endstone.form import ActionForm, Dropdown, Label, ModalForm, TextInput

from .service import expiry_label, player_id
from .ui import ICON_ADD, ICON_BACK, ICON_RANKS, _values
from .i18n import T, tr  # noqa: F401

NICK_RE = re.compile(r"^[A-Za-z0-9 _-]{3,32}$")
MODES = ["Собі", "Іншому гравцю"]


def open_activation(plugin, player: Player) -> None:
    """Step 1: list of paid subscriptions nobody has activated yet."""
    sync = plugin.donatello
    if sync is None:
        player.send_message(tr(player, 'ely.ranks.activation.open_activation.4'))
        return
    items = sync.activatable()
    if items:
        content = tr(player, 'ely.ranks.activation.open_activation.6')
    else:
        content = (
            tr(player, 'ely.ranks.activation.open_activation.7')
        )
    form = ActionForm(title=T('ely.ranks.activation.open_activation.1'), content=content)
    for sub in items:
        order_id = str(sub.get("mainPubOrderId"))
        form.add_button(sync.describe(sub), icon=ICON_RANKS, on_click=lambda p, o=order_id: open_details(plugin, p, o))
    if sync.managed_by(player_id(player)):
        form.add_button(T('ely.ranks.activation.open_activation.5'), icon=ICON_RANKS, on_click=lambda p: open_manage(plugin, p))
    form.add_button(T('ely.ranks.activation.open_activation.2'), icon=ICON_ADD, on_click=lambda p: _refresh(plugin, p))
    form.add_button(T('ely.ranks.activation.open_activation.3'), icon=ICON_BACK)
    player.send_form(form)


def open_manage(plugin, player: Player) -> None:
    """Subscriptions the player activated: the recipient can be changed after proving the card holder name."""
    sync = plugin.donatello
    items = sync.managed_by(player_id(player)) if sync else []
    form = ActionForm(
        title=T('ely.ranks.activation.open_manage.1'),
        content=T('ely.ranks.activation.open_manage.2'),
    )
    for sub in items:
        order_id = str(sub.get("mainPubOrderId"))
        current = sync._links.get(order_id, "?")
        form.add_button(
            T('ely.ranks.activation.open_manage.4', sync.describe(sub), current),
            icon=ICON_RANKS,
            on_click=lambda p, o=order_id: open_details(plugin, p, o, relink=True),
        )
    form.add_button(T('ely.ranks.activation.open_manage.3'), icon=ICON_BACK, on_click=lambda p: open_activation(plugin, p))
    player.send_form(form)


def _refresh(plugin, player: Player) -> None:
    sync = plugin.donatello
    if sync is not None:
        sync.start_fetch()
        player.send_message(tr(player, 'ely.ranks.activation.refresh.1'))


def open_details(plugin, player: Player, order_id: str, error: str = "", relink: bool = False) -> None:
    """Step 2: card holder name + recipient."""
    sync = plugin.donatello
    sub = sync.sub_by_order(order_id) if sync else None
    if sub is None or (order_id in sync._links) != relink:
        player.send_message(tr(player, 'ely.ranks.activation.open_details.3'))
        return
    online = [p.name for p in plugin.server.online_players]
    options = [tr(player, 'ely.ranks.activation.open_details.11')] + online
    group = plugin.storage.groups[sync.rank_of(sub)]
    label = tr(player, 'ely.ranks.activation.open_details.10', error, group.prefix or group.name)
    key = player_id(player)

    def submit(p: Player, data: str) -> None:
        values = _values(data)
        if len(values) < 5:
            return
        typed = str(values[1] or "").strip()
        mode = int(values[2] or 0)
        picked = int(values[3] or 0)
        typed_nick = str(values[4] or "").strip()
        problem = sync.check_card_name(key, order_id, typed, relink)
        if problem:
            p.send_message(f"§c{problem}")
            if not sync.locked_for(key):
                open_details(plugin, p, order_id, error=f"§c{problem}\n", relink=relink)
            return
        if mode == 0:
            nick = p.name
        else:
            nick = typed_nick or (options[picked] if 0 < picked < len(options) else "")
            if not nick:
                p.send_message(tr(p, 'ely.ranks.activation.submit.1'))
                open_details_verified(plugin, p, order_id, key, relink)
                return
            if not NICK_RE.match(nick):
                p.send_message(tr(p, 'ely.ranks.activation.submit.2'))
                open_details_verified(plugin, p, order_id, key, relink)
                return
        open_confirm(plugin, p, order_id, nick, relink)

    form = ModalForm(
        title=T('ely.ranks.activation.open_details.1'),
        controls=[
            Label(label),
            TextInput(T('ely.ranks.activation.open_details.4'), T('ely.ranks.activation.open_details.5')),
            Dropdown(T('ely.ranks.activation.open_details.6'), MODES, 0),
            Dropdown(T('ely.ranks.activation.open_details.7'), options, 0),
            TextInput(T('ely.ranks.activation.open_details.8'), T('ely.ranks.activation.open_details.9')),
        ],
        submit_button=T('ely.ranks.activation.open_details.2'),
        on_submit=submit,
        on_close=lambda p: open_manage(plugin, p) if relink else open_activation(plugin, p),
    )
    player.send_form(form)


def open_details_verified(plugin, player: Player, order_id: str, key: str, relink: bool = False) -> None:
    """Name was already accepted once: do not charge another attempt for a wrong recipient, but ask again."""
    sync = plugin.donatello
    sync._attempts.pop(key, None)
    open_details(plugin, player, order_id, relink=relink)


def open_confirm(plugin, player: Player, order_id: str, nick: str, relink: bool = False) -> None:
    """Step 3: summary, rank conflict warning, final confirmation."""
    sync = plugin.donatello
    sub = sync.sub_by_order(order_id)
    if sub is None or (order_id in sync._links) != relink:
        player.send_message(tr(player, 'ely.ranks.activation.open_details.3'))
        return
    storage = plugin.storage
    group = storage.groups[sync.rank_of(sub)]
    key = player_id(player)
    lines = [tr(player, 'ely.ranks.activation.open_confirm.6', group.prefix or group.name), tr(player, 'ely.ranks.activation.open_confirm.7', nick)]
    duplicate = any(
        str(o.get("mainPubOrderId") or "") != order_id
        and o.get("isActive", True)
        and sync.rank_of(o) == group.id
        and (sync.resolve_nick(o) or "").lower() == nick.lower()
        for o in sync.subscribers
    )
    if duplicate:
        lines.append(
            tr(player, 'ely.ranks.activation.open_confirm.11', nick)
            + (tr(player, 'ely.ranks.activation.open_confirm.13') if nick.lower() == player.name.lower() else "")
        )
    target = storage.find_user(nick)
    if target is None:
        lines.append(tr(player, 'ely.ranks.activation.open_confirm.8'))
    else:
        current = storage.groups.get(target.group_id)
        if current is not None and current.weight > group.weight and (
            target.expires_at is None or target.expires_at > time.time()
        ):
            lines.append(
                tr(player, 'ely.ranks.activation.open_confirm.12', current.prefix or current.name, expiry_label(storage, target))
            )
        elif current is not None and current.id == group.id and not duplicate:
            lines.append(tr(player, 'ely.ranks.activation.open_confirm.14'))
    if relink:
        old = sync._links.get(order_id, "?")
        lines.append(tr(player, 'ely.ranks.activation.open_confirm.9', old))
    else:
        lines.append(tr(player, 'ely.ranks.activation.open_confirm.10'))
    form = ActionForm(title=T('ely.ranks.activation.open_confirm.1'), content="\n".join(lines))
    if duplicate:
        form.add_button(
            T('ely.ranks.activation.open_confirm.3'), icon=ICON_ADD, on_click=lambda p: open_details_verified(plugin, p, order_id, key, relink)
        )
        form.add_button(
            T('ely.ranks.activation.open_confirm.4'), icon="textures/ui/warning", on_click=lambda p: _finish(plugin, p, order_id, nick, relink)
        )
    else:
        form.add_button(T('ely.ranks.activation.open_confirm.5'), icon=ICON_ADD, on_click=lambda p: _finish(plugin, p, order_id, nick, relink))
    form.add_button(T('ely.ranks.activation.open_confirm.2'), icon="textures/ui/cancel")
    player.send_form(form)


def _finish(plugin, player: Player, order_id: str, nick: str, relink: bool = False) -> None:
    sync = plugin.donatello
    if sync is None:
        return
    player.send_message("§a" + sync.link_order(order_id, nick, player_id(player), player.name, relink))
