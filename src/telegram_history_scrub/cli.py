"""Command-line entry point for telegram-history-scrub."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from telethon import TelegramClient

from telegram_history_scrub.config import Config, ConfigError
from telegram_history_scrub.scrub import list_chats, require_session_exists, run_scrub

log = logging.getLogger("telegram-history-scrub")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="telegram-history-scrub",
        description=(
            "Scrub Telegram server-side history (both sides) for OpenClaw chats, "
            "rolling retention only."
        ),
    )
    parser.add_argument(
        "--config",
        default="config.yaml",
        help="YAML config file (default: config.yaml)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="actually delete messages (default is a dry run)",
    )
    parser.add_argument(
        "--login",
        action="store_true",
        help="one-time interactive login to create the session file, then exit",
    )
    parser.add_argument(
        "--list-chats",
        action="store_true",
        help="list dialogs (id, name, type, topic count) to pick config targets, then exit",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="debug logging"
    )
    return parser


async def login_only(cfg: Config) -> None:
    """Create the session file via one-time interactive login."""
    client = TelegramClient(str(cfg.session_path), cfg.api_id, cfg.api_hash)
    log.info(
        "Interactive login: a code will be sent via Telegram; credentials are "
        "stored in %s (treat as a secret).",
        cfg.session_path,
    )
    await client.start()
    me = await client.get_me()
    log.info("Logged in as %s (id=%s)", me.username or me.first_name, me.id)
    await client.disconnect()


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    bootstrap = args.login or args.list_chats
    try:
        cfg = Config.load(args.config, require_targets=not bootstrap)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc

    if args.login:
        asyncio.run(login_only(cfg))
        return

    try:
        require_session_exists(cfg)
    except ConfigError as exc:
        print(f"{exc}", file=sys.stderr)
        print("Run with --login once to create the session.", file=sys.stderr)
        raise SystemExit(2) from exc

    if args.list_chats:
        print("Listing dialogs (read-only)...")
        asyncio.run(list_chats(cfg))
        return

    # Config is the default; --apply is a one-way override that forces a live run.
    if args.apply:
        cfg.dry_run = False
    if cfg.dry_run:
        print("DRY RUN: nothing will be deleted. Use --apply to scrub for real.")
    code = asyncio.run(run_scrub(cfg))
    raise SystemExit(code)


if __name__ == "__main__":
    main()
