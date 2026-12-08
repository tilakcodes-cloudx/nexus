# NEXUS — Project Context for Claude Code

> **PILOT STATUS (SSMRV, 2026-11-22): READ README.md FIRST.** The pilot runs on `orca` and `orca1` behind app.ssmrvnexus.in, with no Terraform. Everything below that mentions `orcab`, `192.168.31.x`, Terraform-managed tenants, fail2ban or the honeypot describes the earlier box and is history, not current state.

## ⚠ CROSS-TENANT ISOLATION — RE-VERIFIED 2026-08-19 AT FIVE TENANTS. READ FIRST
**CURRENT STATE (2026-08-19): FIVE tenants are live — `tilak`, `pratap`, `dinesh`,
`paveen`, `vinay`. The single-tenant blackout is OVER, the probe is FIXED, and isolation
was measured today rather than inherited.**

| call | rc | code | verdict |
|---|---|---|---|
| control: dinesh -> OWN svc `10.43.19.246` | 0 | 200 | control OK |
| test: dinesh -> paveen `10.43.225.50` | **7** | 000 | **BLOCKED** |
| test: dinesh -> pratap `10.43.25.58` | **7** | 000 | **BLOCKED** |
| test: dinesh -> tilak `10.43.254.95` | **7** | 000 | **BLOCKED** |
| test: dinesh -> vinay `10.43.120.92` | **7** | 000 | **BLOCKED** |

**Read the limits before quoting this.** It is ONE direction (dinesh outward), on Service
IPs only, on ONE boot. It is weaker than the 2026-08-07 bidirectional run, which also
bypassed the Service layer with direct pod IPs. It is stronger in exactly one way: four
targets instead of one. **It does NOT re-establish the across-reboot property** — that was
the 2026-08-05 three-boot series and nothing since has repeated it. Enforcement could still
regress on the next boot; the difference is that the probe can now SEE it.

**The four new tenants arrived isolated with nobody editing anything.** All five namespaces
carry a NetworkPolicy AND a ResourceQuota, verified as objects. That is the Django
provisioner (commit 1cd1070) working unattended for the third through sixth time, after
`helpinghearts` and `aipets`. **This is now a well-evidenced property of the creation path,
not a hopeful one.**

**THE STRONGEST VERIFICATION EVER COLLECTED — 2026-08-07. Still the reference, because the
2026-08-19 run above did NOT supersede it on quality, only on breadth.** For about 8 hours a
second tenant (`aipets`, UI-created, since torn down) was live, and isolation was probed
BOTH DIRECTIONS with controls on each side, settled-pod method:

| call | rc | code | verdict |
|---|---|---|---|
| control: tilak -> OWN svc `10.43.254.95` | 0 | 200 | control OK |
| test: tilak -> aipets svc `10.43.86.203` | **7** | 000 | **BLOCKED** |
| test: tilak -> aipets **pod IP** `10.42.0.4:8080` and `:80` | **7** | 000 | **BLOCKED** |
| control: aipets -> OWN svc `10.43.86.203` | 0 | 200 | control OK |
| test: aipets -> tilak svc `10.43.254.95` | **7** | 000 | **BLOCKED** |

Both directions, Service IPs AND direct pod IPs, each side with a passing own-service
control. **That is the strongest isolation evidence this project has ever collected** — the
2026-08-05 series never tested the reverse direction and never bypassed the Service layer,
and the 2026-08-19 run did neither either. **The obvious next probe is therefore to repeat
THIS shape at five tenants: reverse direction, direct pod IPs, control on each side.**
Nothing blocks it now — there are four counterparties instead of zero.

**`nexus-ops/probe-isolation.sh` — FIXED 2026-08-19, commit 61f44c0. The description of the
bug below is HISTORY, kept because the failure shape is the reusable part.** It printed
`ISOLATION IS ENFORCED — 2/2 cross-tenant calls blocked (rc=7)` and exited 0. It was lying,
in three separate ways:
  - its tenant roster is **hardcoded to the old eight**, so it tested `ssmrv 10.43.8.103`
    and `demo2 10.43.65.54` — **both deleted namespaces whose Service IPs now route to
    nothing.**
  - those calls returned **`rc=28` (CURLE_OPERATION_TIMEDOUT)**, not `rc=7`. Its own detail
    lines said `rc=28` while its verdict line claimed `rc=7`. **The verdict quotes an exit
    code it did not observe.**
  - it never tested `aipets`, the one real target that existed while it ran.
**`rc=7` vs `rc=28` IS THE DISCRIMINATOR, and it is now measured rather than assumed:** a
live-but-denied destination gives **`rc=7`** (no route to host — the policy DROPs and the
kernel answers immediately), a **dead IP gives `rc=28`** (nothing answers, curl waits out
its timeout). Both print `code=000` under `-o /dev/null`, so **code alone cannot tell a
blocked tenant from a tenant that does not exist.** A probe that accepts `rc=28` as
"blocked" will report perfect isolation against an empty cluster forever. That is hard
rule #2 living inside the one script written to enforce hard rule #2.

**WHAT THE FIX DID (61f44c0), and what it bought:**
  - **the roster is DISCOVERED from the live cluster on every run.** This is the part that
    mattered most and it paid off immediately: the script found FIVE tenants on a node this
    file still described as single-tenant. A hardcoded roster would have gone on probing
    two dead IPs and never touched any of the four new tenants.
  - **three-way classification.** `rc=7` BLOCKED, `rc=0` + a real code REACHED, **everything
    else INCONCLUSIVE (exit 2)**. The old `else` bucket is gone — that `else` was the bug.
  - **fewer than two live tenants exits 2, never 0.** With no cross-tenant path in existence
    there is nothing to test and no result to report. Had this existed on 2026-08-07 the
    single-tenant window would have announced itself instead of printing green.
  - **a failing control exits 2 even when every target looks perfectly blocked**, because
    "denied" and "broken probe pod" are otherwise indistinguishable.
**Exit codes: 0 enforced / 2 inconclusive / 3 NOT enforced / 1 probe infrastructure failed.**

**IT IS TESTED, AND THE TEST WAS PROVEN ABLE TO FAIL — `nexus-ops/test-probe-classifier.sh`,
43 checks.** Unit-level classifier cases plus an end-to-end section that drives the REAL
script through a stub `kubectl` on PATH. That stub is what makes the `<2`-tenant guard
testable at all: the live cluster has five tenants, so the condition cannot be reached for
real. **Run against the pre-fix script it reports 12 failures** — the discipline from
test-security-posture.py, and the reason this fix is trusted rather than merely believed.
**One honest limit is recorded IN the test file**: two of its `exit 2` assertions also pass
against the old script for the wrong reason (the old hardcoded control IP is absent from
the stub map, so it exits 2 at the control check rather than at any guard). The assertions
that genuinely discriminate are the output-text ones and the exit-0/exit-3 ones. **Do not
read "exit 2" alone as proof of the guard — that is the same error as reading `code=000` as
proof of a denial.**

**THE 2026-08-05 EVIDENCE SERIES — still the reference for boot-to-boot behaviour, and it
was collected at EIGHT-TENANT SCALE.** One good boot is what the failure looks like half
the time, so the series is the proof:

| boot | started | probe | network fix active? | verdict |
|---|---|---|---|---|
| -3 | 02:39:59 | 03:31Z | **NO** — both managers live, `.131`+`.100`, 12 NodeIPs-changed | ENFORCED |
| -2 | 03:56:40 | 04:00Z | yes — networkd unmanaged, single `.100` | ENFORCED |
|  0 | 05:49:07 | 05:55Z + re-run 06:0xZ | yes | ENFORCED |

Boot -2 -> boot -1 was a deliberate reboot fired at 04:03Z, capture-gated. **That is the
first enforced-ACROSS-REBOOT pass, and it is what Phase 6's acceptance criterion asked
for.** Per-boot probe output is in `/home/orcab/isolation-probe-20260805/`.

**⚠ DO NOT WRITE UP THE NETWORK FIX AS THE CAUSE OF ENFORCEMENT RETURNING. The series
above REFUTES it, and the refutation is in row 1.** At 03:31Z on boot -3 isolation was
fully enforced (control 200, both cross-tenant calls rc=7) while the dual-manager fault was
completely live: `192.168.31.131` AND `192.168.31.100` both on `wlp2s0`, TWO default
routes, `Network File: /run/systemd/network/zzzz-dracut-default.network`, node InternalIP
`.131`, and `NodeIPs changed` fired **12 times** that boot. The staged fix file was not
created until 03:14 and did not take effect until the 03:56 boot. **Enforcement came back
BEFORE the fix was active.** So the WiFi dual-manager fight is not shown to be the
isolation-breaker — it is the thing that was fixed in the same window, which is not the
same claim. Same post-hoc trap the dual-stack hypothesis already fell into below.

**WHAT IS ACTUALLY ESTABLISHED, kept strictly separate:**
  - **ESTABLISHED:** the node-identity instability (dual IPv4, dual default route, the
    `.100`/`.131` boot-to-boot flip) had a proven cause and the fix WORKS and HOLDS across
    reboots. Reproduced on two boots: `Network File: n/a`, `State: routable (unmanaged)`,
    ONE IPv4 `192.168.31.100`, ONE default route `proto static`.
  - **ESTABLISHED:** isolation was enforced across three boots on 2026-08-05 at
    **eight-tenant scale**, again on 2026-08-07 **bidirectionally** against a real second
    tenant, and again on 2026-08-19 **one-directionally against four counterparties**. All
    three are point-in-time measurements on boots that are now in the past.
  - **NOT ESTABLISHED:** why it was inert on 2026-08-04, and therefore whether it can
    recur. Nothing has been shown to cause the orphaned-chain state.
  - **OBSERVABLE AGAIN, as of 2026-08-19 — this replaces the "NOT KNOWABLE TODAY" entry
    that stood here through the single-tenant window.** Four counterparties exist and the
    probe is fixed, so the one signal able to see this failure can be run at will. That is
    a restoration of VISIBILITY, not a guarantee: enforcement is still measured per-boot and
    still unmonitored between runs.
  - **STILL TRUE AND STILL THE POINT: a measurement is about the boot it ran on.** The
    2026-08-19 result is not inheritable by tomorrow's boot any more than 2026-08-07's was.
    The "yes, proven" column in the Isolation phase table records OBJECTS plus a
    point-in-time measurement — it has never been a statement about the current boot.
  - **THEREFORE — run `nexus-ops/probe-isolation.sh` after a boot before treating isolation
    as live.** It takes about a minute and it is now the only check that cannot be fooled by
    object correctness. **Nothing runs it automatically; that remains unbuilt.**

**THE WORKING-STATE iptables CAPTURE NOW EXISTS — this was the single most valuable missing
artefact and it is collected.** Taken 04:03:05Z on boot -2 while isolation was enforced.
The dispatch layer that was entirely absent on 2026-08-04 is PRESENT with live counters:

| check | 2026-08-04 (BROKEN) | 2026-08-05 04:03Z (WORKING) |
|---|---|---|
| `FORWARD -> KUBE-ROUTER-FORWARD` jump | exists, 2,974 pkts | exists, **[751:1757928]** |
| rules inside `KUBE-ROUTER-FORWARD` | **0** | **116** |
| `-j KUBE-NWPLCY` jumps | **0** | **87** |
| `KUBE-NWPLCY-*` chain decls | 10, all 0 pkts | 10, **traversed** |
| `KUBE-POD-FW-*` lines | **0** | **464** |

So the failure is precisely and only the middle dispatch layer, confirmed from both sides
rather than inferred from one. Files (NOT tmpfs, survives reboot):
`/home/orcab/isolation-probe-20260805/iptables-20260805T040305Z.txt`, the `.stripped.txt`
twin (strip `[pkts:bytes]` before diffing or the diff is pure noise), and `ipsets-*.txt`.
**If this recurs, diff a fresh broken capture against that stripped file** — that is the
comparison that was impossible until now.

**DO NOT DELETE THE 2026-08-04 DIAGNOSIS BELOW.** It is a correct description of the broken
state and is now the other half of a real diff. What changed is the CURRENT verdict, not
the analysis.

**WHAT WAS MEASURED ON 2026-08-04, WHILE BROKEN** — kept as the reference description of
the failure mode. Proven by the simplest possible test, not inferred: a throwaway namespace
carrying a textbook `podSelector: {} / policyTypes: [Ingress]` deny-all policy was reachable
from `tenant-tilak` on **HTTP 200**. That policy has no room to be misconfigured. All eight
tenants were likewise mutually reachable, on Service IPs AND on direct pod IPs.

**Root cause OF THE BROKEN STATE: the policy chains are fully formed and completely
ORPHANED.** From `sudo iptables-save -c` taken on 2026-08-04 while the failure was live.
**These are BROKEN-state numbers — re-measure before assuming they describe today:**

| check | value |
|---|---|
| `FORWARD -> KUBE-ROUTER-FORWARD` jump | exists, **2,974 pkts / 5.4 MB** — traffic arrives |
| rules inside `KUBE-ROUTER-FORWARD` | **0** — empty chain, packets fall straight through |
| `-j KUBE-NWPLCY` jumps anywhere in the ruleset | **0** |
| packet counters on all 10 `KUBE-NWPLCY-*` chains | **0** — never traversed |
| `KUBE-POD-FW-*` per-pod chains | **0** — the dispatch/DROP layer does not exist |

kube-router built the per-policy chains correctly (right pods, namespaces, ipsets) and
hooked `FORWARD`, but never built the middle layer that dispatches into them. So every
packet enters an empty chain, returns, and continues to `ACCEPT`. The
`mark 0x20000 -> ACCEPT` rule in FORWARD sits at **0 packets**, confirming nothing is ever
marked because no policy chain ever runs.

**Ruled out by evidence, do NOT re-derive:** policies missing or malformed (all 8 present,
specs correct); disabled by flag (real argv is exactly `/usr/local/bin/k3s server`,
`k3s.service.env` is **0 bytes**, no `config.yaml`); controller not running or crashed
(started 16:54:53, `v2.6.3-k3s1`, `NRestarts=0`, no panics, no error lines); `br_netfilter`
unloaded (loaded, all three `bridge-nf-call-*` sysctls `1`); namespace-label drift
(selectors resolve); Service-layer artefact (reproduces on direct pod IPs); recent kernel
change (`7.0.0-28` predates the working 2026-08-03 probes); empty ipsets (**32** live rules
reference `KUBE-SRC/DST-*`, and iptables validates `--match-set` at insert time, so the
sets necessarily exist).

**Asymmetry worth keeping:** `KUBE-ROUTER-INPUT` has **3** rules while
`KUBE-ROUTER-FORWARD` and `KUBE-ROUTER-OUTPUT` have **0**. kube-router is PARTIALLY
programmed, not wholly inert — this looks like a sync that completed for INPUT and silently
did not for the pod/forward path, rather than a controller that never ran.

**NOT DATED.** Nobody knows when this regressed. The 2026-08-03 probes recorded genuine
exit-7 denials with controls, so it worked then. If a k3s restart fixes it, then **it
recurs on boot** — and on a laptop that is power-keyed off daily (see the Known gotcha)
that means isolation is intermittently absent and nothing announces it. Treat "a restart
fixed it" as a symptom, not a resolution.

**WHY NOTHING CAUGHT THIS, and the lesson:** every existing signal was green.
`kubectl get netpol` lists 8. The drift detector compares Terraform to Kubernetes OBJECTS,
and the objects are all correct — **an unenforced NetworkPolicy is structurally invisible
to it.** The controller logged a clean start. Chain EXISTENCE was mistaken for enforcement,
which is the same failure as the PodMonitor note below and hard rule #2. **Only a
settled-pod probe detects this.** That probe should become periodic; nothing else can see it.

**OBJECT CHURN WILL NOT FIX THIS — PROVEN, not predicted (2026-08-04).** Do not waste a
maintenance window deleting and recreating the eight tenant NetworkPolicies. A throwaway
namespace + pod + deny-all policy (`npsync-test`, since torn down) was created as the
strongest possible resync trigger, and iptables was dumped while it was live:
  - a `KUBE-NWPLCY-*` chain for it **DID** appear, correctly formed — 1 rule, the NFLOG
    line, no ACCEPTs, which is right for a deny-all. Chain count 10 -> 11.
  - **every other policy chain's hash was REBUILT too** (`rahul` moved
    `2KUCGYCXWSTK2WHC` -> a new hash, etc). kube-router tore down and rebuilt the whole
    policy-chain set within 95s of the new object.
  - and STILL: **0** `KUBE-POD-FW-*` chains, **0** rules in `KUBE-ROUTER-FORWARD`, **0**
    `-j KUBE-NWPLCY` jumps, **0** packets on every policy rule.
So kube-router does half its job flawlessly and in real time, and the other half not at
all, silently. The watch/sync path is healthy; the per-pod firewall path never runs.

**The ipsets ARE populated — "kube-router cannot see pods" is REFUTED.**
`sudo /var/lib/rancher/k3s/data/current/bin/ipset list KUBE-DST-S267FLV7VIB5YQ4Y` returned
2 members, `10.42.0.232` and `10.42.0.233` — the CURRENT ssmrv pods, created that same
afternoon. Selector resolution is accurate and fresh.
**But note the distinction, it is the whole reason that test was not conclusive:** ipsets
are built from CLUSTER-WIDE pod listings, while the per-pod firewall chains are built only
for pods kube-router considers LOCAL TO THIS NODE. Different code paths. Populated ipsets
rule out "cannot see pods at all"; they do NOT rule out "cannot decide which pods are mine".

**LEADING HYPOTHESIS — the node's Kubernetes identity is DUAL-STACK on a SINGLE-STACK
cluster, and it is not even stable. Well-supported, NOT proven.**
Proven facts:
  - The node registers **TWO** InternalIPs: `192.168.31.131` **and** an IPv6 address.
  - The cluster is **IPv4-only**: `podCIDR = 10.42.0.0/24`, `podCIDRs` has ONE entry, and
    every pod has only an IPv4 podIP.
  - The registered IPv6 is an RFC 4941 **privacy address** (`scope global temporary
    dynamic`), and there are FOUR global IPv6 addresses on `wlp2s0` — two stable
    `mngtmpaddr` and two rotating temporaries. It ROTATES BY DESIGN.
  - **The node's identity is not stable, across boots OR within one.** It has registered
    `192.168.31.100` (2026-08-03) and `192.168.31.131` (2026-08-04/05); both are live on
    `wlp2s0`. **Root cause found 2026-08-05 — see the block below. It is a boot race
    between systemd-networkd and NetworkManager, not k3s choosing arbitrarily.** k3s is a
    victim of the address state, not its author: it passes what it detects,
    `--node-ip=192.168.31.131,2409:...`, visible in the kubelet argv in the journal.
The inference: kube-router v2 is dual-stack aware, so an IPv6 InternalIP makes it attempt
per-family setup. With no IPv6 podCIDR that path is inconsistent, and the per-pod chains
are exactly the per-family work that would be skipped — while the policy chains and ipsets,
built from API objects, complete fine. Matches every observation INCLUDING the silence.
**This is what explains the intermittency nobody could date:** the IPv6 privacy address
rotates and the IPv4 flips between `.100` and `.131`, so the node registers differently on
different boots. Isolation genuinely worked on 2026-08-03 and genuinely does not now.
**NOT PROVEN.** Nobody has shown kube-router aborting for this reason; that needs its debug
logging or the experiment below. Do not write this up as the cause without that.

**ROOT CAUSE OF THE UNSTABLE NODE IDENTITY — FOUND 2026-08-05. TWO NETWORK MANAGERS ARE
FIGHTING OVER `wlp2s0`.** Proven from config and daemon state, not inferred. It explains
every address symptom in this file, including the intermittency nobody could date.

`systemd-networkd` and `NetworkManager` are BOTH `enabled` at boot, and both configure the
same wireless interface:

| what | owner | evidence |
|---|---|---|
| `192.168.31.100/24`, `valid_lft forever` | **NetworkManager** | `nmcli con show ORCA-home` -> `ipv4.method: manual`, `ipv4.addresses: 192.168.31.100/24` |
| `192.168.31.131/24`, `valid_lft 28123sec` | **systemd-networkd** | `networkctl status wlp2s0` -> `192.168.31.131 (DHCPv4 via 192.168.31.1)` |
| rotating IPv6 temporaries | **systemd-networkd** | same profile's `DHCP=yes` brings RA/SLAAC with privacy addressing |
| `default ... proto static metric 600` | NetworkManager | `ip route show default` — TWO default routes |
| `default ... proto dhcp metric 1024 src .131` | systemd-networkd | same |

networkd's authority is `/run/systemd/network/zzzz-dracut-default.network`, a **dracut
initramfs fallback** (dracut 110-11 is installed). `/etc/systemd/network/` is **EMPTY** —
nobody configured this deliberately, it is an initramfs default leaking into the running
system. The profile is a catch-all over every physical interface:

    [Match]
    Kind=!*            <- any non-virtual device; matches wlp2s0 AND enp1s0
    Type=!loopback
    [Network]
    DHCP=yes           <- v4 and v6, plus RA/SLAAC

**And netplan explicitly forbids exactly this.** `/etc/netplan/01-network-manager.yaml`
declares `renderer: NetworkManager` with `wifis: wlp2s0: dhcp4: false`. The intended
configuration is NetworkManager alone, static `.100`, no DHCPv4. A second daemon is
overriding a declared `dhcp4: false`.

**THIS IS THE INTERMITTENCY. It is a BOOT RACE, which is why it resisted dating.**
Whichever daemon wins on a given boot decides the node's identity — that is the whole
content of "InternalIP was `.100` on 2026-08-03 and `.131` on 2026-08-04", and it is why
isolation genuinely worked one day and genuinely did not the next with nobody changing
anything. Two further symptoms fall out of the same race, both previously logged here as
separate mysteries:
  - **The node disagrees with ITSELF about its IPv4.** Node annotations carry
    `flannel.alpha.coreos.com/public-ip: 192.168.31.100` against
    `k3s.io/internal-ip: 192.168.31.131` — two k3s subsystems sampling the interface at
    different moments during the race.
  - **`NodeIPs changed for the node` has fired 2,223 times** across all boots
    (`journalctl -u k3s | grep -c "NodeIPs changed"`), three of them in the first 8 minutes
    of the 2026-08-05 boot, flapping between two RFC 4941 temporaries. The identity is not
    merely unstable across boots — it churns continuously.

**THE `node-ip: 192.168.31.131` PIN IS WITHDRAWN. DO NOT RUN IT.** It was the wrong fix
twice over, and the reasoning is kept so it is not re-proposed:
  1. **It pins to the address that should not exist.** `.131` is networkd's DHCP lease —
     the bug's OUTPUT. `.100` is the statically declared one. The earlier note "`.131` is
     DHCP-assigned, get a reservation first" was correct about the hazard and wrong about
     which address to pin.
  2. **It hardcodes a lease into k3s's startup.** A pinned `node-ip` that is not on the
     interface stops k3s starting cleanly — trading an intermittent isolation failure for
     a possible hard boot failure on a laptop that reboots daily.
The general lesson, same family as hard rule #2: **change the input the daemon reads, not
the literal it is told.** Auto-detection stays correct when the network changes; a pin
freezes a snapshot of it.

**THE WITHDRAWAL STILL STANDS FOR THE IPv6 CLEANUP, and this needs saying because the
obvious next move is to re-propose the pin in a new costume.** After 2026-08-05 the node is
single-IPv4 (`.100`) but still DUAL-STACK: it registers a rotating IPv6 InternalIP and
kubelet starts `--node-ip=192.168.31.100,2409:...`. The tempting fix is
`node-ip: 192.168.31.100` in k3s config. **Do not — reason 1 above is now moot (`.100` IS
the static address, `valid_lft forever`) but reason 2 and the general lesson are not.** A
literal in k3s's startup is still a frozen snapshot, and it would be pinning around a
symptom whose input is one `nmcli` call away. Two input-side options, in order:
  1. `sudo nmcli con mod ORCA-home ipv6.ip6-privacy 0` — stops the RFC 4941 rotation. The
     node keeps a stable IPv6 InternalIP, so it stays dual-stack; this kills the churn, not
     the second family. **Correct only now that NM owns the interface** — before the
     2026-08-05 fix this was a silent no-op against the wrong daemon.
  2. `sudo nmcli con mod ORCA-home ipv6.method disabled` — removes IPv6 from `wlp2s0`
     entirely, so k3s auto-detects a single IPv4 and the node object stops carrying an
     IPv6 InternalIP at all. This is the one that actually makes the node single-stack,
     and it is a bigger blast radius: anything on this host reaching an IPv6-only
     destination over WiFi loses it.
**Neither is urgent and neither is an isolation fix.** Isolation is enforced WITH the
dual-stack identity fully present (see the refutation above), so this is node-identity
hygiene — worth doing for the node-exporter target and for a quiet journal, not because
enforcement depends on it. Whichever is chosen, it changes the input and lets k3s keep
detecting.

**THE FIX — APPLIED AND HOLDING as of the 03:56 boot 2026-08-05. Reproduced on two
consecutive boots, so it is not a one-off.** Staged during the 02:39 boot and deliberately
not activated live; the next boot picked it up exactly as intended. Verified state, both
boots:

    networkctl status wlp2s0   -> Network File: n/a ; State: routable (unmanaged)
    ip -o -4 addr show wlp2s0  -> ONE address, 192.168.31.100/24, valid_lft forever
    ip route show default      -> ONE route, proto static metric 600
    node InternalIP (IPv4)     -> 192.168.31.100   (the statically declared one)

**The `.100`/`.131` flip, the duplicate IPv4 and the duplicate default route are GONE.**
That is the whole of what this change claimed it would fix, and it delivered it. What it
did NOT do is explained under PREDICTION below — read that before reading a still-climbing
flap counter as a failure.

One new file, which takes `wlp2s0` away from networkd and leaves it to NetworkManager as
netplan already declares:

    /etc/systemd/network/10-wlp2s0-unmanaged.network
    [Match]
    Name=wlp2s0
    [Link]
    Unmanaged=yes

`10-` sorts before `zzzz-` and first match wins, so this beats the dracut profile for
`wlp2s0` only. **`enp1s0` is deliberately left alone** (physical, currently `down`, still
matched by the dracut catch-all) — minimum blast radius.

**Why it was NOT activated with `networkctl reload`, and this ordering is the point:**
reload would drain `.131` live, and the RUNNING kubelet was started with
`--node-ip=192.168.31.131,2409:...`. Making it live therefore disturbs k3s's node IP
without restarting k3s — the worst of both. On a node that is power-keyed off daily,
letting the next boot apply it is strictly cleaner.

**Inertness PROVEN before staging, not assumed:**
  - `systemctl show k3s` -> `Wants=network-online.target`, `After=network-online.target`,
    `BindsTo=` empty. k3s has NO dependency on systemd-networkd; the unit graph is
    unchanged.
  - `/etc/systemd/network/` was empty, so this is a NEW file, not an edit — `sudo rm` is
    complete rollback and no `.bak` exists or is needed.
  - **Boot ordering cannot regress**: `systemd-networkd-wait-online` is ALREADY `failed`
    (exit 1) this boot, and `network-online.target` reached active at 02:42:10 anyway,
    satisfied by `NetworkManager-wait-online` (active). The unit this change starves of
    managed links is already not the one carrying the target.

**Re-verify after any boot (all four) — these are the commands, with the 2026-08-05 results:**
    networkctl status wlp2s0 | grep -E "Network File|Address"   # got: n/a          PASS
    ip -o -4 addr show wlp2s0                                   # got: ONE, .100    PASS
    kubectl get node orcab -o jsonpath='{range .status.addresses[*]}{.type}={.address}{"\n"}{end}'
                                          # got: .100 AND an IPv6 InternalIP   STILL DUAL-STACK
    journalctl -u k3s -b | grep -m1 "node-ip="
                                          # got: --node-ip=192.168.31.100,2409:...  STILL DUAL-STACK

**PREDICTION CONFIRMED, exactly as written — it did NOT zero the flap counter, and that is
not a failure.** `use_tempaddr = 2` comes from `/usr/lib/sysctl.d/55-ipv6-privacy.conf`, a
DISTRO default, not from networkd, so once NM alone owned the interface it inherited the
same setting and the rotating IPv6 temporaries came straight back. Measured: `NodeIPs
changed` fired **12 times on boot -3** (fix inactive) and **2 times on boot 0** (fix
active) — a large drop, because half the churn was the two-manager fight, but not zero,
because the IPv6 privacy rotation is untouched. All-boots counter 2,223 -> 2,248.
**The node still registers an IPv6 InternalIP and kubelet still starts dual-stack. That is
the remaining half and it is a SEPARATE item** — see NEXT below.

**STILL NOT PROVEN — keep the two links of the chain separate. The 2026-08-05 series made
this MORE important, not less:**
  - **ANSWERED:** why the node's identity was dual-*IPv4* and unstable. Two network
    managers. Fix applied and holding across two boots.
  - **REFUTED as a sufficient cause:** that a dual-stack node identity is what makes
    kube-router skip the per-pod firewall chains. Isolation is enforced RIGHT NOW with the
    node carrying an IPv6 InternalIP and kubelet started `--node-ip=192.168.31.100,2409:...`.
    If dual-stack identity were sufficient, isolation would be broken. It is not.
  - **ALSO REFUTED as a sufficient cause:** the two-manager fight itself. Isolation was
    enforced at 03:31Z on boot -3 with both managers live and both IPv4s present — see the
    evidence series at the top of this file.
  - **SO: the 2026-08-04 failure has NO established mechanism.** Two leading candidates
    have now each been shown present-while-working. **Do not write either up as the cause.**
    What 2026-08-05 delivered is a real fix for node-identity instability, a working-state
    iptables capture to diff against, and three enforced boots — not an explanation.

**Prediction to check afterwards, not a claim:** this may also fix the node-exporter scrape
that times out against `192.168.31.100` — a target registered when the node had a different
identity. See the node-exporter entry under Known issues.

**Blast radius of the restart, measured rather than assumed (2026-08-04):**
`KillMode=process` + `Delegate=yes`, and the containerd-shims run at `ppid=1` (already
re-parented to init), so tenant CONTAINERS are designed to survive a k3s restart. What
definitely goes away for ~15-30s (k3s took 23s from process start to containers ready on
the 16:54 boot): the API server, so kubectl, HPA scaling, UI tenant create/delete, the
drift detector's signal 2, and the backend's `/api/infra/*` endpoints. Postgres and Redis
are untouched (docker's own containerd, `ppid=1`, independent of k3s).
**Honest limit:** this could NOT be confirmed from history. CLAUDE.md previously explained
Traefik's restart count as "18 boots + one in-boot k3s stop/start = 19"; that arithmetic
does not reproduce — restartCount is **24 against 26 boots** since pod creation, i.e.
slightly FEWER restarts than boots. There has been no in-boot k3s restart recently
(`NRestarts=0`) to isolate cleanly, so the earlier "+1" claim is unverifiable and may have
been a `k3s-killall.sh` rather than a `systemctl restart`. If the mechanism is wrong, all 8
tenants drop for ~30-45s (k3s startup + the measured 7.16s cold start).

**TWO SCRIPTS EXIST FOR THIS — do not hand-roll the commands again (added 2026-08-05):**
  - **`nexus-ops/probe-isolation.sh`** — no sudo. Waits for the API, checks the post-boot
    network state, confirms tenants serve 200 through Traefik, then runs the settled-pod
    probe WITH its mandatory control. Exit `0` enforced / `2` inconclusive (control failed,
    dead/timed-out target, or fewer than two tenants) / `3` NOT enforced / `1` the probe's
    own infrastructure failed.
    **FIXED 2026-08-19 (commit 61f44c0) and RUN CLEAN at five tenants.** Roster discovered
    from the live cluster, `rc=28` scored INCONCLUSIVE rather than blocked, and fewer than
    two tenants refuses to return a verdict at all. Regression test:
    `nexus-ops/test-probe-classifier.sh` — 43 checks, and **12 failures when pointed at the
    pre-fix script**, so it is known able to catch the regression. Full write-up at the top
    of this file.
  - **`nexus-ops/capture-netpol-state.sh`** — needs sudo. Dumps `iptables-save -c` raw AND
    `[pkts:bytes]`-stripped (strip before diffing or the diff is pure noise), lists the
    ipsets, and prints the six discriminating counters against their 2026-08-04 values,
    ending in `PRESENT` / `ORPHANED` / `MIXED`. **This one is unaffected by the teardown**
    — it reads the ruleset, not a tenant roster, so it still works at one tenant and is
    currently the only mechanical check of the dispatch layer that can still be run.
**Honest limit on the probe, now upgraded from a caution to a finding.** This entry used to
say "it has only ever been seen reporting ENFORCED correctly — treat its first genuine
failure with suspicion". That caution was aimed at the wrong direction. **The failure it
actually produced was a false GREEN, not a false red**, and it went undetected because the
verdict line matched what the reader already expected. Same lesson as trap 3 under the
probe recipe, inverted: a check that cannot fail proves nothing, and this one had quietly
become unable to fail.

Older diagnostic artefacts were kept out of git (scratchpad, 536 and 538 lines); the
2026-08-05 set is in `/home/orcab/isolation-probe-20260805/` (NOT `/tmp`, which is tmpfs
and is wiped on reboot). **`ipset` is NOT installed on this box** — k3s bundles one at
`/var/lib/rancher/k3s/data/current/bin/ipset` (needs sudo for the netlink call). Useful
greps: `-c 'KUBE-POD-FW'` (expect 0 while broken), `-cE '^\[.*\] -A KUBE-ROUTER-FORWARD '`
(expect 0), `-cE '\-j KUBE-NWPLCY'` (expect 0). When comparing two dumps, STRIP the
`[pkts:bytes]` prefix first or the diff is pure noise.

## STOPPED HERE (updated 2026-08-19)
**CURRENT STATE IN ONE LINE: the platform runs FIVE tenants, cross-tenant isolation was
re-verified today, both silent-failure bugs are fixed — and FOUR of the five tenants are
invisible to Terraform and to the cost dashboard.**

**What changed since 2026-08-07, and the roster change is the headline because this file
described a single-tenant platform for twelve days while four tenants were created:**
  - **FOUR NEW TENANTS, all UI-created, none recorded here until now:** `pratap` (~10d),
    `dinesh` (~9d), `paveen` (~8d), `vinay` (~6d), alongside `tilak` (30d). Nobody wrote
    them down. **The lesson is that this file does not update itself — check
    `kubectl get ns | grep tenant-` at the start of a session rather than trusting the
    roster written here.**
  - **All five carry a NetworkPolicy AND a ResourceQuota**, unattended, from the Django
    provisioner. Creation-path isolation is now evidenced six times over.
  - **Isolation RE-VERIFIED 2026-08-19** — 4/4 cross-tenant calls refused with `rc=7`,
    control at 200. One direction, one boot. Table at the top of this file.
  - **Both honesty bugs FIXED — commit 61f44c0.** `probe-isolation.sh` no longer reports a
    false green (it was the highest-leverage item outstanding, NEXT #0), and
    `/api/security/status` no longer returns `ok:true` with null counts over a permission
    error. Both fixes ship with tests proven able to FAIL: 43 checks / 12 failures against
    the old script, and 40 checks / 24 failures against the old view.
  - **THE DRIFT DETECTOR REPORTED DRIFT, CORRECTLY, AND IT IS NOW HALF RECONCILED.** All
    four tenants were `untracked_by_terraform` AND `missing_from_cost_allowlist`. **The
    Terraform half is CLOSED (cf31b8d)** — imported, plan clean, isolation re-probed after
    the relabel. **The cost-allowlist half is STILL OPEN**, so `/cost` is aggregating one
    tenant out of five and drift stays non-clean until `REAL_TENANTS` is fixed. See the
    first entry under Known issues.
  - No code was changed by the tenant growth. Every mechanism below — hardening, the
    detached Service patch, backups, drift detection, CI gates — is as it was.

**Phase 1 is CLOSED. Phase 6 is CLOSED — both halves, as of 2026-08-05. See the warning
above for what "closed" does and does not mean here, and read the isolation bullet before
treating it as a live guarantee.**
- **Isolation — CLOSED ON EVIDENCE THAT IS NOW HISTORICAL, and NOT currently re-verifiable.
  Keep these three claims separate:**
    1. **PROVEN 2026-08-05 at eight-tenant scale:** all EIGHT tenants carried a
       NetworkPolicy AND a ResourceQuota, probe-verified both sides — reachable through
       Traefik (200) and denied cross-tenant — across **three consecutive boots including a
       deliberate reboot.** That series is what met Phase 6's acceptance criterion.
    2. **PROVEN 2026-08-07 bidirectionally**, against the short-lived `aipets` tenant, on
       Service IPs *and* direct pod IPs, with a passing own-service control on each side.
       Strongest evidence yet collected. Table at the top of this file.
    3. **NOT VERIFIABLE TODAY.** With one tenant there is no cross-tenant path, so the
       probe has no target. `tilak`'s NetworkPolicy object exists and its spec is correct,
       but **object correctness has never been the question here** — on 2026-08-04 every
       policy in this cluster was spec-correct and completely inert. **Isolation status is
       UNKNOWN as of today and must not be reported as inherited from (1) or (2).**
  The mechanism of the 2026-08-04 failure remains unexplained. The working-state iptables
  capture exists to diff against, and `capture-netpol-state.sh` still runs at one tenant —
  that is the only mechanical check left.
  **CREATION is self-maintaining, as of 2026-08-03 (commit 1cd1070).** The Django
  provisioning path emits both controls itself, so a tenant created through the UI arrives
  isolated instead of waiting for a human to edit terraform.tfvars. Proven twice
  unattended: `helpinghearts` (2026-08-03) and `aipets` (2026-08-07), both of which came up
  with both controls with nobody editing anything.
  **It does still NOT apply to DELETION.** `umbrella` was deleted through the UI on
  2026-08-03 and left two phantom resources in Terraform state — the delete flow knows
  nothing about Terraform. `aipets` tore down cleanly only because it was never codified.
  **`tilak` IS codified, so a UI delete of it would strand phantoms.** See "Live tenants".
- **CI security gates:** proven with a real red→green cycle, not asserted. Run 4 (main,
  clean) 30 passed / 0 failed → **success**. Run 5 (PR #1, privileged container) 27 passed
  / 3 failed → **failure** at Security Scan, with Plan and Apply skipped. Validate passed
  in BOTH runs, which is the whole point: valid Terraform, stopped by the security gate.
  PR #1 closed, branch deleted, main back to 30/0. Details: "CI security gates" below.
- **GitOps apply path is intentionally OFF.** `plan`/`apply` stay gated behind repo
  variable `GITOPS_CLUSTER_ACCESS`, which is a deliberate manual switch, not an oversight.
  Three real prerequisites are missing (local tfstate → a runner starts empty and would
  try to CREATE every live tenant (one today, `tilak`); k3s API is 127.0.0.1:6443 →
  unreachable from a
  hosted runner; no `secrets.KUBECONFIG`), plus the `production` environment has no
  required reviewer. **Do not enable it by flipping the flag alone.** Until those land,
  every apply is run by a human from the node — that is the honest delivery model.

Still open, low priority — known and accepted, none of them block Phase 2:
- **Traefik selector fragility.** The NetworkPolicy Traefik exception matches the
  Helm-assigned label `app.kubernetes.io/name=traefik` (chart traefik-40.1.3). A Helm
  upgrade that relabels Traefik would 502 EVERY tenant, silently — the policy stays valid
  and the pods stay healthy, only the match stops matching. Re-run the reachability probe
  after any Traefik chart upgrade; a more stable selector is worth doing.
- **Dual-path risk — MOOT FOR ssmrv (deleted 2026-08-05), STILL LIVE AS A CLASS.** The
  concrete instance is gone: `var.tenants` is now EMPTY, so no tenant currently has a
  Terraform-owned *workload* for the Django provisioner to fight over. `tilak` is
  isolation-only — Terraform owns its NetworkPolicy and ResourceQuota, not its Deployment —
  so a UI redeploy of tilak touches nothing Terraform claims.
  **The trap returns the instant a tenant is added to `var.tenants`, and the shape is worth
  keeping:** Terraform's container was renamed to `<t>-app` (commit a329373) so the names
  MATCH, meaning a Django patch REPLACES the container in place rather than adding a second
  one — that removed the two-containers-fighting-for-8080 failure. And since the 2026-08-05
  reboot loaded the hardened provisioner, the running Django path emits nginx-unprivileged
  at uid 10101 on port 8080, which MATCHES what Terraform would declare rather than fighting
  it. **Never tested — read off the loaded code, not observed**, and nothing has exercised
  it since ssmrv was torn down.
  **The underlying dual-path problem is untouched:** a Django patch still writes to a
  Terraform-owned object and can still drift state.
- **Surge `ok:false` branch unexercised.** The "Job created, zero pods admitted" path in
  backend/infra/views.py is written but never triggered — forcing it needs a namespace
  filled to its 15-pod ceiling first.

**Phase 2 is CLOSED — all three steps DONE AND VERIFIED LIVE (2026-08-02).**
- Step 1: DJANGO_SECRET_KEY rotated 2026-08-02, every JWT invalidated. Proven.
- Step 2: ALLOWED_HOSTS tightened (no `'*'`) and nexus-ops/fix-ip.sh patched so it can no
  longer put the wildcard back. Live since the 13:47:08 restart and verified against the
  RUNNING service by four checks, including a real tenant created and torn down under the
  new config. Details under Recently completed.
- Step 3: DB password rotated off `changeme_dev_only` and the plaintext removed from BOTH
  committed compose files. **NOT done with a k8s Secret — deliberately.** See below.

**Why step 3 did NOT use Kubernetes Secrets (decided 2026-08-02 — do not "fix" this).**
The plan said "move DB creds into k8s Secrets". Investigation showed neither consumer of
those creds runs in Kubernetes:
  - Django backend = systemd unit `nexus-backend`, a uvicorn process ON THE HOST. Not a
    pod. Cannot mount a Secret; `envFrom` is meaningless for it. It reads backend/.env
    via `load_dotenv()` at settings.py:8.
  - Postgres = a DOCKER container (`nexus_postgres`, from infra/compose/docker-compose.yml).
    Also not a pod.
A k8s Secret would therefore have had NO READER, while the plaintext kept working — green
over nothing, i.e. hard rule #2. What was done instead closes the actual exposure (the
credential committed to git) and rotates it. Revisit the Secret only when the backend
itself moves into k3s; at that point settings.py needs no change, only the env source.

**Phase 4 is CLOSED — backups & restore, DONE AND VERIFIED (2026-08-02).** Commits 29e7956
and 293eac1, plus `nexus.tfstate` added 2026-08-03 in 3fcdab0 (see BACKUP SET below).
`pg_dump -Fc` of `nexus_core` on a timer, plus the two .env files; off-box copy
to **Google Drive via rclone remote `gdrive2`** (was `gdrive` until 2026-08-04 — see the
client_id migration under Known issues; the remote name is the ONLY thing that changed).
**Restore was PROVEN by an actual test
restore, not asserted** — that is what closes the phase under the verification standard.
**Off-box target is Google Drive, NOT R2 — and that was a forced change, not a preference.**
R2 was specced and written up first, then abandoned at the credential step: creating an R2
bucket requires a Cloudflare account with a **payment method**, and none was available.
Drive is free with no card and its 15 GB free tier dwarfs the ~10 MB steady state
(730 KB/run x 14 days). Nothing in backup-nexus.sh is R2- or S3-specific, so retargeting was
a remote-name change only. Details, the `drive.file` scope trap, and both paths are under
Known issues and in `nexus-ops/GDRIVE-SETUP.md`. Three backup gaps are deliberately accepted
(Prometheus TSDB, k3s SQLite datastore, point-in-time recovery) — see BACKUP GAPS under
Known issues before treating any of them as an oversight.

**Phase 3 — metrics half LIVE, scale-to-zero half PAUSED (2026-08-03). Cost dashboard
BUILT.** The phase split cleanly in two and the halves ended in different places:
- **Metrics pipeline: LIVE AND PROVEN.** The Traefik PodMonitor is scraping, verified by
  counter movement rather than by object existence (details in Step 2 below). This is the
  part that other work now depends on — the cost dashboard reads it.
- **Scale-to-zero mechanism: DELIBERATELY PAUSED, not deferred by neglect.** Steps 1-3
  below were completed and NOTHING was installed — no KEDA, no controller, no in-path
  component. Two reasons, both evidence-backed:
    1. **The economics are net-negative at this scale.** All EIGHT tenants together drew
       ~2.6 millicores and ~90 MiB at idle (measured 2026-08-03, when there were eight).
       There is essentially nothing to reclaim. The whole node costs Rs 733-769/month —
       **and that figure is tenant-independent, so it did not fall when seven tenants were
       torn down.** Scaling idle tenants to zero would save a fraction of an
       already-negligible number while adding a component to operate, monitor and debug.
       **Honest scoping note: no formal savings calculation was performed.** The decision
       rests on the magnitude being obviously too small to justify the complexity, not on a
       computed break-even.
       **At ONE tenant this reasoning is stronger, not weaker** — there is now strictly less
       to reclaim, so scale-to-zero stays paused without needing to be re-argued.
    2. **The per-tenant 503 blind spot** (the DECISIVE FINDING below) means a
       metrics-polling controller cannot see a request arrive for a sleeping tenant. Any
       viable mechanism must be in-path, which is a materially bigger change than the
       polling controller originally scoped.
  **Revisit when tenants carry heavier workloads** — the moment per-tenant idle draw is
  large enough that reclaiming it matters, the trade flips. Until then, installing a
  scale-to-zero component would be building machinery to optimise a rounding error.

- **Step 1 — Traefik restart loop: THERE IS NO LOOP.** Boot-correlated, not a fault. See
  the Known gotcha. Verdict: Traefik is a stable foundation; the real finding was that the
  node is a laptop powered off by hand ~daily (also a Known gotcha now).
- **Step 2 — Traefik metrics are scraped.** PodMonitor, not ServiceMonitor. Before: 0
  metric names containing "traefik" (of 2311). After: 16 (of 2327), target
  `podMonitor/monitoring/traefik/0` -> `http://10.42.0.30:9100/metrics` health UP,
  lastError "". Proven live rather than assumed: fired 5 requests at tilak and 3 at jb,
  counters moved +5 and +3 EXACTLY and the other six tenants stayed put.
- **Step 3 — cold-request behaviour at zero replicas, MEASURED (throwaway tenant,
  created and torn down; all 8 real tenants verified 200 after).** Answers below.

**What a scaled-to-zero tenant does TODAY (measured 2026-08-02, not reasoned):**
| state | code | body | size | latency |
|-------|------|------|------|---------|
| 2 replicas (warm)   | 200 | tenant HTML        | 896 B | 0.0011-0.0017 s |
| **0 replicas**      | **503** | **`no available server`** | **20 B** | **0.0006-0.0008 s** |
| host with no Ingress| 404 | `404 page not found` | 19 B | 0.0006 s |
It returns **503 IMMEDIATELY — it does not hang and does not queue.** A 60s-timeout
request came back in 0.016 s wall clock. This is `--providers.kubernetesingress.allowEmptyServices=true`
(set by k3s) keeping the router registered with zero servers. Cloudflare passes the 503
through verbatim (same 20-byte body), it does not substitute its own error page.
**Discriminate on body size: 20 B = scaled to zero, 19 B = no route at all.** Both are
"failure" but they mean completely different things, and the status codes (503 vs 404)
are the only other signal.

**Cold start measured at 7.16 s** (scale 0->1 until first 200). Breakdown: pod created
+0s, container started +1s, `Ready` +7s. **The bottleneck is our own readinessProbe
config, not the container** — `initialDelaySeconds: 2, periodSeconds: 5,
failureThreshold: 1` means a miss on the first probe costs a full 5s wait. Tuning that
is probably the cheapest cold-start win available and needs no new component.

**DECISIVE FINDING FOR THE MECHANISM CHOICE — a cold request is INVISIBLE per-tenant.**
Traefik records the 503 ONLY at entrypoint level: every series carrying `code="503"` is
`traefik_entrypoint_*{entrypoint="web"}`, which has NO tenant label.
`traefik_service_requests_total{service="tenant-coldtest-..."}` recorded only the 200s and
never incremented for the 503s — because Traefik never forwarded to the service, so the
service counter never fired. `traefik_router_*` metrics would carry per-router labels but
are OFF (0 series; `--metrics.prometheus.addRoutersLabels` is not in Traefik's args, and
adding it means redeploying Traefik).
Therefore: `traefik_service_requests_total` is a GOOD **idle** signal (it counts real
ingress traffic and, unlike anything pod-level, excludes kube-probe traffic) but is
**useless as a WAKE signal**. A metrics-polling controller can tell that a tenant is idle
but CANNOT tell that a request arrived for a sleeping tenant, or which tenant it was.
This substantially weakens the "custom idle-controller" option and favours an in-path
component that sees the request itself. **Do not re-derive this — it was measured.**

**COST ACCOUNTING — BUILT AND LIVE at `/cost` (2026-08-03). Commit 84eb3e5.**
The AWS-equivalent-cost dashboard, second half of Phase 3. Shape is one Django endpoint
(`/api/infra/cost`), one page (`nexus-frontend/app/cost/page.jsx`), one checked-in price
file (`backend/infra/aws_prices.json`). **No new components** — nothing installed, no new
pod, no exporter, no scrape config. The backend runs on the host so it reaches Prometheus
directly; the view is one more entry in the existing `infra/views.py` pattern.

**THERE ARE THREE DIFFERENT NUMBERS ON THIS PAGE AND CONFUSING THEM IS THE EASIEST
MISTAKE IN THIS FILE. They answer three different questions:**

**(1) WHAT NEXUS ACTUALLY COSTS TO RUN — Rs 733-769/month = $7.68-$8.06/month.**
CURRENT, and read the caveat: **this figure is TENANT-INDEPENDENT.** It is the node's own
cost — hardware amortisation plus electricity — and it was Rs 733-769 at eight tenants
exactly as it is at one. **Going from 8 tenants to 1 did NOT reduce it.** Do not present it
as a per-tenant or a post-teardown saving.
  hardware: Rs 15,000 / 24 months = Rs 625/mo (declared — repurposed Dell Latitude 3490)
  electricity: 25 W x 24 h x 30 d = 18 kWh/mo x Rs 6-8 = Rs 108-144/mo (**25 W is an
  ASSUMPTION, not a measurement** — see H5)
  internet: Rs 0 incremental (existing connection)
  FX: 95.39 INR/USD, ECB reference 2026-07-31.

**(2) AWS-EQUIVALENT — $37.44 - $141.10/month. ⚠ STALE AS OF 2026-08-19: this was measured
at ONE tenant on 2026-08-07, and there are now FIVE.** It is not "today's scale" any more.
The endpoint still returns numbers, but `REAL_TENANTS = ['tilak']` means it is aggregating
one tenant out of five — see the first entry under Known issues. **Re-read
`/api/infra/cost` AFTER fixing the allowlist before quoting anything here.** Model A scales
with tenant count and will rise; models B and C are dominated by the fixed $35.40 shared
lines and the $73.00 EKS fee and will move much less. Spread **3.8x**, Rs 3,571 - Rs 13,460.
| model | shape | priced from | total/mo |
|-------|-------|-------------|----------|
| A | 1 x t4g.nano, no Kubernetes | measured actual | **$37.44** |
| B-arm | Fargate at declared requests | **reservation** | $119.00 |
| B-x86 | Fargate at declared requests | **reservation** | $127.33 |
| C | 1 x t4g.large + EKS | measured actual | **$141.10** |
Shared lines: RDS $17.95, ALB $17.45, EKS $73.00 (its own line, never folded into compute).
**Note what does NOT shrink with tenant count:** the $35.40 of shared lines and the $73.00
EKS fee are fixed, which is why one tenant is not one-eighth the cost of eight. Model A
compute fell $2.04 against a $35.40 shared floor.

**(3) AWS-EQUIVALENT AT PILOT SCALE — $51.75 - $259.86/month. PROVEN HISTORICAL, 8 tenants,
2026-08-03. NOT current.** Kept because it is the figure the pilot was costed and pitched
on, and because an 8-tenant platform is what this hardware was shown to carry. A 5.0x
spread on the same modelling choice.
| model | shape | priced from | total/mo |
|-------|-------|-------------|----------|
| A | 8 x t4g.nano, no Kubernetes | measured actual | $51.75 |
| C | 1 x t4g.large + EKS | measured actual | $141.10 |
| B-arm | Fargate at declared requests | **reservation** | $193.22 |
| B-x86 | Fargate at declared requests | **reservation** | $259.86 |
**Do not quote (3) as what the platform costs today, and do not quote (2) as what the pilot
proved.** Model C is $141.10 in both because it is a single consolidated instance sized by
memory, and 1 tenant vs 8 does not change the instance — which is itself the clearest
illustration of why the spread exists at all.

**STALE STRING, not yet fixed:** the live endpoint's `headline.driver` text still reads
"Same eight tenants, same month, 3.8x apart" while computing a 1-tenant figure. The
*numbers* are correct and live; the sentence is hardcoded. One-line fix in
`backend/infra/views.py`, not done here because this was a docs change.

**Prices are a COMMITTED SNAPSHOT, not a runtime fetch** — a runtime fetch breaks when this
node's internet does and silently serves stale numbers if AWS reshapes a URL. Every entry
in aws_prices.json carries the publication_date AWS stamped on the source document plus the
exact URL, and the page renders those dates. **Sourcing gotcha worth keeping:**
aws.amazon.com pricing pages render their tables from JavaScript and scrape to prose with
NO NUMBERS. Use the two machine-readable feeds instead — the Price List Bulk API
(`https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/<SERVICE>/current/ap-south-1/index.json`)
and the JSON feed the EC2 page itself reads (b0.p.awsstatic.com). Both are gzipped;
`curl --compressed` is required or json.load dies on byte 0x8b. Refresh commands are in the
`_refresh_commands` key of the price file.

**All thirteen honesty checkpoints (H1-H13) are implemented AND RENDERED**, not narrated in
prose somewhere. The ones with teeth:
- **H1** — every model card states its side as a chip: "priced at measured actual" or
  "priced at reservation". No total renders without one.
- **H2** — memory and CPU over-reservation ALWAYS appear together, memory first and
  visually dominant because memory is what sizes a real instance. **The CPU ratio is NOT
  hardcoded at 507x and must not be.** It is live and unstable — 305-323x observed within
  one hour — because idle CPU is ~2.6 millicores and the denominator is noise. Memory holds
  at 11.4x. Quoting the CPU figure alone implies headroom memory will not support.
- **H3** — at HPA max, EIGHT tenants declared 4.0 cores against a 4.0-core node = **100%**.
  The projection panel REFUSES to project NEXUS past 8 tenants rather than quoting a number
  this hardware cannot deliver.
  **As of 2026-08-07 there is ONE tenant, so the declared ceiling is 0.5 vCPU = 12.5% —
  there is now real headroom.** Do not read that as the capacity problem being solved: **the
  ceiling is unchanged at 8 tenants**, it is simply no longer being approached. The
  admission gap below is likewise unchanged — nothing in the provisioning path consults H3,
  so the 9th UI-created tenant will still oversubscribe the node silently. The teardown
  bought distance from that wall; it did not move it.
- **H4** — both free-tier cases side by side: legacy 12-month (accounts before 2025-07-15)
  and credit-based $100+$100 over 6 months (accounts after). Silently picking the flattering
  one is exactly the failure this file exists to prevent.
- **H5** — NEXUS inputs are DECLARED, not measured, and labelled so, with arithmetic inline
  (Rs 15,000 / 24 = Rs 625/mo hardware; 25 W x 24 h x 30 d = 18 kWh x Rs 6-8 = Rs 108-144).
  **One assumption was required beyond those supplied: 25 W draw**, needed to turn a Rs/kWh
  tariff into a bill. Nothing on this node reports wattage. Flagged as an assumption.
- **H8** — measured availability is ON the dashboard: **53.6% over 22 days**, 29 reboots,
  247 h down, 9.9 h mean uptime per boot, from `journalctl --list-boots` (no sudo). Three
  boot records carried RTC timestamps predating the previous shutdown (the documented
  stale-clock gotcha); those are clamped to the prior boot's end, which counts their gaps as
  zero — so **the figure UNDERSTATES downtime**. The page says so.
- **H13** — tenant aggregation uses an EXPLICIT allowlist, not a `tenant-` prefix match.
  `coldtest` and `restoretest` were torn down but their Prometheus series outlive the
  namespaces; a prefix match would fold two dead tenants into every aggregate and inflate
  the bill by 25%. Adding a real tenant is a one-line edit to `REAL_TENANTS` in views.py —
  **this is the same manual step as the isolation gap, and just as easy to forget.**
  **⚠ `REAL_TENANTS = ['tilak']` is STALE as of 2026-08-19 — there are FIVE tenants, so
  `/cost` is computing on 20% of the platform and every figure it renders is understated.
  See the first entry under Known issues before quoting any cost number.** The paragraph
  below describes the teardown-era reasoning and is still correct about the MECHANISM.
  **`REAL_TENANTS = ['tilak']` as of 2026-08-07**, and the teardown made this checkpoint
  matter far more than it did at eight tenants: **eight torn-down namespaces now have
  Prometheus series outliving them**, so a prefix match today would fold NINE dead tenants
  into every aggregate and overstate the bill by roughly 9x rather than 25%. The allowlist
  is now the only thing standing between this dashboard and a wildly wrong number.
  **PROVEN to work unattended:** when `aipets` went live on 2026-08-07 the drift detector
  flagged `missing_from_cost_allowlist: ['aipets']` — the manual step being forgotten is
  exactly what Signal 1 was built to catch, and it caught it.

Egress is deliberately absent from every total; per-tenant byte counts inherit every defect
of the request counters (peak 10 requests per tenant per WEEK, all probes; series destroyed
rather than reset on reboot; 1-week retention). The omission is stated on the page.

**No silent zeros (hard rule #2):** if Prometheus or kubectl is unreachable the endpoint
returns `ok:false` with the real error and the page renders THAT instead of numbers.

Verified: `django check` 0 issues; `reverse('infra-cost')` resolves; `next build` clean
(/cost 7.78 kB); 10/10 frontend routes 200 after the Nav change; 4/4 infra endpoints 200;
8/8 tenant sites 200 through Traefik.

**DRIFT DETECTOR — BUILT 2026-08-03, commit 3fcdab0. Live at `/drift`, endpoint
`/api/infra/drift`. TWO STEPS OUTSTANDING, both needing sudo — see below.**
Groundwork for the deferred dual-path convergence phase. It answers exactly one question —
*does Terraform still describe reality?* — and **it DETECTS ONLY. It does not reconcile.**
No auto-import, no auto-`state rm`, no `tenants.auto.tfvars.json`. That automation was
scoped, costed and **deliberately not built**: it waits until the detector has run long
enough to show how often drift actually appears, which is a separate decision. Do not
"finish" it by adding the importer.

**TWO SIGNALS, and the reason there are two is the important part.**
- **Signal 1 — three-way set diff** (live namespaces / Django rows / Terraform state, plus
  the cost allowlist as a fourth set). Runs LIVE on every request; it is three cheap reads.
  **This exists because `terraform plan` STRUCTURALLY CANNOT see an untracked tenant.**
  Plan compares CONFIGURED resources to reality, so a tenant in neither `var.tenants` nor
  `var.isolation_only_tenants` is not a discrepancy — it is not in Terraform's universe at
  all. Proven the hard way: on 2026-08-03 plan reported "No changes" while `helpinghearts`,
  a complete live tenant with nine Kubernetes objects, was entirely invisible to it. **A
  detector built on plan alone would have reported green over the exact gap it was built to
  find.** Reads `nexus.tfstate` directly rather than shelling to `terraform state list`:
  no state lock, no binary, no contention with a human mid-apply, and it still works when
  the cluster is unreachable.
- **Signal 2 — `terraform plan -detailed-exitcode`**, three-state handling MANDATORY:
  `0 CLEAN / 2 DRIFT / anything else UNKNOWN`. **Exit 1 is never read as clean.** Writing
  this as `if rc != 2: clean` would report a broken kubeconfig, an unreachable cluster or a
  lock held by a human as "no drift" — the same green-over-nothing failure as
  verify_secretkey.sh and the docker-exec password check. UNKNOWN is ROUTINE here, not
  exotic: `kubernetes_manifest` forces provider connectivity at plan time (no offline
  plans) and this node reboots most days.
  Signal 2 is served from the **hourly timer's cache**, NOT run in-request — it takes ~15s
  and takes a state lock. The cost of caching is staleness, so **staleness is a
  first-class finding**: cache older than 3h ⇒ `ok:false`.

**`ok:true` means THE ANSWER IS TRUSTWORTHY, not that everything is clean.** A confirmed
`verdict: DRIFT` is a SUCCESSFUL detection. `ok:false` is reserved for "cannot tell" —
stale cache, missing cache, unreachable cluster, unreadable state — and in that case the
page renders the real error instead of a verdict. Do not collapse these two.

**NO-APPLY GUARANTEE — structural, not merely unused.** Nothing in the drift tooling can
mutate infrastructure:
  - `_run_terraform()` is the ONLY terraform invocation; `TF_ALLOWED_SUBCOMMANDS` is
    `frozenset({'plan'})`. There are exactly two `subprocess.run` calls in drift.py and the
    other one is kubectl.
  - Every argument is scanned for forbidden tokens (apply/destroy/import/state/taint/...),
    **split on `=` first**, so `-state=/tmp/x` is caught as `state` rather than waved
    through as `state=/tmp/x`.
  - `shell=False` with an argv LIST, so `;` and `&&` are inert data, not metacharacters.
  - Violations raise `DriftGuardError` — they do not warn and continue.
  - `assert_no_apply_path()` re-proves it at the top of EVERY timer run, so the guarantee
    is exercised hourly instead of believed.
  Re-runnable evidence: `nexus-ops/test-drift-failmodes.py`, **24/24**, covering refusal of
  apply/destroy/import/`state rm`/an injected `plan; terraform apply -auto-approve`,
  terraform-error → UNKNOWN (not CLEAN), kubectl failure raising instead of returning an
  empty set, and `combine()` never being optimistic.

**INSTALLED AND RUNNING (2026-08-03 22:54-22:55).** Units are in
`/etc/systemd/system/`, `nexus-drift.timer` is enabled, and the backend was restarted so
`/api/infra/drift` and the `REAL_TENANTS` swap are live in the RUNNING process (verified:
endpoint 200, cost endpoint returns the correct eight).

**THE SCHEDULED PATH IS PROVEN — the timer's own environment, not just a manual run.**
First unattended run, from the journal:
    Aug 03 23:02:23 systemd[1]: Starting nexus-drift.service - NEXUS drift detector...
    Aug 03 23:02:29 python[53728]: no-apply guard OK (6 mutating subcommands refused)
    Aug 03 23:02:29 python[53728]: signal1 (three-way diff): CLEAN
    Aug 03 23:02:29 python[53728]: signal2 (terraform plan): CLEAN (exit=0) No changes...
    Aug 03 23:02:29 python[53728]: VERDICT: CLEAN
    Aug 03 23:02:30 systemd[1]: nexus-drift.service: Deactivated successfully.
`Result=success`, `ExecMainStatus=0`, 6.3s wall clock, 129.6M peak.
**This is what a manual `manage.py check_drift` does NOT prove.** A manual run inherits a
full login shell; the unit does not (hard rule #5). The `no-apply guard OK` line proves the
guard ran under systemd, and `signal2 exit=0` proves `terraform` was found on `/snap/bin`
and `KUBECONFIG` reached the provider — the two things the `Environment=` lines exist for.

**THE ALERT PATH IS NOT PROVEN. Read this precisely, the distinction matters:**
  - **PROVEN:** the timer fires on schedule and the detector runs correctly under systemd.
  - **PARTIALLY checked:** the failure handler's *script text*. After the escape fix below,
    the corrected command form was run BY HAND in a shell and `systemd-analyze verify` is
    clean on the repo file. That is a check of the text, not of the unit.
  - **NEVER EXERCISED:** `nexus-drift-failure.service` has never been started, by systemd
    or by hand. **The `OnFailure=` wiring has never fired.** Every run so far has been
    CLEAN, so systemd has had no reason to invoke it. Nobody has observed this alert
    actually happen.
  So the current honest claim is "the detector reports correctly on schedule", NOT "we will
  be told when it fails". Those are different claims and only the first has evidence.
  Closing the gap needs two things, both sudo:
    1. `sudo systemctl start nexus-drift-failure.service` — runs the handler directly. It
       only echoes and touches nothing. Proves the handler's output is usable. Does NOT
       prove the wiring.
    2. A genuinely non-zero detector run — proves `OnFailure=` actually invokes it. The
       detector is legitimately clean now, so **the honest way to get this is to wait for
       real drift**, not to manufacture it. Treat the first real alert as the test, and
       check the handler's output is sane when it lands.
  **Until step 1 is done, `/etc/systemd/system` still holds the BROKEN pre-fix copy of the
  handler** (see below) — the repo is fixed, the installed unit is not.

**A defect was found in the handler on install, and only because the journal was read.**
systemd logged `nexus-drift-failure.service:28: Ignoring unknown escape sequences`. `&&`
had been over-escaped as `\&\&`; systemd needs no escaping for `&` in an Exec line, so the
backslashes survived into the shell string and the alert would have printed
`cd /home/orcab/nexus/terraform \&\& terraform plan -lock=false` — which does **nothing at
all** if pasted (`cd dir \&\& echo REACHED` prints no REACHED and exits 0, silently).
Every other line was correct, so the alert would still have fired and told the truth; what
was dead was the one command it hands you to investigate with. Fixed in commit 103696e.
**The lesson is the general one: a broken line inside an alert survives indefinitely
because the alert is the thing nobody watches succeed.** Same family as
verify_secretkey.sh and the docker-exec password check — a check nobody has seen fail.

**Honest limits, stated on the page itself:** "alert" is a journal entry plus a red
dashboard, **not a pager** (this box has no mail transport or push channel). And because
`SuccessExitStatus` is deliberately unset, outstanding drift alerts EVERY HOUR until
someone reconciles it — intended pressure, but it will nag.

**NEXT — item 0 is DONE; item 1 is new and is now the highest-leverage thing outstanding.**
  0. ~~Fix `nexus-ops/probe-isolation.sh`.~~ **DONE 2026-08-19, commit 61f44c0**, with a
     43-check regression test proven to fail against the old script. Top of file.
  1. **HALF DONE.** ~~Terraform import of the four untracked tenants~~ — **DONE
     2026-08-19, commit cf31b8d**: all four imported, plan clean at exit 0, isolation
     re-probed after the relabel. **STILL OPEN: `REAL_TENANTS = ['tilak']` in
     `backend/infra/views.py:381`**, so `/cost` still describes one fifth of what is
     running. One-line edit, but it needs `sudo systemctl restart nexus-backend` run by a
     human to take effect in the running process. Write-up under Known issues.
  2. **Re-probe isolation in the REVERSE direction and on direct pod IPs**, matching the
     2026-08-07 method at the new roster. Cheap now that four counterparties exist, and it
     is the gap between today's evidence and the strongest evidence this project has.
  3. Phase 5 (file/media storage) or Phase 7 (front-end polish), now that Phase 6 is
     closed. **Phase 5 is more expensive than the single-tenant note here used to claim** —
     five tenants means five writable volumes to reason about, and the "tenant workloads
     have NO PersistentVolumes" assumption under Known gotchas dies the moment it lands.
  2. Scale-to-zero stays paused until tenant workloads justify it — see the Phase 3 note
     above; at one tenant the case for it is weaker still.
  3. The drift detector's auto-reconcile half stays unbuilt until the detector has produced
     real drift-frequency data. **It has now produced its first genuine unattended
     detection**: on 2026-08-07 it correctly flagged `aipets` as `untracked_by_terraform`
     and `missing_from_cost_allowlist` while it was live, and returned to CLEAN on both
     signals after teardown. That is one real data point, not a frequency — the auto-import
     half stays unbuilt.
**Small open item, its own task, NOT part of any phase: node-identity IPv6 cleanup.** The
node still carries a rotating IPv6 InternalIP and kubelet still starts dual-stack, so
`NodeIPs changed` still fires ~2x per boot instead of 0. **Do NOT fix it by pinning
`node-ip`** — see the withdrawal block at the top of this file for the two input-side
`nmcli` options and their trade-off. Isolation does not depend on it; the node-exporter
target might.
**Phase 7 is NOT started** — but three honesty fixes landed on the `/tenants` card on
2026-08-04 (commit 3624a7e) because they were founding-principle violations, not polish:
the status dot, the pod count and the emoji picker were all decoration. Details and the
two things still hardcoded on that card are under Recently completed. If Phase 7 is taken
up, **audit the other pages for the same pattern first** — this was found by asking why
tenant icons were different colours, not by any test, and nothing guarantees `/tenants`
was the only page asserting state nobody checked.

## What this is
NEXUS is a self-hosted, multi-tenant cloud platform ("the AWS experience on your own
hardware"). Single-node Ubuntu server running k3s. It provisions genuinely isolated
tenants — each gets a Postgres schema, a k8s namespace, Deployment, Service, and
HorizontalPodAutoscaler — reachable at {tenant}.orcanexus.online.

**It is multi-tenant BY DESIGN and runs FIVE tenants as of 2026-08-19.** The distinction
matters when describing this project to anyone: the platform demonstrably CARRIED eight
isolated tenants — that is measured, documented and was the basis of the cost model and
the Phase 6 closure — and it currently RUNS five, with cross-tenant isolation measured
today rather than asserted. Say **"proven at eight, running five"**, not "an eight-tenant
platform" and not "a demo". Both of those are misrepresentations in opposite directions.
(It ran ONE tenant from 2026-08-07 to roughly 2026-08-09; the four current tenants were
created through the UI over the following week and were not recorded here until
2026-08-19.)

Final-year BCA project AND a real product being pitched to colleges. Founding principle:
**every capability must be backed by real infrastructure. No simulated or faked demos.
If something is synthetic, it is labelled as such in the UI.**
**Corollary that the 2026-08-07 teardown made concrete: a capability that can no longer be
VERIFIED must be reported as unverified, even when it was genuinely proven earlier.** That
is why the isolation block at the top of this file says UNKNOWN rather than inheriting the
2026-08-05 result. Inherited green is the same failure as faked green.

## Architecture
- **Frontend:** Next.js 14 (production build), ~/nexus/nexus-frontend. systemd unit
  `nexus-frontend` on :3000. Key files: app/*/page.jsx, lib/api.js, lib/auth.js.
  Rebuild after JSX changes: `cd nexus-frontend && npm run build` then restart the unit.
- **Backend:** Django + DRF + Channels (ASGI), ~/nexus/backend. systemd unit
  `nexus-backend` (uvicorn) on :8000. Apps: tenants/, infra/, accounts/.
  django-tenants (schema-per-tenant). venv at ~/nexus/backend/venv.
  **Runs WITHOUT `--reload`** — every Python edit needs a restart by a human
  (`sudo systemctl restart nexus-backend`); see the correction under Recently completed.
  infra/ endpoints: metrics, tenants, nodes, cost, drift (+ the action endpoints
  kill-pod, scale, reset-scale, surge, drain, cordon).
- **Orchestration:** k3s. kubectl config at /home/orcab/.kube/config. kubectl at
  /usr/local/bin/kubectl. helm installed.
- **Provisioning (Django path):** backend/tenants/k8s_provisioner.py — creates/deletes
  namespaces, ConfigMaps, Deployments, Services, HPAs, Ingress, Certificates.
- **Provisioning (Terraform path):** terraform/main.tf — SEPARATE definition of a tenant.
  See "Dual-path problem" below.
- **Routing:** Traefik (clusterIP 10.43.240.242) + Cloudflare Tunnel (systemd `cloudflared`,
  /etc/cloudflared/config.yml, wildcard *.orcanexus.online). cert-manager for TLS.
- **DB:** PostgreSQL 16 — running as a DOCKER container (`nexus_postgres`, from
  infra/compose/docker-compose.yml), NOT in k3s and not on the host. Published on
  0.0.0.0:5432. Creds via env vars (DB_NAME/DB_USER/DB_PASSWORD/DB_HOST/DB_PORT) read
  from the gitignored backend/.env. `redis` (nexus_redis) runs from the same compose
  file; the `backend` service defined there is NOT running — the backend is the systemd
  unit. Worth knowing: nothing in this platform's data path runs inside Kubernetes except
  the tenant workloads themselves.
- **Monitoring:** metrics-server + kube-prometheus-stack (Prometheus, Grafana, Alertmanager,
  kube-state-metrics, node-exporter) in the `monitoring` ns. Working — see Recently completed.
  **EXCEPT node-exporter, whose scrape target is DOWN (2026-08-03) — there are currently NO
  host-level CPU/memory series. Do not assume `node_*` metrics exist.** See Known issues.
  Prometheus retention is **1 week** (`storage.tsdb.retention.time: 1w`), so no query can
  produce a monthly aggregate, and this node's ~daily reboots gap every longer window.
  Traefik metrics are scraped via `monitoring/traefik-podmonitor.yaml` (added 2026-08-02).
  **It is a PodMonitor, NOT a ServiceMonitor, and that is not a style choice** — the
  kube-system `traefik` Service exposes ONLY `web`(80) and `websecure`(443). The metrics
  entrypoint `:9100` is declared on the POD (container port named `metrics`) and on no
  Service at all, so a ServiceMonitor has nothing to select: it would be created
  successfully and silently never scrape. Verify with
  `kubectl get svc traefik -n kube-system -o jsonpath='{.spec.ports[*].name}'` -> only
  `web websecure`. Two ways to use a ServiceMonitor instead, neither taken: create a
  separate headless `traefik-metrics` Service (2 objects instead of 1), or turn on the
  chart's own metrics Service via HelmChartConfig (redeploys Traefik -> triggers the
  selector-relabel risk below). The PodMonitor touches nothing Traefik owns.
  **The `release: kube-prometheus-stack` label on it is load-bearing** — the Prometheus CR
  sets `podMonitorSelector: {matchLabels: {release: kube-prometheus-stack}}`, so without
  that label the object exists and is never scraped. Same trap as hard rule #2: green over
  nothing. Prove a scrape with the target's health, never with the object's existence:
      kubectl get podmonitor -n monitoring traefik          # object exists — NOT proof
      curl -s 'http://10.43.187.234:9090/api/v1/targets?state=active' \
        | grep -o 'podMonitor/monitoring/traefik[^}]*health":"[a-z]*'   # want health up

## Live tenants (DO NOT TOUCH without explicit confirmation)
**FIVE LIVE TENANTS (2026-08-19): `tilak`, `pratap`, `dinesh`, `paveen`, `vinay`.**
Verified rather than assumed — and the four registries **DO NOT agree**, which is the
open drift item under Known issues:

    kubectl get ns | grep tenant-              -> dinesh, paveen, pratap, tilak, vinay
    Django Tenant rows                         -> dinesh, paveen, pratap, tilak, vinay
    terraform state (isolation_only_tenants)   -> tilak ONLY          <- 4 untracked
    REAL_TENANTS in backend/infra/views.py     -> ['tilak'] ONLY      <- 4 uncounted

    tenant    age     svc ClusterIP     netpol  quota
    tilak     30d     10.43.254.95      yes     yes
    pratap    10d     10.43.25.58       yes     yes
    dinesh     9d     10.43.19.246      yes     yes
    paveen     8d     10.43.225.50      yes     yes
    vinay      6d     10.43.120.92      yes     yes

**Those ClusterIPs are live as of 2026-08-19 and WILL go stale.** Do not hardcode them
into anything — resolve from the cluster. That is the whole lesson of the probe bug.
All five serve HTTP 200 through Traefik, and all four cross-tenant calls from `dinesh`
were refused with `rc=7` today.

`tilak` holds the /my-site demo login and runs a live game at tilak.orcanexus.online.
Current state: deployment 2/2, svc `10.43.254.95`, HPA 2/10, ingress tilak.nexus.local +
tilak.orcanexus.online, HTTP 200 through Traefik serving all **565,179 bytes**. It is
rolled and hardened — nginx-unprivileged on **8080**, uid **10101**, `Seccomp: 2`, sealed
rootfs, no ServiceAccount token. It carries both isolation controls and is codified in
Terraform.

**SEVEN TENANTS WERE TORN DOWN 2026-08-05** (commit 6d8e2d5): ssmrv, chaitanya, demo2,
testing, jb, rahul, helpinghearts. Their Service IPs are recorded further down for
historical reading only — **those IPs now route to nothing, which is a live trap, not
trivia.** See the `rc=7` vs `rc=28` discriminator at the top of this file: a probe aimed at
a deleted tenant times out and can be misread as "blocked". That is exactly the bug
currently sitting in `probe-isolation.sh`.

**`aipets` — created and destroyed 2026-08-07, recorded because the teardown was clean and
that is worth knowing.** A UI-created tenant ("PULSE — AI Robo Pets") lived ~8h. It arrived
**already isolated** (`provisioned-by: django`, both controls present) — the 1cd1070 fix
working unattended, and the second tenant ever to do so after helpinghearts. While it was
live it provided the last genuine cross-tenant isolation verification this platform has
(see the top of this file). Teardown verified on all four: namespace `NotFound`, Tenant row
gone, Domain rows gone, Postgres schema dropped, **and it left no new orphan schema.** Drift
detector CLEAN afterwards on both signals. (At the time this left 7 schemas — `public`,
`tilak` and the five historical orphans; **the orphans were dropped later the same day, so
the database now holds exactly `public` and `tilak`.** See BACKUP GAPS under Known issues.)
**It never entered Terraform, and that is why its teardown was clean** — it was
Django-only, so there was no state to orphan. Contrast `umbrella` below.

**`umbrella` was DELETED 2026-08-03** through the platform UI's type-to-confirm delete
flow. Clean on the Django side — namespace gone, tenant row gone, Postgres schema actually
dropped, unlike the 2026-07-12/13 demo tenants that left the five orphan schemas (since
dropped — see BACKUP GAPS). **NOT clean on
the Terraform side:** umbrella was one of the `isolation_only_tenants`, so its two
resources became phantoms in state and `terraform plan` went to `2 to add` against a
namespace that no longer existed. Reconciled the same day (block removed from
terraform.tfvars, both resources `terraform state rm`'d, plan back to "No changes").
**Any UI delete of a Terraform-codified tenant will do this again** — the delete flow knows
nothing about Terraform. Check `terraform plan` after one. **This is still live risk:
`tilak` IS Terraform-codified, so deleting it through the UI would strand two phantom
resources exactly this way.**
(`bba` was listed here in error and never existed as a namespace — removed 2026-08-02.)
`stark` was deleted; do not recreate it (removed from terraform.tfvars 2026-07-26).

## Hard rules (learned the hard way — violating these has cost hours)
1. **Back up before editing:** `cp file file.bak` first, always.
2. **No silent failures.** Never swallow exceptions, never fake success. Surface real errors.
   Past bugs: dead `n.ok||n.status` showed green over failed deploys; bare `except:` in
   kubectl calls returned zeros; swallowed 409s meant deploys never rolled pods.
3. **Never run destructive commands** (schema drop, namespace/tenant delete, helm uninstall,
   kubectl delete or terraform apply/destroy on tenant resources) without showing the exact
   command first and getting confirmation. Prefer saved-plan form for terraform
   (`plan -out=tfplan` then `apply tfplan`).
4. **Surgical patches over full-file rewrites.** Match exact strings; if a pattern doesn't
   match, stop and report — don't write.
5. **systemd units don't inherit the shell environment.** Env vars (KUBECONFIG, PATH) must be
   declared in the unit file. Backend needs Environment=KUBECONFIG=/home/orcab/.kube/config
   and PATH including /usr/local/bin.
6. **Every change ends with a verification command** proving it works from the terminal.
7. **Restart services after changes:** backend/systemd → `sudo systemctl restart nexus-backend`;
   frontend JSX → rebuild then `sudo systemctl restart nexus-frontend`.
8. **ConfigMaps: 1MiB limit, mount read-only.** Can't hold large files or accept writes.

## Known gotchas
- **⚠ DELETING ANY TENANT THROUGH THE UI NOW STRANDS PHANTOM TERRAFORM RESOURCES. THIS
  CHANGED ON 2026-08-19 AND IT APPLIES TO ALL FIVE TENANTS, NOT JUST `tilak`.**
  Before that date only `tilak` was codified, so a UI delete of any other tenant was
  harmless to Terraform. The import (commit cf31b8d) brought `pratap`, `dinesh`, `paveen`
  and `vinay` into state as well, so **every live tenant is now exposed to this.**
  **The delete flow knows nothing about Terraform** — it removes the namespace, the Django
  row and the Postgres schema, and stops there. What is left behind is two orphaned
  resources per tenant:

      kubernetes_network_policy.tenant_isolation_only["<t>"]
      kubernetes_resource_quota.tenant_isolation_only["<t>"]

  **The signature is `terraform plan` flipping to `2 to add` against a namespace that no
  longer exists** — Terraform still has the declaration, reality no longer has the object,
  so it offers to create it. **Applying that would fail or, worse, recreate isolation
  objects in a namespace being torn down.** This is not hypothetical: `umbrella` did
  exactly this on 2026-08-03 and had to be reconciled by hand the same day.
  **PREFERRED — clean up BEFORE the delete, in this order:**
      1. remove the tenant's block from `isolation_only_tenants` in terraform/terraform.tfvars
      2. terraform state rm 'kubernetes_network_policy.tenant_isolation_only["<t>"]'
         terraform state rm 'kubernetes_resource_quota.tenant_isolation_only["<t>"]'
      3. remove it from REAL_TENANTS in backend/infra/views.py (+ restart the backend)
      4. THEN delete through the UI
      5. terraform plan  -> expect "No changes"
  **Doing only step 2 is a trap:** `state rm` with the block still in tfvars leaves the
  declaration intact, so plan immediately reports `2 to add` — the same phantom state by a
  different route. **Both step 1 and step 2, always.**
  **If the delete already happened**, the same steps reconcile it after the fact; that is
  what was done for `umbrella`. Check with `terraform plan` and expect `No changes`.
  **THERE ARE THREE REGISTRIES, NOT TWO** — Terraform state, terraform.tfvars, and
  `REAL_TENANTS`. Forgetting the third leaves the cost dashboard billing a dead tenant,
  which is the H13 over-count failure the allowlist exists to prevent. The drift detector
  catches all three: `phantom_in_terraform` for the first two and `stale_in_cost_allowlist`
  for the third. **Read it after any delete** — that is the check, and on 2026-08-19 it was
  proven that having the signal is not the same as reading it.
  **`terraform state rm` CANNOT be run by any tooling in this repo** — the drift detector's
  `TF_ALLOWED_SUBCOMMANDS` is `frozenset({'plan'})` and `state` is an explicitly forbidden
  token, so this is a deliberate human action by design. See the NO-APPLY GUARANTEE.
  **The real fix is to teach the delete flow about Terraform**, which is part of the
  deferred convergence phase and is not built. Until then this is a manual discipline.
- HPA reverts imperative `kubectl scale`; change minReplicas or deployment spec instead.
- Terraform-managed replicas conflict with HPA — use lifecycle ignore_changes on replicas.
- nginx:alpine crashes under non-root; use nginxinc/nginx-unprivileged:alpine if needed.
- Redeploying a tenant must roll pods (site-hash annotation on pod template) or new HTML
  won't take effect.
- **A PORT CHANGE on a rolling Deployment behind one Service is NOT ATOMIC, and costs a
  measured ~5.6-7.1s of hard downtime. CONFIRMED 2026-08-05, kept after the teardown
  because it applies to the NEXT tenant, not just the deleted ones.**
  `<t>-svc`'s selector is `app: <t>-app` and BOTH the old and new ReplicaSets' pod
  templates carry that label, so mid-roll the endpoint list holds old pods and new pods at
  once while the Service has exactly **one** `targetPort`. **Whichever value it holds, the
  other set is a broken endpoint.** No ordering fixes this — the deferred-Service-patch
  design removes the *original* bug (patching at t+10ms, which took a tenant down for the
  whole rollout) but does NOT remove this window.
  **Mechanism CONFIRMED, not inferred:** `kubectl get endpoints -w` caught the endpoint
  list carrying the new pods at `:80` while those pods listened on `8080` only, flipping to
  `:8080` the instant the Service was patched. Capture:
  `nexus-ops/rollout-evidence-20260805/tilak-endpoints.txt`.
  **Quote the outage DURATION, never the failure rate.** tilak read 0.71% against testing's
  2.48% and that is NOT a 3.5x improvement — tilak's probe simply ran ~3x longer and diluted
  the rate. Windows were tilak ~5.6s and testing ~7.1s: same order. A rate is a function of
  how long you watched.
  **Still open:** failures do not track the endpoint list one-for-one (a stretch with one
  good pod plus one dead port showed ~0% failure where ~50% was expected). Most plausibly
  EndpointSlice `terminating` marking, which this view does not render — **hypothesis, not
  a finding.** Missing artefact: `kubectl get endpointslices -n tenant-<t> -w -o yaml`.
  **UNTESTED mitigation, logged so it is not mistaken for a plan: a NAMED `targetPort`.**
  `targetPort: http` resolves per-pod against each pod's own port name, so old and new pods
  could each map correctly during one roll. It cannot help a tenant retroactively — a pod
  declaring `containerPort: 80` with no name gives it nothing to resolve against until that
  tenant has already been rolled once, i.e. after it has already paid the window. **Settle
  this before rolling a port change on a live tenant, or accept the window deliberately.**
- Bracketed-paste can mangle terminal input; prefer writing files over pasting long commands.
- **A rejected Host header returns 404 here, NOT 400 — and 404 is ambiguous.** django-tenants'
  `TenantMainMiddleware` runs first in MIDDLEWARE, catches Django's `DisallowedHost` and
  returns an empty `HttpResponseNotFound`. So testing ALLOWED_HOSTS by expecting 400 will
  wrongly read as a FAILED rejection. Worse, TWO different mechanisms return 404, so the
  status code alone cannot tell you which fired. Discriminate on the BODY:
      Host: evil.com          -> 404, 0 bytes            = ALLOWED_HOSTS rejection (good)
      Host: 192.168.31.131    -> 404, Django debug page  = host ALLOWED, no tenant Domain
      Host: 192.168.31.100    -> 405, DRF JSON           = full path works
  Also note nothing lands in the log — `grep DisallowedHost logs/backend.log` returns 0
  even when rejections are happening, so the log is not a usable signal either.
- **A brand-new pod's network test is a race — 000 does not mean "denied".** A pod that
  curls from its container `args` runs before the CNI has programmed NetworkPolicy rules
  for it, so it fails to connect regardless of policy. Always sleep the container, `kubectl
  wait --for=condition=Ready`, then `exec` — and always pair the test with a control call
  to a destination that MUST succeed, or "blocked" and "broken probe pod" are
  indistinguishable. Full recipe under "Isolation phase". This produced a real false alarm
  on 2026-08-02.
- **Postgres is the SOURCE OF TRUTH for tenant site content — the ConfigMaps are
  derived.** `Tenant.site_html` is a TextField, and `k8s_provisioner.py` writes the
  `<t>-site` ConfigMap from it. Verified 2026-08-02 by md5 across all 8 tenants:
  ConfigMap content and `md5(site_html)` matched 8/8 EXACTLY. This is why Phase 4
  backs up one 16 MB database and nothing else — a pg_dump of `nexus_core` captures
  every tenant's site, **including tilak's 564,743-byte game, which is in NO git
  repo** (largest tracked file is CLAUDE.md at ~57 KB). Two consequences:
    - Never back up the ConfigMaps as if they were primary. They are a cache.
    - `length(site_html)` counts CHARACTERS, not bytes. tilak is 564,743 chars but
      565,179 bytes on the wire (UTF-8 multibyte). Both numbers are correct; compare
      md5, not length, or a healthy restore will look like a 436-byte discrepancy.
- **Tenant workloads have NO PersistentVolumes and write no disk state.** The only PV
  in the cluster is Prometheus's 5Gi. Every tenant volume is a `configMap`, plus
  ssmrv's two `emptyDir`s from the read-only-rootfs hardening. Specifically:
  **tilak's "live game" stores nothing server-side** — it is static content from a
  ConfigMap, so there is no per-tenant upload/media state to protect. If a tenant ever
  gains a writable volume (Phase 5, file/media storage), this assumption dies and the
  backup scope must be revisited in the same change.
- **A lost DB_PASSWORD is RECOVERABLE — via the same pg_hba `trust` rule that makes
  password verification untrustworthy.** `docker exec nexus_postgres psql -U
  nexus_admin` connects over `local all all trust` with no password at all (confirmed
  2026-08-02), so you can always get in and `ALTER ROLE` to reset. The security
  footgun documented above is simultaneously the recovery path. Same for
  DJANGO_SECRET_KEY: regenerate it, everyone re-logs-in, sessions survive
  (`SESSION_ENGINE=db`). So secrets are a LOW backup priority — do not build a vault
  story to solve a problem that is already recoverable.
- **A tenant SITE never touches Django.** `<t>.orcanexus.online` is served Traefik -> nginx
  pod. So "the tenant site loads" is NOT evidence about ALLOWED_HOSTS, sessions, or any
  Django-side change, in either direction. Only the API (`POST /api/tenants/`) and the
  dashboard exercise Django. Don't accept a green tenant site as proof of a backend change.
- **Traefik's restart count is BOOT-CORRELATED, not a fault — do not re-investigate it.**
  Diagnosed read-only 2026-08-02 at 19 restarts. The Traefik POD is never rescheduled (it
  was created 2026-07-16 and survives reboots), so its `restartCount` accumulates one per
  node boot, forever. `journalctl --list-boots` showed exactly 18 boots since that pod was
  created; 18 boots + one in-boot k3s stop/start = 19. The container's lifetime brackets
  the k3s service's lifetime precisely (container start is 10-20s after each
  `ExecMainStartTimestamp`). `exitCode 255` + `reason: Unknown` is the signature of a
  container killed when containerd went away during shutdown — NOT a crash (which gives an
  app exit code), NOT a clean stop (143), NOT an OOM (which says `OOMKilled`). Ruled out
  by evidence, not assumption: no `oom-kill` in dmesg or journal across all boots, zero
  error/warn/fatal/panic lines in the container log, `k3s.service NRestarts=0`, and a
  3-minute delta sample showing a flat count with an unchanged containerID.
  **The number will keep climbing ~1 per reboot and means nothing.** Judge Traefik health
  by container log + `/ping` + a reachability probe, never by restartCount.
- **THIS NODE IS A LAPTOP, and it is powered off by hand ~daily.** `systemd-detect-virt` =
  `none`, DMI = Dell Latitude 3490, chassis type 10 (laptop). Bare metal, not a VM, so
  reboots are never live-migration. Cause of every reboot is logged and mundane: across 14
  boots, 10 ended with `systemd-logind: Power key pressed short. System is powering down.`
  and 4 with `Lid closed`. NOT unattended-upgrades (no `Automatic-Reboot` set anywhere in
  /etc/apt/apt.conf.d, no `/var/run/reboot-required`), NOT thermal (no thermal/MCE events),
  NOT power loss (every shutdown is clean). Consequences worth knowing:
    - Every reboot is a full platform outage. 4 boots on 2026-08-02 alone
      (05:52, 11:56, 19:29, 20:14).
    - `BAT0/capacity` was 0% while `status=Charging` — the battery is present and at 84%
      design health (charge_full 2597000 / design 3100000) but was fully drained, so at
      that moment an AC blip would have killed the node instantly. Not a UPS today.
    - 3 boots recorded a start time of `2026-04-15 18:32:53` — the RTC reading stale before
      NTP corrects it. `timedatectl` is correct and synced now, so this is intermittent and
      cosmetic, but it makes `journalctl --list-boots` ordering misleading.
  This is a hardware-reliability fact about the pilot, not a bug to fix in code.
- **TWO network managers are enabled on this box, and `/etc/systemd/network/` being empty
  does NOT mean systemd-networkd is idle.** It picks up
  `/run/systemd/network/zzzz-dracut-default.network`, a dracut initramfs catch-all
  (`Kind=!*` + `DHCP=yes`) that matches every physical interface and silently overrides
  netplan's declared `dhcp4: false`. Check ownership with
  `networkctl status <iface> | grep "Network File"` — NOT by listing
  `/etc/systemd/network/`, which is empty and looks reassuring. This produced a duplicate
  IPv4, duplicate default routes, and a boot-race node identity that took two sessions to
  explain. Anything on this host that reasons about "the node's IP address" must be read
  in that light. Fix staged 2026-08-05 — see the top-of-file block.
- **NEVER verify a DB password from inside the postgres container — `trust` makes every
  password succeed.** `pg_hba.conf` in the postgres:16 image starts with
  `local all all trust` and `host all all 127.0.0.1/32 trust`, and only the final
  `host all all all scram-sha-256` actually checks a password. So
  `docker exec nexus_postgres psql -U nexus_admin -h 127.0.0.1 ...` connects over a TRUST
  rule and returns success for ANY password — including a deliberately bogus one. This is
  the same class of trap as verify_secretkey.sh: a check that cannot fail proves nothing.
  Caught live on 2026-08-02, where it briefly reported an un-rotated password as rotated.
  Correct method — connect from the HOST over the published port, so the source is the
  docker gateway (172.18.0.1) and the scram rule applies. Use the backend's own psycopg2,
  which is exactly the path Django takes:
      /home/orcab/nexus/backend/venv/bin/python -c "import psycopg2; psycopg2.connect(
        dbname='nexus_core', user='nexus_admin', password=PW,
        host='127.0.0.1', port=5432, connect_timeout=5)"
  ALWAYS run three cases: old password (expect REJECTED), new password (expect ACCEPTED),
  and a BOGUS control (expect REJECTED). Without the bogus control you cannot tell a real
  rejection from a broken test.
- **`POSTGRES_PASSWORD` in compose only applies at FIRST volume init.** The `pgdata`
  volume already exists, so editing that line changes nothing about the live password —
  and worse, it leaves the compose file disagreeing with reality while the backend (which
  reads backend/.env, not compose) keeps working, hiding the mismatch until a rebuild.
  Rotating a live DB password requires `ALTER ROLE`; the compose/env edit only keeps the
  declared value in sync.
- **`Tenant.status` is a PROVISIONING RECORD, not pod health — and there is NO `failed`
  value.** It is written in exactly two places (`serializers.py:45,52` -> `provisioning`,
  `:77` -> `active`) and **nothing ever reconciles it against the cluster**. So `active`
  means "provisioning returned without raising", NOT "the pods are up": a tenant sitting
  in CrashLoopBackOff still reads `active`. Do not build a health indicator on it — live
  pod state is in the `infra/` endpoints. It is also a free-text `CharField` with no
  `choices`, and if `provision_tenant_namespace()` raises, status is simply never advanced
  past `provisioning`. **A tenant stuck on `provisioning` therefore means EITHER in-flight
  OR failed, and nothing distinguishes them.** The `/tenants` card renders that ambiguity
  in its tooltip rather than smoothing it over — keep it that way.
- **SAVING A `Tenant` ROW OVER AN EXISTING SCHEMA SILENTLY ADOPTS IT. django-tenants does
  NOT warn, error, or migrate.** Found and fixed 2026-08-07, commit 3e7d1b0.
  `Tenant.auto_create_schema = True`, so `TenantMixin.save()` calls
  `create_schema(check_if_exists=True)`, and the existing-schema path in
  `django_tenants/models.py` is literally:

      if check_if_exists and schema_exists(self.schema_name):
          return False

  **It returns `False`.** No raise, no migration, no drop. So creating a tenant whose
  schema already exists hands that tenant whatever is already in the schema — any
  migration state, any leftover tables, **any user accounts** — and the calling code
  reports success. This is invisible by construction: the tenant row is created, the API
  returns 201, and nothing anywhere says "adopted" instead of "created".
  **This was live, and it was one command away from mattering.** `seed_dev_data.py` would
  have adopted the orphan `acme` schema, frozen 20 migrations back and carrying a superuser
  row with `is_superuser`/`is_staff`/`is_active` all True — making that account reachable at
  `acme.nexus.local`. Both halves are now closed: the command refuses via
  `guard_no_orphan_schema()` (NOT overridable, including by `--force`), and the five orphan
  schemas are dropped.
  **The general rule: before creating a tenant programmatically, check `schema_exists()`
  first and refuse if it does.** The `public` schema is the one legitimate exception — it
  always pre-exists and django-tenants expects the public tenant to adopt it.
  **Related trap in the same commit, and it is the more transferable lesson: a `DEBUG`-based
  guard DOES NOT WORK ON THIS NODE.** `DEBUG = True` is hardcoded at `settings.py:27` and
  does not read the `DEBUG` value in `.env`, so `if not settings.DEBUG: refuse` never fires
  here. `seed_dev_data`'s production guard therefore keys on **"do any non-public tenants
  exist"**, which actually fires. **Check that a guard can fire on the machine it protects
  before trusting it** — same family as hard rule #2 and the bogus-password control.
- **An emoji is NOT one character — size any emoji column for at least 2.** `'🛡️'` and
  `'⚙️'` are a base codepoint plus `U+FE0F VARIATION SELECTOR-16`, so `len()` is **2**,
  while `'🏢'` and `'⚡'` are 1. `Tenant.logo` is `max_length=16` for that reason; a
  `max_length=1` column would have silently rejected a quarter of the picker with a
  validation error that reads like a UI bug. Django CharField length counts CHARACTERS,
  and DRF **rejects** over-length input rather than truncating — verified. Same family as
  the `length(site_html)` characters-vs-bytes note above: when text is multibyte, pick the
  unit deliberately.

## Dual-path problem (architectural — decided: patch both for now, converge on Terraform later)
There are TWO independent definitions of "what a tenant is": k8s_provisioner.py (Django) and
terraform/main.tf. They have diverged. Long-term plan is to converge on Terraform as the
single source of truth (matches README's GitOps/IaC story), but that requires careful
tenant-by-tenant `terraform import` of live state and is deferred to its own dedicated phase.
For now: keep both, patch to parity when needed. Any manual kubectl delete can re-drift
Terraform state — reconcile when it happens.

## Known issues — scheduled work (do NOT fix mid-sprint; slotted into phases)
- **PARTLY RESOLVED 2026-08-19 — the Terraform half is CLOSED (commit cf31b8d), the cost
  allowlist half is STILL OPEN.** Four tenants were untracked by Terraform AND missing from
  the cost allowlist; the drift detector caught both and nobody had looked.
  **Terraform: DONE.** All four imported, `terraform plan` back to "No changes" at exit 0,
  `untracked_by_terraform: []`. Details at the end of this entry.
  **Cost allowlist: NOT DONE.** `REAL_TENANTS = ['tilak']` at `backend/infra/views.py:381`
  is unchanged, so `/cost` still aggregates ONE tenant out of five and every figure it
  renders is understated. `missing_from_cost_allowlist` still lists all four. **Fixing it
  is a one-line edit plus `sudo systemctl restart nexus-backend` — the restart is required
  and must be run by a human (the backend has no `--reload`; see Recently completed).**
  Live verdict from `/api/infra/drift` as this was found:

      signal1 (three-way diff): DRIFT
        untracked_by_terraform:      ['dinesh', 'paveen', 'pratap', 'vinay']   <- NOW []
        missing_from_cost_allowlist: ['dinesh', 'paveen', 'pratap', 'vinay']   <- STILL OPEN
        phantom_in_terraform: []   django_without_namespace: []
      signal2 (terraform plan): CLEAN (exit=0) "No changes."
      ok: true      <- the ANSWER is trustworthy; the VERDICT is DRIFT

  **`ok:true` with `verdict:DRIFT` is a SUCCESSFUL DETECTION, not a fault.** Do not
  "fix" it by making it green.
  **THIS IS THE SIGNAL-1 RATIONALE DEMONSTRATED A SECOND TIME, at 4x the scale of the
  first.** Signal 2 says CLEAN and is not lying: `terraform plan` compares CONFIGURED
  resources to reality, so a tenant in neither `var.tenants` nor `isolation_only_tenants`
  is not a discrepancy — **it is not in Terraform's universe at all.** A detector built on
  plan alone would report "No changes" over four complete live tenants, exactly as it did
  over `helpinghearts` on 2026-08-03. Signal 1 exists precisely because plan CANNOT see
  this, and it has now earned its keep twice.
  **TWO CONSEQUENCES, and the second is quietly the worse one:**
    1. **Terraform could not rebuild this platform.** Four of five tenants are outside
       state. Their NetworkPolicy and ResourceQuota objects exist and enforce (proven by
       probe today), but they are Django-owned and codified nowhere.
    2. **THE COST DASHBOARD IS COMPUTING ON ONE TENANT OUT OF FIVE.**
       `REAL_TENANTS = ['tilak']` at `backend/infra/views.py:381` is the H13 allowlist, and
       it has not been touched since the teardown. **Every number on `/cost` therefore
       reflects 20% of the platform** — the per-tenant aggregates, the over-reservation
       ratios, and the AWS-equivalent models alike. **The `$37.44-$141.10` range recorded
       under STOPPED HERE is a 1-tenant figure and is now WRONG as a description of this
       platform.** Do not quote it until the allowlist is fixed and the endpoint re-read.
       Note H13 is working as designed here — the allowlist is failing SAFE (undercounting
       known tenants) rather than the prefix-match failure mode it was built to prevent
       (folding dead namespaces in and overcounting). But it is still wrong.
  **HOW THE TERRAFORM HALF WAS DONE (2026-08-19, cf31b8d) — this is the worked recipe for
  the next UI-created tenant, and it is now a two-tenant-class precedent with
  `helpinghearts`:**
    1. **Measure the live objects FIRST, before writing tfvars.** The quota spec is
       computed from `max_replicas`, so a wrong value there makes the follow-up plan
       *resize a live tenant*. All four measured byte-identical to `tilak` and matched the
       module's arithmetic at `max_replicas = 10` exactly (500m / 640Mi / 2 / 2560Mi / 15).
       The netpol specs were diffed against `tilak`'s too — identical modulo namespace,
       Traefik exception in ONE `from{}` block, `podSelector` already `{}`.
    2. **`terraform plan` BEFORE importing, to see the hazard.** It read `8 to add` — an
       apply at that moment would have tried to CREATE eight already-existing objects and
       collided on all of them. That is what the import prevents.
    3. **Import, then plan again and require `0 to add`.** Anything else means the import
       did not take. It read `0 to add, 8 to change, 0 to destroy`.
    4. **Review the plan as JSON, never as prose** — `terraform show -json` walked
       leaf-by-leaf. 24 changed leaves, ALL under `.metadata[0].labels`, actions
       update/no-op, `replace_paths` empty, `tilak` a clean no-op. **Zero `spec` changes**,
       which is cleaner than helpinghearts (that one also moved `pod_selector: null -> {}`
       inside `spec`). Then apply from the SAVED plan per hard rule #3.
    5. **Re-probe isolation afterwards.** Writing to a live NetworkPolicy is exactly the
       case where Terraform's state agreeing with itself proves nothing about behaviour.
       Post-apply: ENFORCED, 4/4 `rc=7`, control 200 — and the control is the load-bearing
       part, because a broken `podSelector` strangles the tenant's own pod-to-pod traffic
       while the site still serves 200 through Traefik.
  **The `provisioned-by: django` provenance is now gone from all five** — object labels no
  longer show which path created a tenant. Same deliberate trade as helpinghearts; use git
  and this file instead.
  **A UI DELETE OF ANY TENANT NOW STRANDS PHANTOMS.** Before this import only `tilak` was
  exposed; **all five are now codified**, so deleting any of them through the UI leaves two
  phantom resources in Terraform state exactly as `umbrella` did. Check `terraform plan`
  after any UI delete.
  **H3 capacity, recomputed:** five tenants x 0.5 vCPU at HPA max = **2.5 of 4.0 vCPU
  (62.5%)**. Real headroom, but the ceiling is unchanged — **the 9th tenant oversubscribes
  the node and nothing in the provisioning path consults H3.** Four tenants of margin left.
- **`terraform plan` clean — helpinghearts relabel APPLIED and CLOSED 2026-08-03.** Kept
  because the review method is the reusable part, not the outcome.
  It was open for a few hours at `Plan: 0 to add, 2 to change, 0 to destroy`
  (`-detailed-exitcode` = **2**). Option 1 of three was taken: apply the relabel, matching
  the demo2 import precedent. Applied from a SAVED PLAN (`plan -out=relabel.tfplan` then
  `apply relabel.tfplan`) per hard rule #3; state backed up to
  `nexus.tfstate.bak-20260803-*-prerelabel` first; plan file deleted after.
  Result: labels are now `managed-by=terraform`, `provisioned-by=gitops`, `part-of=nexus`,
  and `nexus.io/tenant` is gone. **The `provisioned-by: django` provenance is deliberately
  sacrificed** — you can no longer tell from an object's labels which path created it, so
  use git and this file for that.
  **The review method worth reusing.** `terraform plan`'s human-readable output HID four
  blocks behind `# (N unchanged ... hidden)`, which is not evidence. `terraform show -json
  <planfile>` piped through a leaf-by-leaf before/after walk is, and it found **7 changed
  leaves total, actions `['update']`, `replace_paths` empty, no destroy anywhere.**
  **It also found that "metadata-only" was NOT strictly true.** Six of the seven were
  labels; the seventh was `spec[0].pod_selector[0].match_labels: null -> {}` — inside
  `spec`, not `metadata`. Semantically inert (both forms are the empty selector, meaning
  every pod in the namespace) but a real write to the object, and it would have been waved
  through by reading the prose summary. Same normalisation the demo2 import produced.
  Proven unchanged rather than assumed: quota `spec` byte-identical, and BOTH netpol
  ingress rules byte-identical including the Traefik exception's single `from{}` block.
  **Do not read "0 to add" as "0 changes"** — that misreading is what left this open for
  a session, and it is the reason the detector's Signal 2 keys on `-detailed-exitcode`
  rather than on parsing the `Plan:` line.
  The two rejected options, for the record: `lifecycle { ignore_changes =
  [metadata[0].labels] }` (would not have suppressed the `spec` change anyway, and masks
  genuine label drift — which matters because the Traefik selector risk IS a label
  problem), and leaving it (plan never clean, detector alerts hourly, everyone learns to
  ignore it).
- **HISTORICAL, NOT A CURRENT CONDITION — the node briefly ran 9 tenants on 2026-08-03.**
  Recording this only so a future reader does not misread it as an open capacity breach.
  For roughly one day the platform carried nine tenants (the eight of 2026-08-02 plus
  `helpinghearts`), which at HPA max declares **4.5 vCPU against a 4.0-vCPU node — 112%,
  i.e. oversubscribed**. `umbrella` was then deleted, putting the count back to eight and
  the declared ceiling back to **4.0 vCPU = exactly 100%**, which is H3's original finding
  unchanged. **Nothing is over the ceiling today and nothing needs fixing.**
  What IS worth carrying forward: the ninth tenant was provisioned through the UI without
  anything checking the ceiling first. The 100% figure means **the platform is full at 8
  tenants** — the next UI-created tenant oversubscribes the node again, silently, and the
  UI will report success. Nothing in the provisioning path consults H3. That is a real gap
  for Phase 7 or whenever self-service onboarding is taken seriously, and it is a
  capacity-admission problem, not a bug in anything that exists today.
- **node-exporter — WAS DOWN since ~2026-08-03, is UP as of 2026-08-05. The prediction in
  this entry was CONFIRMED: the network fix recovered it, nobody touched node-exporter.**
  Measured 06:05Z on the 05:49 boot:
        pool:   serviceMonitor/monitoring/kube-prometheus-stack-prometheus-node-exporter/0
        url:    http://192.168.31.100:9100/metrics
        health: up          lastError: ''
        count({__name__=~"node_.+"})            -> 2581 series   (was 3 over 7d)
        count(node_memory_MemTotal_bytes)       -> 1             (was 0)
  **Host-level CPU/memory series exist again**, so the cost dashboard's host-utilisation
  row is no longer structurally BLOCKED and a measured wattage input is back on the table —
  the 25 W figure in H5 is an assumption purely because of this outage.
  **Honest limit, same discipline as everything else here: the CORRELATION is strong and
  the MECHANISM is still not proven.** The scrape URL is unchanged (`.100` throughout) —
  what changed is that `.100` is now the interface's only IPv4 with a single default route,
  instead of a `secondary` address competing with a DHCP `.131` and a second default route.
  Pod -> host-IP return-path/source-address selection under that split is the plausible
  story and fits "reachable from the host, times out from inside the pod", but nothing was
  instrumented to show it. **If it goes down again, that is the thing to capture.**
  ORIGINAL DIAGNOSIS, kept because it will be needed if this recurs:
  The scrape target reported `health: down`, `lastError: Get
  "http://192.168.31.100:9100/metrics": context deadline exceeded`.
  What made it strange, and what NOT to re-derive:
    - The pod is healthy — `Running 1/1`, `hostNetwork: true`, listening on `*:9100`.
    - **From the host both addresses answer 200**: `curl http://192.168.31.100:9100/metrics`
      and `http://192.168.31.131:9100/metrics` both succeed. Both IPs are live on `wlp2s0`
      and the k8s node InternalIP is registered as `192.168.31.100`.
      **UPDATE 2026-08-05: the instability has a ROOT CAUSE and a staged fix.** The node
      InternalIP moved `.100` -> `.131` with nobody changing anything because **two network
      managers are both configuring `wlp2s0`** — NM holds the static `.100`,
      systemd-networkd's dracut fallback holds a DHCP `.131`. A scrape target registered on
      one boot is therefore wrong on the next, which explains "reachable from the host,
      times out from inside the pod" far better than anything about node-exporter itself.
      **Do not restart node-exporter.** The fix is staged and applies on the next boot (see
      the top-of-file block); after it lands, `.100` becomes the single, stable IPv4 — and
      it is already what flannel picked. **Re-check this target BEFORE doing any other work
      here, and treat a fix as a prediction confirmed rather than a coincidence.**
      **-> That is exactly what happened. The fix landed on the 03:56 boot and the target
      is UP with no one restarting node-exporter, as predicted. See the header of this
      entry for the measurement and for the mechanism caveat.**
    - So it is reachable from the node but times out from inside the Prometheus pod. That
      points at pod -> host-IP networking (flannel/cni routing), NOT at node-exporter being
      broken. **Do not start by restarting node-exporter — it is not the thing that is
      failing.**
    - It is NOT the Traefik `:9100` metrics port: Traefik declares 9100 as a CONTAINER port
      with no hostPort, so there is no host-level conflict. Checked, ruled out.
  **The "needs its own investigation" that used to close this entry is now OPTIONAL** —
  the target is up and the series are back. What remains is the unproven mechanism above,
  which only matters if it recurs. **The cost dashboard has not been revisited**: its
  host-utilisation row and the 25 W assumption were written while these series did not
  exist, and nobody has yet gone back to use them. That is a Phase 3 follow-up, not a bug.
- **Uncommitted work predating 2026-08-03 — one RESOLVED, one still open.**
    - `backend/tenants/k8s_provisioner.py` — **RESOLVED 2026-08-03, committed as 1cd1070.**
      It was indeed the isolation-gap fix. It was reviewed and, better, it had already been
      proven in production without anyone realising: `helpinghearts` was created through
      the UI while this file was dirty, so the running backend used it, and that tenant came
      up with both controls. Diffing its NetworkPolicy against Terraform's `rahul` policy
      showed them byte-identical apart from name, namespace selector and provenance labels;
      a settled-pod probe confirmed cross-tenant denial with a passing control call. The
      commit also extracts the tenant sizing constants — values unchanged, so it is a
      refactor for the existing tenants, not a resize. Note the 409 handling is deliberately
      a NO-OP (no patch, no replace) so it can never fight Terraform's copies of the same
      object names.
    - `package-lock.json` — **RESOLVED 2026-08-04. It was the stray, and it is deleted.**
      The open question was whether the root file was the frontend's real lockfile or an
      artefact of an npm run in the wrong directory. Answered by opening it rather than by
      reasoning: 84 bytes, 6 lines, `"packages": {}` — zero entries — and there is no
      `package.json` at the repo root at all. `npm` run from the root with no manifest
      leaves exactly that. Dated Jul 13.
      **The two files were never the same file.** `nexus-frontend/package-lock.json` is
      the real one — 14169 bytes, 30 package entries — and has been TRACKED in git the
      whole time, so the "does the frontend's lockfile belong in git" half of the question
      was already answered yes and needed no action.
      Guarded against recurrence at `.gitignore:31` with **`/package-lock.json`**.
      **The leading slash is load-bearing and must not be dropped:** unanchored, the
      pattern also matches `nexus-frontend/package-lock.json` and would start silently
      ignoring changes to the frontend's real dependency pin — green over nothing, hard
      rule #2. Proven in both directions rather than assumed: a recreated root lockfile is
      ignored (`git check-ignore` -> `.gitignore:31`), while the frontend lockfile stays
      un-ignored, stays tracked, and a real edit to it still shows as `M` in `git status`.
      `/package.json` is deliberately NOT ignored — `npm install` with no manifest creates
      only the lockfile, so that is the artefact actually seen here, and hiding a root
      `package.json` (which would be someone's deliberate choice) would be the same
      failure this file keeps running into.
- **Off-box backup target is GOOGLE DRIVE, not R2 (changed 2026-08-02).** R2 was
  specced and written up first, then abandoned at the credential step: creating an R2
  bucket requires a Cloudflare account with a **payment method**, and none was
  available. Drive was chosen because it is free with no card, and the 15 GB free tier
  dwarfs the ~10 MB steady state (730 KB/run x 14 days).
    - rclone remote name is **`gdrive`** and the script keys off exactly that string.
    - Scope is **`drive.file`**, deliberately NOT full `drive`. rclone can only see
      files it created, so `rclone lsd gdrive:` legitimately returns NOTHING at top
      level and that is not an error — do not "fix" it by widening the scope.
    - Nothing in backup-nexus.sh is backend-specific. Verified: the only rclone verbs
      used are `listremotes`, `copy` and `ls`, with no `--s3-*`, `--endpoint`,
      provider or region flag anywhere. Retargeting is a remote-name change only.
    - R2 may be revisited if a card ever becomes available; `nexus-ops/GDRIVE-SETUP.md`
      records both paths.
- **rclone shared client_id — MIGRATED 2026-08-04, commit 5e73112. Steps 1-7 DONE AND
  PROVEN; step 8 is PENDING and date-gated, not forgotten.** This was the single item
  that could silently un-close an otherwise-proven Phase 4: `gdrive` used rclone's SHARED
  Google Drive client_id, which Google is retiring **during 2026**, and every call printed
  the NOTICE saying so. The off-box leg now runs on a dedicated OAuth client_id via remote
  **`gdrive2`** — same Drive account, same `scope=drive.file`, and the script diff is one
  word (`RCLONE_REMOTE="${RCLONE_REMOTE:-gdrive2}"`, backup-nexus.sh:55).
    - **Steps 1-7, all complete:** (1) Google Cloud project + Drive API enabled;
      (2) OAuth client ID (Desktop app) created; (3) `gdrive2` built as a **PARALLEL**
      remote — `[gdrive]` was never edited in place, so rollback never depended on an
      undo; (4) `[gdrive]`'s block proven untouched by diff against the backups taken
      around the change (the only drift is an `access_token` rclone refreshed during the
      00:13 run, an hour before gdrive2 existed — `refresh_token`, `type`, `scope` and
      `team_drive` all unchanged); (5) round-trip integrity on gdrive2 — 4 KB of random
      data written, read back with `rclone cat`, sha256 matched, then purged and confirmed
      gone; (6) a FULL backup run via `RCLONE_REMOTE=gdrive2` env override **with the
      script untouched** (`20260804-005335Z`, 4/4 files off-box, `.ok` written, exit 0);
      (7) the default flipped in the script and committed.
    - **Step 8 — PENDING until roughly 2026-08-18: remove `[gdrive]` from rclone.conf and
      revoke its OAuth token.** Both remotes are still present (`rclone listremotes` ->
      `gdrive:`, `gdrive2:`). **This is deliberately date-gated, NOT an oversight.** With
      `scope=drive.file` each remote can only see files IT created, so **gdrive2 cannot
      read gdrive's older uploads** — deleting `[gdrive]` today would orphan every
      still-in-retention backup taken before the cutover. The last gdrive upload was
      `20260804-001359Z`; 14-day retention rolls past it around **2026-08-18**, and only
      then is the old remote safe to drop.
      **STILL PENDING as of 2026-08-04 — re-verified, not assumed:** `rclone listremotes`
      returns `gdrive:` and `gdrive2:`, and the oldest local run still in retention is
      `20260802-214137Z`, i.e. pre-cutover. Nothing has changed; the date gate holds.
      **When you do it, the failure mode is now LOUD rather than silent** — a slip that
      removes `[gdrive2]` fails the very next backup with a FATAL line naming the remote
      it looked for and listing what is actually configured (see the closed skip-not-fail
      gap above). That is the specific hazard the 2026-08-04 work was done to cover, and
      it is also the first entry in the failure handler's likely-causes list.
    - **Rollback is one word** — edit the default back, or set `RCLONE_REMOTE=gdrive` in
      the environment. Both verified to resolve correctly.
    - **Zero retirement notices on gdrive2, with a control** — the NOTICE grep was proven
      to still fire against `gdrive:`, so the clean result is a real negative and not a
      broken check. Same discipline as the bogus-password control: a check that cannot
      fail proves nothing.
    - Operationally relevant, and still true: that NOTICE goes to **stderr**, verified
      empirically. The script's `rclone ls | wc -l` file-count gate redirects
      `2>/dev/null` so the NOTICE cannot be miscounted as a file. If that redirect is ever
      removed, a short upload could satisfy the file-count check on the strength of a
      warning line. This mattered more while the shared client_id was in use, but the gate
      must keep the redirect regardless.
    - `nexus-ops/GDRIVE-SETUP.md` was SWEPT 2026-08-04 and now documents gdrive2, the
      4-file backup set, both remotes' config shape (secrets redacted), the step-8
      procedure with its "verify `[gdrive2]` survived" check, and the skip-not-fail gap
      below. Backup: `GDRIVE-SETUP.md.bak-20260804-*`.
    - **A missing remote did NOT fail the run — CLOSED 2026-08-04, commit 18c754c.**
      Kept because the shape of the bug is the reusable part.
      The gap: backup-nexus.sh's off-box block was `if <remote configured>; then ... else
      log SKIPPED; fi`. A revoked *token* failed loudly (`rclone copy` errors -> `fail`),
      but a remote that was absent, renamed, or mistyped in `RCLONE_REMOTE` took the else
      branch: it logged `off-box: SKIPPED` and `THIS BACKUP EXISTS ONLY ON THIS DISK`,
      wrote `offbox: NOT CONFIGURED — local only` to the manifest, and **exited 0 with
      `.ok` written**. The run counted as a SUCCESS, the timer stayed green, and the
      OnFailure handler never fired — nothing announced that the only copy of this data
      was one disk on a laptop. It was loud in the journal, which is why it survived
      review, but the journal is precisely the thing nobody watches succeed.
      The fix: an unusable off-box target is now FATAL. The three prerequisites (rclone
      binary, config, remote present) are checked **one at a time** so the FATAL line
      names WHICH one is wrong instead of listing three possibilities at 3am.
      **`ALLOW_LOCAL_ONLY=1` restores the skip as an opt-IN**, recorded in the manifest,
      so local-only is a decision someone made rather than one they inherited.
      **A pipefail trap worth keeping:** the remote lookup captures `listremotes` to a
      variable and matches with a here-string. Piping into `grep -q` lets grep exit on
      first match and SIGPIPE the writer, making the PIPELINE return 141 — which would
      fail a run whose remote is present and correct. A false alarm here is expensive: it
      fires the alert and teaches everyone to ignore it.
      **Still true and still the reason this mattered:** step 8 hand-edits rclone.conf,
      and a slip removing `[gdrive2]` instead of `[gdrive]` is exactly this failure. It
      now stops the run instead of silently downgrading it. **Verify off-box by grepping
      the manifest's `offbox:` line, never by the exit code** — that habit is still
      correct, because `ALLOW_LOCAL_ONLY=1` also exits 0.
- **BACKUP SET is FOUR files as of 2026-08-03, not three.** `nexus.tfstate` was added in
  commit 3fcdab0. It was an unrelated exposure found while scoping the drift detector:
  `*.tfstate` is gitignored and was in no backup set, so it existed in exactly one place
  on one laptop with every local `.bak` on the same disk. Losing it does not lose the
  cluster, but it ORPHANS every Terraform-managed resource — a later apply from empty
  state tries to CREATE ssmrv's 8 resources and the 16 netpol/quotas that already exist
  and collides on all of them. ~85 KB to carry, hours to reconstruct.
    - The copy is validated as parseable JSON **and** asserted to hold >0 resources
      before the run counts. A truncated state file restores as confidently as a good one.
    - **The off-box file-count gate went `>= 3` to `>= 4` in the SAME change** (now
      `EXPECT_FILES`). Leaving it at 3 would have let a run that silently dropped the new
      file still pass — the exact green-over-nothing the gate exists to prevent. **If you
      ever add a fifth file, raise `EXPECT_FILES` in the same commit.**
    - **Both were EXERCISED for the first time by the 00:13 run on 2026-08-04, not just
      written.** Commit 3fcdab0 landed on 2026-08-03 but the only backup that day ran at
      08:38:14Z — BEFORE it — and shipped 3 files with no tfstate line at all. The
      first run to carry the new file was `20260804-001359Z`, from the journal:
          00:13:59  === NEXUS backup 20260804-001359Z ===
          00:14:00  terraform state -> nexus.tfstate-20260804-001359Z.json
                    (11 resources, 85007 bytes)
          00:15:36  off-box OK: 4 files verified present on gdrive
          00:15:40  === OK: /home/orcab/nexus-backups/20260804-001359Z (804K) ===
      `Deactivated successfully`, 1min 40.955s wall clock, 23.1M peak. Run size went
      728K -> 804K, and the `>0 resources` assertion passed against a real 11-resource
      state. **This run was still on the OLD `gdrive` remote** — it proves the backup-set
      change, not the client_id migration; those are two separate things that happened
      about 40 minutes apart the same night.
- **BACKUP GAPS — deliberately accepted 2026-08-02, do NOT treat as oversights.**
  Phase 4 backs up `nexus_core` (pg_dump -Fc), the two .env files, and `nexus.tfstate`.
  That is a scoping decision backed by measurement, not laziness — see the Phase 4
  inventory. Three things are knowingly NOT backed up:
    1. **Prometheus TSDB (the only PV in the cluster, 5Gi, `local-path`, reclaim
       policy Delete).** Metrics history is NOT recreatable. Losing it resets the
       Phase 3 idle baseline and the Phase 4 cost-accounting input to zero. Accepted
       because it is observability, not tenant data. **This is the gap most likely to
       be quietly regretted** — if cost accounting ever bills from historical data,
       this becomes real and needs Velero or a Thanos/remote-write sidecar.
    2. **k3s SQLite datastore** (`/var/lib/rancher/k3s/server/db`, root-owned, so
       inspecting or backing it up is sudo-gated). Accepted because everything in it
       is reconstructable: ssmrv + all 8 netpol/quota from Terraform, the 7
       Django-owned workloads by re-running the provisioner against a restored DB,
       the 8 site ConfigMaps from `site_html` (hash-proven, see below), and the 8 TLS
       secrets from cert-manager's `nexus-selfsigned-issuer`. Rebuild cost is hours,
       not data.
    3. **Point-in-time recovery.** `archive_mode=off`, `wal_level=replica`, zero
       replication slots. A daily dump means up to 24h of loss. Turning on WAL
       archiving needs a Postgres restart (tenant-facing) and a repository to manage
       — deliberately deferred until "we have a verified restorable dump" was true,
       which it now is.
  **THE FIVE ORPHAN SCHEMAS ARE GONE — DROPPED 2026-08-07.** This entry used to say they
  were "explicitly left alone ... harmless". They were audited before removal and the
  "harmless" verdict turned out to be wrong in one specific, important way — see below.
  **`nexus_core` now contains exactly TWO schemas: `public` and `tilak`.** The database is
  12 MB. If you see any other schema, something created it.
  **What they were:** `acme`, `cyberdyne`, `cyberdynetwo`, `skynet`, `wayne` — 1752 kB, 50
  tables, 303 rows, all frozen at 2026-07-12/13, left by demo tenants whose rows were
  deleted without dropping the schema. Contents were Django scaffolding (permissions,
  content types, migration records) and no business data.
  **The audit before dropping — worth keeping, because "unreferenced" needed proving:**
  no `tenants_tenant` or `tenants_domain` rows, **no inbound cross-schema FKs** (the only
  cross-schema FK in the whole database is `tilak.django_admin_log -> public.accounts_tenantuser`,
  which survived the drop), no views, no functions, no non-default grants, no k8s objects,
  zero Prometheus series, nothing in cron or the systemd timers, nothing in `nexus-ops/`.
  **WHY THEY WERE NOT ACTUALLY HARMLESS — the finding that justified the drop.** `acme`
  held a live **superuser row** (`Orca`, `is_superuser`/`is_staff`/`is_active` all True,
  pbkdf2 hash, dated 2026-07-12), and `backend/tenants/management/commands/seed_dev_data.py`
  would have **silently adopted that schema** — see the silent-adoption gotcha under Known
  gotchas. A dormant superuser one management command away from being reachable at
  `acme.nexus.local` is not a housekeeping item. **Both halves were fixed: the command now
  refuses (commit 3e7d1b0) and the schemas are dropped.**
  **Recovery if ever needed:** every backup taken before 2026-08-07 21:35Z contains all
  five (390 TOC entries), plus a dedicated pre-drop dump at
  `~/nexus-backups/predrop-20260807-213515Z/` (537 TOC entries, verified with
  `pg_restore -l` before the drop ran). **That dump is DB-only** — no `.env`, no tfstate,
  no off-box copy — because `sudo systemctl start nexus-backup.service` cannot authenticate
  from the agent shell, so it was taken directly with `docker exec pg_dump`.
- **Secrets in plaintext — CLOSED 2026-08-02 (Phase 2 step 3).** The DB password is
  rotated and no longer appears in any tracked file. Remaining, accepted, NOT closed:
  the credential still lands in plaintext on disk in two gitignored 0600 files
  (backend/.env, infra/compose/.env), because the host-systemd + docker architecture has
  nowhere better to put it. See Recently completed.
- **Django SECRET_KEY was committed to git history — NEUTRALISED 2026-08-02 by rotation.**
  The key was hardcoded in settings.py:14 and pushed in commit a4580fb (Phase 1), so the
  OLD value is still readable in git history forever. That value is now dead: it was
  rotated out on 2026-08-02, so what history exposes no longer signs anything. The live
  key lives only in the gitignored backend/.env. NOTE: .env still holds an unrelated older
  `SECRET_KEY` with a DIFFERENT value — do not switch settings.py to that name, it would
  silently rotate the key again. SIMPLE_JWT sets no SIGNING_KEY, so this key signs every
  tenant's access/refresh tokens. History rewrite was NOT done and is not needed.
- **ALLOWED_HOSTS wildcard — CLOSED 2026-08-02.** settings.py declares six explicit entries
  and no `'*'`, fix-ip.sh can no longer put the wildcard back, and it is live and verified
  against the running service. See Recently completed. Remaining nit, low priority:
  `192.168.31.131` is in ALLOWED_HOSTS but is NOT a django-tenants Domain, so a request
  with that Host passes host validation and then 404s at tenant resolution. Pre-existing
  and harmless today (the frontend targets https://api.orcanexus.online); fix-ip.sh
  section 5 registers the detected IP as a public-schema Domain if it ever runs.
- **NEW TENANTS ARRIVE UN-ISOLATED — CLOSED 2026-08-03 (commit 1cd1070).** Kept here
  because the history explains why the fix is shaped the way it is.
  The gap: the Django path created namespace + Deployment + Service + HPA + Ingress, but
  NetworkPolicy and ResourceQuota were Terraform-owned via `var.isolation_only_tenants`, so
  any tenant created through the platform UI — the headline "instant deploy" feature — was
  reachable cross-tenant and unbounded on cpu/memory until a human edited terraform.tfvars
  and applied. Nothing warned; the UI reported success. Proven live twice: a probe from
  tenant-tilak reached the freshly created tenant-rahul on HTTP 200 (2026-08-02), and the
  throwaway `hosttest` tenant came up with neither control the same day.
  The fix: `ensure_tenant_isolation()` in k8s_provisioner.py now creates both objects
  BEFORE the workload, so a tenant is never briefly reachable during provisioning.
  Proven by `helpinghearts` — see "Isolation phase".
  **What is NOT closed:** this fixed CREATION only. **Deletion still drifts** — removing a
  Terraform-codified tenant through the UI leaves phantom resources in Terraform state, as
  `umbrella` did on 2026-08-03. And the dual-path problem is untouched: Django still owns
  namespace/Deployment/Service/HPA/Ingress/cert for 7 of 8 tenants, so `terraform plan`
  reporting clean still does NOT mean Terraform could rebuild the platform.
  Also still true, and the reason a UI-created tenant is not fully "known" until someone
  acts: it lands in neither Terraform map, and **`terraform plan` says "No changes" over a
  completely untracked tenant** — it only compares CONFIGURED resources to reality, so an
  unconfigured tenant is not a discrepancy, it is invisible. That is exactly what happened
  with helpinghearts. Adding a new tenant is still a manual edit in two places:
  `isolation_only_tenants` in terraform.tfvars (plus a `terraform import`) and
  `REAL_TENANTS` in backend/infra/views.py.
- **backend/verify_secretkey.sh proves CONTINUITY, not ROTATION — do not trust it for a
  rotation.** Its section 3 mints a token with the CURRENTLY-loaded key and presents it to
  a server running that same key, so after a rotation it mints with the NEW key, gets a
  200, and prints ">>> signature accepted — key is UNCHANGED". It reports a successful
  rotation as a failed one. It was written for the env-var move, where continuity was the
  goal. To prove a rotation you must capture a token signed with the OLD key BEFORE
  restarting, then present that saved token after (see the 2026-08-02 rotation under
  Recently completed). Its earlier `curl -o /tmp` bug is fixed — responses are captured
  in-memory, so the bogus "HTTP 000 = service down" reading is gone. Sections 1, 2 and 4
  (service state, auth endpoint serving, log errors) are still fine as-is.
  → rewrite into a rotation-aware script when convenient. Low priority.
- **nexus-ops/fix-ip.sh reverts the ALLOWED_HOSTS fix.** Its section-2 Python block does a
  full-line `re.sub` on ALLOWED_HOSTS and writes a literal ending in `'*'` — it is not an
  append. So once ALLOWED_HOSTS is tightened, the next run of fix-ip.sh (i.e. the next
  network change) silently puts the wildcard back, and prints "ALLOWED_HOSTS updated" as
  if it succeeded. Patch fix-ip.sh in the SAME change that tightens settings.py, not after.
  Committed as-is in 5ed72ac (honest current state). → Phase 2, with ALLOWED_HOSTS.
- **docker-compose POSTGRES_PASSWORD in plaintext — CLOSED 2026-08-02.** Both compose
  files (there were TWO, not one — `docker-compose.yml` AND `docker-compose.dev.yml`, the
  latter never previously logged here) now use
  `POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?set POSTGRES_PASSWORD in infra/compose/.env}`.
  The `:?` form is load-bearing: compose ABORTS when the value is missing instead of
  falling back to a default, so a rebuilt volume can never silently get a wrong password.
- **Postgres is published on 0.0.0.0:5432 — still open, accepted, worth revisiting.**
  `docker port nexus_postgres` -> `0.0.0.0:5432` and `[::]:5432`, so the DB is reachable
  from any host on the LAN, and `nexus_admin` is a SUPERUSER (`rolsuper=t`). This is why
  the 2026-08-02 password rotation mattered rather than being hygiene. Binding to
  `127.0.0.1:5432` would close it, since the only consumer is the backend on the same
  host — but that would break the compose `backend` service if it is ever actually run
  (it is currently defined and NOT running). Not changed as part of Phase 2.
- **HISTORICAL (ssmrv deleted 2026-08-05) — redeploying a TERRAFORM-WORKLOAD-OWNED tenant
  through the Django/platform path re-wedges it.** ssmrv's workload was Terraform-owned, but
  `k8s_provisioner.py` patches the same Deployment and added its own container
  (`{schema}-app`, `nginx:alpine`, port 80). That container could not run under the
  Terraform pod-level `securityContext` (runAsUser 101) and CrashLoopBackOffed, wedging the
  rollout — exactly what happened 2026-07-30..08-02. Recovery was `terraform plan`/`apply`.
  **`var.tenants` is EMPTY today so nothing can hit this right now**, but any tenant later
  added to it inherits the trap. See the dual-path bullet under STOPPED HERE for how the
  shape has changed since.
- **Quotas reject pods that declare no resources — check any new pod spec.** Every tenant
  namespace now has a ResourceQuota setting `requests.*`, so Kubernetes Forbids any pod
  without requests AND limits for both cpu and memory. This already bit the surge load
  generator (fixed) and the isolation probe pods (documented workaround in the Isolation
  phase section). Anything new that creates pods in a tenant namespace must declare
  resources or it will be silently rejected — the parent object is created fine, only the
  pod is refused.

## Build plan (phases — do in order, verify each before next)
1. Observability — Prometheus + Grafana, per-tenant dashboards. (DONE — see Recently completed)
2. Secrets management — plaintext creds out of git. (DONE 2026-08-02, all 3 steps.
   Scope note: delivered WITHOUT k8s Secrets, on purpose — neither the backend nor
   postgres runs in k8s, so a Secret would have had no reader. See STOPPED HERE.)
3. Scale-to-zero + cost accounting (AWS-equivalent-cost dashboard).
   Scope: **SPLIT — cost accounting DONE 2026-08-03, scale-to-zero PAUSED on purpose.**
   Cost dashboard is live at `/cost` (commit 84eb3e5), H1-H13 honesty checkpoints rendered.
   Range is **$37.44-$141.10/mo at today's ONE tenant**; the 8-tenant pilot figure was
   $51.75-$259.86/mo. Both are real and they are not interchangeable — see the three-number
   breakdown under STOPPED HERE before quoting either. Traefik metrics pipeline is
   live and proven. Scale-to-zero mechanism was NOT chosen and NOTHING was installed —
   the economics are net-negative at ~2.6 millicores of total idle draw, and the
   per-tenant 503 blind spot rules out the cheap polling-controller option. Revisit when
   tenant workloads are heavy enough that reclaiming idle capacity is worth a component.
   Full reasoning in STOPPED HERE. **This phase is deliberately NOT marked closed** — the
   scale-to-zero half is parked, not delivered, and calling it done would be the same
   green-over-nothing failure as hard rule #2.
4. Backups & restore — scheduled per-tenant schema dumps + one-click restore.
   Scope: **DONE 2026-08-02 and CLOSED.** pg_dump -Fc of nexus_core on a timer + both
   .env files, off-box to Google Drive via rclone (`gdrive:`), **restore proven by an
   actual test restore**. R2 was specced first and abandoned — it needs a Cloudflare
   account with a payment method. Three gaps deliberately accepted (Prometheus TSDB, k3s
   SQLite datastore, point-in-time recovery) — see BACKUP GAPS under Known issues.
   RISK RETIRED 2026-08-04: the shared-client_id deadline is closed. The off-box leg now
   runs on the dedicated OAuth client_id via remote `gdrive2`, proven by an unattended
   timer run at 08:09:29Z with zero retirement notices. One cleanup step remains (drop
   `[gdrive]`, revoke its token) and is date-gated on retention — see Known issues.
5. File/media storage — writable per-tenant volume (also solves large media like videos).
6. Isolation + CI/CD security gates — NetworkPolicy+quotas for all tenants (canary on demo2
   first), verify SAST/SCA/IaC scanning fail builds on findings.
   Scope: **CLOSED 2026-08-05 — both halves.** The CI/CD half was already proven to fail a
   build on a real finding (see "CI security gates" below).
   Isolation: **CLOSED ON 2026-08-05 EVIDENCE, at eight-tenant scale** — all eight tenants
   had both controls, codified in Terraform, with enforcement **probe-verified across THREE
   consecutive boots including one deliberate reboot** (04:03Z, capture-gated). That series
   — not any single run — is what met the acceptance criterion this entry previously set:
   enough boots to distinguish "fixed" from "got lucky". Evidence table at the top of this
   file. Re-proven bidirectionally 2026-08-07 against a second tenant.
   **Closed on the criterion, NOT on an explanation. Read this before treating it as
   settled.** The mechanism of the 2026-08-04 inert-chain failure is still unknown, and
   both leading candidates (the two-manager WiFi fight; dual-stack node identity) have now
   each been observed PRESENT while isolation worked, so neither is the cause. What makes
   the closure defensible rather than optimistic is that a **working-state iptables capture
   now exists** to diff a future failure against, which is the one thing that was missing.
   **⚠ THE PHASE IS CLOSED AND THE PROBE WORKS AGAIN, BUT NOTHING RUNS IT AUTOMATICALLY.**
   Through the single-tenant window (2026-08-07 to 2026-08-19) this signal was OFFLINE
   twice over — no cross-tenant target, and a script that returned a false green. **Both
   are resolved**: five tenants exist and the script was fixed in 61f44c0, with today's run
   returning a real ENFORCED verdict. **What is still missing is the schedule.** The
   standing instruction is unchanged and still manual: run
   `nexus-ops/probe-isolation.sh` after a boot before treating isolation as live. Making it
   periodic is still unbuilt, and it is still the only check that can see this failure.
   RISK — Traefik selector stability: the NetworkPolicy Traefik exception matches label
   `app.kubernetes.io/name=traefik`, which is Helm-assigned (chart traefik-40.1.3). A Helm
   upgrade that relabels Traefik would silently 502 every tenant carrying this policy —
   silently, because the policy stays valid and the pods stay healthy; only the match
   stops matching. **At one tenant this is a smaller blast radius but the same defect** — a
   relabel takes `tilak` down, and would take every future tenant down with it. A more
   stable selector is worth doing, and the reachability probe must be re-run after any
   Traefik chart upgrade.
7. Front-end polish to production/premium tier.
(Deferred, own phase: converge dual provisioning path onto Terraform.)
   Groundwork landed 2026-08-03: the drift detector (commit 3fcdab0) makes the divergence
   VISIBLE and measurable before anything is converged. Scoping found a hard blocker for
   full convergence worth knowing up front — **`kubernetes_manifest` does not support
   `terraform import`**, and the per-tenant cert is a `kubernetes_manifest` (main.tf:388),
   so convergence is not a pure import exercise and needs that resource restructured.
   Backlog if it is ever attempted: ~42 imports (7 tenants x 6 resources), against a clean
   seam at the isolation objects and a messy one at the workload (Django patches
   Deployments operationally, site ConfigMaps are Django-owned by design, HPA needs
   ignore_changes, Checkov needs a literal image digest per tenant).

## Verification standard
A capability counts only if it can be proven from a terminal. After each change, provide the
exact command that confirms it works (kubectl get, curl, psql \dn, etc.). A phase is done when
verified, not when it looks done.

## Isolation phase — ROLLOUT COMPLETE (2026-08-02); ROSTER NOW ONE TENANT (2026-08-07)
> **⚠ THE "yes, proven" COLUMN DESCRIBES OBJECTS PLUS A POINT-IN-TIME MEASUREMENT. It is
> NOT a statement about the current boot, and as of 2026-08-07 it CANNOT BE.** The
> NetworkPolicy exists and its spec is correct — that part is stable and has never been the
> failure mode. **Enforcement was ABSENT on 2026-08-04, passed on three consecutive boots
> 2026-08-05, and was last proven 2026-08-07; the mechanism of the 2026-08-04 failure is
> still unexplained.** See the warning at the top of this file.
> **The old instruction here was "re-run `nexus-ops/probe-isolation.sh` before believing
> any row in this table". THAT IS NO LONGER AVAILABLE:** one tenant means no cross-tenant
> path to probe, and the script is separately broken. **So the table below is currently
> unfalsifiable — treat it as a record of objects, and isolation behaviour as UNKNOWN.**

**CURRENT ROSTER — FIVE TENANTS (2026-08-19):**

| tenant | NetworkPolicy | ResourceQuota | codified in Terraform |
|--------|---------------|---------------|-----------------------|
| tilak  | yes, probe-verified as a TARGET | yes | yes |
| pratap | yes, probe-verified as a TARGET | yes | **NO** |
| dinesh | yes, probe-verified as SOURCE (control 200) | yes | **NO** |
| paveen | yes, probe-verified as a TARGET | yes | **NO** |
| vinay  | yes, probe-verified as a TARGET | yes | **NO** |

"probe-verified as a TARGET" means a call from `dinesh` to it was refused with `rc=7` on
2026-08-19 — real enforcement evidence, not object existence. **No tenant here has been
verified as a SOURCE except `dinesh`**, so the reverse direction is untested at this
roster; see the top of the file for why that is the obvious next probe.

**HISTORICAL — the eight-tenant roster, all probe-verified 2026-08-03, ALL NOW TORN DOWN
(2026-08-05, commit 6d8e2d5).** Kept because the rollout method and the evidence standard
are the reusable parts, and because the 2026-08-05 three-boot series was measured against
exactly this roster:

| tenant        | NetworkPolicy | ResourceQuota | codified in Terraform |
|---------------|---------------|---------------|-----------------------|
| ssmrv         | yes, proven   | yes, proven   | yes                   |
| demo2         | yes, proven   | yes, proven   | yes                   |
| tilak         | yes, proven   | yes, proven   | yes  (**still live**) |
| chaitanya     | yes, proven   | yes, proven   | yes                   |
| helpinghearts | yes, proven   | yes, proven   | yes (imported 08-03)  |
| testing       | yes, proven   | yes, proven   | yes                   |
| jb            | yes, proven   | yes, proven   | yes                   |
| rahul         | yes, proven   | yes, proven   | yes                   |

(`umbrella` was in this table and was DELETED 2026-08-03 via the UI. Its row is gone and
its two phantom Terraform resources were `state rm`'d — see "Live tenants" above.)
(`aipets` never appeared in this table — it lived ~8h on 2026-08-07, arrived already
isolated from the Django provisioner, and provided the last genuine cross-tenant proof.)

**helpinghearts — the first tenant that did NOT need this rollout (2026-08-03).** Created
through the platform UI, it arrived with both controls already in place because the Django
provisioner now emits them (commit 1cd1070). Its NetworkPolicy spec is byte-identical to
Terraform's, apart from provenance labels — verified by diffing the live object against
`rahul-deny-cross-tenant`: only the name, the namespace selector, and the
`managed-by`/`provisioned-by` labels differ, both ingress rules match exactly.
  Verified by (settled-pod method):
    curl -H "Host: helpinghearts.orcanexus.online" http://10.43.240.242/  -> HTTP 200
    settled pod in tenant-tilak -> http://10.43.205.48/   -> blocked, curl exit 7
    same pod -> its own svc 10.43.254.95                  -> HTTP 200 (control)
  Imported into `isolation_only_tenants` on 2026-08-03. The import planned at **0 to add**
  — nothing to create, which is the point — then a relabel was applied from a saved plan
  the same day, so this is now FULLY CODIFIED and `terraform plan` is clean. **The quota
  spec and BOTH netpol ingress rules were unchanged by that apply**, which is the real
  proof that the Django path reproduces main.tf section 9's arithmetic exactly. Same
  shape as the demo2 import below. Details and the review method under Known issues.
  **Isolation re-proven AFTER the apply, not assumed** — the whole point of touching a
  live tenant's policy is that Terraform's state agreeing with itself proves nothing about
  behaviour:
    curl -H "Host: helpinghearts.orcanexus.online" ... x3      -> 200 200 200
    settled pod in tenant-tilak -> http://10.43.205.48/        -> blocked, curl exit 7
    same pod -> its own svc 10.43.254.95                       -> HTTP 200 (control)
    same pod -> ssmrv 10.43.8.103                              -> blocked (control 2)
    settled pod INSIDE tenant-helpinghearts -> own svc x4      -> 200 200 200 200
  That last one is the one that matters: the applied change wrote to `spec`
  (`pod_selector.match_labels: null -> {}`), and a bad podSelector would strangle the
  tenant's own pod-to-pod traffic while the site still served 200 through Traefik — a
  failure that looks perfectly healthy from outside. It does not.

**demo2 (canary) — DONE 2026-08-02.** Both controls are live, codified and proven.
`demo2-quota` was created by Terraform; `demo2-deny-cross-tenant` was imported so state
matches the live object (the apply only relabelled it to `provisioned-by=gitops` and
normalised an empty `pod_selector` — both ingress rules were untouched, so the verified
behaviour never changed). Declared in main.tf section 9 via `var.isolation_only_tenants`,
which codifies ONLY the netpol+quota and deliberately does not claim the Django-owned
workload.
  Verified by:
    kubectl get resourcequota -n tenant-demo2   -> demo2-quota, pods 2/15, cpu 100m/500m
    curl -H "Host: demo2.orcanexus.online" http://10.43.240.242/   -> HTTP 200
    probe from tenant-tilak -> http://10.43.65.54/                 -> HTTP 000 (denied)

  Sizing note: at HPA max (10 pods) the quota's requests.cpu (500m) and requests.memory
  (640Mi) are consumed EXACTLY, with zero headroom. The `pods = max+5` slack is real but
  the CPU/memory ceilings bind first, so a rolling update while pinned at max replicas
  would be blocked. Not hit in practice (demo2 sits at 2), and it matches ssmrv's proven
  sizing, so it was kept for consistency — revisit if any tenant actually runs near max.

**The five remaining tenants were rolled 2026-08-02**, one at a time in the order
chaitanya → umbrella → testing → jb → tilak (tilak last: it carries the /my-site demo
login and the live game). Each was added to `isolation_only_tenants` in terraform.tfvars,
planned to a saved plan (exactly `2 to add` each time), applied, and both probes re-run
before starting the next. All seven pass. `terraform plan` is clean — state matches the
cluster.

**rahul was isolated later the same day (2026-08-02), after the rollout had closed.** It
was created by hand through the platform UI and arrived with neither control — see the
structural gap under Known issues. Same procedure: added to `isolation_only_tenants`,
planned at exactly `2 to add, 0 to change, 0 to destroy`, applied from the saved plan,
`terraform plan` clean afterwards.
  Pre-flight worth repeating for any future tenant: confirm the pods ALREADY declare
  resources before adding a quota. rahul's declared requests 50m/64Mi limits 200m/128Mi,
  identical to tilak. Had they declared none, the quota would have left the running pods
  alone but blocked every future rollout and HPA scale-up.
  Verified by (settled-pod method — see below):
    curl -H "Host: rahul.orcanexus.online" http://10.43.240.242/   -> HTTP 200 (x3)
    settled pod in tenant-tilak -> http://10.43.234.6/             -> blocked, curl exit 7
    same pod -> its own svc 10.43.254.95                           -> HTTP 200 (control)
    same pod -> ssmrv 10.43.8.103                                  -> blocked (control)
    settled pod INSIDE tenant-rahul -> http://10.43.234.6/         -> HTTP 200 (x4)
  That last one matters: it proves the same-namespace ingress rule works and the policy is
  not silently strangling the tenant's own pod-to-pod traffic while still serving 200
  through Traefik — the failure mode main.tf section 9 warns about.

Verification probes (per tenant, both must pass):
    curl -s -o /dev/null -w '%{http_code}\n' \
      -H "Host: <t>.orcanexus.online" http://10.43.240.242/              -> expect 200
    SETTLED probe pod in tenant-<other> -> http://<t-svc-ip>/            -> expect blocked

### The probe recipe — USE THE SETTLED-POD FORM (corrected 2026-08-02)
Two independent traps. The first was known; the second invalidated the method used for the
whole original rollout and was only caught when isolating `rahul`.

**Trap 1 — quotas reject pods with no resources.** Every namespace has a quota setting
`requests.*`, so a bare `kubectl run probe --image=curlimages/curl` is Forbidden. This
kubectl (v1.36.2) has no `--requests`/`--limits` flags, so resources must go via
`--overrides`.

**Trap 2 — a BRAND-NEW pod returns 000 whether or not a policy denies it.** The old recipe
put curl in the container `args`, so it ran the instant the container started, before the
CNI had programmed NetworkPolicy rules for that pod. 000 therefore meant EITHER "denied"
OR "the pod wasn't ready yet", and nothing distinguished them. This produced a real false
alarm: rahul's own intra-namespace traffic was reported blocked when it was fine — from a
settled pod the same call returns 200.

Correct form: sleep the container, WAIT for Ready, then exec. And ALWAYS include a control
call to the pod's OWN service in the same run — without it, "denied" and "my probe pod is
broken" look identical.

    kubectl run persist -n tenant-<src> --restart=Never --image=curlimages/curl --overrides='
    {"spec":{"containers":[{"name":"probe","image":"curlimages/curl",
      "command":["sleep","300"],
      "resources":{"requests":{"cpu":"50m","memory":"64Mi"},
                   "limits":{"cpu":"200m","memory":"128Mi"}}}]}}'
    kubectl wait --for=condition=Ready pod/persist -n tenant-<src> --timeout=60s
    sleep 10
    # the test:
    kubectl exec persist -n tenant-<src> -- curl -m 8 -s -o /dev/null -w '%{http_code}\n' http://<other-svc-ip>/
    # the control (MUST be 200, proves the probe pod's networking works):
    kubectl exec persist -n tenant-<src> -- curl -m 8 -s -o /dev/null -w '%{http_code}\n' http://<own-svc-ip>/
    kubectl delete pod persist -n tenant-<src>

Reading the result: a denied call fails to connect, so `kubectl exec` exits **7**
(CURLE_COULDNT_CONNECT). Wrap in `sh -c '...; echo "exit=$?"'` if the exit code is needed
explicitly.

**TRAP 3 — `%{http_code}` DOES print `000` on a denial when `-o /dev/null` is used, and
this file previously said it prints NOTHING. CORRECTED 2026-08-05.** Both forms exist and
the difference is not cosmetic:
    curl -m 8 -s -w '%{http_code}' http://<ip>/                -> denial prints nothing
    curl -m 8 -s -o /dev/null -w '%{http_code}' http://<ip>/   -> denial prints "000"
**DECIDE ON THE EXIT CODE, NEVER ON EMPTINESS.** A blocked-detection written as
`[ -z "$code" ]` classifies every blocked call as REACHED and reports working isolation as
broken. That is not hypothetical — it happened on 2026-08-05 in
`nexus-ops/probe-isolation.sh`, which twice reported `*** ISOLATION IS NOT ENFORCED ***`
against a cluster that was enforcing correctly, with `rc=7 code=000` visible in its own
output. Caught only because the per-call detail lines were made visible; the verdict line
alone looked entirely plausible and matched what the reader already expected.
**This is hard rule #2 inverted — red over green — and it is just as dangerous.** A false
alarm on a security control burns a maintenance window and teaches everyone to distrust
the one probe that can see this failure. Correct test:
    reached  = rc == 0 AND code non-empty AND code != "000"
    blocked  = anything else

The original seven tenants were rolled using the racy form. Their denials were re-confirmed
2026-08-02 with the settled-pod method (tilak -> rahul and tilak -> ssmrv both blocked,
while tilak -> its own svc returned 200 from the same pod), so the results stand — but the
recipe that produced them did not constitute proof.

**Service IPs — LIVE: `tilak 10.43.254.95` and nothing else.**

**⚠ EVERY IP BELOW IS DEAD. This list is the single most dangerous stale thing in this file
and it is kept only so a future reader RECOGNISES these addresses rather than trusting
them.** chaitanya 10.43.87.16, helpinghearts 10.43.205.48, testing 10.43.209.107,
jb 10.43.83.75, ssmrv 10.43.8.103, demo2 10.43.65.54, rahul 10.43.234.6, umbrella
10.43.171.206, aipets 10.43.86.203. All torn down; none of them route.
**Curling any of these returns `rc=28` and `code=000`, which is trivially misread as
"blocked".** That is precisely the bug now sitting in `probe-isolation.sh` — it still
targets `ssmrv 10.43.8.103` and `demo2 10.43.65.54` and scores the timeouts as enforced
isolation. **Never write an isolation test against a hardcoded IP; resolve the target from
the live cluster, and require `rc=7`, never merely a non-200.**

## CI security gates — PROVEN 2026-08-02
The gates block a bad change. Demonstrated as a controlled experiment, not an assertion:

| run | ref | Checkov | verdict |
|-----|-----|---------|---------|
| 4 | main, clean            | 30 passed / 0 failed | **success** |
| 5 | PR #1, privileged container | 27 passed / 3 failed | **failure** at Security Scan |

Run 5 added `privileged = true` + `allow_privilege_escalation = true` to the tenant
deployment. Checkov failed it on CKV_K8S_16, CKV_K8S_20 and CKV_K8S_22; Plan and Apply
were skipped. **Validate passed in both runs**, which is the point — the change was valid
Terraform, so it was the security gate that stopped it, not a syntax error. PR #1 was
closed and the branch deleted; main is back to 30/0.

Reproduce either side locally with the exact image CI uses — no push needed:
    docker run --rm -v "$PWD:/src" -w /src ghcr.io/bridgecrewio/checkov:3.3.8 \
      -d terraform/ --framework terraform --quiet --compact
    docker run --rm -v "$PWD:/src" -w /src aquasec/trivy:latest \
      config terraform/ --severity CRITICAL,HIGH --exit-code 1

### What had to be fixed to get there
The pipeline had **never been green** — it failed on every run since it was written, so
the gate's signal was meaningless and the Apply job had never once executed.
- Four real Checkov findings on `tenant_app["ssmrv"]`, all now remediated: read-only root
  filesystem (with memory-backed emptyDirs at /tmp and /var/cache/nginx — the only paths
  nginx-unprivileged writes), `imagePullPolicy: Always`, and the image pinned by digest.
- The digest must be spelled out **literally in terraform.tfvars**, not left to the
  `optional()` default in variables.tf. Checkov cannot resolve a default through a
  `for_each` over a map variable and still sees a blank image. Useful side effect: a
  tenant added without an explicit image now fails the scan.
- The SARIF upload step had no `continue-on-error`, so its failure (code scanning needs
  GitHub Advanced Security, which this private repo lacks) aborted the job and **skipped
  both Trivy steps** — a missing licence was silently switching off two real gates.

### GitOps apply path is parked, and why (do not "fix" by flipping the flag)
`plan` and `apply` are gated behind repo variable `GITOPS_CLUSTER_ACCESS`. Three real
prerequisites are missing, all verified 2026-08-02:
1. **State** — `backend "local"` and `*.tfstate` is gitignored, so a runner starts EMPTY
   and `apply -auto-approve` would try to CREATE every live tenant (one today). Needs a remote
   backend.
2. **Reachability** — the k3s API server is `https://127.0.0.1:6443`. No hosted runner can
   reach it. Needs a self-hosted runner on the node.
3. **Credentials** — `secrets.KUBECONFIG` does not exist (the repo has zero secrets), so
   the step writes an empty kubeconfig.
Also: the `production` environment has **no protection rules** — add a required reviewer
before enabling, or `-auto-approve` runs unattended against live tenants.
Until then, every apply is run by a human from the node. That is the honest delivery model.

## Recently completed
- **Two silent-failure bugs fixed, both with tests proven able to FAIL (2026-08-19).
  Commit 61f44c0.** Backup: `CLAUDE.md.bak-20260819-123254`. Same root failure in both —
  a check that could not fail — and the same remedy: make the failure path report, then
  drive the check into that path and watch it report.
    - **`nexus-ops/probe-isolation.sh`** — the false green. Full write-up at the top of
      this file; test `nexus-ops/test-probe-classifier.sh`, 43 checks, **12 failures
      against the pre-fix script**.
    - **`/api/security/status`** — returned `ok:true` with null ban counts on every single
      call. **There were TWO silent paths, not the one that was known:** the bare
      `except Exception: pass`, and an `if r.returncode == 0` that quietly skipped the
      parse on a non-zero exit. **The second is the one that actually fired**, every time:
      `fail2ban-client` needs root for `/var/run/fail2ban/fail2ban.sock` (`srwx------
      root:root`) and the backend is unprivileged, so it exits 255 with "you must be root".
      The endpoint had **never once returned a real number** while reporting success.
      Now `ok` means the answer is KNOWN, the real stderr is returned, and `privileged_gap`
      names the limitation and points at `/api/security/posture`, which answers the same
      question from the readable log without root. Same convention as drift and posture.
      Test `nexus-ops/test-security-status.py`, 40 checks, **24 failures against the
      pre-fix view**. Verified against the RUNNING service, not just the test:
      `curl localhost:8000/api/security/status` -> `ok:false` with the live exit-255 text.
    - **Both test suites carry a CONTROL that runs the OLD implementation and asserts it
      returns the WRONG answer**, so neither can pass vacuously. That is the discipline
      from `test-security-posture.py`, and it is the reason these two fixes are trusted
      rather than believed. **A test written for a silent-failure bug must survive the
      failure it tests for** — the first draft of the status test died on `KeyError:
      'error'` against the buggy payload and hid every remaining assertion; it reads the
      field defensively now.
- **Tenant pods hardened to a high uid, no SA token, RuntimeDefault seccomp — APPLIED TO
  LIVE ssmrv (2026-08-04). Commits d9516a3 (code) and 0ef8166 (apply + baseline).**
  Backups: `backend/tenants/k8s_provisioner.py.bak-20260804-212642`,
  `terraform/main.tf.bak-...`, `nexus-ops/test-provisioner-spec.py.bak-...`,
  `nexus-ops/ssmrv-handoff-baseline/deploy.yaml.bak-20260804-215100`,
  `terraform/nexus.tfstate.bak-20260804-214246-prehardening` (11 resources).
  Closes the last three Checkov findings on the rendered tenant manifests:
  **87 passed / 3 failed -> 90 passed / 0 failed.** CKV_K8S_40 (uid under the
  host-collision range), CKV_K8S_38 (SA token), CKV_K8S_31 (seccomp). `terraform/` stays
  **30/0**, so CI is unaffected.
  **`TENANT_RUN_AS_UID = 10101`, and fsGroup MUST track it.** The tmpfs emptyDirs are the
  only writable paths under a sealed rootfs and Kubernetes group-owns them to fsGroup.
  Raising one without the other makes /tmp unwritable and nginx dies with
  `[emerg] mkdir() "/tmp/proxy_temp" failed (13: Permission denied)` — the 2026-07-30
  nginx:alpine wedge signature. **Proven by a deliberate CONTROL run that reproduced that
  exact error**, so the passing case is a real negative. Verified before writing any code
  by running the digest-pinned image at uid 10101 with sealed rootfs, cap-drop ALL and
  tmpfs mounted root:10101 mode 0770 -> serves 200.
  **Seccomp uses the `seccompProfile` FIELD, never the
  `seccomp.security.alpha.kubernetes.io/pod` annotation.** Checkov 3.3.8 accepts the
  annotation, but Kubernetes REMOVED it in 1.25 and now ignores it — it would turn the
  check green over a control that does not exist. Same trap family as hard rule #2.
  **terraform/main.tf section 4 moved in the SAME commit and that was not optional** — it
  declares `run_as_user` for ssmrv, so changing only the provisioner would have left
  Terraform reverting Django's patch on every apply, the two paths fighting over one field.
  Applied from a saved plan per hard rule #3, reviewed leaf-by-leaf from
  `terraform show -json` first: 1 resource, action `update`, `replace_paths` empty, no
  create/delete anywhere, exactly 5 changed leaves. Image, container_port,
  read_only_root_filesystem and replicas proven UNCHANGED, so this carried none of the
  port-move ordering hazard. A second apply correctly refused with `Saved plan is stale`.
  Verified at RUNTIME, not from the spec — this is the part that matters:
    `id` in the container            -> uid=10101
    /var/run/secrets/.../serviceaccount -> No such file or directory
    /proc/1/status                   -> `Seccomp: 2` (filter mode), 1 filter
    touch /etc/probe (control)       -> Read-only file system
    /tmp/nginx.pid owned 10101:10101 -> the fsGroup coupling working
  Drift detector CLEAN after (signal1 CLEAN, signal2 exit=0 "No changes"), on both
  `check_drift` and the live endpoint. Spec test 60/60, 8/8 tenants 200.
  **DOWNTIME WAS NOT ZERO — measured, not assumed, and this is a PLATFORM property worth
  keeping.** A 7Hz probe through Traefik across the rollout: **710 samples, 3 failures
  (0.42%)** — one 502 and two connection failures, all inside the 33s rollout, 500 clean
  samples after. Each was isolated between 200s, so sub-second rather than a window.
  Cause is pod TERMINATION, not startup: `terminationGracePeriodSeconds: 30` with **no
  preStop hook**, so endpoint removal races container shutdown and Traefik briefly forwards
  to a pod that has stopped accepting connections. `maxUnavailable` rounds to 0 and did its
  job; it cannot cover the endpoint-propagation gap. **This is NOT specific to this change
  — no tenant has a preStop hook, so EVERY pod roll behaves this way, including an ordinary
  UI site-HTML edit.** A ~5s preStop sleep would close it.
  **A limit was found in the test's own mechanism and is recorded in the file:**
  `test-provisioner-spec.py` compares against the COMMITTED baseline, not the cluster, so
  applying alone does NOT make its `PENDING_APPLY` allowlist fail — re-capturing the
  baseline is what does. Do both in the same change.
- **Tenant dashboard card wired to REAL state — three constants replaced (2026-08-04).
  Commit 3624a7e.** Backups: `nexus-frontend/app/tenants/page.jsx.bak-20260804-151605`,
  `backend/tenants/models.py.bak-20260804-154043`, `serializers.py.bak-...`,
  `nexus-frontend/lib/api.js.bak-...`.
  The card on `/tenants` had four fields and **three of them were decoration** — the UI
  asserting things nothing checked. All three were found by reading the code after a
  question about why tenant icons were different colours; none had ever been logged here.
    1. **Status dot was hardcoded.** Literally `<div className="st"><i />Running</div>` —
       green, for every tenant, unconditionally. Django has maintained a real `status`
       the whole time (`serializers.py:45,52` -> `provisioning`, `:77` -> `active`) and
       the page never read it. Now mapped, with **no `|| 'active'` fallback** — a missing
       status renders grey UNKNOWN, never green, which was the entire point.
    2. **Pod count was fabricated.** `pods: t.pods || 2`, where `pods` is **not in the
       serializer's field list at all**, so `t.pods` was always `undefined` and every card
       printed a hardcoded **2** forever. It went unnoticed because HPA `minReplicas` is 2
       and everything idles at 2, so the fake and the truth coincided. The surge test drove
       `testing` to 3 replicas and the card would still have said 2.
    3. **Emoji picker never persisted.** THREE independent breaks, all of which had to be
       fixed for one round trip: `createTenant()` had no `logo` argument so the choice was
       never sent, there was no column to hold it, and the list view hardcoded `e: '🏢'`.
  **SCHEMA `isolated` and TLS `on`, on the same card, are STILL hardcoded strings.**
  They were true for all 8 tenants when written and the objects are still present on
  `tilak`; neither is checked. Left alone deliberately — each needs its own query.
  **The `isolated` string is worse now than it was.** It asserts a property that, since the
  teardown, **cannot be verified at all** (one tenant, no cross-tenant path — see top of
  file). So the card states as fact the one thing this platform currently cannot confirm.
  Whoever takes Phase 7 should make it render UNKNOWN rather than `isolated`.
  **DESIGN DECISION worth not re-litigating: the pod count reads `/api/infra/metrics`,
  NOT `/api/tenants/`.** That endpoint already returns per-tenant pod phases keyed by
  schema, and `infraMetrics()` already existed in `lib/api.js`, so this needed **no
  backend change and no new kubectl call**. The reason is failure isolation, not
  convenience: `/api/tenants/` is the tenant REGISTRY and Postgres is its truth. A cluster
  read there would make listing and **deleting** tenants depend on k3s being reachable —
  on a node that is power-keyed off most days. Two calls also give correct failure
  semantics for free: metrics dies, one badge shows an em-dash, the registry is
  unaffected. `podCounts` stays `null` on failure with **no `{}` fallback**, so "cluster
  unreachable" and "cluster fine" cannot render identically. Shows `running/total` when
  they disagree, so a CrashLoopBackOff pod is visible instead of rounded away, and polls
  every 15s because a frozen count is its own lie.
  **SCHEMA CHANGE — `Tenant.logo`, migration `tenants/0003_tenant_logo.py`, APPLIED to the
  live DB.** `tenants` is in `SHARED_APPS`, so this is the public schema; applied with
  `migrate_schemas --shared`. Precedent was `0002_tenant_site_html`.
  The SQL was reviewed BEFORE running and is purely additive:
      ALTER TABLE "tenants_tenant" ADD COLUMN "logo" varchar(16) DEFAULT '🏢' NOT NULL;
      ALTER TABLE "tenants_tenant" ALTER COLUMN "logo" DROP DEFAULT;
  **`DROP DEFAULT` is NOT destructive** — it removes the default CONSTRAINT, not the
  column; Django backfills via the ADD, then manages defaults in Python. A crude
  `grep -i drop` flags it and cries wolf; check for `DROP COLUMN`/`DROP TABLE`/`TRUNCATE`/
  `DELETE FROM`/type-change instead, all of which were absent. 9 rows backfilled with the
  building emoji — what they already displayed — so no visual change for existing tenants.
  **The DB was ahead of the running backend for ~11 minutes and that was SAFE**, checked
  rather than assumed (`/api/tenants/` 401, `/api/infra/metrics` 200): an additive column
  is invisible to old code, which SELECTs its own column list. This is NOT the Phase 2
  step 3 situation, where DB and app genuinely disagreed and caused a 4-minute outage.
  Verified against the RUNNING services (both restarted 15:53:40, after the 15:42 edits
  and 15:44 build), all seven:
    live GET /api/tenants/ over HTTP    -> `logo` present on all 8 rows
    wrote '🛡️' (2 codepoints), re-read over HTTP -> unchanged, then restored
    statusUi()  8/8  (failed/deleting/null/''/'ACTIVE'; only active+ACTIVE go green)
    podCell()   6/6  (metrics-down, no-schema, unknown-schema all -> em-dash)
    all 8 picker emoji accepted by the serializer; over-length REJECTED not truncated
    next build clean 15/15 routes; django check 0 issues
    shipped bundle contains the new strings and none of the old hardcoded markup
  **NOT VERIFIED — nobody has LOOKED at the page.** Same gap as the cost dashboard: there
  is no browser on this node, and `/tenants` is auth-gated and renders its cards
  client-side, so `curl` only reaches the prerendered shell and a markup grep returns
  nothing. Everything above is terminal-provable per the verification standard; the visual
  render is not. **Also unproven: the live POST create path with a chosen emoji** — that
  needs a throwaway tenant created and torn down, the way Phase 2 step 2 did with
  `hosttest`. Storage and serialization are proven; the create call is not.
  Useful technique from this session: to exercise an auth-gated endpoint on the RUNNING
  service without knowing anyone's password, mint a token in a shell —
  `RefreshToken.for_user(u).access_token` for an existing superuser. No DB write (there is
  no `token_blacklist` app), and unlike Django's test client it proves the running process.
- **Off-box backup leg cut over to the dedicated client_id, and PROVEN UNATTENDED
  (2026-08-04). Commit 5e73112.** `gdrive` -> `gdrive2`, closing the one dated risk that
  could have silently un-closed Phase 4. Backup: `nexus-ops/backup-nexus.sh.bak-20260804-005520`.
  Migration steps 1-7 and the pending step 8 are under Known issues — do not re-derive them.
  **The proof that matters is the 08:09 run: the first time the SCHEDULED path went through
  gdrive2, under systemd, with nobody watching.** From the journal:
      08:09:29  Starting nexus-backup.service...
      08:09:30  terraform state -> nexus.tfstate-20260804-080929Z.json
                (11 resources, 85007 bytes)
      08:09:31  off-box: copying to gdrive2:nexus-backups/20260804-080929Z/
      08:09:42  off-box OK: 4 files verified present on gdrive2
      08:09:46  === OK: /home/orcab/nexus-backups/20260804-080929Z (804K) ===
      08:09:46  Deactivated successfully.
  `Result=success`, `ExecMainStatus=0`, 16.932s wall clock, 104.7M peak.
  **ZERO retirement NOTICE lines in that run** — compare the 00:13 run on `gdrive`, which
  printed two (one per rclone invocation). That is the migration's whole point, visible as
  an absence in the journal rather than as a claim.
  **Why this proves more than the step-6 env-override run.** Step 6 (`20260804-005335Z`)
  was launched by hand from a login shell with `RCLONE_REMOTE=gdrive2` exported. The 08:09
  run inherited none of that: it used the committed default, under systemd's stripped
  environment (hard rule #5), with the config resolved from the unit — so it proves the
  script's own default is correct, not that an override works.
  **It also incidentally proved `Persistent=true` on the timer.** The node was off from
  01:01:23Z to 07:56:05Z and so MISSED the 02:00 window entirely; the run fired at 08:09:29,
  ~13 min after boot, as a catch-up. On a laptop that is power-keyed off by hand most days,
  that setting is the difference between a missed backup and a late one — and this is the
  first time it has been observed doing its job on a real miss.
  Verified by (all five):
    journalctl -u nexus-backup.service   -> `off-box OK: 4 files ... on gdrive2`, exit 0
    systemctl show ... Result/ExecMainStatus -> success / 0
    systemctl list-timers nexus-backup   -> LAST 08:09:29, NEXT 2026-08-05 00:02:15
    grep offbox ~/nexus-backups/20260804-080929Z/MANIFEST.txt
                                         -> gdrive2:nexus-backups/20260804-080929Z/ (4 files)
    rclone listremotes                   -> gdrive:, gdrive2:  (both, per pending step 8)
  **What this does NOT establish — and the backup handler is one step AHEAD of the drift
  one, so keep the two straight.** `nexus-backup-failure.service` was added the same night
  in 767abd9, deliberately BEFORE the swap, so the riskiest change was made with an alert
  already in place.
    - **DONE — the handler's output is proven.** It was started directly on 2026-08-03 at
      23:38:49 and ran clean (`Deactivated successfully`), printing usable text: it leads
      with the distinction that actually matters at 3am (local dump failed = no backup at
      all, vs off-box copy failed = local is fine but this run never left the laptop), and
      it names the `.ok` marker as the arbiter. This is the drift detector's outstanding
      "step 1", already done here.
    - **DONE 2026-08-04 — the `OnFailure=` wiring FIRED, and the alert text was corrected
      because of what the first firing exposed.** Commit 18c754c. This was the last
      unproven half: a manual `systemctl start` exercises the handler's OUTPUT but not the
      WIRING, and those are different claims.
      `nexus-ops/test-backup-onfailure.sh` (new, 199 lines) forces a real failure by
      injecting a bogus `RCLONE_REMOTE` through a systemd drop-in. **It never starts the
      handler** — every `systemctl start` in it targets `nexus-backup.service` — so an
      alert appearing in the journal can only have come from `OnFailure=`. Drop-in removal
      is in an EXIT trap, not on the happy path, so it runs on success, on failure and on
      Ctrl-C; cleanup is then VERIFIED rather than assumed.
      **TWO full runs, 09:34:32 and 10:01:56.** From the journal, the second:
          10:01:58  FATAL: off-box: remote 'definitely-not-a-real-remote' is not in
                    /home/orcab/.config/rclone/rclone.conf (have: gdrive: gdrive2:) ...
          10:01:58  nexus-backup.service: Failed with result 'exit-code'.
          10:01:58  nexus-backup.service: Triggering OnFailure= dependencies.
          10:01:58  Starting nexus-backup-failure.service - NEXUS backup FAILURE handler...
          10:02:15  === OK: /home/orcab/nexus-backups/20260804-100159Z (804K) ===
      Both runs: failure -> handler -> failed dir removed (no `.ok`) -> a genuine backup
      through gdrive2, 4 files, 804K. Cleanup verified after: no drop-in directory,
      `systemctl is-failed` -> `inactive`, installed handler byte-identical to the repo.
      **The test could not have existed before the skip-not-fail fix above** — a bogus
      remote used to take the else branch and exit 0, so there was nothing to fail.
      **Not recorded here: the test's own PASS/FAIL tally.** Those lines go to the
      terminal, not the journal (`grep -c "ALL CHECKS PASSED"` over the journal -> 0), so
      the evidence above is systemd's own record rather than the script's self-report.
      To get the tally into this file, capture a run with `sudo ... | tee`.
    - **A DEFECT IN THE HANDLER, found only because the first firing produced a real alert
      to read against a real FATAL line.** The handler told the reader that an off-box
      failure says `off-box copy FAILED`. That string is printed by **exactly ONE of the
      six off-box fail paths** in backup-nexus.sh. The failure that actually fired — a bad
      remote — printed none of it. Anyone following the alert at 3am would have grepped,
      found nothing, and concluded the LOCAL dump had failed, which is the worse of the
      two modes the handler exists to separate.
      Fixed to point at the prefix **`FATAL: off-box`**, which covers all six, and
      backup-nexus.sh:216 (`manifest re-push FAILED`) gained that prefix — it had been the
      one off-box path carrying no `off-box` token at all. Proven by grouping every `fail`
      call in the script: **6/6 off-box paths carry the prefix, 10/10 local-dump paths do
      not.** **If you add another off-box fail path, keep the prefix or this alert lies
      again.** Same family as the `\&\&` defect in 103696e — and neither was found by a
      test. Both were found by reading the output.
    - **Missing-remote added to the likely-causes list, FIRST (2026-08-04).** The list is
      ordered "in the order they actually happen here", and this is the one dated hazard:
      pending step 8 hand-edits the very file that failure mode reads. It points back at
      the FATAL line's own content rather than restating it, so the alert and the log line
      cannot drift apart again — which is the bug directly above.
      It renders in the 10:01 alert and NOT in the 09:34 one, which is how you tell the
      two test runs apart in the journal.
      **Quoting trap worth keeping: the ExecStart payload is wrapped in SINGLE quotes, so
      an apostrophe anywhere in the text terminates it early** and mangles the unit.
      "typo'd" had to become "mistyped". Check with
      `grep -c "'" nexus-backup-failure.service` -> expect exactly **2**, the delimiters.
    - **Stale cause list FIXED 2026-08-04** (backup:
      `nexus-backup-failure.service.bak-20260804-*`). It led with "rclone shared client_id
      retired", which after the migration is no longer the leading suspect. Now leads with
      token expiry/revocation on gdrive2, and carries an inverted note: if the retirement
      NOTICE appears AT ALL, something has fallen back to the old remote — check
      `RCLONE_REMOTE` and backup-nexus.sh:55.
      Verified the way the drift handler's defect taught us to: the ExecStart payload was
      extracted and RUN, rendering all 29 echo lines (not 27 — miscounted at the time;
      33 after the 2026-08-04 additions) with no stray backslashes at exit 0, and
      each of the three `investigate:` commands was executed and returns real data.
      `systemd-analyze verify` is clean, with **no "Ignoring unknown escape sequences"** —
      the exact warning that exposed the `\&\&` defect in 103696e.
    - **THE INSTALLED COPY IS IN SYNC** — verified 2026-08-04 10:09, `diff` returns
      nothing. **The test installs the repo copy at its own step 1**, so running the test
      IS the `sudo cp`, and the alert you then observe is guaranteed to be the text that
      is in git. That is deliberate: it removes the "fixed repo file is not a fixed alert"
      trap by construction instead of by remembering. Re-check with:
          diff /home/orcab/nexus/nexus-ops/nexus-backup-failure.service \
               /etc/systemd/system/nexus-backup-failure.service   # expect no output
    - **Still NOT proven, and the gap is now narrow — do not overclaim it.** Every firing
      so far was provoked by the test's injected drop-in. **No UNPLANNED failure has ever
      invoked this handler.** The mechanism is proven and the text is proven; what remains
      unobserved is a genuine backup failure in the wild. Much smaller than before, but
      "the wiring works" and "we will notice a real backup failure" are still different
      claims and only the first has evidence.
    - **The drift handler is now the one that is BEHIND.** `nexus-drift-failure.service`
      still has never been started and its `OnFailure=` has never fired (see the ALERT
      PATH block under STOPPED HERE). The technique in `test-backup-onfailure.sh`
      transfers directly — inject a fault via drop-in, never start the handler yourself,
      clean up in a trap — so the drift detector's outstanding "wait for real drift" step
      no longer has to be a wait.
- **Drift detector INSTALLED, and its first unattended run PROVEN (2026-08-03).** Units
  copied to `/etc/systemd/system/` and `nexus-drift.timer` enabled at 22:54; backend
  restarted 22:55:10 (after `drift.py`'s 21:57:34 mtime, so the new code is genuinely in
  the running process). First scheduled run 23:02:23 -> 23:02:30, `VERDICT: CLEAN`,
  `Result=success`, `ExecMainStatus=0`. Journal excerpt and why the scheduled path proves
  more than a manual run are under STOPPED HERE.
  Verified by (all six):
    journalctl -u nexus-drift.service     -> VERDICT: CLEAN, Deactivated successfully
    systemctl show ... Result/ExecMainStatus -> success / 0
    systemctl list-timers nexus-drift     -> fired 23:02:23, next 00:00:55
    curl localhost:8000/api/infra/drift   -> 200, ok:true, verdict CLEAN (was 404 pre-restart)
    curl localhost:8000/api/infra/cost    -> the correct eight tenants (REAL_TENANTS live)
    curl localhost:3000/drift             -> 200
  **What this does NOT establish — do not let the green run imply it:** the `OnFailure=`
  path has never fired and `nexus-drift-failure.service` has never been started. See the
  ALERT PATH IS NOT PROVEN block under STOPPED HERE before claiming the platform will tell
  you when drift appears.
  **Handler defect found and fixed the same night, commit 103696e** — an over-escaped
  `\&\&` that made the alert's own remediation command a no-op. It was caught by READING
  THE JOURNAL after the first run, not by any test, because nothing exercises the handler.
- **helpinghearts relabel APPLIED (2026-08-03) — the last thing between the drift detector
  and a CLEAN verdict.** A real `terraform apply` against a LIVE tenant's NetworkPolicy and
  ResourceQuota, from a saved plan, with the plan reviewed leaf-by-leaf from
  `terraform show -json` first. `Apply complete` on the first run; a second invocation
  correctly refused with `Error: Saved plan is stale` rather than double-applying.
  Full rationale, the 7 changed leaves, and the "metadata-only was not strictly true"
  finding are under Known issues. Post-apply behaviour proof is under "Isolation phase".
  Verified after (all five): drift detector CLEAN/exit 0; tilak -> helpinghearts blocked
  (exit 7) with its own-svc control at 200 and ssmrv blocked as a second control;
  helpinghearts' OWN pod -> own svc 200 x4; helpinghearts through Traefik 200 x3;
  8/8 tenants 200 and 8/8 carrying both isolation objects.
  **Worth carrying forward: `terraform plan`'s human-readable output is NOT evidence.**
  It hid four blocks behind `# (N unchanged ... hidden)`. Reviewing the saved plan as JSON
  is what surfaced the one change that was inside `spec` rather than `metadata`.
- **Drift detector BUILT (2026-08-03), commit 3fcdab0.** Live at `/drift` (nav `08 Drift`,
  super-admin only), endpoint `/api/infra/drift`. Full design, both signals, the no-apply
  guarantee and the two outstanding sudo steps are under STOPPED HERE — do not re-derive.
  Backups: `CLAUDE.md.bak-20260803-*`, `backend/infra/views.py.bak-20260803-214509` and
  `-2145xx`, `urls.py.bak-...`, `lib/api.js.bak-...`, `components/Nav.jsx.bak-...`.
  15 files, 1170 insertions. New: `backend/infra/drift.py`,
  `backend/infra/management/commands/check_drift.py`, `nexus-frontend/app/drift/page.jsx`,
  `nexus-ops/nexus-drift.{service,timer}`, `nexus-ops/nexus-drift-failure.service`,
  `nexus-ops/test-drift-failmodes.py`. Modified: infra/views.py (+82), infra/urls.py,
  lib/api.js, Nav.jsx, backup-nexus.sh, .gitignore.
  **CURRENT VERDICT: CLEAN (2026-08-03, after the helpinghearts relabel was applied).**
      signal1 (three-way diff): CLEAN
      signal2 (terraform plan): CLEAN (exit=0) No changes. Your infrastructure matches
                                the configuration.
      VERDICT: CLEAN     command exit code 0
  Exit 0 means the timer will now run WITHOUT tripping `OnFailure`, so the next non-zero
  run is a real signal rather than the standing state. This is the first time both signals
  have agreed.
  **What it reported when first built — DRIFT, not clean, and that is the point:**
    signal1 (three-way diff): CLEAN     — live 8, django 8, tfstate 8, allowlist 8
    signal2 (terraform plan): DRIFT (exit=2) Plan: 0 to add, 2 to change, 0 to destroy
      kubernetes_network_policy.tenant_isolation_only["helpinghearts"] updated in-place
      kubernetes_resource_quota.tenant_isolation_only["helpinghearts"] updated in-place
    VERDICT: DRIFT     command exit code 2
  **It was validated against a real, known, benign drift rather than a green baseline** —
  it was built while drift existed, reported it, and went CLEAN only once that drift was
  actually reconciled. A detector that has only ever been seen agreeing with a clean world
  has not been tested. That drift is now closed — see Known issues.
  Verified by (all six):
    venv/bin/python infra/drift.py    -> 6 mutating subcommands refused, `plan` allowed
    manage.py check_drift             -> verdict DRIFT, exit 2 (0=clean 1=unknown 2=drift)
    test-drift-failmodes.py           -> 24/24
    django test client GET /api/infra/drift -> 200, ok:true, verdict DRIFT
    reverse('infra-drift')            -> /api/infra/drift
    next build                        -> clean, /drift 4.64 kB, 15/15 routes
  **Honest notes worth keeping:**
    - **The endpoint was verified through Django's TEST CLIENT, not over HTTP**, because
      the backend cannot be restarted from the agent shell. That proves the view, the URL
      and the payload; it does NOT prove the running service serves it. Until someone runs
      the restart, `curl localhost:8000/api/infra/drift` will still 404.
    - **The premise it was built on was wrong, and the detector is what caught it.** This
      session began believing the helpinghearts import had landed at 0 changes. It had
      not — "0 to add" had been misread as "0 changes". Running
      `terraform plan -detailed-exitcode` returned 2 immediately.
    - `nexus-ops/drift-state.json` is the timer's cache: machine-generated, per-host,
      gitignored. Written with an atomic `os.replace` so a reader never sees a
      half-written file and never has to guess whether truncated JSON means "no drift".
- **AWS cost-comparison dashboard BUILT (2026-08-03) — Phase 3 cost-accounting half,
  commit 84eb3e5, merged to main.** Live at `/cost` (nav `07 Cost`, super-admin only).
  Backups: `backend/infra/views.py.bak-20260803-092546`, `urls.py.bak-...`,
  `lib/api.js.bak-...`, `CLAUDE.md.bak-20260803-104844`.
  Six files, 1333 insertions: new `backend/infra/aws_prices.json` and
  `nexus-frontend/app/cost/page.jsx`; `cost_report()` appended to infra/views.py;
  one line each in infra/urls.py, lib/api.js, components/Nav.jsx (Orca renumbered 07 -> 08).
  Full design, the three models, the sourcing gotcha and all H1-H13 checkpoints are
  documented under STOPPED HERE — do not re-derive them.
  **Deliberately EXCLUDED from that commit** (both predated the session):
  `backend/tenants/k8s_provisioner.py` (171 insertions, unreviewed) and
  `package-lock.json` (untracked). **Both are since resolved — neither is dirty now:**
  the provisioner was committed as 1cd1070 on 2026-08-03, and the root lockfile was
  identified as a stray and deleted on 2026-08-04. See Known issues for both.
  Verified by (all six):
    django check                      -> 0 issues
    reverse('infra-cost')             -> /api/infra/cost, resolves to the view
    next build                        -> clean, /cost 7.78 kB
    10 frontend routes                -> 200 (Nav change touches every page)
    4 infra endpoints                 -> 200 (metrics, tenants, nodes, cost)
    8/8 tenant sites via Traefik      -> 200
  **Honest notes on how it went, worth keeping:**
    - **The backend did NOT need a restart** — live 200 on /api/infra/cost before any
      restart. Only the frontend needed `sudo systemctl restart nexus-frontend`, run by a
      human because sudo still cannot authenticate non-interactively from the agent shell.
      **CORRECTION (2026-08-03): the reason given here was WRONG, and it is the dangerous
      kind of wrong.** This entry said "uvicorn is running with reload". It is not — the
      unit's ExecStart is
      `venv/bin/uvicorn nexus_core.asgi:application --host 0.0.0.0 --port 8000`
      with **no `--reload` flag** (`systemctl cat nexus-backend` to confirm). A NEW url
      route can appear to work without a restart for other reasons, but an edit to an
      already-imported module does NOT take effect. Caught red-handed the same day: editing
      `REAL_TENANTS` in infra/views.py changed nothing on the live endpoint across three
      consecutive curls, because the old module was still in memory.
      **Assume every backend Python edit needs `sudo systemctl restart nexus-backend`, run
      by a human.** This is the Phase 2 step 3 lesson exactly — that outage happened because
      an automatic restart was assumed and was not.
    - **No screenshot was produced and none is possible today.** There is no browser on
      this node and no browser tooling in the agent session. The page was verified by
      rendering the live `/api/infra/cost` response and by route/status checks, NOT by
      looking at it. If a visual regression matters later, that gap has to be closed
      first — installing a headless browser is the only route and it is a real new
      component, so it needs its own decision.
    - **The 507x CPU over-reservation figure from 2026-08-02 is NOT reproducible and was
      not hardcoded.** Re-measured at 305-323x across one hour. Idle CPU is ~2.6
      millicores total, so the ratio's denominator is noise. Memory (11.4x) is stable and
      is the figure to quote. The dashboard renders live values and says this in amber.
- **DB password rotated + plaintext removed from both compose files (2026-08-02) —
  Phase 2 step 3, DONE AND VERIFIED LIVE. Phase 2 is now CLOSED.**
  Backups: `backend/.env.bak-20260802-194211` (holds the DEAD old password, chmod 600),
  `infra/compose/docker-compose.yml.bak-20260802-194211`,
  `infra/compose/docker-compose.dev.yml.bak-20260802-194211`, `CLAUDE.md.bak-20260802-194211`.
  Old password `changeme_dev_only` (sha256[:12] `40fc4c5cbc39`) -> new `5ac56cd3b784`,
  43 chars, generated with `secrets.token_urlsafe(32)` — token_urlsafe again, NOT
  `get_random_secret_key()`, for the same python-dotenv `#`-truncation reason as the
  SECRET_KEY rotation. The old value stays readable in git history forever (commits
  a4580fb, adda198, d570561, 35dfcba) and is now dead, exactly like the SECRET_KEY.
  What changed:
    - `backend/.env` DB_PASSWORD (surgical: the patch script asserted exactly one
      DB_PASSWORD line, that new != old, and diffed every other line against the backup —
      DJANGO_SECRET_KEY, the unrelated SECRET_KEY, and DB_NAME/USER/HOST/PORT byte-identical).
      Mode tightened 664 -> 600.
    - NEW gitignored `infra/compose/.env` (mode 600) holding POSTGRES_PASSWORD, auto-loaded
      by compose from the project dir. Kept in sync with backend/.env by hand — they are
      the same credential.
    - Both compose files switched to `${POSTGRES_PASSWORD:?...}`. NO k8s Secret — see the
      "Why step 3 did NOT use Kubernetes Secrets" note in STOPPED HERE.
    - `ALTER ROLE nexus_admin PASSWORD ...` — the actual rotation. Confirmed
      `log_statement = none` first so the password was not written to the postgres log.
  **Honest note on how it went: the restart step failed and the API was down for ~4
  minutes.** `sudo systemctl restart nexus-backend` cannot run non-interactively from the
  agent shell (`sudo: A terminal is required to authenticate`), so ALTER ROLE landed while
  the old uvicorn process was still holding the old password in `os.environ` — every
  Django request returned 500 with `OperationalError ... password authentication failed`
  until a human ran the restart. **Sequence this better next time: have the restart
  command ready to run by hand, or the DB and the app WILL disagree for as long as it
  takes.** Note `systemctl is-active` said `active` throughout — the process was alive and
  simply could not authenticate, so is-active is NOT a health signal here.
  Blast radius during the outage, measured not assumed: all 8 tenant sites stayed 200
  through Traefik (they are Traefik -> nginx and never touch Django), frontend 200, no
  data touched — ALTER ROLE changes only the role's password.
  Verified after the restart (PID 2479 -> 19126, ActiveEnterTimestamp 19:54:57 > .env
  mtime 19:46:28), all seven:
    old password from the host          -> REJECTED   <- PROOF the rotation is real
    new password from the host          -> ACCEPTED
    bogus password from the host        -> REJECTED   <- control, proves the test can fail
    GET /api/auth/login/                -> 405 (view reached)
    GET /api/tenants/                   -> 401 (auth required; was 500 while broken)
    Django ORM connection               -> 14 schemas visible, current_user nexus_admin
    temp-table write + rollback         -> write path OK
    8/8 tenant sites + frontend         -> 200
    grep for the old password in tracked files -> CLEAN
  **The password checks MUST be run from the host, not `docker exec` — see the pg_hba
  `trust` gotcha above. The first attempt used docker exec and wrongly reported the
  un-rotated password as already rotated.**
  Checks 4-6 prove the RUNNING process; the psycopg2 checks run in a separate process and
  prove what the DB accepts. Both are needed — neither alone shows the app reconnected.
- **ALLOWED_HOSTS tightened + fix-ip.sh patched (2026-08-02) — Phase 2 step 2, DONE AND
  VERIFIED LIVE.** Live since the restart at 13:47:08 (PID 52783, after the 13:15:57 edit).
  Backups: `backend/nexus_core/settings.py.bak-20260802-131550`,
  `nexus-ops/fix-ip.sh.bak-20260802-131550`.
  Verified against the RUNNING service, all four:
    1. tilak/ssmrv/demo2/rahul via Traefik                          -> 200 (unaffected)
    2. Host 192.168.31.100 / 127.0.0.1 / localhost /
       api.orcanexus.online on :8000/api/auth/login/                -> 405 (view reached)
    3. Host evil.com / orcanexus.online.evil.com / notorcanexus.online
       / 192.168.31.99                                              -> REJECTED
    4. POST /api/tenants/ subdomain=hosttest                        -> 201, deployment 2/2,
       svc+HPA+ingress, hosttest.orcanexus.online served its own HTML at 200; then torn
       down -> namespace gone, Postgres schema dropped, 2 domains + tenant row removed,
       the 8 real tenants untouched.
  Check 4 is the one that actually proves instant deploy survives the change — and it ran
  under the new config, unlike the manual `rahul` creation earlier the same day (that one
  predated the restart, so it proved nothing about this change).
  **Check 3 returns 404, not 400** — see the Known gotcha above before re-testing this;
  grading on status code alone gets both check 2 and check 3 backwards.
  settings.py now declares, with no `'*'`:
    ['.orcanexus.online', '.nexus.local', '192.168.31.131', '192.168.31.100',
     'localhost', '127.0.0.1']
  The leading dot is deliberate and load-bearing: Django treats `.orcanexus.online` as a
  subdomain wildcard matching the apex AND every subdomain, so instant tenant provisioning
  keeps working with no edit here. Do NOT replace it with a list of today's tenant names.
  **Found while doing this: settings.py hardcoded 192.168.31.100 but this host's primary
  route address is 192.168.31.131.** Access at .131 was working ONLY because of the `'*'`.
  Both addresses are live on wlp2s0 and both are now listed — dropping the wildcard without
  adding .131 would have locked the dashboard out at its own current IP.
  fix-ip.sh's section-2 block is now ADDITIVE: it parses the list with `ast.literal_eval`,
  appends the detected IP, strips any `'*'`, and never removes an entry — so it cannot
  revert the hardening and cannot lock the box out. It leaves settings.py UNCHANGED and
  says so if the line is missing or unparseable, instead of the old silent "updated".
  Proven against copies before applying (3 dry runs): hardened list + new IP -> IP appended
  and `.orcanexus.online` intact; same run again -> genuine no-op; today's wildcard line ->
  `'*'` STRIPPED. Django's own `validate_host` accepted tilak/hosttest/apex/api/deep
  subdomains and a not-yet-existing `brand-new-college-2027.orcanexus.online`, and rejected
  evil.com, `orcanexus.online.evil.com` (suffix confusion) and a wrong same-subnet IP.
  Caveat on those proofs: all of them ran in short-lived processes reading the file. NONE
  of them exercise the running service. See STOPPED HERE for what still has to be run.
  Caveat on the pre-apply proofs: they ran in short-lived processes reading the file, not
  against the service. The four checks above are what closed that gap.
  **The isolation gap was re-confirmed as structural during this work:** the throwaway
  `hosttest` tenant came up with no NetworkPolicy and no ResourceQuota, exactly like
  `rahul`. It is the provisioning path, not a one-off mistake. See Known issues.
- **DJANGO_SECRET_KEY rotated (2026-08-02) — Phase 2 step 1 of 3.** Every JWT in
  circulation was invalidated; all users across all seven tenants were signed out and had
  to log in again. Backup at `backend/.env.bak-20260802-123512` (holds the dead old key).
  Old key sha256[:12] `0a19e034c85e` (66 chars) -> new `93f76964efac` (64 chars).
  Only the `DJANGO_SECRET_KEY=` line in backend/.env changed — settings.py was NOT edited,
  the unrelated `SECRET_KEY=` line was left alone, and the patch script asserted both
  before writing. The systemd unit declares no EnvironmentFile; `load_dotenv()` plus
  `WorkingDirectory=/home/orcab/nexus/backend` is what loads .env, so edit + restart is
  sufficient and no unit change was needed.
  Generated with `secrets.token_urlsafe(48)`, NOT Django's `get_random_secret_key()` — the
  latter's charset includes `#`, which python-dotenv can read as a comment and truncate.
  Use token_urlsafe for any future rotation.
  Blast radius, verified rather than assumed: settings.py:19 is the ONLY consumer in the
  repo (no Dockerfile, k8s manifest or Terraform file carries it). SESSION_ENGINE is
  `backends.db`, so the session cookie is an opaque key and Django admin sessions SURVIVE
  a rotation — the sign-out is JWT-only. No `token_blacklist` app, so no DB cleanup.
  Outstanding password-reset links break (`PasswordResetTokenGenerator` is key-derived).
  Frontend `lib/api.js:20` turns any 401 into `logout()`, so users get bounced to login.
  Verified by (all four, in this order — check 1 is the real proof):
    # BEFORE restart: mint a token with the old key, confirm accepted
    curl -H "Authorization: Bearer $OLD" localhost:8000/api/auth/whoami/  -> 200 "Orca"
    # AFTER restart (ActiveEnterTimestamp 12:52:01 > .env mtime 12:38:12):
    same saved token                        -> 401 token_not_valid  <- PROOF
    POST /api/auth/login/ (real creds)      -> 200, new refresh+access pair
    that fresh access token on /whoami/     -> 200
    loaded key sha256[:12]                  -> 93f76964efac (MATCH)
  Note the fingerprint check runs in a separate process reading .env, so it proves what is
  on DISK; only the rejected old token proves the RUNNING process rotated.
  Check 2 needed real credentials, so a throwaway user `__rotcheck_tmp__` was created, used
  for one HTTP login, and deleted — user count back to 3 (ids 1 Orca, 2 tilak, 4 demo2user).
  Platform sanity after rotation: tilak/ssmrv/demo2 all 200 via Traefik, frontend 200.
- **ssmrv hardened to clear the IaC gate (2026-08-02).** Its container now runs with a
  read-only root filesystem, `imagePullPolicy: Always`, and a digest-pinned image, with
  16Mi memory-backed emptyDirs at /tmp and /var/cache/nginx.
  **SUPERSEDED 2026-08-04: the uid is now 10101, not 101** (CKV_K8S_40), and the pod also
  carries a RuntimeDefault seccomp profile and mounts no ServiceAccount token. The rule
  below still holds — only the number changed. See the 2026-08-04 hardening entry above.
  Note for future edits: the
  pod-level `securityContext` (runAsUser 101 at the time) plus a sealed rootfs means any container
  added to this deployment must be unprivileged AND must not write outside those two
  paths. Details and rationale under "CI security gates".
  Verified by:
    kubectl exec -n tenant-ssmrv <pod> -- touch /etc/probe  -> Read-only file system
    kubectl exec -n tenant-ssmrv <pod> -- touch /tmp/probe  -> writable
    curl -H "Host: ssmrv.orcanexus.online" http://10.43.240.242/ -> SSMRV content, 200
- **ssmrv stuck rollout — RESOLVED 2026-08-02, and ssmrv now serves its own content.**
  Root cause: the Terraform-owned Deployment had picked up a SECOND container from the
  Django provisioner (`ssmrv-app`, `nginx:alpine`, port 80, mounting the `ssmrv-site`
  ConfigMap). `nginx:alpine` cannot run as uid 101 —
  `[emerg] mkdir() "/var/cache/nginx/client_temp" failed (13: Permission denied)` — so
  ReplicaSet `ssmrv-app-576b6bbdd` never went Ready (28 restarts, ~3d) and the site stayed
  up only because the stale ReplicaSet `ssmrv-app-58c79f7656` survived.
  Fix: rather than just reverting to the declared single-container spec (which would have
  dropped the site mount and left ssmrv on the stock nginx page), `terraform/main.tf`
  section 4 gained an OPTIONAL `site_configmap` per tenant — a `dynamic volume` +
  `dynamic volume_mount` at /usr/share/nginx/html read-only, plus a `nexus/site-hash`
  pod-template annotation derived from a `data "kubernetes_config_map"` read of the
  ConfigMap, so a content change actually rolls pods. `ssmrv` sets
  `site_configmap = "ssmrv-site"` in terraform.tfvars. Terraform reads that ConfigMap
  rather than owning it — the content is still Django-written.
  One apply produced one healthy container and closed the old "ssmrv serves stock nginx"
  issue at the same time.
  Verified by:
    kubectl rollout status deploy/ssmrv-app -n tenant-ssmrv  -> successfully rolled out
    kubectl get rs -n tenant-ssmrv        -> both old RSs at 0; new RS 2/2, 0 restarts
    curl -H "Host: ssmrv.orcanexus.online" http://10.43.240.242/
                                          -> "<h1>Welcome to SSMRV</h1>…", HTTP 200
    probe from tenant-jb -> http://10.43.8.103/               -> HTTP 000 (denied)
- **surge load generator fixed for quota'd namespaces (backend/infra/views.py).** The Job
  its `/api/infra/surge` endpoint creates ran busybox containers with NO resource
  requests, so once a namespace had a quota every load pod was Forbidden. The Job object
  applied cleanly, so the endpoint returned `ok: True` for a surge that generated zero
  traffic — precisely the "green over a failure" pattern in hard rule #2. Now each load
  container declares requests 10m/16Mi and limits 100m/32Mi (10 of them fit alongside the
  2 app pods inside the quota), and the endpoint polls the Job and returns `ok: False`
  with the FailedCreate message if no pod actually starts.
  Note the honest consequence: during a surge the namespace holds 12 of its 15 pod slots,
  so the HPA can only scale 2 -> 5 while load is running. That is the quota working, not
  a bug.
  Verified by a real surge against tenant-testing after restarting the backend:
    curl -X POST localhost:8000/api/infra/surge -d '{"schema":"testing","duration":40}'
      -> {"ok":true,...,"pods":10}          (all 10 load pods admitted)
    kubectl get resourcequota testing-quota -n tenant-testing
      -> under load: pods 12/15, requests.cpu 200m/500m, limits.cpu 1400m/2
    kubectl get events -n tenant-testing --field-selector reason=FailedCreate
      -> empty (nothing rejected)
    kubectl get hpa testing-hpa -n tenant-testing
      -> cpu 57%/50%, SuccessfulRescale "New size: 3" — real load, real scale-up
    Job self-cleaned via ttlSecondsAfterFinished; site stayed 200 throughout and the
    cross-tenant probe still returned 000 afterwards.
  The ok:false branch (Job created, zero pods admitted) is written but has not been
  exercised — forcing it needs the namespace filled to its 15-pod ceiling first.
- **Phase 1 Observability — DONE.** kube-prometheus-stack running in the `monitoring` ns:
  Prometheus, Grafana, Alertmanager, kube-state-metrics, node-exporter, operator — all
  pods Running. Per-tenant Grafana dashboard landed in 4c32d93. metrics-server still
  working alongside it (HPAs depend on it).
  Verified by: `kubectl get pods -n monitoring` -> 6 pods, all Running.
- **ssmrv is now both reachable AND isolated** — the two used to be in conflict. It gained an
  Ingress + TLS Certificate (it had Deployment + Service only, predating ingress wiring), and
  its deny-by-default NetworkPolicy gained a Traefik exception. The exception puts
  `namespace_selector` (kube-system) and `pod_selector` (app.kubernetes.io/name=traefik) in
  ONE `from{}` block so they AND together — only Traefik is admitted, cross-tenant deny stays
  intact. Two `from{}` entries would OR and open all of kube-system. Committed in 4d5b08c;
  git now matches the live cluster for these resources.
  Verified by probe:
    curl -H "Host: ssmrv.orcanexus.online" http://10.43.240.242/          -> HTTP 200
    kubectl run probe -n tenant-demo2 --image=curlimages/curl -- \
      curl -m 6 http://<ssmrv-svc-ip>/                                    -> HTTP 000 (denied)
- Terraform state reconciled: removed 6 phantom `stark` resources; state now matches cluster
  (only ssmrv's 6 resources Terraform-managed). Backups: nexus.tfstate.bak-*, terraform.tfvars.bak.

## Capabilities and limits
What works and the honest limits: docs/CAPABILITIES.md. Day-to-day operation, settings, backups and restore: docs/ADMIN-GUIDE.md.
