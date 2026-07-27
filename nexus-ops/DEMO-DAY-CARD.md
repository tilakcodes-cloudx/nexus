# NEXUS — Demo Day Field Card

**The one risk: the IP changes when you join a new network. Everything else is solved.**

---

## Tonight (do this before you sleep)

**1. Put the ops kit on the server:**
```bash
scp ~/Downloads/nexus-ops.zip orcab@192.168.31.100:~/nexus/
```
```bash
cd ~/nexus && mkdir -p nexus-ops && unzip -o nexus-ops.zip -d nexus-ops && chmod +x nexus-ops/*.sh
```

**2. REHEARSE THE HOTSPOT SWITCH** — this is the important one:
- Turn on your iPhone hotspot.
- Connect the **server laptop** to it.
- Connect the **presentation laptop** to it.
- On the server, run:
```bash
cd ~/nexus/nexus-ops && ./fix-ip.sh
```
- Note the IP it prints. **Write it on your hand.**
- Restart: `./start-nexus.sh` — all smoke tests should be green.
- Open `http://<that-ip>:3000` on the presentation laptop.
- Run the phone attack. Confirm the ban animation fires.

**If that works tonight, tomorrow works.** Same hotspot = almost certainly the same IP.

**3. Pre-pull the surge image** (so the first surge isn't slow):
```bash
kubectl run tmp --image=busybox:1.36 --restart=Never -n tenant-stark -- true
kubectl delete pod tmp -n tenant-stark --ignore-not-found
```

**4. Charge everything.** Server laptop, presentation laptop, iPhone. Bring chargers.

---

## Tomorrow — the 3-minute setup

**USE YOUR OWN HOTSPOT. Do not use the college wifi.**

Why: college networks often block device-to-device traffic (client isolation), which would kill the phone attack *and* the presentation laptop reaching the server. Your hotspot is a network you control. This single choice removes most of the risk.

1. **iPhone hotspot ON.**
2. **Server laptop** → connect to hotspot.
3. **Presentation laptop** → connect to hotspot.
4. On the server:
```bash
cd ~/nexus/nexus-ops
./fix-ip.sh
./start-nexus.sh
```
5. Wait for the smoke test. **All green = you're live.**
6. Open `http://<ip>:3000` on the presentation laptop.
7. Update the iPhone attack script with the new IP (fix-ip.sh prints the exact command).

---

## If something's red

| Symptom | Fix |
|---|---|
| Dashboard shows "demo mode" | Backend down or wrong IP. Re-run `./fix-ip.sh` then `./start-nexus.sh` |
| Any smoke test red | Read which one. Postgres down? `cd ~/nexus/infra/compose && docker compose up -d postgres redis` |
| Phone can't reach server | Both on the **same hotspot**? Test: `nc -zv -w2 <ip> 2222` in iSH |
| Attack doesn't ban | Already banned from a prior run → `./reset-demo.sh` |
| Frontend on 3001 not 3000 | Old process alive → `./stop-nexus.sh` then `./start-nexus.sh` |
| Everything's weird | `./stop-nexus.sh && ./start-nexus.sh` — 30 seconds, clean |

---

## The absolute fallback

If the network fails completely: **demo directly on the server laptop.** Plug it into the projector, open `http://localhost:3000`. Everything works — provisioning, orbs, surge, self-heal, containers, nodes. The only thing you lose is the phone attack (you can still run `bash ~/nexus/security/simulate_attack.sh` and explain that fail2ban ignores localhost, which is itself a good answer).

**Never let the network stop the demo.**

---

## Demo order (7 minutes)

1. **Intro** — "Everything runs on this laptop, in this room. Not AWS."
2. **Tenants** — deploy one named after a professor → `kubectl get pods -n tenant-<name>` to prove it.
3. **Infrastructure** — Assign pods (orbs burst in) → Surge (traffic line climbs, HPA adds pods in 30-60s) → tap an orb (red shatter → heals back).
4. **Containers** — `docker ps` in the read-only shell. "Don't trust the UI, ask the server."
5. **Security** — phone attack → real ban → shield slam with your real IP.
6. **Nodes** — cordon/uncordon. Explain single-node honestly.
7. **Orca** — ask it a question, let it speak.

---

## Say these

- **Point at "SIMULATED" before they find it.** "That one line is synthetic — it's labelled. Everything else is real."
- **Pod hierarchy:** a **pod wraps containers**, not the reverse. Kubernetes schedules pods.
- **Self-healing:** "The controller compares desired vs actual and schedules a replacement. Kubernetes doesn't repair a pod — it replaces it."
- **Scaling:** "The HPA watches CPU and scales *before* saturation. It's proactive, not error-driven."
- **Cordon vs drain:** "Cordon = no new pods land here. Drain = also evict existing ones. That's how you patch a node with zero downtime."
- **Single node:** "Pod failure self-heals. Node failure doesn't — that's a deliberate scope choice, not an oversight."
- **Biggest challenge:** "A plain `kubectl scale` gets reverted by the HPA in 30 seconds. I had to stop fighting the controller and raise its minReplicas floor. Kubernetes is declarative — you change desired state, you don't issue commands."

**Your opening line:** *"Everything you'll see is real infrastructure. Where something's simulated, it says so on screen. Ask me to prove anything."*

Then let them ask. The proof is the pitch.
