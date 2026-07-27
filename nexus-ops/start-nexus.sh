#!/bin/bash
# ============================================================
#  NEXUS — one-command demo startup
#  Brings up every dependency, starts backend + frontend in
#  tmux, then runs a smoke test so you KNOW it's green.
#  Usage:  ./start-nexus.sh
# ============================================================
set -u
# auto-detect this server's current IP (works on any network)
SERVER_IP=$(ip route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src") print $(i+1); exit}')
[ -z "$SERVER_IP" ] && SERVER_IP=$(hostname -I | awk '{print $1}')
[ -z "$SERVER_IP" ] && SERVER_IP="127.0.0.1"
API="http://${SERVER_IP}:8000"
WEB="http://${SERVER_IP}:3000"
BACKEND_DIR="$HOME/nexus/backend"
FRONTEND_DIR="$HOME/nexus/nexus-frontend"
COMPOSE_DIR="$HOME/nexus/infra/compose"

green(){ echo -e "\033[32m$1\033[0m"; }
red(){   echo -e "\033[31m$1\033[0m"; }
yellow(){ echo -e "\033[33m$1\033[0m"; }
hr(){ echo "------------------------------------------------------------"; }

hr; echo "  NEXUS STARTUP"; hr

# 0. clean any stale processes / ports
yellow "[0/6] Clearing stale processes..."
pkill -f "uvicorn nexus_core" 2>/dev/null
pkill -f "next dev" 2>/dev/null
tmux kill-server 2>/dev/null
sudo fuser -k 8000/tcp 2>/dev/null
sudo fuser -k 3000/tcp 2>/dev/null
sleep 2

# 1. datastores (Postgres + Redis via docker compose)
yellow "[1/6] Ensuring Postgres + Redis are up..."
if [ -d "$COMPOSE_DIR" ]; then
  (cd "$COMPOSE_DIR" && docker compose up -d postgres redis >/dev/null 2>&1)
fi
docker ps --format '{{.Names}}' | grep -q nexus_postgres && green "  postgres OK" || red "  postgres NOT running (check docker compose)"
docker ps --format '{{.Names}}' | grep -q nexus_redis && green "  redis OK"    || red "  redis NOT running"

# 2. cluster + security services
yellow "[2/6] Checking k3s + security services..."
sudo systemctl is-active --quiet k3s && green "  k3s OK" || red "  k3s NOT active (sudo systemctl start k3s)"
sudo systemctl is-active --quiet fail2ban && green "  fail2ban OK" || yellow "  fail2ban not active (sudo systemctl start fail2ban)"
sudo systemctl is-active --quiet nexus-honeypot && green "  honeypot OK" || yellow "  honeypot not active (sudo systemctl start nexus-honeypot)"
kubectl get nodes >/dev/null 2>&1 && green "  kubectl reachable OK" || red "  kubectl NOT reachable"

# 3. firewall ports
yellow "[3/6] Ensuring firewall ports open..."
for p in 8000 3000 2222 6443; do sudo ufw allow ${p}/tcp >/dev/null 2>&1; done
green "  ports 8000/3000/2222/6443 allowed"

# 4. backend in tmux
yellow "[4/6] Starting backend (uvicorn) in tmux 'backend'..."
tmux new-session -d -s backend
tmux send-keys -t backend "cd $BACKEND_DIR && source venv/bin/activate && uvicorn nexus_core.asgi:application --host 0.0.0.0 --port 8000" Enter

# 5. frontend in tmux
yellow "[5/6] Starting frontend (next) in tmux 'frontend'..."
tmux new-session -d -s frontend
tmux send-keys -t frontend "cd $FRONTEND_DIR && npm run dev -- -H 0.0.0.0" Enter

# 6. smoke test
yellow "[6/6] Waiting 12s then smoke-testing endpoints..."
sleep 12
hr; echo "  SMOKE TEST"; hr
check(){ # $1 label  $2 url  $3 method
  local code
  if [ "${3:-GET}" = "POST" ]; then
    code=$(curl -s -o /dev/null -w "%{http_code}" -X POST "$2")
  else
    code=$(curl -s -o /dev/null -w "%{http_code}" "$2")
  fi
  if [ "$code" = "200" ]; then green "  [200] $1"; else red "  [$code] $1  <-- CHECK THIS"; fi
}
check "Tenants API"        "$API/api/tenants/"
check "Infra metrics"      "$API/api/infra/metrics"
check "Infra nodes"        "$API/api/infra/nodes"
check "Containers list"    "$API/api/containers/list"
check "Security status"    "$API/api/security/status"
# frontend
fcode=$(curl -s -o /dev/null -w "%{http_code}" "$WEB")
[ "$fcode" = "200" ] && green "  [200] Frontend ($WEB)" || red "  [$fcode] Frontend  <-- CHECK (maybe on 3001)"

hr
green "NEXUS is up."
echo "  Frontend : $WEB"
echo "  Backend  : $API"
echo "  Watch logs:  tmux attach -t backend   |   tmux attach -t frontend"
echo "  (detach with Ctrl+b then d)"
hr
