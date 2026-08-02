# Cloudflare R2 setup for NEXUS backups (tier 2, off-box)

**Status: NOT configured. Nothing has been created in Cloudflare.**
The backup script runs today and writes locally; the off-box step logs
`SKIPPED — R2 not configured` and says plainly that the backup exists only on
this disk. It does not fail, and it does not pretend to have shipped anything.

Everything below needs a **human in the Cloudflare dashboard** — none of it can
be done from this box, because the only Cloudflare credential present is the
root-owned *tunnel* credential (`/etc/cloudflared/063b0094-….json`), which is
scoped to the tunnel and is not an R2 key.

---

## What you have to create (5 minutes, dashboard)

1. **An R2 bucket.**
   Cloudflare dashboard → R2 → *Create bucket*.
   Name: `nexus-backups`. Location: automatic. No public access.

2. **An R2 API token.**
   R2 → *Manage R2 API Tokens* → *Create API token*.
   - Permission: **Object Read & Write**
   - Scope it to the `nexus-backups` bucket only (not "all buckets")
   - TTL: whatever you're comfortable with; forever is fine for a single-box backup
   You get three values, shown **once**:
   - `Access Key ID`
   - `Secret Access Key`
   - the S3 endpoint, of the form `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`

3. **Give them to rclone** (interactive, run it yourself so the secret never
   passes through a shell history or an agent transcript):

   ```
   ~/.local/bin/rclone config
   ```
   - `n` (new remote) → name: **`r2`**  ← the script expects exactly this name
   - Storage: `s3`
   - Provider: `Cloudflare`
   - `env_auth`: `false`
   - `access_key_id`: *(paste)*
   - `secret_access_key`: *(paste)*
   - `region`: `auto`
   - `endpoint`: `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`
   - leave the rest default, `q` to quit

4. **Lock the config file down** (it holds the secret in plaintext, same class
   of exposure as `backend/.env`):
   ```
   chmod 600 ~/.config/rclone/rclone.conf
   ```

5. **Verify before trusting it:**
   ```
   ~/.local/bin/rclone listremotes                 # expect: r2:
   ~/.local/bin/rclone lsd r2:                     # expect: nexus-backups
   ~/.local/bin/rclone touch r2:nexus-backups/_probe && \
     ~/.local/bin/rclone ls r2:nexus-backups/ && \
     ~/.local/bin/rclone delete r2:nexus-backups/_probe
   ```
   Once `listremotes` shows `r2:`, the backup script picks it up automatically
   on the next run — no edit needed. It then asserts that **3 files landed** in
   the remote and fails the run if fewer did, so a silent partial upload cannot
   report success.

---

## Retention on the R2 side

Local retention is 14 days, pruned by the script. Match it in R2 with a
lifecycle rule (dashboard → the bucket → Settings → Object lifecycle rules):

- Rule: **delete objects 14 days after creation**, prefix: *(empty — whole bucket)*

Do this in the dashboard rather than in the script. A script that deletes remote
objects is a script that can delete the wrong remote objects; the bucket's own
lifecycle rule cannot be misfired by a bug on this box.

---

## Cost — stated plainly

Cloudflare R2's free tier is **10 GB stored, 1 M Class-A + 10 M Class-B ops per
month, and zero egress fees**.

This workload:
- ~730 KB per daily backup (dump + env tarball + manifest)
- × 14 days retention = **~10 MB steady state**
- ~3 PUTs/day = ~90 Class-A ops/month

That is roughly **0.1% of the free-tier storage allowance**, so the expected
bill is **£0**. But be clear-eyed about what that means: it is a **Cloudflare
account with a payment method attached**, and free-tier terms are a business
decision that Cloudflare can change. If they ever do, at this data volume the
paid rate ($0.015/GB-month) works out to well under **£0.01/month** — but the
bill would be non-zero and would arrive on a card.

If you'd rather have no account and no card at all, the alternative remains a
USB disk plus an `rclone copy` to a local mount — free, but only as good as the
habit of plugging it in, and it fails silently when you don't.
