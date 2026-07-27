#!/usr/bin/env python3
"""
NEXUS SOC Honeypot — fake SSH-like service on port 2222.
Every connection attempt is logged as a failed login, for fail2ban to catch.
Never actually authenticates anyone — pure bait, safe by design.
"""
import socket
import logging
from datetime import datetime

logging.basicConfig(
    filename='/var/log/nexus-honeypot.log',
    level=logging.INFO,
    format='%(asctime)s %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)

HOST = '0.0.0.0'
PORT = 2222

def run_honeypot():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    server.listen(5)
    print(f"[NEXUS Honeypot] Listening on {HOST}:{PORT}")

    while True:
        conn, addr = server.accept()
        ip = addr[0]
        logging.info(f"Failed password for invalid user admin from {ip} port {addr[1]} ssh2")
        print(f"[NEXUS Honeypot] Connection attempt from {ip}")
        conn.close()

if __name__ == '__main__':
    run_honeypot()
