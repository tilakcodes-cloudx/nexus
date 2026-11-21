#!/usr/bin/env bash
# Usage: pilot/deploy.sh frontend "<string that must exist in the new build>"
#        pilot/deploy.sh backend  "<string that must exist in the new code>"
# Builds, pushes, pins the pushed digest on the cluster and in the manifest,
# waits for the rollout, then proves the new code is running by content.
set -euo pipefail
which_one="${1:?frontend|backend}"; marker="${2:?marker string to find in the running pod}"
root="$HOME/nexus"; img="ghcr.io/tilakcodes-cloudx/nexus-$which_one"
case "$which_one" in
  frontend) cd "$root/nexus-frontend"
            build=(sudo docker build --build-arg NEXT_PUBLIC_API_BASE=https://api.ssmrvnexus.in --build-arg NEXT_PUBLIC_BASE_DOMAIN=ssmrvnexus.in -t "$img:latest" .)
            check=(sudo k3s kubectl exec -n nexus deploy/frontend -- sh -c "grep -rlF -- '$marker' .next/static | head -1") ;;
  backend)  cd "$root/backend"
            build=(sudo docker build -t "$img:latest" .)
            check=(sudo k3s kubectl exec -n nexus deploy/backend -- sh -c "grep -rlF -- '$marker' /app --include=*.py | head -1") ;;
  *) echo "usage: $0 frontend|backend <marker>"; exit 2 ;;
esac
"${build[@]}" >/dev/null
sudo docker push "$img:latest" | tee /tmp/push-$which_one.txt | tail -1
digest=$(grep -o 'sha256:[a-f0-9]\{64\}' /tmp/push-$which_one.txt | tail -1)
[ -n "$digest" ] || { echo "FAILED: no digest in push output"; exit 1; }
echo "pinning $img@$digest"
sudo k3s kubectl set image "deploy/$which_one" -n nexus "$which_one=$img@$digest"
sudo k3s kubectl rollout status "deploy/$which_one" -n nexus --timeout=240s
# keep the manifest in step with the cluster
sed -i "s|image: $img[:@][^ ]*|image: $img@$digest|" "$root/pilot/$which_one-deployment.yaml"
grep -n "image:" "$root/pilot/$which_one-deployment.yaml"
found=$("${check[@]}" 2>/dev/null || true)
if [ -n "$found" ]; then echo "VERIFIED by content: $found"; else echo "FAILED: marker not found in the running pod"; exit 1; fi
