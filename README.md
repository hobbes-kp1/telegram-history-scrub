# telegram-history-scrub

Daily, unattended purge of Telegram server-side chat history for OpenClaw-related chats,
using the **user-level MTProto API (Telethon)** — the only mechanism that removes **both
sides** of a conversation with `revoke=True`.

Implements the decisions in the datastore specs:
[`telegram-history-scrubbing.md`](../../../datastore/gestion-openclaw-kp1/telegram/telegram-history-scrubbing.md)
and
[`telegram-history-scrub-spec.md`](../../../datastore/gestion-openclaw-kp1/telegram/telegram-history-scrub-spec.md).

## Behaviour

- **Rolling retention everywhere**: delete only messages older than `now - N days` (default 7).
- **Private chats**: retention purge only — the chat is never removed from the client.
- **Forum groups**: purge **all topics** inside configured groups; the topics themselves are kept.
- **Dry-run is the default**; pass `--apply` to actually delete.
- Deletes with `revoke=True` (both sides, server-side), in batches, honoring Telegram flood waits.
- Idempotent: re-running is a harmless no-op.

## Setup

```bash
uv sync
export TG_API_ID=<id> TG_API_HASH=<hash>   # from my.telegram.org

# 1) one-time interactive login — NO config file needed yet
uv run telegram-history-scrub --login
#    (session -> ./telegram-history-scrub.session, or $TG_SESSION_PATH)

# 2) list dialogs (id, name, type, topic count) to pick targets — read-only
uv run telegram-history-scrub --list-chats

# 3) write configs/jon.yaml using the ids from step 2, then:
# dry-run
uv run telegram-history-scrub --config configs/jon.yaml
# live purge
uv run telegram-history-scrub --config configs/jon.yaml --apply
```

> `--login` and `--list-chats` only need the env credentials — the config file
> is required exclusively by the scrub itself (it must declare targets).

## Multi-user

One install, **per-user config + per-user session + one interactive login per user**:

- `configs/<user>.yaml` — that user's targets, retention, and `session_path: sessions/<user>.session`
- each user generates their own API ID/hash (my.telegram.org) and runs `--login` once
- the scheduler loops over `configs/*.yaml`:

```bash
for cfg in configs/*.yaml; do
  telegram-history-scrub --config "$cfg"
done
```

## Credentials

- `TG_API_ID` / `TG_API_HASH` — from my.telegram.org (env or systemd `LoadCredentialEncrypted`).
- Telethon session file — created by `--login`; treat it as a credential; never commit it.
- Config & session paths must never be in the repo (see `.gitignore`).

## Deployment

Daily **systemd service + timer**; secrets via `LoadCredentialEncrypted`. See
`deploy/` for units once provisioned.

## Notes / limits

- Scrub is a **secondary control**; it only removes visible server history. Do not send
  sensitive data to the channel in the first place.
- Residual backups/metadata on Telegram's infrastructure cannot be scrubbed by any script.
