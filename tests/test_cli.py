"""Tests for CLI behaviour: config is the dry-run default, --apply overrides it."""

from __future__ import annotations

import pytest

from telegram_history_scrub import cli

BASE_CONFIG = (
    "retention_default_days: 7\n"
    "targets:\n"
    "  - type: private_chat\n"
    "    chat: me\n"
)


def _run_main(monkeypatch, tmp_path, config_text, argv_extra=()):
    """Run cli.main offline and return the Config it handed to run_scrub."""
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(config_text)
    captured = {}

    async def fake_run_scrub(cfg):
        captured["cfg"] = cfg
        return 0

    monkeypatch.setattr(cli, "require_session_exists", lambda cfg: None)
    monkeypatch.setattr(cli, "run_scrub", fake_run_scrub)

    with pytest.raises(SystemExit):
        cli.main(["--config", str(cfg_file), *argv_extra])
    return captured["cfg"]


def test_config_dry_run_false_is_honored(monkeypatch, tmp_path):
    # Regression: cli used to overwrite cfg.dry_run with `not args.apply`,
    # silently ignoring `dry_run: false` in the config.
    cfg = _run_main(monkeypatch, tmp_path, "dry_run: false\n" + BASE_CONFIG)
    assert cfg.dry_run is False


def test_config_default_stays_dry_run(monkeypatch, tmp_path):
    cfg = _run_main(monkeypatch, tmp_path, BASE_CONFIG)
    assert cfg.dry_run is True


def test_apply_forces_live_even_when_config_is_dry_run(monkeypatch, tmp_path):
    cfg = _run_main(
        monkeypatch, tmp_path, "dry_run: true\n" + BASE_CONFIG, ("--apply",)
    )
    assert cfg.dry_run is False
