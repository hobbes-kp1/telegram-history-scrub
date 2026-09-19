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
uv run python -m telegram_history_scrub --config configs/jon.yaml       # dry-run (default)
uv run python -m telegram_history_scrub --config configs/jon.yaml --apply  # live purge
```

Session bootstrap (one-time, interactive) — **no config file needed**, env creds suffice:

```bash
export TG_API_ID=<id> TG_API_HASH=<hash>
uv run python -m telegram_history_scrub --login   # phone + code
#    (session -> ./telegram-history-scrub.session, or $TG_SESSION_PATH)
```

Pick targets (read-only, lists id/name/type/topic count for each dialog):

```bash
uv run python -m telegram_history_scrub --list-chats
```

Only the scrub itself requires a config file (it must declare targets).

## Multi-user operation (FR12)

One install serves every OpenClaw user; each user gets their own config, their own session, and one interactive login:

- **Per-user config** — `configs/<user>.yaml`, each declaring that user's targets (chats/groups), retention, and `session_path: sessions/<user>.session`.
- **Per-user credentials** — each user generates their own API ID + API hash (my.telegram.org) and runs `--login` **once**, creating their own session file. The session only works for that account, so it doubles as identity/consent.
- **Per-user runner** — the daily cron/systemd loop invokes the tool once per config:

```bash
for cfg in configs/*.yaml; do
  telegram-history-scrub --config "$cfg"
done
```

No structural code change needed: `--config` is already the per-user selector (no separate `--user` flag), and secrets travel as env / secret-store per run.

`--list-chats` prints every dialog with its numeric id, name, type (`private_chat` / `forum_group` / `group` / `channel`) and topic count for forum groups — use those ids in the config instead of guessing URLs (private groups have no resolvable link, only a numeric id).

## Operational notes

- Idempotent: deleting already-deleted messages is a harmless no-op.
- Runs daily via **systemd service + timer**; secrets via `LoadCredentialEncrypted`.
- Scrub is a secondary control; primary control remains "don't send sensitive data to the channel" (residual backups on Telegram's side are not scrubbable).
