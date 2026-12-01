"""Settings read from environment variables (or a local .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class ConfigError(Exception):
    pass


def _int(env: dict, key: str, default: int | None = None, required: bool = False) -> int | None:
    raw = env.get(key, "").strip()
    if not raw:
        if required:
            raise ConfigError(f"{key} is required")
        return default
    try:
        return int(raw)
    except ValueError:
        raise ConfigError(f"{key} must be a number, got {raw!r}") from None


@dataclass(frozen=True)
class Settings:
    token: str
    guild_id: int
    announce_channel_id: int
    next_role_id: int | None
    notify_role_id: int | None
    manager_role_id: int | None
    turn_minutes: int
    remind_before_minutes: int
    timezone: ZoneInfo
    data_file: str

    @classmethod
    def from_env(cls, env: dict | None = None) -> Settings:
        env = dict(os.environ if env is None else env)
        token = env.get("DISCORD_TOKEN", "").strip()
        if not token:
            raise ConfigError("DISCORD_TOKEN is required (see .env.example)")
        tz_name = env.get("TIMEZONE", "Europe/Stockholm").strip()
        try:
            tz = ZoneInfo(tz_name)
        except ZoneInfoNotFoundError:
            raise ConfigError(f"Unknown TIMEZONE {tz_name!r}") from None
        turn = _int(env, "TURN_MINUTES", 60)
        remind = _int(env, "REMIND_BEFORE_MINUTES", 10)
        if turn <= 0 or remind < 0:
            raise ConfigError("TURN_MINUTES must be > 0 and REMIND_BEFORE_MINUTES >= 0")
        return cls(
            token=token,
            guild_id=_int(env, "GUILD_ID", required=True),
            announce_channel_id=_int(env, "ANNOUNCE_CHANNEL_ID", required=True),
            next_role_id=_int(env, "NEXT_ROLE_ID"),
            notify_role_id=_int(env, "NOTIFY_ROLE_ID"),
            manager_role_id=_int(env, "MANAGER_ROLE_ID"),
            turn_minutes=turn,
            remind_before_minutes=remind,
            timezone=tz,
            data_file=env.get("DATA_FILE", "data/state.json").strip(),
        )
