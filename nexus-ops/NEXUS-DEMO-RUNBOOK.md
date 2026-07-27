# NEXUS · Demo-Day Runbook

**Principle:** every moment on screen is backed by real infrastructure. Nothing is faked. Speak to that.

---

## 0. The night before

- [ ] Charge both laptops + phone. Bring chargers.
- [ ] Confirm the demo network (iPhone hotspot **or** college WiFi). The **server laptop** and **presentation laptop** must be on the **same network**.
- [ ] On the server, run `./start-nexus.sh` and confirm all smoke-test lines are green.
- [ ] **Pre-pull the surge image once** (first surge is slow otherwise):
  `kubectl run tmp --image=busybox:1.36 --restart=Never -n tenant-stark -- true; kubectl delete pod tmp -n tenant-stark --ignore-not-found`
- [ ] Do ONE full dry run of every page. Then `./reset-demo.sh`.
- [ ] iPhone iSH ready: `nc` installed, `attack.sh` saved. Test `nc -zv -w2 192.168.31.100 2222`.

---

## 1. Bring it up (server laptop)

```
cd ~/nexus/nexus-ops
./start-nexus.sh
```
Wait for the SMOKE TEST block. **Every line must be [200] green.** If one is red, see Fallbacks.

Open on the presentation laptop: **http://192.168.31.100:3000**

Leave two terminals visible if you like (proof it's real):
- `tmux attach -t backend`  (shows live API hits)
- a spare shell for `kubectl get pods -A -w`

---

## 2. The story (page by page)

### Intro (/) — 20s
Let the cinematic intro play. "NEXUS is a self-hosted cloud platform. Everything you'll see runs on this hardware, in this room — not AWS." Scroll → "Build your company" → click **Create your first tenant**.

### 02 Tenants — the core wow (90s)
- Point at the green banner: "connected to the real backend."
- Fill: name (e.g. a professor's name), email, colour, logo, and a custom HTML site.
- Click **Deploy Tenant**. Narrate the real steps as they ticker.
- **Proof:** switch to the shell → `kubectl get pods -n tenant-<name>` → real pods Running.
- "That was a real Postgres schema, a real namespace, real pods — provisioned live."

### 03 Infrastructure — living cluster (90s)
- "These glowing orbs are real pods, streamed from kubectl every 3 seconds."
- **Assign:** pick a tenant, set 5, **Assign** → watch orbs burst in. "I just guaranteed that company 5 pods of capacity."
- **Surge:** pick the professor's tenant → **Surge**. "Real traffic is hitting their site now — watch the requests line climb and CPU rise." (Wait 30–60s; narrate. The HPA adds pods → orbs burst in.)
- **Self-heal:** tap a pod orb → red shatter → "I killed that pod." → it bursts back. "Kubernetes rebuilt it automatically. I didn't touch anything."

### 04 Containers — proof it's real (45s)
- "Don't trust the UI — let's ask the server directly."
- In the read-only shell: `docker ps`, then `kubectl get pods -A`. Real output.
- "Read-only for safety, but that's the live cluster answering."

### 05 Security — attack & defend (75s)
- Security page up, top-right shows **THREAT FEED LIVE**.
- Pick up iPhone → iSH → `./attack.sh`. "I'm brute-forcing the platform from this phone right now."
- Screen: tracers → attempts climb → **real fail2ban ban** → shield SLAMS → your phone's real IP stamped **BANNED**.
- "The firewall blocked my phone automatically. No human in the loop."

### 06 Nodes — honest architecture (45s)
- "This is the real cluster — one node here." (point at the node card + honesty note)
- Click **Cordon** → node goes amber/unschedulable. "In a multi-node setup, draining this migrates pods to another machine with zero downtime — same mechanism, one more box." Click **Uncordon** to restore.
- Point at the iPhone card outside the boundary: "That phone is the external attacker — not part of the cluster."

### Finale — Orca (30s)
- Go to **07 Orca**. Ask: "What is NEXUS?" / "How does self-healing work?"
- Orca answers out loud. "An AI layer that explains the platform it runs on."

---

## 3. Reset between run-throughs
```
cd ~/nexus/nexus-ops && ./reset-demo.sh
```
Unbans your phone, uncordons nodes, resets HPAs to 2. Fresh slate.

---

## 4. Fallbacks (when something wobbles)

**A page is blank / won't load**
- Reload. If still blank: `tmux attach -t frontend` — is it on 3001? Then use `:3001`. Or restart: `./stop-nexus.sh && ./start-nexus.sh`.

**Banner shows "demo mode" (backend not reached)**
- Backend down or port blocked. `tmux attach -t backend` to see the error. `sudo ufw allow 8000/tcp`. Restart backend.

**Surge doesn't add pods**
- It's real HPA — takes 30–60s. Keep narrating the rising traffic line. If truly stuck, use **Assign** instead (instant, still real) and say "I can also guarantee capacity manually."

**Attack doesn't ban**
- fail2ban ignores localhost — you MUST attack from the **phone** (different IP). Confirm phone is on the same network. Re-run `./attack.sh`. If already banned from a prior run, `./reset-demo.sh` first.

**Node cordon/drain stuck**
- Just `kubectl uncordon <node>` (or `./reset-demo.sh`). Prefer **Cordon/Uncordon** live; avoid **Drain** on the single node (pods go Pending).

**Everything's weird**
- `./stop-nexus.sh` then `./start-nexus.sh`. 30 seconds, clean slate.

---

## 5. Truth cards (if a judge probes)
- "Is the phone a node?" → "No — it's the external attacker. The cluster is the server; I won't claim otherwise."
- "Is the surge real?" → "Yes — a real load generator hits the service, real CPU, the real HorizontalPodAutoscaler scales it."
- "Is the terminal real?" → "Yes, read-only for safety — it runs real docker/kubectl on the server."
- "Show me it's not faked" → drop to the shell: `kubectl get pods -A`, `docker ps`, `sudo fail2ban-client status nexus-honeypot`.

You built something real. Let it speak.
