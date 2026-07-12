#!/bin/bash
IP=$(hostname -I | awk '{print $1}')
echo "Current server IP: $IP"
echo "address=/nexus.local/$IP" | sudo tee /etc/dnsmasq.d/nexus.conf
sudo systemctl restart dnsmasq
echo ""
echo "Set this as your laptop's manual DNS server: $IP"
echo "Or add to laptop /etc/hosts if DNS override isn't available: $IP  test.nexus.local acme.nexus.local"
