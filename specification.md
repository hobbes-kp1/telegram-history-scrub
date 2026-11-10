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
- **Service/structural messages are never targeted**: forum topic header/root messages (`message.action` set, or `message.id == topic_id`) are excluded — Telegram refuses to delete them, so counting them would inflate every run by one phony message per topic.
- **Numeric ids are resolved against the user's dialogs**, not passed blindly to Telethon (bare numeric strings are not resolvable as entities) — use the ids printed by `--list-chats`.
- Delete with `revoke=True` (both sides, server-side), in batches, honoring `FloodWaitError`.
- Credentials (API_ID, API_HASH, session) come from the environment/secret store — never from the repo or command line.

## Inputs

- **Config file** (YAML, path via `--config` / env `SCRUB_CONFIG`):
  - `retention_default_days` (default 7)
  - `targets`: list of `{type: private_chat|forum_group, id|username, retention_days?}`
  - `dry_run` (default true) — the config default; `--apply` forces a live run regardless, without touching the config
- **Environment / secrets**:
  - `TG_API_ID`, `TG_API_HASH` (my.telegram.org credentials)
  - session file path (Telethon `.session` blob) — created once via one-time interactive login, then stored as a secret

## Outputs

- **Per-target summary line** at INFO: `target <id> (<kind>) done: scanned=…, would delete|deleted=…, skipped=… (across N topics)` — so each configured target reports its own numbers.
- Per-batch deletion detail at DEBUG (the per-100-message lines are hidden at INFO to keep output readable).
- Flood-wait warnings and errors at WARN/ERROR.
- Overall `summary:` line (all targets combined).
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

`--list-chats` prints, per dialog: the pasteable id, `archived` flag when set, name, type (`private_chat` / `forum_group` / `group` / `channel`), topic count for forum groups, and a `config:` hint (or **"not a target"** for types the scrub doesn't handle — including legacy `-5…` ids of groups migrated to `-100…` forums). It also prints the session account at the top. Use the printed ids in the config instead of guessing URLs (private groups have no resolvable link, only a numeric id).

## Operational notes

- Idempotent: deleting already-deleted messages is a harmless no-op.
- Runs daily via **systemd service + timer**; secrets via `LoadCredentialEncrypted`.
- Scrub is a secondary control; primary control remains "don't send sensitive data to the channel" (residual backups on Telegram's side are not scrubbable).
