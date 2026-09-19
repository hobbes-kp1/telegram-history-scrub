"""Configuration loading for telegram-history-scrub.

Config is YAML. Secrets (API_ID, API_HASH, session path) come from the
environment, never from the config file or the repo.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


class ConfigError(RuntimeError):
    """Raised for invalid or missing configuration."""


@dataclass
class Target:
    kind: str  # "private_chat" | "forum_group"
    peer: str  # chat id or @username
    retention_days: int | None = None  # None => use default


@dataclass
class Config:
    retention_default_days: int = 7
    dry_run: bool = True
    targets: list[Target] = field(default_factory=list)
    session_path: Path = Path("telegram-history-scrub.session")

    @property
    def api_id(self) -> int:
        value = os.environ.get("TG_API_ID", "").strip()
        if not value:
            raise ConfigError("TG_API_ID is not set (required).")
        try:
            return int(value)
        except ValueError:
            raise ConfigError("TG_API_ID must be an integer.") from None

    @property
    def api_hash(self) -> str:
        value = os.environ.get("TG_API_HASH", "").strip()
        if not value:
            raise ConfigError("TG_API_HASH is not set (required).")
        return value

    @classmethod
    def load(cls, path: Path | str, require_targets: bool = True) -> Config:
        """Load config. Bootstrap actions (--login, --list-chats) may run with no
        config file at all and ``require_targets=False``: env credentials plus
        defaults suffice (session path overridable via TG_SESSION_PATH)."""
        path = Path(path)
        try:
            exists = path.is_file()
        except OSError:
            # e.g. relative default "config.yaml" in a CWD the service user
            # cannot traverse (PermissionError on stat) — treat as no config.
            exists = False
        if not exists:
            if not require_targets:
                cfg = cls()
                if os.environ.get("TG_SESSION_PATH"):
                    cfg.session_path = Path(os.environ["TG_SESSION_PATH"])
                return cfg
            raise ConfigError(f"config file not found: {path}")
        raw: Any = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not isinstance(raw, dict):
            raise ConfigError("config root must be a mapping.")

        retention = raw.get("retention_default_days", 7)
        if not isinstance(retention, int) or retention < 1:
            raise ConfigError("retention_default_days must be a positive integer.")

        cfg = cls(
            retention_default_days=retention,
            dry_run=bool(raw.get("dry_run", True)),
        )

        session = raw.get("session_path") or os.environ.get("TG_SESSION_PATH")
        if session:
            cfg.session_path = Path(session)

        targets = raw.get("targets", [])
        if require_targets and (not isinstance(targets, list) or not targets):
            raise ConfigError("config must declare at least one target.")
        if not isinstance(targets, list):
            targets = []
        for entry in targets:
            if not isinstance(entry, dict):
                raise ConfigError("each target must be a mapping.")
            kind = entry.get("type")
            if kind not in ("private_chat", "forum_group"):
                raise ConfigError(
                    f"target type must be 'private_chat' or 'forum_group', got {kind!r}"
                )
            peer = entry.get("chat") or entry.get("group") or entry.get("peer")
            if not peer:
                raise ConfigError("target requires 'chat'/'group'/'peer' identifier.")
            rt = entry.get("retention_days")
            if rt is not None and (not isinstance(rt, int) or rt < 1):
                raise ConfigError("retention_days must be a positive integer.")
            cfg.targets.append(Target(kind=kind, peer=str(peer), retention_days=rt))
        return cfg
