"""Tests for telegram-history-scrub configuration loading."""

from __future__ import annotations

import pytest

from telegram_history_scrub.config import Config, ConfigError


def test_load_minimal(tmp_path):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(
        "retention_default_days: 7\n"
        "targets:\n"
        "  - type: private_chat\n"
        "    chat: me\n"
        "  - type: forum_group\n"
        "    group: '@mygroup'\n"
        "    retention_days: 5\n"
    )
    cfg = Config.load(cfg_file)
    assert cfg.retention_default_days == 7
    assert cfg.dry_run is True
    assert len(cfg.targets) == 2
    assert cfg.targets[0].kind == "private_chat"
    assert cfg.targets[0].retention_days is None
    assert cfg.targets[1].kind == "forum_group"
    assert cfg.targets[1].retention_days == 5


def test_empty_targets_rejected(tmp_path):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("targets: []\n")
    with pytest.raises(ConfigError):
        Config.load(cfg_file)


def test_bad_type_rejected(tmp_path):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(
        "targets:\n"
        "  - type: supergroup\n"
        "    chat: me\n"
    )
    with pytest.raises(ConfigError):
        Config.load(cfg_file)


def test_missing_file():
    with pytest.raises(ConfigError):
        Config.load("does-not-exist.yaml")


def test_missing_file_bootstrap_ok(tmp_path):
    # --login / --list-chats run before any config exists: no file, no targets
    cfg = Config.load(str(tmp_path / "nope.yaml"), require_targets=False)
    assert cfg.retention_default_days == 7
    assert cfg.targets == []


def test_empty_targets_ok_in_bootstrap(tmp_path):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("targets: []\n")
    cfg = Config.load(cfg_file, require_targets=False)
    assert cfg.targets == []


def test_bootstrap_tolerates_unreadable_config_path(monkeypatch, tmp_path):
    # e.g. service user running from a CWD it cannot traverse:
    # is_file() raises PermissionError before "file missing" is decided.
    import pathlib

    def raiser(self):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(pathlib.Path, "is_file", raiser)
    cfg = Config.load("/etc/telegram-history-scrub/janwyl.yaml", require_targets=False)
    assert cfg.targets == []
    assert cfg.retention_default_days == 7
