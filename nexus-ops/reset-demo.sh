#!/bin/bash
# Reset demo state between run-throughs: unban attacker, uncordon node,
# reset tenant HPAs to min 2, remove surge jobs. Keeps stark + initech.
echo "Resetting demo state..."
# unban all honeypot IPs
for ip in $(sudo fail2ban-client status nexus-honeypot 2>/dev/null | grep 'Banned IP list' | sed 's/.*://'); do
  sudo fail2ban-client set nexus-honeypot unbanip "$ip" 2>/dev/null && echo "  unbanned $ip"
done
# uncordon every node
for n in $(kubectl get nodes -o name 2>/dev/null | sed 's|node/||'); do
  kubectl uncordon "$n" >/dev/null 2>&1 && echo "  uncordoned $n"
done
# reset tenant HPA floors to 2/10 and remove surge jobs
for ns in $(kubectl get ns -o name 2>/dev/null | grep '^namespace/tenant-' | sed 's|namespace/||'); do
  schema=${ns#tenant-}
  kubectl patch hpa ${schema}-hpa -n ${ns} --type merge -p '{"spec":{"minReplicas":2,"maxReplicas":10}}' >/dev/null 2>&1
  kubectl delete job surge-${schema} -n ${ns} --ignore-not-found >/dev/null 2>&1
done
echo "  tenant HPAs reset to min 2"
echo "Demo state reset. Ready for a fresh run-through."
