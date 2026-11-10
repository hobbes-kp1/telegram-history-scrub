"""Tests for telegram-history-scrub scrub helpers."""

from __future__ import annotations

import asyncio

from telegram_history_scrub.scrub import _delete_batches, parse_numeric_id


def test_parse_numeric_id_positive():
    assert parse_numeric_id("1234567") == 1234567


def test_parse_numeric_id_negative():
    assert parse_numeric_id("-1001234567890") == -1001234567890


def test_parse_numeric_id_none_for_names():
    assert parse_numeric_id("me") is None
    assert parse_numeric_id("@username") is None
    assert parse_numeric_id("https://t.me/group") is None


def test_delete_batches_dry_run_never_calls_client():
    class FakeClient:
        async def delete_messages(self, *args, **kwargs):
            raise AssertionError("delete_messages must not be called in dry-run")

    deleted, skipped = asyncio.run(
        _delete_batches(FakeClient(), "peer", [1, 2, 3], apply=False)
    )
    assert (deleted, skipped) == (3, 0)


def test_delete_batches_apply_revokes_on_both_sides():
    class FakeClient:
        def __init__(self):
            self.calls = []

        async def delete_messages(self, peer, ids, revoke=False):
            self.calls.append((peer, list(ids), revoke))
            return type("Result", (), {"deleted_count": len(ids)})()

    client = FakeClient()
    deleted, skipped = asyncio.run(
        _delete_batches(client, "peer", [1, 2, 3], apply=True)
    )
    assert (deleted, skipped) == (3, 0)
    assert client.calls == [("peer", [1, 2, 3], True)]
