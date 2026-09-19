#!/usr/bin/env bash
# Runs the Telegram history scrub once for every config in /etc/telegram-history-scrub/.
# Used by telegram-history-scrub.service; can also be run manually:
#   sudo -u tgscrub UV_CACHE_DIR=/var/cache/uv deploy/run-all.sh
set -euo pipefail

CONFIG_DIR="${TSCRUB_CONFIG_DIR:-/etc/telegram-history-scrub}"
VENV_BIN="/opt/telegram-history-scrub/.venv/bin"
export UV_CACHE_DIR="${UV_CACHE_DIR:-/var/cache/uv}"

# systemd LoadCredentialEncrypted injects decrypted values as files under
# $CREDENTIALS_DIRECTORY (unit only). Manual runs can skip this; provide
# TG_API_ID / TG_API_HASH in the environment instead.
if [[ -n "${CREDENTIALS_DIRECTORY:-}" ]]; then
    export TG_API_ID="${TG_API_ID:-$(cat "${CREDENTIALS_DIRECTORY}/TG_API_ID")}"
    export TG_API_HASH="${TG_API_HASH:-$(cat "${CREDENTIALS_DIRECTORY}/TG_API_HASH")}"
fi

if [[ -z "${TG_API_ID:-}" || -z "${TG_API_HASH:-}" ]]; then
    echo "ERROR: TG_API_ID / TG_API_HASH not set (and no systemd credentials available)" >&2
    exit 3
fi

failed=0
shopt -s nullglob
for cfg in "${CONFIG_DIR}"/*.yaml; do
    echo "==== $(basename "${cfg}") ===="
    "${VENV_BIN}/python" -m telegram_history_scrub --config "${cfg}" \
        || { echo "FAILED: ${cfg}" >&2; failed=1; }
done

exit "${failed}"
