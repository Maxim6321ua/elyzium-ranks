import json
import re

from endstone import Player
from endstone.form import ActionForm, Dropdown, ModalForm, TextInput, Toggle

from .db import Group, User
from .service import expiry_label, format_expiry, group_description, group_name, group_prefix, player_id
from .i18n import T, lang_of, tr  # noqa: F401
from .i18n import T, tr  # noqa: F401

ADMIN_PERMISSION = "ranks.admin"
GROUP_ID_RE = re.compile(r"^[a-z0-9_]{2,24}$")

ICON_RANKS = "textures/ui/permissions_op_crown"
ICON_PLAYERS = "textures/ui/FriendsIcon"
ICON_PLAYER = "textures/ui/icon_steve"
ICON_SETTINGS = "textures/ui/icon_setting"
ICON_PERMS = "textures/items/book_writable"
ICON_ADD = "textures/ui/confirm"
ICON_DELETE = "textures/blocks/barrier"
ICON_SEARCH = "textures/items/spyglass"
ICON_BACK = "textures/items/arrow"
ICON_INFO = "textures/items/paper"
ICON_RANK = "textures/items/name_tag"


def _values(data: str) -> list:
    try:
        values = json.loads(data)
    except (TypeError, ValueError):
        return []
    return values if isinstance(values, list) else []


def _is_admin(plugin, player: Player) -> bool:
    if player.has_permission(ADMIN_PERMISSION):
        return True
    player.send_message(tr(player, 'ely.ranks.__init__.on_command.2'))
    return False


def _confirm(player: Player, title: str, content: str, yes: str, on_yes, on_no) -> None:
    form = ActionForm(title=title, content=content)
    form.add_button(yes, icon=ICON_ADD, on_click=on_yes)
    form.add_button(T('ely.ranks.activation.open_confirm.2'), icon="textures/ui/cancel", on_click=on_no)
    player.send_form(form)


# ---- main ----


def open_main(plugin, player: Player) -> None:
    ranks = plugin.ranks
    user = plugin.storage.users.get(player_id(player))
    lines = []
    if user is not None:
        group = ranks.group_of(user)
        lang = lang_of(player)
        lines.append(tr(player, "ely.ranks.your_rank", group_prefix(group, lang), expiry_label(plugin.storage, user, lang=lang)))
    form = ActionForm(title=T('ely.ranks.ui.open_main.1'), content="\n".join(lines))
    form.add_button(T('ely.ranks.ui.open_main.2'), icon="textures/items/diamond_sword", on_click=lambda p: open_rank_list(plugin, p))
    if plugin.donatello is not None:
        form.add_button(T('ely.ranks.ui.open_main.3'), icon=ICON_ADD, on_click=lambda p: plugin.open_activation(p))
    if player.has_permission(ADMIN_PERMISSION):
        form.add_button(T('ely.ranks.ui.open_main.4'), icon=ICON_RANKS, on_click=lambda p: open_groups(plugin, p))
        form.add_button(T('ely.ranks.ui.open_main.5'), icon=ICON_PLAYERS, on_click=lambda p: open_players(plugin, p))
    form.add_button(T('ely.ranks.activation.open_activation.3'), icon="textures/ui/cancel")
    player.send_form(form)


RANK_ICONS = {
    "player": "textures/items/wood_sword",
    "gladiator": "textures/items/stone_sword",
    "content_maker": "textures/items/book_writable",
    "champion": "textures/items/iron_sword",
    "legend": "textures/items/diamond_sword",
    "king": "textures/items/netherite_sword",
    "moderator": "textures/items/gold_sword",
    "developer": "textures/items/netherite_sword",
}


def _rank_icon(group: Group) -> str:
    return RANK_ICONS.get(group.id, "textures/items/iron_sword")


def open_rank_list(plugin, player: Player) -> None:
    form = ActionForm(title=T('ely.ranks.ui.open_rank_list.1'), content=T('ely.ranks.ui.open_rank_list.2'))
    lang = lang_of(player)
    for group in plugin.storage.sorted_groups():
        label = f"{group_prefix(group, lang)}§r"
        if group.description:
            label += f"\n§6{group_description(group, lang)[:40]}"
        form.add_button(label, icon=_rank_icon(group), on_click=lambda p, g=group: open_rank_info(plugin, p, g))
    form.add_button(T('ely.ranks.activation.open_manage.3'), icon=ICON_BACK, on_click=lambda p: open_main(plugin, p))
    player.send_form(form)


def open_rank_info(plugin, player: Player, group: Group) -> None:
    lang = lang_of(player)
    lines = [f"{group_prefix(group, lang)}§r"]
    if group.description:
        lines.append(f"§7{group_description(group, lang)}")
    prices = dict((dict(plugin.config.get("donatello") or {})).get("monthly_prices") or {})
    if group.id in prices:
        lines.append(tr(player, "ely.ranks.price", f"{prices[group.id]:g}"))
    parent = plugin.storage.groups.get(group.parent) if group.parent else None
    if parent:
        lines.append(tr(player, "ely.ranks.inherits", group_prefix(parent, lang)))
    form = ActionForm(title=group_name(group, lang), content="\n".join(lines))
    form.add_button(T('ely.ranks.activation.open_manage.3'), icon=ICON_BACK, on_click=lambda p: open_rank_list(plugin, p))
    player.send_form(form)


# ---- groups ----


def open_groups(plugin, player: Player) -> None:
    if not _is_admin(plugin, player):
        return
    form = ActionForm(title=T('ely.ranks.ui.open_groups.1'), content=T('ely.ranks.ui.open_groups.2'))
    for group in plugin.storage.sorted_groups():
        parent = plugin.storage.groups.get(group.parent) if group.parent else None
        sub = tr(player, 'ely.ranks.ui.open_groups.4', group.weight) + (tr(player, 'ely.ranks.ui.open_groups.5', parent.name) if parent else "")
        form.add_button(f"§0{group.name}\n{sub}", icon=ICON_RANK, on_click=lambda p, g=group: open_group(plugin, p, g))
    form.add_button(T('ely.ranks.ui.open_groups.3'), icon=ICON_ADD, on_click=lambda p: open_create_group(plugin, p))
    form.add_button(T('ely.ranks.activation.open_manage.3'), icon=ICON_BACK, on_click=lambda p: open_main(plugin, p))
    player.send_form(form)


def open_group(plugin, player: Player, group: Group) -> None:
    if not _is_admin(plugin, player) or plugin.storage.groups.get(group.id) is not group:
        return
    storage = plugin.storage
    members = sum(1 for u in storage.users.values() if u.group_id == group.id)
    parent = storage.groups.get(group.parent) if group.parent else None
    content = (
        tr(player, 'ely.ranks.ui.open_group.6', group.id, group.name, group.prefix or '§8немає', group.description or '—', group.weight, parent.name if parent else 'нічого', len(group.permissions), members)
    )
    form = ActionForm(title=T('ely.ranks.ui.open_group.1', group.name), content=content)
    form.add_button(T('ely.ranks.ui.open_group.2'), icon=ICON_SETTINGS, on_click=lambda p: open_group_settings(plugin, p, group))
    form.add_button(
        T('ely.ranks.ui.open_group.3'),
        icon=ICON_PERMS,
        on_click=lambda p: open_permissions(
            plugin,
            p,
            tr(p, 'ely.ranks.ui.open_group.9', group.name),
            lambda: group.permissions,
            lambda perm, value: (storage.set_group_permission(group, perm, value), plugin.ranks.apply_group(group)),
            lambda q: open_group(plugin, q, group),
        ),
    )
    form.add_button(T('ely.ranks.ui.open_group.4'), icon=ICON_PLAYERS, on_click=lambda p: open_group_members(plugin, p, group))
    if group.id != plugin.ranks.default_rank:
        form.add_button(T('ely.ranks.ui.open_group.5'), icon=ICON_DELETE, on_click=lambda p: _delete_group(plugin, p, group))
    form.add_button(T('ely.ranks.activation.open_manage.3'), icon=ICON_BACK, on_click=lambda p: open_groups(plugin, p))
    player.send_form(form)


def _parent_options(plugin, group: Group | None) -> list[Group]:
    return [g for g in plugin.storage.sorted_groups() if group is None or g.id != group.id]


def open_group_settings(plugin, player: Player, group: Group) -> None:
    parents = _parent_options(plugin, group)
    names = [tr(player, 'ely.ranks.ui.open_group_settings.11')] + [g.name for g in parents]
    current = next((i + 1 for i, g in enumerate(parents) if g.id == group.parent), 0)

    def submit(p: Player, data: str) -> None:
        if not _is_admin(plugin, p) or plugin.storage.groups.get(group.id) is not group:
            return
        values = _values(data)
        if len(values) < 5:
            return
        name, prefix, description, weight = (str(v or "").strip() for v in values[:4])
        index = int(values[4] or 0)
        parent_id = parents[index - 1].id if 0 < index <= len(parents) else None
        if plugin.ranks.would_cycle(group, parent_id):
            p.send_message(tr(p, 'ely.ranks.ui.submit.4'))
            return
        group.name = name or group.name
        group.prefix = prefix
        group.description = description
        try:
            group.weight = int(weight)
        except ValueError:
            pass
        group.parent = parent_id
        plugin.storage.save_group(group)
        plugin.ranks.apply_group(group)
        p.send_message(tr(p, 'ely.ranks.ui.submit.1', group.name))
        open_group(plugin, p, group)

    form = ModalForm(
        title=T('ely.ranks.ui.open_group_settings.1', group.name),
        controls=[
            TextInput(T('ely.ranks.ui.open_group_settings.3'), T('ely.ranks.ui.open_group_settings.4'), group.name),
            TextInput(T('ely.ranks.ui.open_group_settings.5'), T('ely.ranks.ui.open_group_settings.6'), group.prefix),
            TextInput(T('ely.ranks.ui.open_group_settings.7'), T('ely.ranks.ui.open_group_settings.8'), group.description),
            TextInput(T('ely.ranks.ui.open_group_settings.9'), "10", str(group.weight)),
            Dropdown(T('ely.ranks.ui.open_group_settings.10'), names, current),
        ],
        submit_button=T('ely.ranks.ui.open_group_settings.2'),
        on_submit=submit,
        on_close=lambda p: open_group(plugin, p, group),
    )
    player.send_form(form)


def open_create_group(plugin, player: Player) -> None:
    parents = _parent_options(plugin, None)
    names = [tr(player, 'ely.ranks.ui.open_group_settings.11')] + [g.name for g in parents]

    def submit(p: Player, data: str) -> None:
        if not _is_admin(plugin, p):
            return
        values = _values(data)
        if len(values) < 5:
            return
        group_id, name, prefix, weight = (str(v or "").strip() for v in values[:4])
        group_id = group_id.lower()
        if not GROUP_ID_RE.match(group_id):
            p.send_message(tr(p, 'ely.ranks.ui.submit.5'))
            return
        if group_id in plugin.storage.groups:
            p.send_message(tr(p, 'ely.ranks.ui.submit.6'))
            return
        index = int(values[4] or 0)
        try:
            weight_value = int(weight)
        except ValueError:
            weight_value = 0
        group = Group(
            id=group_id,
            name=name or group_id,
            prefix=prefix,
            weight=weight_value,
            parent=parents[index - 1].id if 0 < index <= len(parents) else None,
        )
        plugin.storage.save_group(group)
        p.send_message(tr(p, 'ely.ranks.ui.submit.2', group.name))
        open_group(plugin, p, group)

    form = ModalForm(
        title=T('ely.ranks.ui.open_create_group.1'),
        controls=[
            TextInput(T('ely.ranks.ui.open_create_group.3'), "vip"),
            TextInput(T('ely.ranks.ui.open_group_settings.3'), "VIP"),
            TextInput(T('ely.ranks.ui.open_create_group.4'), "§b[VIP]"),
            TextInput(T('ely.ranks.ui.open_create_group.5'), "50", "50"),
            Dropdown(T('ely.ranks.ui.open_group_settings.10'), names, len(names) - 1),
        ],
        submit_button=T('ely.ranks.ui.open_create_group.2'),
        on_submit=submit,
        on_close=lambda p: open_groups(plugin, p),
    )
    player.send_form(form)


def _delete_group(plugin, player: Player, group: Group) -> None:
    def yes(p: Player) -> None:
        if not _is_admin(plugin, p) or plugin.storage.groups.get(group.id) is not group:
            return
        moved = plugin.storage.delete_group(group, plugin.ranks.default_rank)
        for uid in moved:
            user = plugin.storage.users.get(uid)
            if user:
                plugin.ranks.apply_user(user)
        p.send_message(tr(p, 'ely.ranks.ui.yes.1', group.name, len(moved)))
        open_groups(plugin, p)

    _confirm(
        player,
        tr(player, 'ely.ranks.ui.delete_group.1'),
        tr(player, 'ely.ranks.ui.delete_group.2', group.name),
        tr(player, 'ely.ranks.ui.delete_group.3'),
        yes,
        lambda p: open_group(plugin, p, group),
    )


def open_group_members(plugin, player: Player, group: Group) -> None:
    members = sorted((u for u in plugin.storage.users.values() if u.group_id == group.id), key=lambda u: u.name.lower())
    form = ActionForm(title=T('ely.ranks.ui.open_group_members.1', group.name), content=T('ely.ranks.ui.open_group_members.2', len(members)))
    for user in members[:50]:
        form.add_button(
            f"§0{user.name}\n§8{expiry_label(plugin.storage, user)}",
            icon=ICON_PLAYER,
            on_click=lambda p, u=user: open_user(plugin, p, u),
        )
    form.add_button(T('ely.ranks.activation.open_manage.3'), icon=ICON_BACK, on_click=lambda p: open_group(plugin, p, group))
    player.send_form(form)


# ---- permissions editor (shared by groups and users) ----


def open_permissions(plugin, player: Player, title: str, get, set_, back) -> None:
    if not _is_admin(plugin, player):
        return
    permissions = get()
    form = ActionForm(
        title=f"§l{title}",
        content=T('ely.ranks.ui.open_permissions.1', len(permissions)),
    )
    form.add_button(
        T('ely.ranks.ui.open_permissions.2'),
        icon=ICON_ADD,
        on_click=lambda p: open_add_permission(plugin, p, title, get, set_, back),
    )
    for permission, value in sorted(permissions.items()):
        form.add_button(
            f"{'§2[+]' if value else '§4[-]'} §0{permission}",
            on_click=lambda p, perm=permission: _edit_permission(plugin, p, title, perm, get, set_, back),
        )
    form.add_button(T('ely.ranks.activation.open_manage.3'), icon=ICON_BACK, on_click=back)
    player.send_form(form)


def _edit_permission(plugin, player: Player, title: str, permission: str, get, set_, back) -> None:
    value = get().get(permission)
    reopen = lambda p: open_permissions(plugin, p, title, get, set_, back)  # noqa: E731
    form = ActionForm(title=T('ely.ranks.ui.edit_permission.1'), content=T('ely.ranks.ui.edit_permission.2', permission, '§aдозволено' if value else '§cзаборонено'))
    form.add_button(
        tr(player, 'ely.ranks.ui.edit_permission.4') if value else tr(player, 'ely.ranks.ui.edit_permission.5'),
        icon=ICON_SETTINGS,
        on_click=lambda p: (set_(permission, not value), reopen(p)),
    )
    form.add_button(T('ely.ranks.ui.edit_permission.3'), icon=ICON_DELETE, on_click=lambda p: (set_(permission, None), reopen(p)))
    form.add_button(T('ely.ranks.activation.open_manage.3'), icon=ICON_BACK, on_click=reopen)
    player.send_form(form)


def open_add_permission(plugin, player: Player, title: str, get, set_, back) -> None:
    registered = sorted(p.name for p in plugin.server.plugin_manager.permissions)
    options = [tr(player, 'ely.ranks.ui.open_add_permission.6')] + registered

    def submit(p: Player, data: str) -> None:
        if not _is_admin(plugin, p):
            return
        values = _values(data)
        if len(values) < 3:
            return
        index = int(values[0] or 0)
        typed = str(values[1] or "").strip()
        permission = typed or (options[index] if 0 < index < len(options) else "")
        if permission:
            set_(permission, bool(values[2]))
            p.send_message(tr(p, 'ely.ranks.ui.submit.7', permission))
        open_permissions(plugin, p, title, get, set_, back)

    form = ModalForm(
        title=T('ely.ranks.ui.open_add_permission.1'),
        controls=[
            Dropdown(T('ely.ranks.ui.open_add_permission.3'), options, 0),
            TextInput(T('ely.ranks.ui.open_add_permission.4'), "platforms.admin"),
            Toggle(T('ely.ranks.ui.open_add_permission.5'), True),
        ],
        submit_button=T('ely.ranks.ui.open_add_permission.2'),
        on_submit=submit,
        on_close=lambda p: open_permissions(plugin, p, title, get, set_, back),
    )
    player.send_form(form)


# ---- users ----


def open_players(plugin, player: Player) -> None:
    if not _is_admin(plugin, player):
        return
    storage = plugin.storage
    form = ActionForm(title=T('ely.ranks.ui.open_players.1'), content=T('ely.ranks.ui.open_players.2'))
    form.add_button(T('ely.ranks.ui.open_players.3'), icon=ICON_SEARCH, on_click=lambda p: _search_user(plugin, p))
    for online in sorted(plugin.server.online_players, key=lambda o: o.name.lower()):
        user = storage.users.get(player_id(online))
        if user is None:
            continue
        group = plugin.ranks.group_of(user)
        form.add_button(f"§0{user.name}\n§8{group.name}", icon=ICON_PLAYER, on_click=lambda p, u=user: open_user(plugin, p, u))
    form.add_button(T('ely.ranks.activation.open_manage.3'), icon=ICON_BACK, on_click=lambda p: open_main(plugin, p))
    player.send_form(form)


def _search_user(plugin, player: Player) -> None:
    def submit(p: Player, data: str) -> None:
        values = _values(data)
        name = str(values[0] or "").strip() if values else ""
        if not name:
            return
        user = plugin.storage.find_user(name)
        if user is None:
            p.send_message(tr(p, 'ely.ranks.ui.submit.8', name))
            return
        open_user(plugin, p, user)

    form = ModalForm(
        title=T('ely.ranks.ui.search_user.1'),
        controls=[TextInput(T('ely.ranks.activation.open_details.9'), "Steve")],
        submit_button=T('ely.ranks.ui.search_user.2'),
        on_submit=submit,
        on_close=lambda p: open_players(plugin, p),
    )
    player.send_form(form)


def open_user(plugin, player: Player, user: User) -> None:
    if not _is_admin(plugin, player):
        return
    ranks = plugin.ranks
    group = ranks.group_of(user)
    online = ranks.find_online(user.id) is not None
    content = (
        tr(player, 'ely.ranks.ui.open_user.5', user.name, '§aонлайн' if online else '§8офлайн', group.prefix or group.name, expiry_label(plugin.storage, user), len(user.permissions))
    )
    form = ActionForm(title=f"§l{user.name}", content=content)
    form.add_button(T('ely.ranks.ui.open_user.1'), icon=ICON_RANK, on_click=lambda p: _set_user_rank(plugin, p, user))
    form.add_button(
        T('ely.ranks.ui.open_user.2'),
        icon=ICON_PERMS,
        on_click=lambda p: open_permissions(
            plugin,
            p,
            tr(p, 'ely.ranks.ui.open_group.9', user.name),
            lambda: user.permissions,
            lambda perm, value: (plugin.storage.set_user_permission(user, perm, value), ranks.apply_user(user)),
            lambda q: open_user(plugin, q, user),
        ),
    )
    form.add_button(T('ely.ranks.ui.open_user.3'), icon=ICON_INFO, on_click=lambda p: _show_effective(plugin, p, user))
    if user.group_id != ranks.default_rank:
        form.add_button(
            T('ely.ranks.ui.open_user.4'),
            icon=ICON_DELETE,
            on_click=lambda p: (ranks.reset(user, f"admin:{p.name}"), open_user(plugin, p, user)),
        )
    form.add_button(T('ely.ranks.activation.open_manage.3'), icon=ICON_BACK, on_click=lambda p: open_players(plugin, p))
    player.send_form(form)


def _set_user_rank(plugin, player: Player, user: User) -> None:
    groups = plugin.storage.sorted_groups()
    current = next((i for i, g in enumerate(groups) if g.id == user.group_id), 0)

    def submit(p: Player, data: str) -> None:
        if not _is_admin(plugin, p):
            return
        values = _values(data)
        if len(values) < 2:
            return
        index = int(values[0] or 0)
        if not 0 <= index < len(groups):
            return
        try:
            days = int(str(values[1] or "0").strip() or 0)
        except ValueError:
            p.send_message(tr(p, 'ely.ranks.__init__.on_command.4'))
            return
        expires_at = plugin.ranks.set_rank(user, groups[index].id, days or None, f"admin:{p.name}")
        p.send_message(tr(p, 'ely.ranks.ui.submit.3', user.name, groups[index].name, format_expiry(expires_at)))
        open_user(plugin, p, user)

    form = ModalForm(
        title=T('ely.ranks.ui.open_group.1', user.name),
        controls=[
            Dropdown(T('ely.ranks.ui.set_user_rank.2'), [g.name for g in groups], current),
            TextInput(T('ely.ranks.ui.set_user_rank.3'), "30", "0"),
        ],
        submit_button=T('ely.ranks.ui.set_user_rank.1'),
        on_submit=submit,
        on_close=lambda p: open_user(plugin, p, user),
    )
    player.send_form(form)


def _show_effective(plugin, player: Player, user: User) -> None:
    ranks = plugin.ranks
    chain = " » ".join(g.name for g in ranks.chain(ranks.group_of(user)))
    permissions = ranks.effective_permissions(user)
    lines = [f"{'§a[+]' if v else '§c[-]'} §f{k}" for k, v in sorted(permissions.items())]
    content = tr(player, 'ely.ranks.ui.show_effective.2', chain) + ("\n".join(lines) if lines else tr(player, 'ely.ranks.ui.show_effective.3'))
    form = ActionForm(title=T('ely.ranks.ui.show_effective.1', user.name), content=content)
    form.add_button(T('ely.ranks.activation.open_manage.3'), icon=ICON_BACK, on_click=lambda p: open_user(plugin, p, user))
    player.send_form(form)
