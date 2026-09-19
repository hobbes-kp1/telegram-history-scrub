# DEPLOYMENT — telegram-history-scrub on SVKP1-2026

**Status:** LIVE (2026-09-19) — daily timer active, service validated end-to-end.
**Repo:** https://github.com/hobbes-kp1/telegram-history-scrub

## Host layout

| Path | Owner:Group | Mode | Purpose |
|------|-------------|------|---------|
| `/opt/telegram-history-scrub` | `tgscrub:tgscrub` | 755/644 | Code (clone + `uv sync`), owned by the service user so it can `git pull` itself |
| `/etc/telegram-history-scrub/` | `root:tgscrub` | 750 | Per-user configs (`<user>.yaml`) — admin writes, service reads |
| `/var/lib/telegram-history-scrub/sessions/` | `tgscrub:tgscrub` | 700 | Telethon session files (credentials — nobody else can read) |
| `/var/cache/uv` | `tgscrub:tgscrub` | 700 | uv cache (service user has no `$HOME`) |
| `/etc/telegram-history-scrub/creds/` | `root:root` | 700 | Encrypted systemd credentials |

## Service account

- **User:** `tgscrub` — `useradd --system --no-create-home --shell /usr/sbin/nologin tgscrub`
- Runs everything; also owns `/opt/telegram-history-scrub` so updates are `sudo -u tgscrub git pull`.

## Secrets (systemd-creds, host-bound encryption)

```bash
printf '%s' '<TG_API_ID>'   | sudo systemd-creds encrypt --name=TG_API_ID   - /etc/telegram-history-scrub/creds/TG_API_ID.cred
printf '%s' '<TG_API_HASH>' | sudo systemd-creds encrypt --name=TG_API_HASH - /etc/telegram-history-scrub/creds/TG_API_HASH.cred
```

- Unit loads them via `LoadCredentialEncrypted`; `run-all.sh` reads them from `$CREDENTIALS_DIRECTORY`.
- Rotate: re-encrypt the `.cred` file, no unit change needed.

## Scheduling

- **Unit:** `/etc/systemd/system/telegram-history-scrub.service` (one-shot, `User=tgscrub`, hardened)
- **Timer:** `/etc/systemd/system/telegram-history-scrub.timer`
  - `OnCalendar=*-*-* 02:30:00 Europe/Paris`, `RandomizedDelaySec=600`, `Persistent=true`
- Runner: `deploy/run-all.sh` — executes scrub once per `/etc/telegram-history-scrub/*.yaml`.
- New users = new `--login` + new `<user>.yaml`; **no unit/timer changes**.

## Current users

| User | Config | Session |
|------|--------|---------|
| janwyl | `/etc/telegram-history-scrub/janwyl.yaml` | `/var/lib/telegram-history-scrub/sessions/janwyl.session` (currently `dry_run: true`) |

## Verify / operate

```bash
systemctl list-timers telegram-history-scrub.timer
sudo systemctl status telegram-history-scrub.service
sudo journalctl -u telegram-history-scrub.service --since today
sudo systemctl start telegram-history-scrub.service   # manual run
```

## Safety rules (from the design docs)

- `dry_run: true` lives in the config; go live per-run with `--apply`, never by editing the file.
- Never point a real scrub at the group `-1003994038716` ("Jon and Hobbes KP1") — it's this chat.
- Scrub is a **secondary control**; the primary control is: don't send sensitive data to the channel.
- Residual backups/metadata on Telegram's side are not scrubbable (vendor's word only).
