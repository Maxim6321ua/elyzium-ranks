"""Хто справжній оператор: лише записи operator у permissions.json сервера."""

import json
from pathlib import Path


def server_root(data_folder: Path) -> Path:
    # plugins/<name> -> корінь bedrock_server
    return Path(data_folder).parent.parent


def operator_xuids(path: Path) -> set[str] | None:
    """None, якщо файл не прочитався. Порожній набір — файл є, але операторів у ньому немає."""
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(raw, list):
        return None
    found: set[str] = set()
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        if str(entry.get("permission", "")).lower() != "operator":
            continue
        xuid = str(entry.get("xuid") or "").strip()
        if xuid:
            found.add(xuid)
    return found


def ensure_member(path: Path, xuid: str, operators: set[str]) -> None:
    """Записує гравця як member, щоб корона оператора не поверталась після перезаходу."""
    if not xuid or xuid in operators or not path.is_file():
        return
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    if not isinstance(raw, list):
        return
    changed = False
    found = False
    for entry in raw:
        if not isinstance(entry, dict) or str(entry.get("xuid") or "").strip() != xuid:
            continue
        found = True
        if str(entry.get("permission", "")).lower() == "operator":
            entry["permission"] = "member"
            changed = True
    if not found:
        raw.append({"permission": "member", "xuid": xuid})
        changed = True
    if changed:
        path.write_text(json.dumps(raw, indent=3) + "\n", encoding="utf-8")
