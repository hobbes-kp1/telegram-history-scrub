"""Core scrubbing logic for telegram-history-scrub.

Only date-windowed (rolling retention) purges are performed in production:
messages older than ``now - N days`` are deleted with ``revoke=True``, which
removes them for both sides on Telegram's servers. Private chats are never
removed from the client; forum topics are preserved (only their messages are
purged).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from telethon import TelegramClient, functions
from telethon.errors import FloodWaitError
from telethon.tl import types

from telegram_history_scrub.config import Config, ConfigError, Target

log = logging.getLogger("telegram-history-scrub")

BATCH_SIZE = 100


def cutoff_for(target: Target, cfg: Config) -> datetime:
    days = target.retention_days or cfg.retention_default_days
    return datetime.now(UTC) - timedelta(days=days)


async def _message_ids_older_than(
    client: TelegramClient, peer: object, cutoff: datetime, topic_id: int | None = None
) -> list[int]:
    """Collect IDs of messages older than ``cutoff`` inside ``peer`` (optionally
    scoped to a forum topic via ``topic_id``). Newest messages come first, so we
    can stop early once we reach a message newer than the cutoff."""
    ids: list[int] = []
    kwargs: dict = {"entity": peer}
    if topic_id is not None:
        kwargs["reply_to"] = topic_id
    async for message in client.iter_messages(**kwargs):
        if message.date is None:
            continue
        if getattr(message, "action", None) is not None:
            # Service messages (topic created, join/leave, pins...) are
            # structural: Telegram refuses to delete them, so they would be
            # recounted on every run. Never treat them as scrub targets.
            continue
        if topic_id is not None and message.id == topic_id:
            # The topic's root/header message is the same structural message
            # surfaced under the topic id — also undeletable.
            continue
        if message.date >= cutoff:
            # iter_messages returns newest first: once we hit a message newer
            # than the cutoff, every remaining message is at least as new.
            continue
        ids.append(message.id)
        if len(ids) >= BATCH_SIZE * 50:  # safety ceiling per target/topic
            log.warning("hit per-run safety ceiling; stopping early (target=%s)", peer)
            break
    return ids


async def _delete_batches(
    client: TelegramClient, peer: object, ids: list[int], apply: bool
) -> tuple[int, int]:
    """Delete ``ids`` in batches with revoke=True. Returns (deleted, skipped)."""
    deleted = 0
    skipped = 0
    for start in range(0, len(ids), BATCH_SIZE):
        batch = ids[start : start + BATCH_SIZE]
        if not apply:
            log.debug("  [dry-run] batch would delete %d message(s)", len(batch))
            deleted += len(batch)
            continue
        try:
            result = await client.delete_messages(peer, batch, revoke=True)
            n = result.deleted_count if hasattr(result, "deleted_count") else len(batch)
            deleted += int(n)
            log.debug("  deleted %d message(s)", int(n))
        except FloodWaitError as exc:
            log.warning("flood wait %s seconds; sleeping", exc.seconds)
            await asyncio.sleep(exc.seconds + 1)
            skipped += len(batch)
    return deleted, skipped


def parse_numeric_id(peer: str) -> int | None:
    """Return the numeric dialog id if ``peer`` is a plain integer string
    (e.g. "-1001234567890" or "1234567"), else None."""
    try:
        return int(str(peer).strip())
    except ValueError:
        return None


async def resolve_peer(
    client: TelegramClient, peer: str, dialogs: list
) -> object:
    """Resolve a target peer. Numeric strings are matched against the user's
    dialogs (the ids printed by --list-chats); everything else (username,
    @username, t.me link, "me") goes through Telethon's normal resolution."""
    numeric = parse_numeric_id(peer)
    if numeric is not None:
        for dialog in dialogs:
            if dialog.id == numeric:
                return await client.get_input_entity(dialog.entity)
        raise ValueError(
            f"id {numeric} is not in your dialogs — run --list-chats to see valid ids"
        )
    return await client.get_input_entity(peer)


async def scrub_target(
    client: TelegramClient, target: Target, cfg: Config, dialogs: list
) -> dict[str, int]:
    """Scrub one configured target. Returns a stats dict."""
    cutoff = cutoff_for(target, cfg)
    log.info(
        "target %s (%s): retention=%d days, cutoff=%s",
        target.peer,
        target.kind,
        target.retention_days or cfg.retention_default_days,
        cutoff.date().isoformat(),
    )
    try:
        peer = await resolve_peer(client, str(target.peer), dialogs)
    except (ValueError, TypeError) as exc:
        log.error("cannot resolve target %r: %s", target.peer, exc)
        return {"scanned": 0, "deleted": 0, "skipped": 0, "error": 1}

    stats = {"scanned": 0, "deleted": 0, "skipped": 0, "error": 0}

    if target.kind == "private_chat":
        ids = await _message_ids_older_than(client, peer, cutoff)
        stats["scanned"] = len(ids)
        d, s = await _delete_batches(client, peer, ids, not cfg.dry_run)
        stats["deleted"], stats["skipped"] = d, s
        log.info(
            "target %s (%s) done: scanned=%d, %s=%d, skipped=%d",
            target.peer,
            target.kind,
            stats["scanned"],
            "would delete" if cfg.dry_run else "deleted",
            stats["deleted"],
            stats["skipped"],
        )
        return stats

    # forum_group: purge all topics, keep the topics themselves.
    try:
        topics = await client(
            functions.messages.GetForumTopicsRequest(
                peer=peer, offset_date=0, offset_id=0, offset_topic=0, limit=100
            )
        )
    except Exception as exc:  # noqa: BLE001 - surface anything to stats/log
        log.error("cannot list topics for %r: %s", target.peer, exc)
        stats["error"] += 1
        return stats

    topic_ids: list[int] = [t.id for t in topics.topics if hasattr(t, "id")]
    for topic_id in topic_ids:
        ids = await _message_ids_older_than(client, peer, cutoff, topic_id=topic_id)
        stats["scanned"] += len(ids)
        d, s = await _delete_batches(client, peer, ids, not cfg.dry_run)
        stats["deleted"] += d
        stats["skipped"] += s
    log.info(
        "target %s (%s) done: scanned=%d, %s=%d, skipped=%d (across %d topics)",
        target.peer,
        target.kind,
        stats["scanned"],
        "would delete" if cfg.dry_run else "deleted",
        stats["deleted"],
        stats["skipped"],
        len(topic_ids),
    )
    return stats


async def run_scrub(cfg: Config) -> int:
    """Connect and scrub every target. Returns process exit code."""
    client = TelegramClient(str(cfg.session_path), cfg.api_id, cfg.api_hash)
    await client.start()
    try:
        total = {"scanned": 0, "deleted": 0, "skipped": 0, "error": 0}
        dialogs = await client.get_dialogs()
        for target in cfg.targets:
            stats = await scrub_target(client, target, cfg, dialogs)
            for key in total:
                total[key] += stats.get(key, 0)
        log.info(
            "summary: %d scanned | %d %s | %d skipped | %d errors",
            total["scanned"],
            total["deleted"],
            "would delete" if cfg.dry_run else "deleted",
            total["skipped"],
            total["error"],
        )
        return 1 if total["error"] else 0
    finally:
        await client.disconnect()


async def list_chats(cfg: Config) -> None:
    """Print all dialogs (id, name, type, topic count) so config targets can
    be picked safely — no deletion, read-only."""
    client = TelegramClient(str(cfg.session_path), cfg.api_id, cfg.api_hash)
    await client.start()
    try:
        me = await client.get_me()
        me_name = (me.first_name or "") + (f" {me.last_name}" if getattr(me, "last_name", None) else "")
        print(f"session account: {me_name.strip() or '?'} (id={me.id})")
        dialogs = await client.get_dialogs()
        for dialog in sorted(dialogs, key=lambda d: str(d.id)):
            entity = dialog.entity
            name = dialog.name or ""
            username = getattr(entity, "username", None)
            if isinstance(entity, types.Channel):
                if getattr(entity, "forum", False):
                    kind = "forum_group"
                elif getattr(entity, "megagroup", False):
                    kind = "group"
                else:
                    kind = "channel"
            elif isinstance(entity, types.Chat):
                kind = "group"
            elif isinstance(entity, types.User):
                kind = "private_chat"
            else:
                kind = "?"
            extra = ""
            if kind == "forum_group":
                try:
                    res = await client(
                        functions.messages.GetForumTopicsRequest(
                            peer=entity, offset_date=0, offset_id=0, offset_topic=0, limit=1
                        )
                    )
                    count = getattr(res, "count", len(res.topics))
                    extra = f" ({count} topics)"
                except Exception as exc:  # noqa: BLE001 - display-only helper
                    extra = f" (topics: {type(exc).__name__})"
            handle = f" @{username}" if username else ""
            archived = " [archived]" if getattr(dialog, "archived", False) else ""
            peer_id = dialog.id  # pasteable form: -100… for groups, plain id for users
            if kind == "private_chat" and getattr(entity, "is_self", False):
                hint = "config: chat: me"
            elif kind == "private_chat":
                hint = f"config: chat: {peer_id}"
            elif kind == "forum_group":
                hint = f"config: group: {peer_id}"
            elif kind == "group" or kind == "channel":
                hint = "not a target (only private_chat / forum_group supported)"
            else:
                hint = f"config: id: {peer_id}"
            print(
                f"{peer_id}{archived}  {name}{handle}  [{kind}{extra}]  {hint}"
            )
    finally:
        await client.disconnect()


def require_session_exists(cfg: Config) -> None:
    """Fail fast (for unattended runs) when the session file is missing."""
    if not cfg.session_path.is_file():
        raise ConfigError(
            f"session file not found: {cfg.session_path}. "
            "Run once with --login to create it."
        )
