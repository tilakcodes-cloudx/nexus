# Rollout evidence — 2026-08-05, `testing` and `tilak`

Raw capture behind the ~5.6–7.1s outage window recorded in CLAUDE.md and
`SSMRV-WORKLOAD-HANDOFF.md`. Kept because the mechanism claim rests on
`tilak-endpoints.txt`, and a claim whose evidence lives in a wiped scratchpad is
an assertion.

| file | what |
|---|---|
| `tilak-endpoints.txt` | **the decisive artefact.** `kubectl get endpoints -w`, timestamped, across tilak's roll |
| `tilak-probe.txt` | 3076 samples — 2840 HEAD @ ~5.6Hz + 236 GET @ ~0.5Hz |
| `tilak-pods.txt` | `kubectl get pods -w`, timestamped, same window |
| `testing-probe.txt` | 1087 samples, GET-only @ ~5.6Hz, the earlier roll |
| `probe-tilak.sh` / `probe-testing.sh` | the probes that produced the above |

## What `tilak-endpoints.txt` proves

    13:53:44  10.42.0.196:80, 10.42.0.211:80          baseline, both old pods
    13:57:38  ... , 10.42.0.221:80                    NEW pod added — AT :80
    13:57:49  10.42.0.221:80, 10.42.0.222:80          BOTH new pods, still :80
    13:57:50  10.42.0.221:8080, 10.42.0.222:8080      Service patched

`.221` and `.222` are the hardened pods. They listen on **8080 only**, and the
endpoint list carries them at **:80** — because the endpoints controller renders
every Ready pod at the *Service's* `targetPort`, and one Service has one
`targetPort` while the selector matches both ReplicaSets. Every such entry is a
dead port. This is the mechanism observed directly rather than inferred.

## Two probe-design notes worth carrying forward

**Quote the outage DURATION, not the failure rate.** tilak reads 0.71%
(22/3076) against testing's 2.48% (27/1087), which looks like a 3.5x
improvement and is not one — tilak's probe simply ran ~3x longer and diluted
the rate. The windows are ~5.6s and ~7.1s. Rate is a function of how long you
watched.

**tilak's probe is HEAD + sampled GET, and that is deliberate.** tilak's body is
565,179 bytes; a 6Hz GET pulls ~3.2 MB/s, enough to move a HPA sitting at
2%/50% and perturb the rollout being measured. HEAD sees 502/000 on the same
path at zero bytes; a 0.5Hz GET proves the body still serves, which HEAD cannot.
`testing` was GET-only because its body is 74 bytes.

## The gap this capture did NOT close

Failures do not track the endpoint list one-for-one. From 13:57:38.4–44.2 the
set was one good pod plus one dead port (expect ~50% failure, observed ~0%);
from 13:57:44.25 it went to ~100% while a good old pod was still listed. Note
the 13:57:43.98 event with byte-identical `ENDPOINTS` content — something
changed that this view does not render, most plausibly `.196` being marked
terminating in the EndpointSlice, which Traefik would honour by dropping it.
**Hypothesis, not a finding.** Confirming it needs
`kubectl get endpointslices -n tenant-<t> -w -o yaml`, which is the next
missing artefact.
