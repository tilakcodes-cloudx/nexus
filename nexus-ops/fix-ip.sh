#!/bin/bash
# ============================================================
#  NEXUS — fix-ip.sh
#  Detects this server's current IP and rewrites every place
#  the old IP was hardcoded. Run this after joining ANY new
#  network (college wifi, phone hotspot, etc).
#
#  Usage:  ./fix-ip.sh              (auto-detect IP)
#          ./fix-ip.sh 10.42.0.5    (force a specific IP)
# ============================================================
set -u

BACKEND_DIR="$HOME/nexus/backend"
FRONTEND_DIR="$HOME/nexus/nexus-frontend"
ATTACK_SCRIPT="$HOME/nexus/security/simulate_attack.sh"

green(){ echo -e "\033[32m$1\033[0m"; }
red(){   echo -e "\033[31m$1\033[0m"; }
yellow(){ echo -e "\033[33m$1\033[0m"; }
hr(){ echo "------------------------------------------------------------"; }

# ---- 1. Determine the new IP ----
if [ $# -ge 1 ]; then
  NEW_IP="$1"
else
  # primary route IP = the address this machine uses to reach the network
  NEW_IP=$(ip route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src") print $(i+1); exit}')
  [ -z "$NEW_IP" ] && NEW_IP=$(hostname -I | awk '{print $1}')
fi

if [ -z "$NEW_IP" ]; then
  red "Could not detect an IP. Are you connected to a network?"
  echo "Run:  ip a    then re-run:  ./fix-ip.sh <your-ip>"
  exit 1
fi

hr; echo "  NEXUS — IP RECONFIGURATION"; hr
green "  Detected server IP:  $NEW_IP"
echo

# ---- 2. Frontend env ----
yellow "[1/5] Frontend API base (.env.local)..."
echo "NEXT_PUBLIC_API_BASE=http://${NEW_IP}:8000" > "$FRONTEND_DIR/.env.local"
green "  set NEXT_PUBLIC_API_BASE=http://${NEW_IP}:8000"

# ---- 3. Django ALLOWED_HOSTS ----
yellow "[2/5] Django ALLOWED_HOSTS..."
SETTINGS="$BACKEND_DIR/nexus_core/settings.py"
if [ -f "$SETTINGS" ]; then
  cp "$SETTINGS" "$SETTINGS.bak"
  python3 - "$SETTINGS" "$NEW_IP" << 'PY'
import re, sys
path, ip = sys.argv[1], sys.argv[2]
s = open(path).read()
# Replace the whole ALLOWED_HOSTS line with a permissive-but-explicit list
new = "ALLOWED_HOSTS = ['nexus.local', '.nexus.local', '%s', 'localhost', '127.0.0.1', '*']" % ip
s2 = re.sub(r"^ALLOWED_HOSTS\s*=\s*\[.*?\]", new, s, count=1, flags=re.M|re.S)
if s2 == s:
    print("  WARNING: ALLOWED_HOSTS line not found — check settings.py manually")
else:
    open(path, 'w').write(s2)
    print("  ALLOWED_HOSTS updated (includes '*' so any IP works)")
PY
else
  red "  settings.py not found at $SETTINGS"
fi

# ---- 4. Attack script target ----
yellow "[3/5] Attack script target IP..."
if [ -f "$ATTACK_SCRIPT" ]; then
  sed -i "s/^TARGET_IP=.*/TARGET_IP=\"${NEW_IP}\"/" "$ATTACK_SCRIPT"
  green "  simulate_attack.sh now targets ${NEW_IP}"
else
  yellow "  attack script not found (skipping)"
fi

# ---- 5. django-tenants Domain records ----
yellow "[4/5] Registering IP as a public-schema domain..."
cd "$BACKEND_DIR" || exit 1
if [ -d venv ]; then source venv/bin/activate; fi
python3 manage.py shell -c "
from tenants.models import Tenant
try:
    from tenants.models import Domain
except Exception:
    from django_tenants.models import DomainMixin as Domain
try:
    pub = Tenant.objects.get(schema_name='public')
    for host in ['${NEW_IP}', 'localhost', '127.0.0.1', 'nexus.local']:
        obj, created = Domain.objects.get_or_create(domain=host, tenant=pub, defaults={'is_primary': False})
        print(('  + added ' if created else '  = exists ') + host)
except Exception as e:
    print('  WARNING: could not register domains:', e)
" 2>/dev/null || yellow "  (domain registration skipped — check manually if tenants page fails)"

# ---- 6. Firewall ----
yellow "[5/5] Firewall ports..."
for p in 8000 3000 2222 6443; do sudo ufw allow ${p}/tcp >/dev/null 2>&1; done
green "  ports 8000/3000/2222/6443 open"

hr
green "DONE — server is now reachable at:"
echo "  Dashboard : http://${NEW_IP}:3000"
echo "  API       : http://${NEW_IP}:8000"
echo
yellow "NEXT STEPS:"
echo "  1. Restart NEXUS:        cd ~/nexus/nexus-ops && ./start-nexus.sh"
echo "  2. On your iPhone (iSH), update attack.sh to target ${NEW_IP}:"
echo "       echo 'for i in 1 2 3 4 5; do nc -w1 ${NEW_IP} 2222; sleep 1; done; echo sent' > attack.sh"
echo "  3. On the presentation laptop, open:  http://${NEW_IP}:3000"
hr
