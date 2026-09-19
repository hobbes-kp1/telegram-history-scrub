# deploy/ — systemd units for telegram-history-scrub

Run the scrub **daily** as an unprivileged `tgscrub` user, with API secrets
encrypted at rest via `systemd-creds` (`LoadCredentialEncrypted`).

## Components

| File | Purpose |
|------|---------|
| `run-all.sh` | Runs the scrub for every `/etc/telegram-history-scrub/*.yaml` in one batch. Reads `TG_API_ID`/`TG_API_HASH` from `$CREDENTIALS_DIRECTORY` when run by systemd (falls back to env for manual runs). |
| `telegram-history-scrub.service` | One-shot service: `User=tgscrub`, loads the two encrypted credentials, runs `run-all.sh`. |
| `telegram-history-scrub.timer` | Daily at 02:30 Europe/Paris (+ up to 10 min random offset), persistent. |

## Prerequisites (see repo README "Installation & setup")

- Code cloned to `/opt/telegram-history-scrub`, owned by `tgscrub`.
- `tgscrub` system user exists (no login shell, no home).
- `uv` installed system-wide; `uv sync` done as `tgscrub` with `UV_CACHE_DIR=/var/cache/uv`.
- One-time `--login` per user → `/var/lib/telegram-history-scrub/sessions/<user>.session`.
- Per-user config at `/etc/telegram-history-scrub/<user>.yaml` (`root:tgscrub`, 640).

## Install

```bash
# 1. encrypt the API secrets (systemd-creds, key bound to the host)
sudo mkdir -p /etc/telegram-history-scrub/creds && sudo chmod 700 /etc/telegram-history-scrub/creds
printf '%s' '<TG_API_ID>'   | sudo systemd-creds encrypt --name=TG_API_ID   - /etc/telegram-history-scrub/creds/TG_API_ID.cred
printf '%s' '<TG_API_HASH>' | sudo systemd-creds encrypt --name=TG_API_HASH - /etc/telegram-history-scrub/creds/TG_API_HASH.cred

# 2. install units
sudo cp deploy/telegram-history-scrub.service /etc/systemd/system/
sudo cp deploy/telegram-history-scrub.timer   /etc/systemd/system/
sudo systemctl daemon-reload

# 3. run once immediately to validate (watch the log)
sudo systemctl start telegram-history-scrub.service
journalctl -u telegram-history-scrub.service -n 50 --no-pager

# 4. enable the daily timer
sudo systemctl enable --now telegram-history-scrub.timer
systemctl list-timers telegram-history-scrub.timer
```

## Test / inspect

```bash
sudo systemctl start telegram-history-scrub.service    # one run now
journalctl -u telegram-history-scrub.service --since today   # results
systemctl status telegram-history-scrub.timer
```

## Troubleshooting

- **`TG_API_ID is not set`** → credentials not loaded: confirm the `.cred` files
  exist and `systemd-creds list` resolves them; re-run `daemon-reload`.
- **`Permission denied` on config/session** → check ownership:
  configs 640 `root:tgscrub`, `/var/lib/telegram-history-scrub/sessions` 700 `tgscrub`.
- **uv cache errors** → `Environment=UV_CACHE_DIR=/var/cache/uv` is already set in the unit.
- **Rotate a secret** → re-encrypt the corresponding `.cred` file (step 1) — the
  service picks it up on next start; no unit change needed.
- **Running the same session from two places** → don't run `--login` manually while
  the timer is active; one session file, one process at a time.
