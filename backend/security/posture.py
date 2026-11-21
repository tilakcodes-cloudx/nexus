"""
Live status for the six defence layers rendered on /security.

WHY THIS MODULE EXISTS
----------------------
Until 2026-08-07 that page rendered a hardcoded `<span class="badge">ACTIVE</span>`
on all six layers, unconditionally. Nothing checked anything. Every claim
happened to be true when audited, which is exactly what makes the pattern
dangerous: it had been right for so long that nobody asked what would happen if
fail2ban died. The answer was "the page keeps saying ACTIVE".

That is the same failure as the /tenants status dot (fixed in 3624a7e) and as
hard rule #2 generally — green asserted over something nobody measured. On a
security page it is the worst place to have it.

THE TIER MODEL — the important design decision
----------------------------------------------
These six layers are knowable to genuinely DIFFERENT depths, and flattening
them back to one word would recreate the original bug in a new costume. So
every layer reports a TIER alongside its status, and the UI renders it:

  PROVEN        we directly observed the control doing its job
  RUNNING       the daemon is alive and holding its configuration
  CONFIGURED    we can read the intent but not the runtime
  UNVERIFIABLE  the check cannot be performed at all right now, and we say so

A layer is never allowed to claim a tier above what was actually measured.
UNVERIFIABLE is a first-class outcome, not an error: see the NetworkPolicy
check, where it is the correct and permanent answer at one tenant.

PRIVILEGE
---------
Everything here runs UNPRIVILEGED, as the user the backend already runs as.
No sudo, no new component, no exporter. Where root would be needed for a
deeper answer (ufw's live rule set, fail2ban's socket) the check stops at the
tier it can honestly reach and says why, rather than shelling out to sudo or
pretending.

TRAP, recorded so nobody "improves" this later
-----------------------------------------------
The honeypot check MUST NOT connect to the honeypot. The nexus-honeypot jail is
maxretry=3 / findtime=60 with no ignoreip, so a polling connect-check bans this
node against its own honeypot within a minute and then flaps its own badge. The
passive /proc/net/tcp read below observes the listening socket without opening
a connection, runs in ~1ms, and cannot trip anything.
"""

import os
import re
import shutil
import subprocess
import time

SYSTEMCTL_BIN = shutil.which('systemctl') or '/usr/bin/systemctl'
KUBECTL_BIN = shutil.which('kubectl') or '/usr/local/bin/kubectl'

FAIL2BAN_JAIL_LOCAL = '/etc/fail2ban/jail.local'
FAIL2BAN_LOG = '/var/log/fail2ban.log'
UFW_CONF = '/etc/ufw/ufw.conf'
UFW_DEFAULTS = '/etc/default/ufw'
PROC_TCP = ('/proc/net/tcp', '/proc/net/tcp6')

# Recent fail2ban activity older than this stops counting as PROVEN. The jail's
# own bantime is 120s and findtime 60s, so a quiet hour is entirely normal and
# must NOT read as a failure — it drops the tier to RUNNING, not the status.
FAIL2BAN_PROVEN_WINDOW_S = 24 * 3600

TIER_PROVEN = 'PROVEN'
TIER_RUNNING = 'RUNNING'
TIER_CONFIGURED = 'CONFIGURED'
TIER_UNVERIFIABLE = 'UNVERIFIABLE'


def _layer(key, name, subtitle):
    """Base record. Status starts UNKNOWN — a check must EARN anything better."""
    return {
        'key': key,
        'name': name,
        'subtitle': subtitle,
        'status': 'unknown',      # ok | degraded | down | unknown
        'tier': TIER_UNVERIFIABLE,
        'detail': '',
        'evidence': [],
        'error': None,
        'privileged_gap': None,   # what root would additionally tell us
    }


def _unit_active(unit):
    """`systemctl is-active <unit>` — works unprivileged. Returns the raw word."""
    try:
        r = subprocess.run([SYSTEMCTL_BIN, 'is-active', unit],
                           capture_output=True, text=True, timeout=5)
        return (r.stdout or r.stderr or '').strip()
    except Exception as e:
        return 'error: %s' % e


def _tail(path, max_bytes=64 * 1024):
    """Last max_bytes of a file as lines. Bounded so a huge log cannot blow up
    the request. Returns [] rather than raising if unreadable."""
    try:
        size = os.path.getsize(path)
        with open(path, 'rb') as fh:
            if size > max_bytes:
                fh.seek(size - max_bytes)
                fh.readline()          # discard the partial first line
            return fh.read().decode('utf-8', 'replace').splitlines()
    except Exception:
        return []


# --------------------------------------------------------------------------
# 1. Honeypot
# --------------------------------------------------------------------------

def _honeypot_port():
    """Read the port from the fail2ban jail so the UI and the jail cannot drift
    apart. Falls back to 2222 only if the config is unreadable."""
    section = None
    for line in _read_lines(FAIL2BAN_JAIL_LOCAL):
        s = line.strip()
        if s.startswith('[') and s.endswith(']'):
            section = s[1:-1]
        elif section == 'nexus-honeypot' and s.lower().startswith('port'):
            m = re.search(r'=\s*(\d+)', s)
            if m:
                return int(m.group(1)), 'from %s [nexus-honeypot]' % FAIL2BAN_JAIL_LOCAL
    return 2222, 'DEFAULT — could not read port from %s' % FAIL2BAN_JAIL_LOCAL


def _read_lines(path):
    try:
        with open(path, 'r') as fh:
            return fh.read().splitlines()
    except Exception:
        return []


def _listening_on(port):
    """PASSIVE check: read the kernel socket table. Does NOT connect — see the
    module docstring for why connecting here is actively harmful."""
    want = '%04X' % port
    for path in PROC_TCP:
        for line in _read_lines(path)[1:]:
            f = line.split()
            if len(f) > 3 and f[1].split(':')[-1].upper() == want and f[3].upper() == '0A':
                return True
    return False


def check_honeypot():
    L = _layer('honeypot', 'Honeypot', 'fake SSH · lures & logs attackers')
    try:
        port, src = _honeypot_port()
        L['name'] = 'Honeypot :%d' % port
        L['evidence'].append('port %d (%s)' % (port, src))
        if _listening_on(port):
            L['status'] = 'ok'
            L['tier'] = TIER_RUNNING
            L['detail'] = 'listening on :%d' % port
            L['evidence'].append('/proc/net/tcp: LISTEN state found (passive read, no connection made)')
        else:
            L['status'] = 'down'
            L['tier'] = TIER_RUNNING
            L['detail'] = 'NOTHING listening on :%d' % port
            L['evidence'].append('/proc/net/tcp: no LISTEN socket for this port')
    except Exception as e:
        L['error'] = 'honeypot check failed: %s' % e
    return L


# --------------------------------------------------------------------------
# 2. Fail2Ban
# --------------------------------------------------------------------------

def _enabled_jails():
    """Jails with `enabled = true` in jail.local. This is CONFIGURED state —
    it is not proof the jail is running, which needs the root-only socket."""
    jails, section = [], None
    for line in _read_lines(FAIL2BAN_JAIL_LOCAL):
        s = line.split('#')[0].strip()
        if s.startswith('[') and s.endswith(']'):
            section = s[1:-1]
        elif section and re.match(r'^enabled\s*=\s*true\s*$', s, re.I):
            if section not in jails:
                jails.append(section)
    return jails


def _recent_fail2ban_activity():
    """Most recent Ban/Unban/Found event. This is the only part of fail2ban we
    can observe at RUNTIME without root, and it is what lifts this layer to
    PROVEN — it is the daemon visibly doing its job."""
    pat = re.compile(r'^([\d-]+ [\d:,]+)\s+fail2ban\.(actions|filter)\s+.*?\[([\w-]+)\]\s+(Ban|Unban|Found)\s+(\S+)')
    latest = None
    for line in _tail(FAIL2BAN_LOG):
        m = pat.match(line)
        if m:
            latest = {'when': m.group(1), 'jail': m.group(3),
                      'action': m.group(4), 'target': m.group(5)}
    if not latest:
        return None
    try:
        ts = time.mktime(time.strptime(latest['when'].split(',')[0], '%Y-%m-%d %H:%M:%S'))
        latest['age_seconds'] = int(time.time() - ts)
    except Exception:
        latest['age_seconds'] = None
    return latest


def check_fail2ban():
    L = _layer('fail2ban', 'Fail2Ban', 'auto-ban on brute-force')
    try:
        state = _unit_active('fail2ban')
        L['evidence'].append('systemctl is-active fail2ban -> %s' % state)
        jails = _enabled_jails()
        L['evidence'].append('enabled jails in %s: %s'
                             % (FAIL2BAN_JAIL_LOCAL, ', '.join(jails) if jails else 'none found'))
        L['subtitle'] = '%d jail%s · auto-ban on brute-force' % (len(jails), '' if len(jails) == 1 else 's')
        L['privileged_gap'] = ('live jail state and current ban counts need root '
                               '(%s is root-only), so jail COUNT here is configured, not running'
                               % '/var/run/fail2ban/fail2ban.sock')

        if state != 'active':
            L['status'] = 'down'
            L['tier'] = TIER_RUNNING
            L['detail'] = 'unit is %s' % state
            return L

        act = _recent_fail2ban_activity()
        if act and act.get('age_seconds') is not None and act['age_seconds'] <= FAIL2BAN_PROVEN_WINDOW_S:
            L['status'] = 'ok'
            L['tier'] = TIER_PROVEN
            L['detail'] = 'active · %d jails · last %s %s (%s) %s ago' % (
                len(jails), act['action'], act['target'], act['jail'], _ago(act['age_seconds']))
            L['evidence'].append('%s: %s %s in [%s] at %s'
                                 % (FAIL2BAN_LOG, act['action'], act['target'], act['jail'], act['when']))
        else:
            # Quiet is NORMAL and is not a failure. Tier drops, status does not.
            L['status'] = 'ok'
            L['tier'] = TIER_RUNNING
            L['detail'] = 'active · %d jails · no ban activity in the last %dh' % (
                len(jails), FAIL2BAN_PROVEN_WINDOW_S // 3600)
            L['evidence'].append('%s: no Ban/Found events within the window (quiet is normal)'
                                 % FAIL2BAN_LOG)
    except Exception as e:
        L['error'] = 'fail2ban check failed: %s' % e
    return L


def _ago(sec):
    if sec is None:
        return 'unknown'
    if sec < 90:
        return '%ds' % sec
    if sec < 5400:
        return '%dm' % (sec // 60)
    return '%dh' % (sec // 3600)


# --------------------------------------------------------------------------
# 3. UFW
# --------------------------------------------------------------------------

def _kv_file(path, prefix):
    out = {}
    for line in _read_lines(path):
        s = line.split('#')[0].strip()
        if s.startswith(prefix) and '=' in s:
            k, _, v = s.partition('=')
            out[k.strip()] = v.strip().strip('"\'')
    return out


def check_ufw():
    L = _layer('ufw', 'UFW Firewall', 'deny-by-default · iptables DROP')
    try:
        state = _unit_active('ufw')
        L['evidence'].append('systemctl is-active ufw -> %s' % state)
        enabled = _kv_file(UFW_CONF, 'ENABLED').get('ENABLED', '').lower()
        pol = _kv_file(UFW_DEFAULTS, 'DEFAULT_')
        inp = pol.get('DEFAULT_INPUT_POLICY', '?')
        fwd = pol.get('DEFAULT_FORWARD_POLICY', '?')
        L['evidence'].append('%s: ENABLED=%s' % (UFW_CONF, enabled or 'unreadable'))
        L['evidence'].append('%s: INPUT=%s FORWARD=%s' % (UFW_DEFAULTS, inp, fwd))
        L['privileged_gap'] = ('`ufw status` and the live iptables ruleset are root-only, so '
                               'the policy above is what ufw is CONFIGURED to apply, not a '
                               'reading of the rules currently loaded')

        if state != 'active' or enabled != 'yes':
            L['status'] = 'down'
            L['tier'] = TIER_RUNNING
            L['detail'] = 'unit=%s, ENABLED=%s' % (state, enabled or 'unreadable')
            return L

        if inp.upper() == 'DROP':
            L['status'] = 'ok'
            L['detail'] = 'enabled · default INPUT %s, FORWARD %s' % (inp, fwd)
        else:
            # Running but NOT deny-by-default: the subtitle's claim is false.
            L['status'] = 'degraded'
            L['detail'] = 'enabled BUT default INPUT policy is %s, not DROP' % inp
        # Unit state is runtime; the policy is config. Highest honest tier is RUNNING.
        L['tier'] = TIER_RUNNING
    except Exception as e:
        L['error'] = 'ufw check failed: %s' % e
    return L


# --------------------------------------------------------------------------
# 4. NetworkPolicy  — the one that CANNOT reach PROVEN today
# --------------------------------------------------------------------------

def _kubectl(args, timeout=15):
    try:
        return subprocess.run([KUBECTL_BIN] + args, capture_output=True, text=True, timeout=timeout)
    except Exception:
        return None


def check_networkpolicy():
    L = _layer('networkpolicy', 'NetworkPolicy (K8s)', 'deny-by-default per tenant')
    try:
        ns = _kubectl(['get', 'ns', '-o', 'jsonpath={range .items[*]}{.metadata.name}{"\\n"}{end}'])
        if ns is None or ns.returncode != 0:
            L['error'] = 'kubectl get ns failed: %s' % (ns.stderr.strip() if ns else 'not executable')
            return L
        tenant_ns = [n for n in ns.stdout.split() if n.startswith('tenant-')]

        np = _kubectl(['get', 'netpol', '-A', '-o',
                       'jsonpath={range .items[*]}{.metadata.namespace}{"/"}{.metadata.name}{"\\n"}{end}'])
        if np is None or np.returncode != 0:
            L['error'] = 'kubectl get netpol failed: %s' % (np.stderr.strip() if np else 'not executable')
            return L
        policies = [p for p in np.stdout.split() if p]
        covered = {p.split('/')[0] for p in policies}
        missing = [n for n in tenant_ns if n not in covered]

        L['evidence'].append('%d tenant namespace(s): %s' % (len(tenant_ns), ', '.join(tenant_ns) or 'none'))
        L['evidence'].append('%d NetworkPolicy object(s): %s' % (len(policies), ', '.join(policies) or 'none'))

        if missing:
            L['status'] = 'down'
            L['tier'] = TIER_CONFIGURED
            L['detail'] = 'NO policy in: %s' % ', '.join(missing)
            return L

        # Objects are all present. Now the part that matters, and the reason
        # this layer gets its own paragraph in CLAUDE.md:
        #
        # Object correctness has NEVER been the failure mode here. On 2026-08-04
        # every NetworkPolicy in this cluster was spec-correct and completely
        # INERT — the iptables dispatch layer was missing, and a throwaway
        # deny-all namespace was reachable on HTTP 200. Enforcement can only be
        # demonstrated by a cross-tenant probe, which needs a SECOND tenant.
        #
        # With fewer than two tenants there is no cross-tenant path in
        # existence, so this is not a check that is failing — it is a check that
        # cannot be performed. That is UNVERIFIABLE, and saying so is the whole
        # point of this module.
        if len(tenant_ns) < 2:
            L['status'] = 'unknown'
            L['tier'] = TIER_UNVERIFIABLE
            L['detail'] = ('policy present on %d/%d tenant(s) — enforcement UNVERIFIABLE '
                           'with %d tenant, no cross-tenant path exists to probe'
                           % (len(covered & set(tenant_ns)), len(tenant_ns), len(tenant_ns)))
            L['privileged_gap'] = ('enforcement needs a settled-pod cross-tenant probe between two '
                                   'live tenants. Objects being correct proves nothing: they were '
                                   'correct and inert on 2026-08-04.')
            return L

        L['status'] = 'ok'
        L['tier'] = TIER_CONFIGURED
        L['detail'] = ('policy present on all %d tenants — enforcement NOT probed by this '
                       'endpoint' % len(tenant_ns))
        L['privileged_gap'] = ('a cross-tenant settled-pod probe is required to raise this above '
                               'CONFIGURED; run nexus-ops/probe-isolation.sh')
    except Exception as e:
        L['error'] = 'networkpolicy check failed: %s' % e
    return L


# --------------------------------------------------------------------------
# 5. Schema isolation
# --------------------------------------------------------------------------

def check_schema_isolation():
    L = _layer('schema', 'Schema Isolation', 'Postgres schema-per-tenant')
    try:
        from django.db import connection
        from tenants.models import Tenant

        rows = [t.schema_name for t in Tenant.objects.all()]
        with connection.cursor() as cur:
            cur.execute("select nspname from pg_namespace "
                        "where nspname not like 'pg_%' and nspname <> 'information_schema' "
                        "order by 1")
            schemas = [r[0] for r in cur.fetchall()]

        expected = set(rows) | {'app_' + t.schema_name for t in Tenant.objects.filter(database=True)}
        actual = set(schemas)
        orphans = sorted(actual - expected)       # schema with no tenant row
        missing = sorted(expected - actual)       # tenant row with no schema

        L['evidence'].append('%d schema(s): %s' % (len(schemas), ', '.join(schemas)))
        L['evidence'].append('%d tenant row(s): %s' % (len(rows), ', '.join(sorted(rows))))
        L['evidence'].append('app_<tenant> schemas count as expected only for tenants with a database')

        if missing:
            L['status'] = 'down'
            L['tier'] = TIER_PROVEN
            L['detail'] = 'tenant row with NO schema: %s' % ', '.join(missing)
        elif orphans:
            # Not a breach of isolation, but real drift worth surfacing — five of
            # these survived from 2026-07-12 until they were dropped 2026-08-07.
            L['status'] = 'degraded'
            L['tier'] = TIER_PROVEN
            L['detail'] = 'orphan schema with no tenant row: %s' % ', '.join(orphans)
        else:
            L['status'] = 'ok'
            L['tier'] = TIER_PROVEN
            L['detail'] = '%d tenant schema(s), one per tenant, no orphans' % (len(rows) - 1
                                                                              if 'public' in expected else len(rows))
    except Exception as e:
        L['error'] = 'schema isolation check failed: %s' % e
    return L


# --------------------------------------------------------------------------
# 6. TLS
# --------------------------------------------------------------------------

def check_tls():
    L = _layer('tls', 'TLS Everywhere', 'cert-manager · per-tenant certs')
    try:
        import json as _json
        r = _kubectl(['get', 'certificate', '-A', '-o', 'json'])
        if r is None or r.returncode != 0:
            L['error'] = 'kubectl get certificate failed: %s' % (r.stderr.strip() if r else 'not executable')
            return L
        items = (_json.loads(r.stdout) or {}).get('items', [])
        total, ready, not_ready, soonest = 0, 0, [], None
        for it in items:
            total += 1
            name = '%s/%s' % (it['metadata']['namespace'], it['metadata']['name'])
            conds = {c['type']: c for c in (it.get('status') or {}).get('conditions', [])}
            if (conds.get('Ready') or {}).get('status') == 'True':
                ready += 1
            else:
                not_ready.append(name)
            na = (it.get('status') or {}).get('notAfter')
            if na and (soonest is None or na < soonest[1]):
                soonest = (name, na)

        L['evidence'].append('%d certificate(s), %d Ready' % (total, ready))
        if soonest:
            L['evidence'].append('earliest expiry: %s at %s' % soonest)

        if total == 0:
            L['status'] = 'down'
            L['tier'] = TIER_PROVEN
            L['detail'] = 'no cert-manager Certificates exist'
        elif not_ready:
            L['status'] = 'degraded'
            L['tier'] = TIER_PROVEN
            L['detail'] = '%d/%d Ready — NOT ready: %s' % (ready, total, ', '.join(not_ready))
        else:
            L['status'] = 'ok'
            L['tier'] = TIER_PROVEN
            L['detail'] = '%d/%d Ready' % (ready, total)
            if soonest:
                L['detail'] += ' · earliest expiry %s' % soonest[1][:10]
    except Exception as e:
        L['error'] = 'tls check failed: %s' % e
    return L


# --------------------------------------------------------------------------

def check_postgres_exposure():
    L = _layer('pgexposure', 'Postgres exposure', 'only nexus pods and opted-in tenants may connect')
    try:
        r = _kubectl(['get', 'netpol', 'postgres-from-nexus-only', '-n', 'nexus', '-o', 'json'])
        if r is None or r.returncode != 0:
            L['status'] = 'down'; L['tier'] = TIER_CONFIGURED
            L['detail'] = 'NetworkPolicy postgres-from-nexus-only not found: %s' % ((r.stderr.strip()[:120]) if r else 'kubectl failed')
            return L
        L['status'] = 'ok'; L['tier'] = TIER_CONFIGURED
        L['detail'] = 'policy present; enforcement was probed from outside by hand (a labelled and an unlabelled namespace), not by this endpoint'
        L['evidence'].append('postgres-from-nexus-only in namespace nexus')
    except Exception as e:
        L['error'] = 'postgres exposure check failed: %s' % e
    return L


def check_pod_hardening():
    L = _layer('hardening', 'Tenant pod hardening', 'non-root, read-only root filesystem, no capabilities')
    try:
        import json as _json
        r = _kubectl(['get', 'deploy', '-A', '-l', 'app', '-o', 'json'], timeout=20)
        if r is None or r.returncode != 0:
            L['error'] = 'kubectl get deploy failed: %s' % ((r.stderr.strip()[:150]) if r else 'not executable')
            return L
        bad, n = [], 0
        for it in (_json.loads(r.stdout) or {}).get('items', []):
            ns = it['metadata']['namespace']
            if not ns.startswith('tenant-'):
                continue
            for c in it['spec']['template']['spec'].get('containers', []):
                n += 1
                sc = c.get('securityContext') or {}
                ok = (sc.get('runAsNonRoot') is True and sc.get('readOnlyRootFilesystem') is True
                      and sc.get('allowPrivilegeEscalation') is False
                      and 'ALL' in ((sc.get('capabilities') or {}).get('drop') or []))
                if not ok:
                    bad.append(ns)
        L['evidence'].append('%d tenant container(s) inspected' % n)
        L['tier'] = TIER_PROVEN
        if bad:
            L['status'] = 'down'; L['detail'] = 'not hardened: %s' % ', '.join(sorted(set(bad)))
        elif n == 0:
            L['status'] = 'unknown'; L['tier'] = TIER_UNVERIFIABLE; L['detail'] = 'no tenant containers exist to inspect'
        else:
            L['status'] = 'ok'; L['detail'] = 'all %d container(s) declare non-root, read-only root filesystem, no privilege escalation, all capabilities dropped' % n
    except Exception as e:
        L['error'] = 'pod hardening check failed: %s' % e
    return L


def check_image_scans():
    L = _layer('imagescan', 'Image scan gate', 'custom images scanned and pinned by digest')
    try:
        import json as _json
        from tenants.models import Tenant
        custom = list(Tenant.objects.exclude(image=''))
        L['tier'] = TIER_PROVEN
        if not custom:
            L['status'] = 'unknown'; L['tier'] = TIER_UNVERIFIABLE
            L['detail'] = 'no tenant uses a custom image; the default image is not gated'
            return L
        r = _kubectl(['get', 'pods', '-A', '-o', 'json'], timeout=20)
        if r is None or r.returncode != 0:
            L['error'] = 'kubectl get pods failed'
            return L
        running = {}
        for it in (_json.loads(r.stdout) or {}).get('items', []):
            ns = it['metadata']['namespace']
            if ns.startswith('tenant-'):
                for cs in it['status'].get('containerStatuses', []) or []:
                    running.setdefault(ns[7:], set()).add(cs.get('imageID', ''))
        bad = []
        for t in custom:
            pinned = (t.image_resolved or '').split('@')[-1]
            L['evidence'].append('%s: %s' % (t.schema_name, t.image_scan_summary or 'no scan recorded'))
            if not pinned or not any(pinned in i for i in running.get(t.schema_name, [])):
                bad.append(t.schema_name)
        if bad:
            L['status'] = 'down'; L['detail'] = 'running image does not match the scanned digest: %s' % ', '.join(bad)
        else:
            L['status'] = 'ok'; L['detail'] = '%d custom image(s); each running digest matches the scanned digest' % len(custom)
    except Exception as e:
        L['error'] = 'image scan check failed: %s' % e
    return L


CHECKS = [check_networkpolicy, check_schema_isolation, check_postgres_exposure,
          check_pod_hardening, check_image_scans]


def collect():
    """Run all six. A failure in one must not blank the other five, so each is
    isolated — but a check that raises reports its own error and stays at
    status=unknown rather than being silently dropped."""
    layers = []
    for fn in CHECKS:
        try:
            layers.append(fn())
        except Exception as e:                      # belt and braces
            layers.append({**_layer(fn.__name__, fn.__name__, ''),
                           'error': 'check raised: %s' % e})
    return layers


def summarise(layers):
    """Roll-up. Deliberately pessimistic: anything not positively 'ok' degrades
    the summary, and an unknown is NEVER counted as healthy."""
    counts = {}
    for l in layers:
        counts[l['status']] = counts.get(l['status'], 0) + 1
    if counts.get('down'):
        verdict = 'DEGRADED'
    elif counts.get('unknown') or counts.get('degraded'):
        verdict = 'ATTENTION'
    else:
        verdict = 'HEALTHY'
    return {
        'verdict': verdict,
        'counts': counts,
        'total': len(layers),
        'ok': counts.get('ok', 0),
        'proven': sum(1 for l in layers if l['tier'] == TIER_PROVEN and l['status'] == 'ok'),
    }
