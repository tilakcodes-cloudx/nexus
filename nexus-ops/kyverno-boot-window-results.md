# Kyverno boot-window measurements — results ledger

**Current state: n = 0. NO MEASUREMENT HAS BEEN TAKEN.**

This file exists so the methodology is fixed *before* any number arrives.
Deciding what counts as acceptable after seeing the data is how a convenient
first result becomes "the number".

Produced by `nexus-ops/measure-kyverno-boot-window.sh`. Feeds
`B1-CONTAINER-CONTRACT.md` §5.2 — but only once n reaches 3.

---

## What is being measured

Kyverno deregisters its resource webhook on graceful shutdown and recreates it
on start (B1 §5.2). Between the API server accepting writes and the webhook
returning, a pod created in a tenant namespace is admitted unchecked.

    t0       API server begins accepting writes   (k3s journal, that boot)
    t1       the resource webhook exists          (its creationTimestamp)
    window   t1 - t0
    exposed  tenant pods CREATED inside [t0, t1)

`exposed` is the number that matters. `window` is the opportunity; `exposed` is
whether anything took it.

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

| # | boot (UTC) | t0 api-ready | t1 webhook | window | exposed pods | notes |
|---|---|---|---|---|---|---|
| — | — | — | — | — | — | no measurement yet |

**Why n = 0 as of 2026-08-19 19:58 UTC:** Kyverno was installed at 14:59:59,
about three hours into the boot that began at 11:59:40, and that boot is still
running. The preceding boot ended 2026-08-17, two days before Kyverno existed.
There have been **zero Kyverno-era reboots**, so the gap has never had an
opportunity to occur. The script returns exit 2 (NOT A BOOT MEASUREMENT) and
reports nothing, which is correct.

Running the queued checks today would pass — the webhook has been registered
continuously for hours — and would measure the wrong thing: "passes 4h into a
boot" says nothing about "how long after boot did it re-register".

---

## How to add a result

After a reboot, on that boot:

    ./nexus-ops/measure-kyverno-boot-window.sh

* **exit 0** — paste the RESULT block into the table above, increment n.
* **exit 2** — not a valid boot measurement; record nothing.
* **exit 3** — the webhook is absent *right now*. Enforcement is off. Record it
  as its own line and treat it as a finding, not a sample.
* **exit 1** — an endpoint could not be established. UNKNOWN, not zero.

At n = 3, write the range and max into B1 §5.2 and replace its "not measured
yet" paragraph. Not before.
