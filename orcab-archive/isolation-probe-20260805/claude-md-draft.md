=============================================================================
BLOCK A — REPLACES the "CONSEQUENCE FOR THE FIX" paragraph in the top warning
(the one proposing `node-ip: 192.168.31.131`). Sits directly after the
"LEADING HYPOTHESIS" block, which is AMENDED by Block B below.
=============================================================================

**ROOT CAUSE OF THE UNSTABLE NODE IDENTITY — FOUND 2026-08-05. TWO NETWORK
MANAGERS ARE FIGHTING OVER `wlp2s0`.** This is proven from config and daemon
state, not inferred. It explains every address symptom recorded in this file,
including the intermittency nobody could date.

`systemd-networkd` and `NetworkManager` are BOTH `enabled` at boot, and both
configure the same wireless interface:

| what | owner | evidence |
|---|---|---|
| `192.168.31.100/24`, `valid_lft forever` | **NetworkManager** | `nmcli con show ORCA-home` -> `ipv4.method: manual`, `ipv4.addresses: 192.168.31.100/24` |
| `192.168.31.131/24`, `valid_lft 28123sec` | **systemd-networkd** | `networkctl status wlp2s0` -> `192.168.31.131 (DHCPv4 via 192.168.31.1)` |
| rotating IPv6 temporaries | **systemd-networkd** | same profile's `DHCP=yes` brings RA/SLAAC with privacy addressing |
| `default ... proto static metric 600` | NetworkManager | `ip route show default` — TWO default routes |
| `default ... proto dhcp metric 1024 src .131` | systemd-networkd | same |

networkd's authority is `/run/systemd/network/zzzz-dracut-default.network`, a
**dracut initramfs fallback** (dracut 110-11 is installed). `/etc/systemd/network/`
is **EMPTY** — nobody configured this deliberately, it is an initramfs default
leaking into the running system. The profile is a catch-all over every physical
interface:

    [Match]
    Kind=!*            <- any non-virtual device; matches wlp2s0 AND enp1s0
    Type=!loopback
    [Network]
    DHCP=yes           <- v4 and v6, plus RA/SLAAC

**And netplan explicitly forbids exactly this.** `/etc/netplan/01-network-manager.yaml`
declares `renderer: NetworkManager` with `wifis: wlp2s0: dhcp4: false`. The
intended configuration is NetworkManager alone, static `.100`, no DHCPv4. A
second daemon is overriding a declared `dhcp4: false`.

**THIS IS THE INTERMITTENCY. It is a BOOT RACE, which is why it resisted dating.**
Whichever daemon wins on a given boot decides the node's identity — that is the
whole content of "InternalIP was `.100` on 2026-08-03 and `.131` on 2026-08-04",
and it is why isolation genuinely worked one day and genuinely did not the next
with nobody changing anything. Two further symptoms fall out of the same race,
both previously logged here as separate mysteries:
  - **The node disagrees with ITSELF about its IPv4.** Node annotations carry
    `flannel.alpha.coreos.com/public-ip: 192.168.31.100` against
    `k3s.io/internal-ip: 192.168.31.131` — two k3s subsystems sampling the
    interface at different moments during the race.
  - **`NodeIPs changed for the node` has fired 2,223 times** across all boots
    (`journalctl -u k3s | grep -c "NodeIPs changed"`), three of them in the first
    8 minutes of the 2026-08-05 boot, flapping between two RFC 4941 temporaries.
    The identity is not merely unstable across boots — it churns continuously.

**THE `node-ip: 192.168.31.131` PIN IS WITHDRAWN. DO NOT RUN IT.** It was the
wrong fix twice over, and the reasoning is worth keeping so it is not re-proposed:
  1. **It pins to the address that should not exist.** `.131` is networkd's DHCP
     lease — the bug's OUTPUT. `.100` is the statically declared one. The earlier
     note "`.131` is DHCP-assigned, get a reservation first" was correct about the
     hazard and wrong about which address to pin.
  2. **It hardcodes a lease into k3s's startup.** A pinned `node-ip` that is not on
     the interface stops k3s starting cleanly — trading an intermittent isolation
     failure for a possible hard boot failure on a laptop that reboots daily. The
     objection stands and is the reason this was not run.
The general lesson, same family as hard rule #2: **change the input the daemon
reads, not the literal it is told.** Auto-detection stays correct when the network
changes; a pin freezes a snapshot of it.

**THE FIX — STAGED 2026-08-05, APPLIES ON NEXT BOOT. Deliberately not activated
live.** One new file, which takes `wlp2s0` away from networkd and leaves it to
NetworkManager as netplan already declares:

    /etc/systemd/network/10-wlp2s0-unmanaged.network
    [Match]
    Name=wlp2s0
    [Link]
    Unmanaged=yes

`10-` sorts before `zzzz-` and first match wins, so this beats the dracut profile
for `wlp2s0` only. **`enp1s0` is deliberately left alone** (physical, currently
`down`, still matched by the dracut catch-all) — minimum blast radius.

**Why it was NOT activated with `networkctl reload`, and this ordering is the
point:** reload would drain `.131` live, and the RUNNING kubelet was started with
`--node-ip=192.168.31.131,2409:...`. Making it live therefore disturbs k3s's node
IP without restarting k3s — the worst of both. On a node that is power-keyed off
daily, letting the next boot apply it is strictly cleaner.

**Inertness PROVEN before staging, not assumed:**
  - `systemctl show k3s` -> `Wants=network-online.target`, `After=network-online.target`,
    `BindsTo=` empty. k3s has NO dependency on systemd-networkd; the unit graph is
    unchanged.
  - `/etc/systemd/network/` was empty, so this is a NEW file, not an edit —
    `sudo rm` is complete rollback and no `.bak` exists or is needed.
  - **Boot ordering cannot regress**: `systemd-networkd-wait-online` is ALREADY
    `failed` (exit 1) this boot, and `network-online.target` reached active at
    02:42:10 anyway, satisfied by `NetworkManager-wait-online` (active). The unit
    this change starves of managed links is already not the one carrying the target.

**Verify after the next boot (all four):**
    networkctl status wlp2s0 | grep -E "Network File|Address"   # want Network File: n/a
    ip -o -4 addr show wlp2s0                                   # want ONE address, .100
    kubectl get node orcab -o jsonpath='{range .status.addresses[*]}{.type}={.address}{"\n"}{end}'
    journalctl -u k3s -b | grep -m1 "node-ip="                  # want no second family

**PREDICTION, so a partial result is not misread as failure: this will NOT zero
the flap counter.** `use_tempaddr = 2` comes from `/usr/lib/sysctl.d/55-ipv6-privacy.conf`,
a DISTRO default, not from networkd — so once NM alone owns the interface it
inherits the same setting and the rotating IPv6 temporaries return. What this
change definitively fixes is the two-manager race, the dual IPv4, and the
boot-to-boot `.100`/`.131` flip. **If `NodeIPs changed` keeps climbing afterwards,
the follow-up is `sudo nmcli con mod ORCA-home ipv6.ip6-privacy 0`** — which is
correct only AFTER this change, because NetworkManager does not own those
addresses today and the command would currently be a silent no-op against the
wrong daemon.

**STILL NOT PROVEN — keep the two links of the chain separate:**
  - **ANSWERED:** why the node's identity is dual-stack and unstable. Two network
    managers. Above, from config and daemon state.
  - **STILL A HYPOTHESIS:** that this dual-stack identity is what makes kube-router
    skip the per-pod firewall chains. Nothing has been shown aborting for this
    reason; the k3s journal logs a clean network-policy-controller start with no
    IPv6 error, exactly as recorded before. **Do not write this up as the cause of
    the isolation failure.** What changed on 2026-08-05 is that the instability now
    has a proven cause and a low-risk fix — not that enforcement is explained.
    Whether isolation returns is the TEST, and per Phase 6 it must survive a reboot
    before isolation counts as closed.

=============================================================================
BLOCK B — small AMENDMENT inside the existing "LEADING HYPOTHESIS" block
Replace the two bullets beginning "That IPv6 address is `2409:...:e0ee:42d`" and
"**The node's identity is not stable across boots.**" with:
=============================================================================

  - The registered IPv6 is an RFC 4941 **privacy address** (`scope global temporary
    dynamic`), and there are FOUR global IPv6 addresses on `wlp2s0` — two stable
    `mngtmpaddr` and two rotating temporaries. It ROTATES BY DESIGN.
  - **The node's identity is not stable, across boots OR within one.** It has
    registered `192.168.31.100` (2026-08-03) and `192.168.31.131` (2026-08-04/05);
    both are live on `wlp2s0`. **Root cause found 2026-08-05 — see the block below.
    It is a boot race between systemd-networkd and NetworkManager, not k3s
    choosing arbitrarily.** k3s is a victim of the address state, not its author:
    it passes what it detects, `--node-ip=192.168.31.131,2409:...`, visible in the
    kubelet argv in the journal.

=============================================================================
BLOCK C — AMENDMENT to the node-exporter entry under "Known issues"
Replace the "UPDATE 2026-08-04: the node InternalIP is now .131" paragraph with:
=============================================================================

      **UPDATE 2026-08-05: the instability has a ROOT CAUSE and a staged fix.**
      The node InternalIP moved `.100` -> `.131` with nobody changing anything
      because **two network managers are both configuring `wlp2s0`** — NM holds the
      static `.100`, systemd-networkd's dracut fallback holds a DHCP `.131`. A
      scrape target registered on one boot is therefore wrong on the next, which
      explains "reachable from the host, times out from inside the pod" far better
      than anything about node-exporter itself. **Do not restart node-exporter.**
      The fix is staged and applies on the next boot (see the top-of-file block);
      after it lands, `.100` becomes the single, stable IPv4 — and it is already
      what flannel picked. **Re-check this target BEFORE doing any other work here,
      and treat a fix as a prediction confirmed rather than a coincidence.**

=============================================================================
BLOCK D — new entry for "Known gotchas"
=============================================================================

- **TWO network managers are enabled on this box, and `/etc/systemd/network/` being
  empty does NOT mean systemd-networkd is idle.** It picks up
  `/run/systemd/network/zzzz-dracut-default.network`, a dracut initramfs catch-all
  (`Kind=!*` + `DHCP=yes`) that matches every physical interface and silently
  overrides netplan's declared `dhcp4: false`. Check ownership with
  `networkctl status <iface> | grep "Network File"` — NOT by listing
  `/etc/systemd/network/`, which is empty and looks reassuring. This produced a
  duplicate IPv4, duplicate default routes, and a boot-race node identity that
  took two sessions to explain. Anything on this host that reasons about "the
  node's IP address" must be read in that light.
