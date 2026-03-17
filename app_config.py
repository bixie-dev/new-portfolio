from __future__ import annotations

import os
from dataclasses import dataclass


def _getenv_required(name: str) -> str:
    value = os.getenv(name)
    if value is None or not value.strip():
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value.strip()


def _parse_csv_ints(value: str | None) -> set[int]:
    if value is None:
        return set()
    value = value.strip()
    if not value:
        return set()
    out: set[int] = set()
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        out.add(int(part))
    return out


@dataclass(frozen=True)
class AppConfig:
    discord_token: str
    sqlite_path: str
    admin_role_ids: set[int]

    @staticmethod
    def from_env() -> "AppConfig":
        return AppConfig(
            discord_token=_getenv_required("DISCORD_TOKEN"),
            sqlite_path=os.getenv("SQLITE_PATH", "bot.db").strip() or "bot.db",
            admin_role_ids=_parse_csv_ints(os.getenv("ADMIN_ROLE_IDS")),
        )

