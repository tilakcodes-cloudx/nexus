#!/usr/bin/env bash
# Erases a NEXUS install that THIS installer made, so the installer can be tested again from clean.
# It refuses on any machine without the installer's marker (the pilot has none).
set -u
[ "$(id -u)" = 0 ] || { echo "run as root"; exit 1; }
[ -d /var/lib/nexus-install ] || { echo "REFUSED: this machine has no installer marker (/var/lib/nexus-install). Nothing was changed."; exit 1; }
[ "${1:-}" = "--i-understand-this-erases-everything" ] || { echo "usage: reset.sh --i-understand-this-erases-everything"; exit 2; }
echo "This will DELETE k3s, every NEXUS site and database on $(hostname)."
read -r -p "Type this machine's host name to continue: " a
[ "$a" = "$(hostname)" ] || { echo "host name did not match; nothing changed"; exit 1; }
systemctl disable --now nexus-backup.timer 2>/dev/null; rm -f /etc/systemd/system/nexus-backup.service /etc/systemd/system/nexus-backup.timer
cloudflared service uninstall 2>/dev/null
[ -x /usr/local/bin/k3s-uninstall.sh ] && /usr/local/bin/k3s-uninstall.sh
docker images --format '{{.Repository}}:{{.Tag}}' 2>/dev/null | grep -E '^nexus-(backend|frontend):' | xargs -r docker rmi -f
rm -rf /var/lib/nexus-install /root/nexus-install-secrets.env
systemctl daemon-reload
echo "Reset done. Backups in /var/backups/nexus (if any) were left in place."
