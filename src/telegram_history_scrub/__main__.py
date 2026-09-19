"""Entry point for ``python -m telegram_history_scrub``.

Makes ``uv run python -m telegram_history_scrub`` and the systemd runner's
``python -m telegram_history_scrub`` invocation work identically to the
installed ``telegram-history-scrub`` console script.
"""

from __future__ import annotations

from telegram_history_scrub.cli import main

if __name__ == "__main__":
    main()
