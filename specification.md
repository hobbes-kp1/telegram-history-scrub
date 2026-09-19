# telegram-history-scrub — Specification

**Status:** draft (v0.1) · **Date:** 2026-09-19 · **Related:** `telegram-history-scrubbing.md` + `telegram-history-scrub-spec.md` in the datastore (`/datastore/gestion-openclaw-kp1/telegram/`)

## Purpose

Daily, unattended purge of Telegram server-side chat history for OpenClaw-related chats, using the **user-level MTProto API (Telethon)** — the only mechanism that can remove **both sides** of a conversation with `revoke=True`. This implements the decisions recorded in the datastore spec documents.

## Behaviour (locked decisions)

- **Rolling retention everywhere**: delete only messages older than `now - N days`; default `N = 7`.
- **Private chats**: retention purge only — the chat itself is **never** removed from the client.
- **Forum groups**: purge **all topics** inside configured groups; topics themselves are kept.
- Only **date-windowed** purges are used in production. `full_revoke` / `purge_all` modes exist in the config model but are unused by default.
- **Dry-run is the default**: report what would be deleted without deleting.
- Delete with `revoke=True` (both sides, server-side), in batches, honoring `FloodWaitError`.
- Credentials (API_ID, API_HASH, session) come from the environment/secret store — never from the repo or command line.

## Inputs

- **Config file** (YAML, path via `--config` / env `SCRUB_CONFIG`):
  - `retention_default_days` (default 7)
  - `targets`: list of `{type: private_chat|forum_group, id|username, retention_days?}`
  - `dry_run` (default true)
- **Environment / secrets**:
  - `TG_API_ID`, `TG_API_HASH` (my.telegram.org credentials)
  - session file path (Telethon `.session` blob) — created once via one-time interactive login, then stored as a secret

## Outputs

- Log lines per target/topic: messages scanned / deleted / skipped / errors, flood waits.
- Exit code 0 on success (or no-op), non-zero on unrecoverable error (for cron/systemd alerting).
- In dry-run: same report, nothing deleted.

## Usage

```bash
uv run python -m telegram_history_scrub --config config.yaml            # dry-run (default)
uv run python -m telegram_history_scrub --config config.yaml --apply    # live purge
```

Session bootstrap (one-time, interactive):

```bash
uv run python -m telegram_history_scrub --login --config config.yaml    # phone + code
```

## Operational notes

- Idempotent: deleting already-deleted messages is a harmless no-op.
- Runs daily via **systemd service + timer**; secrets via `LoadCredentialEncrypted`.
- Scrub is a secondary control; primary control remains "don't send sensitive data to the channel" (residual backups on Telegram's side are not scrubbable).
