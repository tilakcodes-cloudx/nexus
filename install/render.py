#!/usr/bin/env python3
"""Render the NEXUS manifests that carry a domain, image name or limit, for another install.

Reads ../pilot/*.yaml, writes changed copies to <output-dir>. The pilot files are never modified.
With no NEXUS_* settings the output is identical to the pilot files. Every substitution must match
exactly once, otherwise this stops with RENDER FAILED and writes nothing.
"""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('NEXUS_PILOT_DIR') or os.path.join(os.path.dirname(HERE), 'pilot')
E = lambda k: os.environ.get(k, '').strip()


def fail(msg):
    sys.exit('RENDER FAILED: ' + msg)


def sub(text, pat, fn, what):
    new, c = re.subn(pat, fn, text, flags=re.M)
    if c != 1:
        fail('%s: expected exactly 1 match, found %d' % (what, c))
    return new


def q(v):
    return json.dumps(str(v))


def setenv(t, name, v):
    return sub(t, r'(- name: %s\n\s+value: )[^\n]*' % name, lambda m: m.group(1) + q(v), name)


def addenv(t, after, pairs):
    block = ''.join('            - name: %s\n              value: %s\n' % (k, q(v)) for k, v in pairs if v)
    if not block:
        return t
    return sub(t, r'(- name: %s\n\s+value: [^\n]*\n)' % after, lambda m: m.group(1) + block, 'insert after ' + after)


def image(t, which, new):
    return sub(t, r'(image: )ghcr\.io/tilakcodes-cloudx/nexus-%s[@:]\S+' % which, lambda m: m.group(1) + new, 'image nexus-' + which)


def policy(t, p):
    return sub(t, r'(imagePullPolicy: )Always', lambda m: m.group(1) + p, 'imagePullPolicy')


if len(sys.argv) != 2:
    sys.exit('usage: render.py <output-dir>')
OUT = sys.argv[1]
dom = E('NEXUS_DOMAIN').lower()
if dom and not re.fullmatch(r'[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*\.[a-z]{2,}', dom):
    fail('NEXUS_DOMAIN is not a plain domain name: %r' % dom)
pol, ib, ifr = E('NEXUS_PULL_POLICY'), E('NEXUS_IMAGE_BACKEND'), E('NEXUS_IMAGE_FRONTEND')


def read(n):
    with open(os.path.join(SRC, n)) as f:
        return f.read()


res = {}
t = read('backend-deployment.yaml')
if ib: t = image(t, 'backend', ib)
if pol: t = policy(t, pol)
if dom: t = setenv(t, 'NEXUS_BASE_DOMAIN', dom)
if E('NEXUS_SUBMISSIONS'): t = setenv(t, 'NEXUS_SUBMISSIONS', E('NEXUS_SUBMISSIONS'))
if E('NEXUS_MAX_SITES'): t = setenv(t, 'NEXUS_MAX_SITES', E('NEXUS_MAX_SITES'))
if E('NEXUS_SITE_TTL_DAYS'): t = setenv(t, 'NEXUS_SITE_TTL_DAYS', E('NEXUS_SITE_TTL_DAYS'))
t = addenv(t, 'NEXUS_BASE_DOMAIN', [('NEXUS_STRICT_HOSTS', 'on' if dom else ''), ('NEXUS_API_HOST', 'api.' + dom if dom else ''),
                                    ('NEXUS_DASHBOARD_HOST', 'app.' + dom if dom else ''),
                                    ('NEXUS_BUILD_REGISTRY_PREFIX', E('NEXUS_BUILD_REGISTRY_PREFIX'))])
res['backend-deployment.yaml'] = t

t = read('frontend-deployment.yaml')
if ifr: t = image(t, 'frontend', ifr)
if pol: t = policy(t, pol)
res['frontend-deployment.yaml'] = t

t = read('ingress.yaml')
if dom:
    t = sub(t, r'(host: )app\.ssmrvnexus\.in', lambda m: m.group(1) + 'app.' + dom, 'ingress app host')
    t = sub(t, r'(host: )api\.ssmrvnexus\.in', lambda m: m.group(1) + 'api.' + dom, 'ingress api host')
res['ingress.yaml'] = t

t = read('expire-sites-cronjob.yaml')
if ib: t = image(t, 'backend', ib)
if pol: t = policy(t, pol)
if dom: t = setenv(t, 'NEXUS_BASE_DOMAIN', dom)
if E('NEXUS_SITE_TTL_DAYS'): t = setenv(t, 'NEXUS_SITE_TTL_DAYS', E('NEXUS_SITE_TTL_DAYS'))
res['expire-sites-cronjob.yaml'] = t

os.makedirs(OUT, exist_ok=True)
for n, body in res.items():
    with open(os.path.join(OUT, n), 'w') as f:
        f.write(body)
print('rendered %d files to %s' % (len(res), OUT))
