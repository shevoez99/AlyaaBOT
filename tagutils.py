import json
import os

DATA_FILE = "data/guild_config.json"
SEP = " | "
MAX_NICK = 32


def _load() -> dict:
    if not os.path.exists(DATA_FILE):
        return {}
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def _save(data: dict) -> None:
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def get_config(guild_id: int) -> dict:
    return _load().get(str(guild_id), {})


def set_value(guild_id: int, key: str, value) -> None:
    data = _load()
    data.setdefault(str(guild_id), {})[key] = value
    _save(data)


def default_name(member) -> str:
    """The member's real/default name (not their server nickname)."""
    return member.global_name or member.name


def strip_tag(name: str, tag: str | None = None) -> str:
    """Remove a leading 'TAG | ' (current tag first, otherwise any old tag)."""
    if tag and name.startswith(tag + SEP):
        return name[len(tag + SEP):]
    if SEP in name:
        return name.split(SEP, 1)[1]
    return name


def build_nick(tag: str, base: str) -> str:
    prefix = f"{tag}{SEP}"
    return prefix + base[: MAX_NICK - len(prefix)]
