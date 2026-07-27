#!/bin/bash
# Cleanly stop NEXUS backend + frontend (leaves k3s/postgres/redis running)
echo "Stopping NEXUS app servers..."
tmux kill-session -t backend 2>/dev/null
tmux kill-session -t frontend 2>/dev/null
pkill -f "uvicorn nexus_core" 2>/dev/null
pkill -f "next dev" 2>/dev/null
sudo fuser -k 8000/tcp 2>/dev/null
sudo fuser -k 3000/tcp 2>/dev/null
echo "Stopped. (k3s, postgres, redis left running.)"
