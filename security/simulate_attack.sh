#!/bin/bash
# NEXUS SOC Demo — simulates brute-force attempts against the honeypot
# Safe: hits port 2222 (fake service), never touches real SSH (port 22)

TARGET_IP="192.168.31.100"
TARGET_PORT=2222
ATTEMPTS=5

echo "[NEXUS Attack Sim] Starting simulated brute-force against $TARGET_IP:$TARGET_PORT"
for i in $(seq 1 $ATTEMPTS); do
    echo "[Attempt $i/$ATTEMPTS] Connecting..."
    timeout 1 bash -c "echo > /dev/tcp/$TARGET_IP/$TARGET_PORT" 2>/dev/null
    sleep 0.5
done
echo "[NEXUS Attack Sim] Simulation complete. Check fail2ban status."
