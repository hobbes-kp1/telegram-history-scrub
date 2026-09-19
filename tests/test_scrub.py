"""Tests for telegram-history-scrub scrub helpers."""

from __future__ import annotations

from telegram_history_scrub.scrub import parse_numeric_id


def test_parse_numeric_id_positive():
    assert parse_numeric_id("1234567") == 1234567


def test_parse_numeric_id_negative():
    assert parse_numeric_id("-1001234567890") == -1001234567890


def test_parse_numeric_id_none_for_names():
    assert parse_numeric_id("me") is None
    assert parse_numeric_id("@username") is None
    assert parse_numeric_id("https://t.me/group") is None
