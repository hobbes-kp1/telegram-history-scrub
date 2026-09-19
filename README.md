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

## Installation & setup (Enterprise Linux host)

**Recommended layout** (host, outside the container and outside any OneDrive-synced tree):

```
/opt/telegram-history-scrub/        # the code (clone here, uv sync, read-only after)
/etc/telegram-history-scrub/        # configs/<user>.yaml (per-user targets/retention)
/var/lib/telegram-history-scrub/    # sessions/<user>.session + runtime state (chmod 700)
```

**1. Install uv** (system-wide so the service user can use it):

```bash
sudo apt install uv          # option A: packaged on Ubuntu 24.04+ / newer Debian
# or option B: official release binary straight into /usr/local/bin
sudo curl -LsS https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-unknown-linux-gnu.tar.gz \
  | sudo tar -xzf - -C /usr/local/bin --strip-components=1
```

**2. Clone + service user + permissions** (as root):

```bash
sudo git clone https://github.com/hobbes-kp1/telegram-history-scrub.git /opt/telegram-history-scrub

sudo useradd --system --no-create-home --shell /usr/sbin/nologin tgscrub

sudo chown -R tgscrub:tgscrub /opt/telegram-history-scrub

sudo install -d -o tgscrub -g tgscrub -m 700 /var/lib/telegram-history-scrub/sessions
sudo install -d -o root    -g tgscrub -m 750 /etc/telegram-history-scrub
```

- `/opt/telegram-history-scrub` → `tgscrub:tgscrub`, 755/644
- `/etc/telegram-history-scrub` → `root:tgscrub`, **750** (admin writes configs, service reads)
- `/var/lib/telegram-history-scrub/sessions` → `tgscrub:tgscrub`, **700** (sessions = credentials)

**3. Sync the environment** (as the service user — note the cache dir, see below):

```bash
sudo -u tgscrub env UV_CACHE_DIR=/var/cache/uv bash -c 'cd /opt/telegram-history-scrub && uv sync'
```

> **uv cache gotcha:** `tgscrub` has no home (`useradd --no-create-home`), so uv's
> default cache path `~/.cache/uv` doesn't exist and fails with `Permission denied`.
> Always set `UV_CACHE_DIR=/var/cache/uv` (create it once: `sudo install -d -o tgscrub -g tgscrub -m 700 /var/cache/uv`). The systemd unit sets it too.

**4. One-time login per user** (interactive — the code goes to that user's Telegram):

```bash
sudo -u tgscrub env \
  TG_API_ID=<id> TG_API_HASH=<hash> \
  UV_CACHE_DIR=/var/cache/uv \
  TG_SESSION_PATH=/var/lib/telegram-history-scrub/sessions/<user>.session \
  /opt/telegram-history-scrub/.venv/bin/telegram-history-scrub --login
```

**5. Pick targets** (read-only):

```bash
sudo -u tgscrub env \
  TG_API_ID=<id> TG_API_HASH=<hash> \
  UV_CACHE_DIR=/var/cache/uv \
  TG_SESSION_PATH=/var/lib/telegram-history-scrub/sessions/<user>.session \
  /opt/telegram-history-scrub/.venv/bin/telegram-history-scrub --list-chats
```

**6. Write the config** `/etc/telegram-history-scrub/<user>.yaml` using the ids printed
by `--list-chats` (use the `-100…` forum ids, not the legacy `-5…` duplicates), then:

```bash
# dry-run first (default — nothing deleted)
sudo -u tgscrub env UV_CACHE_DIR=/var/cache/uv \
  /opt/telegram-history-scrub/.venv/bin/telegram-history-scrub \
  --config /etc/telegram-history-scrub/<user>.yaml

# live purge only after validating the dry-run
sudo -u tgscrub env UV_CACHE_DIR=/var/cache/uv \
  /opt/telegram-history-scrub/.venv/bin/telegram-history-scrub \
  --config /etc/telegram-history-scrub/<user>.yaml --apply
```

**7. Schedule it** — daily **systemd service + timer** running as `tgscrub`,
`WorkingDirectory=/opt/telegram-history-scrub`, credentials via
`LoadCredentialEncrypted`, looping over `/etc/telegram-history-scrub/*.yaml`.
See `deploy/` for the units once provisioned.

## Notes / limits

- Scrub is a **secondary control**; it only removes visible server history. Do not send
  sensitive data to the channel in the first place.
- Residual backups/metadata on Telegram's infrastructure cannot be scrubbed by any script.
