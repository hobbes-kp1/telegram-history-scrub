"""telegram-history-scrub — daily, unattended purge of Telegram server-side history.

Rolling retention everywhere: only messages older than ``now - N days`` are
deleted, with ``revoke=True`` so both sides are removed server-side.
"""

from __future__ import annotations

from telegram_history_scrub.cli import main

__all__ = ["main"]
__version__ = "0.1.0"
