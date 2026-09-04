# NEXUS SSMRV Pilot — captured manifests

These are the live manifests of the SSMRV pilot cluster (control-plane `orca1`,
worker `orca`, namespace `nexus`), captured into version control on 2026-09-04 so the
pilot is reproducible. Before this, the pilot existed ONLY in the live cluster.

Captured from `kubectl get deploy,svc -n nexus -o yaml`, cleaned of server-generated
fields (status, resourceVersion, uid, creationTimestamp, generation, managedFields,
last-applied-configuration, cluster-assigned Service IPs).

## Contents
- backend-deployment.yaml   — Django/gunicorn, ghcr.io/tilakcodes-cloudx/nexus-backend:latest, :8000
- frontend-deployment.yaml  — Next.js, ghcr.io/tilakcodes-cloudx/nexus-frontend:latest, :3000
- postgres-deployment.yaml  — postgres:16, :5432
- backend-service.yaml / frontend-service.yaml / postgres-service.yaml — ClusterIP

## KNOWN OPEN ITEMS — these manifests capture the pilot AS-IS, including its problems

1. **Placeholder secrets (Phase 0 Task 1).** backend `DJANGO_SECRET_KEY` and
   `DATABASE_URL`, and postgres `POSTGRES_PASSWORD`, are insecure placeholders. They are
   captured verbatim on purpose (this is the real current state), and must be replaced
   with real values sourced from a Kubernetes Secret before the pilot goes live. The
   backend `DATABASE_URL` password and the postgres `POSTGRES_PASSWORD` are the SAME
   credential and must change together.

2. **Postgres on emptyDir (Phase 0 Task 2).** `pgdata` is an `emptyDir` — data is lost
   on pod restart/reschedule/reboot. Replace with a PersistentVolumeClaim.

3. **No ingress / no NetworkPolicy / no ResourceQuota.** The pilot has none of the
   isolation objects the orcab platform has. Not captured here because they don't exist
   yet. To be added later; do not claim isolation on the pilot until it is probe-verified.

## Not committed
`pilot-raw.yaml` (the uncleaned dump) is a staging artifact and should not be committed.
