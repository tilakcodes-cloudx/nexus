# Kyverno boot-window measurements — results ledger

**Current state: n = 0. NO MEASUREMENT HAS BEEN TAKEN.**

This file exists so the methodology is fixed *before* any number arrives.
Deciding what counts as acceptable after seeing the data is how a convenient
first result becomes "the number".

Produced by `nexus-ops/measure-kyverno-boot-window.sh`. Feeds
`B1-CONTAINER-CONTRACT.md` §5.2 — but only once n reaches 3.

---

## What is being measured

Around a Kyverno restart there is a period in which the resource webhook is not
evaluating pods (B1 §5.2). The question is how long that lasts after a boot, and
whether anything can get through it.

    t0       API server begins accepting writes   (k3s journal, that boot)
    attempts apply kyverno-violation-control.yaml every second, timestamped
    t1       the FIRST attempt Kyverno actually rejects
    window   t1 - t0, bracketed below by the last attempt that was not enforced
    exposed  tenant pods CREATED inside [t0, t1)

`exposed` is the number that matters. `window` is the opportunity; `exposed` is
whether anything took it.

**Each attempt is classified five ways, and the middle three are the point:**
ENFORCED / **UNCHECKED** (admitted — the exposure, observed rather than assumed)
/ **FAIL_CLOSED** (webhook registered but unreachable: nothing admitted, nothing
evaluated either) / **BLOCKED_OTHER** (the namespace ResourceQuota rejects this
pod too — "it was rejected" is not "Kyverno is enforcing") / API_DOWN.

---

## Methodology failure, 2026-08-19 — recorded because n stayed 0

**The first Kyverno-era reboot happened (20:03:59 UTC) and produced no
measurement. The method was wrong.**

v1 of the script computed `window = webhook.metadata.creationTimestamp −
api_ready`. Kyverno does not delete and recreate the
ValidatingWebhookConfiguration around a restart — it **patches** the existing
object, so `creationTimestamp` is frozen at first install and never moves.
Measured on that boot, with Kyverno installed at 15:19 on the *previous* boot:

| field | value |
|---|---|
| `creationTimestamp` | `2026-08-19T15:19:11Z` — unchanged by the reboot |
| `generation` | 4 — so the object *has* been rewritten |
| `managedFields[].time` | `2026-08-19T20:06:57Z` — when, on this boot |

On every boot after the first, that subtraction yields a negative number. The
script would have exited 1 (UNKNOWN) rather than printing a false figure, so
nothing wrong was ever recorded — **but that is the arithmetic protecting us,
not the design.** It could not have produced a correct number either.

**This is a methodology failure, not a data point. n remains 0.** The boot of
2026-08-19 20:03:59 is logged below as a missed opportunity so the count of
Kyverno-era reboots and the count of measurements do not silently diverge.

`managedFields[].time` is **not** the fix and must not be substituted in. It is
the time of the last write to the object, not the time enforcement resumed; any
later reconcile moves it. It is quoted above as corroboration only.

**Replaced by a direct behavioural probe** (above): ask the API server whether
the contract is being applied, repeatedly, and time the answer changing. Nothing
is inferred from an object's opinion of its own age.

**It must be started at boot.** Enforcement was back ~33s after api-ready on the
20:03:59 boot. A human power-keying the laptop on and opening a terminal is
minutes late, and the script now refuses that case (`STARTED TOO LATE`, exit 2 —
observed at +1074s on 2026-08-19) instead of reporting a useless upper bound.
Install `nexus-ops/nexus-kyverno-boot-window.service`; that needs sudo and is
the outstanding human step.

**A side finding that changes what we expect to see, and is NOT yet settled.**
B1 §5.2 recorded that a graceful shutdown *deletes* the webhook config —
measured by `kubectl scale --replicas=0`, and correct for that. It did **not**
happen on the real reboot: the object survived intact. A surviving config with
`failurePolicy: Fail` would fail *closed* during the gap rather than admit
unchecked, which is a materially smaller exposure. The probe distinguishes
FAIL_CLOSED from UNCHECKED explicitly for exactly this reason. **Do not write
either version up as the answer before n ≥ 3.**

---

## Methodology, fixed 2026-08-19 before any data existed

**Minimum n = 3; n = 5 preferred.** Three is the smallest sample that shows a
range rather than a point. It matches the precedent already in this project:
the 2026-08-05 isolation series used three consecutive boots including one
deliberate reboot, and CLAUDE.md is explicit that one good boot "is what the
failure looks like half the time".

**Report the RANGE and the MAX, never the mean.** For a security gap the worst
observed window is the operative figure. A mean understates exposure, and
averaging three samples from a variable system manufactures precision that is
not there.

**Outlier rule.** If one result differs from the others by more than ~2x, it is
reported as a spread and the contending workload at that boot is investigated —
not averaged away. This node's startup genuinely varies: `journalctl
--list-boots` shows boot -2 lasting 22 minutes against boot -1 at ~12 hours,
CLAUDE.md records 4 boots in a single day, and three boot records carry stale
RTC timestamps that make ordering misleading.

**n = 1 is recorded as "provisional, n=1", never as the figure.**

**Prefer natural reboots to staged ones.** A deliberate reboot on an idle
machine measures the best case. The question is what happens when something else
is contending at startup, which is exactly what an ordinary power-key reboot
produces.

**Exit 3 is not an outlier to average.** The webhook absent well into a boot
means enforcement did not come back at all. That is actionable from a single
occurrence and must not be folded into a distribution.

---

## Results

| # | boot (UTC) | t0 api-ready | window | gap behaviour | exposed pods | notes |
|---|---|---|---|---|---|---|
| — | — | — | — | — | — | no measurement yet |

### Kyverno-era reboots, and what came of each

| boot (UTC) | measured? | why |
|---|---|---|
| 2026-08-19 20:03:59 | **no** | methodology failure — v1 measured `creationTimestamp`, which is frozen at install. Probe not running at boot. See above. |

**Why n = 0 as of 2026-08-19 20:30 UTC:** one Kyverno-era reboot has now
happened and it was not captured. The rewritten probe has never run at boot —
it has only been driven synthetically (77 checks) and run once mid-boot, where
it correctly refused. **The next reboot is the first real opportunity, and only
if the systemd unit is installed before it.**

Two things that would each turn a future boot into another missed one:

* **The unit is not installed.** Until `sudo systemctl enable
  nexus-kyverno-boot-window.service` has been run, nothing starts the probe at
  boot and a by-hand run will refuse with exit 2.
* **Running it mid-boot and reading the refusal as a result.** Exit 2 is the
  script declining to measure. It is not a window of zero and not a sample.

---

## How to add a result

**Once**, with sudo, before any of this can work:

    sudo cp nexus-ops/nexus-kyverno-boot-window.service /etc/systemd/system/
    sudo systemctl daemon-reload
    sudo systemctl enable nexus-kyverno-boot-window.service

Then after each reboot, read what it captured:

    journalctl -u nexus-kyverno-boot-window.service -b --no-pager
    ls /home/orcab/kyverno-boot-window/          # per-run attempt transcripts

* **exit 0** — paste the RESULT block into the table above, increment n. Record
  the `gap behaviour` field (EXPOSED / CLOSED / UNOBSERVED) as well as the
  window; it is the half that decides whether B1 §5.2 is right.
* **exit 2** — not a valid boot measurement; record nothing in the Results
  table. Add a line to the reboots table so the missed boot is still counted.
* **exit 3** — enforcement never came back. Record it as its own line and treat
  it as a finding, not a sample.
* **exit 1** — an endpoint could not be established. UNKNOWN, not zero.

Running the script by hand still works and is worth doing to confirm the tooling
is alive, but past ~20s after api-ready it will refuse. That refusal is the
script working.
* **exit 1** — an endpoint could not be established. UNKNOWN, not zero.

At n = 3, write the range and max into B1 §5.2 and replace its "not measured
yet" paragraph. Not before.
