# NEXUS · ORCA 2.0 — Frontend

The full cinematic story app: hero → tenants → infrastructure → containers → security → nodes → Orca AI.
Built with Next.js 14 (App Router). Three.js is loaded from CDN (no npm install needed for it).

## Run

```bash
cd nexus-frontend
npm install
npm run dev
```

Open http://localhost:3000

## Connect to your real backend

The Tenants page and Security page talk to your Django backend. Point them at your server:

Create `.env.local` in this folder:

```
NEXT_PUBLIC_API_BASE=http://192.168.31.100:8000
```

- **Tenants page** → `GET /api/tenants/` (list) and `POST /api/tenants/` (create).
  If the backend is unreachable it falls back to demo mode automatically (banner shows which mode).
- **Security page** → subscribes to `ws://<server>:8000/ws/threat-feed/` and shows real fail2ban ban events live.
  The "Simulate Attack" button also works standalone for rehearsal.

### Backend fields the frontend sends when creating a tenant
```
{ name, admin_email, theme_color, subdomain, site_html }
```
`site_html` is the per-tenant custom website (your super-admin feature). Store it on the Tenant model
and serve it from each tenant's pod via a ConfigMap-mounted index.html.

## Routes
| Path | Page |
|------|------|
| `/` | Cinematic hero + "Build your company" scroll |
| `/tenants` | Create tenant + registry (WIRED to backend) |
| `/infrastructure` | Live telemetry, surge, self-heal |
| `/containers` | docker ps + interactive shell |
| `/security` | Attack sim + threat feed (WIRED to WebSocket) |
| `/nodes` | Phone + PC one cluster, migration |
| `/orca` | AI narrator (speaks, female voice picker) |

## Notes
- Orca's answers live in the `KB` array in `app/orca/page.jsx` — edit/add freely.
- Orca voice: pick a female voice from the dropdown on your demo machine (Chrome's
  "Google UK English Female" or macOS "Samantha" are smooth). Rate/pitch are tuned for a warm tone.
- The lightning ring is `components/LightningRing.jsx`, shared by every page.
- Deploy sequence phases in `app/tenants/page.jsx` mirror your real provisioning pipeline.
