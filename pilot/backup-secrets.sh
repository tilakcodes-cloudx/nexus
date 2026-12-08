#!/usr/bin/env bash
# Run BY HAND after any change to the platform secrets. Writes a passphrase-encrypted copy of them.
# Keep that file OFF this server (password manager, USB stick). It is needed to restore after a disk loss:
# without nexus-secrets the restored database cannot be unlocked by the platform.
# Usage: pilot/backup-secrets.sh [output-file]
set -euo pipefail
command -v gpg >/dev/null || { echo "gpg is not installed (sudo apt install gnupg)"; exit 1; }
out="${1:-$HOME/nexus-secrets-$(date +%Y%m%d).yaml.gpg}"
K="kubectl"; kubectl get ns >/dev/null 2>&1 || K="sudo k3s kubectl"
tmp=$(mktemp); chmod 600 "$tmp"; trap 'rm -f "$tmp"' EXIT
for s in nexus-secrets ghcr-secret ghcr-pull; do $K get secret -n nexus "$s" -o yaml >> "$tmp"; echo '---' >> "$tmp"; done
[ "$(grep -c '^kind: Secret' "$tmp")" = "3" ] || { echo "FAILED: expected 3 secrets"; exit 1; }
gpg --symmetric --cipher-algo AES256 --output "$out" "$tmp"
echo "Encrypted copy written: $out  (store it off this server; the passphrase is not saved anywhere)"
