"""College project submissions.

A student proposes a project (a public GitHub repo that already has a Dockerfile) and gets a private status
link. Students have NO hosting rights. The platform admin reviews and hosts the good ones through the normal
build-and-deploy path; this module only records the proposal, the decision and which site went live.
Everything here is off unless NEXUS_SUBMISSIONS=on."""
import hashlib
import os
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .builds import GIT_RE, REF_RE
from .audit import audit
from .models import AuditEntry, SiteReport, Submission, Tenant
from .serializers import RESERVED_SUBDOMAINS
from .views import _is_admin

SUB_RE = re.compile(r'^[a-z][a-z0-9-]{1,28}[a-z0-9]$')
EXACT_BLOCKED = {'public', 'principal', 'admission', 'admissions', 'exam', 'exams', 'result', 'results', 'official',
                 'college', 'hod', 'fees', 'fee', 'placement', 'placements', 'library', 'hostel', 'alumni', 'staff',
                 'faculty', 'support', 'helpdesk', 'portal', 'login', 'mail', 'email'}
SUBSTR_BLOCKED = ('principal', 'admission', 'official', 'ssmrv')
PER_EMAIL_PER_DAY = 3
MAX_WAITING = 200
STATUSES = ('submitted', 'needs_changes', 'approved', 'rejected', 'live', 'archived')


def _on():
    return os.environ.get('NEXUS_SUBMISSIONS', 'off').strip().lower() == 'on'


def _off():
    return Response({'detail': 'Not found.'}, status=404)


def _staff(request):
    u = request.user
    return bool(u and u.is_authenticated and _is_admin(u))


def _ttl_days():
    try:
        return max(0, int(os.environ.get('NEXUS_SITE_TTL_DAYS', '0') or 0))
    except ValueError:
        return 0


def _new_expiry(base=None):
    """Expiry for a site going live now, or extended from `base` if that is still in the future. None = sites never expire."""
    d = _ttl_days()
    if not d:
        return None
    start = base if base and base > timezone.now() else timezone.now()
    return start + timedelta(days=d)


def _open_reports(s):
    if s.status != 'live':
        return []
    return [{'id': r.id, 'reason': r.reason, 'contact': r.contact, 'created_at': r.created_at.isoformat()}
            for r in s.reports.filter(status='open').order_by('created_at')[:10]]


def _close_reports(s, who):
    s.reports.filter(status='open').update(status='actioned', handled_by=who, handled_at=timezone.now())


def _ip_hash(request):
    ip = (request.META.get('HTTP_CF_CONNECTING_IP')
          or (request.META.get('HTTP_X_FORWARDED_FOR') or '').split(',')[0].strip()
          or request.META.get('REMOTE_ADDR') or '')
    return hashlib.sha256((settings.SECRET_KEY + '|' + ip).encode()).hexdigest()


def _live_url(s):
    base = os.environ.get('NEXUS_BASE_DOMAIN', 'ssmrvnexus.in')
    return 'https://%s.%s' % (s.tenant_schema, base) if s.status == 'live' and s.tenant_schema else ''


def _pub(s):
    return {'title': s.title, 'status': s.status, 'review_note': s.review_note, 'created_at': s.created_at.isoformat(),
            'updated_at': s.updated_at.isoformat(), 'live_url': _live_url(s), 'git_url': s.git_url, 'git_ref': s.git_ref,
            'requested_subdomain': s.requested_subdomain, 'dockerfile_found': s.dockerfile_found,
            'port': s.expose_port, 'notes': s.check_note}


def _adm(s):
    d = _pub(s)
    d.update({'id': s.id, 'description': s.description, 'student_name': s.student_name, 'email': s.email,
              'roll_no': s.roll_no, 'department': s.department, 'guide': s.guide, 'stack': s.stack,
              'reviewed_by': s.reviewed_by, 'tenant_schema': s.tenant_schema,
              'expires_at': s.expires_at.isoformat() if s.expires_at else None,
              'days_left': (s.expires_at - timezone.now()).days if s.expires_at and s.status == 'live' else None,
              'reports': _open_reports(s)})
    return d


def check_dockerfile(url, ref):
    """Fetch the repo's root Dockerfile from GitHub. found: True / False (clearly missing) / None (could not tell)."""
    m = GIT_RE.match(url)
    raw = 'https://raw.githubusercontent.com/%s/%s/%s/Dockerfile' % (m.group(1), m.group(2), urllib.parse.quote(ref or 'HEAD', safe='/'))
    try:
        req = urllib.request.Request(raw, headers={'User-Agent': 'nexus-submissions'})
        with urllib.request.urlopen(req, timeout=8) as r:
            text = r.read(65536).decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return {'found': False if e.code == 404 else None, 'port': None, 'warnings': []}
    except Exception:
        return {'found': None, 'port': None, 'warnings': []}
    ports = [int(p) for p in re.findall(r'(?im)^\s*EXPOSE\s+(\d{1,5})', text)]
    warnings = []
    if not ports:
        warnings.append('The Dockerfile has no EXPOSE line, so the admin will have to enter the port.')
    elif ports[0] < 1024:
        warnings.append('It listens on port %d. Sites run without root privileges, so use a port of 1024 or higher.' % ports[0])
    return {'found': True, 'port': ports[0] if ports else None, 'warnings': warnings}


def _expose_problem(chk):
    """Hosting rule: the Dockerfile must declare the port the app listens on (EXPOSE, 1024-65535)."""
    if os.environ.get('NEXUS_REQUIRE_EXPOSE', 'on').strip().lower() == 'off' or chk.get('found') is not True:
        return None
    p = chk.get('port')
    if p is None:
        return {'git_url': 'The Dockerfile has no EXPOSE line. Add one that names the port your app listens on, for example "EXPOSE 8080". It must be 1024 or higher.'}
    if p < 1024 or p > 65535:
        return {'git_url': 'The Dockerfile says EXPOSE %d. Sites run without root, so use a port from 1024 to 65535 and make your app listen on it, for example "EXPOSE 8080".' % p}
    return None


def _clean(d, self_pk=None):
    err = {}

    def s(key, lo, hi, label, required=True):
        v = str(d.get(key) or '').strip()
        if required and not v:
            err[key] = '%s is required' % label
        elif v and not (lo <= len(v) <= hi):
            err[key] = '%s must be %d to %d characters' % (label, lo, hi)
        return v
    out = {'title': s('title', 3, 120, 'Title'), 'description': s('description', 10, 2000, 'Description'),
           'student_name': s('student_name', 2, 100, 'Name'), 'roll_no': s('roll_no', 2, 30, 'Roll number'),
           'department': s('department', 2, 80, 'Department'), 'guide': s('guide', 0, 100, 'Guide', False),
           'stack': s('stack', 0, 40, 'Stack', False)}
    email = str(d.get('email') or '').strip().lower()
    try:
        validate_email(email)
    except DjangoValidationError:
        err['email'] = 'Enter a valid email address'
    doms = [x.strip().lower().lstrip('@') for x in os.environ.get('NEXUS_SUBMISSION_EMAIL_DOMAINS', '').split(',') if x.strip()]
    if 'email' not in err and doms and email.rsplit('@', 1)[-1] not in doms:
        err['email'] = 'Use your college email address (%s)' % ', '.join('@' + x for x in doms)
    out['email'] = email
    url = str(d.get('git_url') or '').strip().rstrip('/')
    if url.endswith('.git'):
        url = url[:-4]
    if not GIT_RE.match(url):
        err['git_url'] = 'Enter a public GitHub repository URL like https://github.com/user/repo'
    out['git_url'] = url
    ref = str(d.get('git_ref') or '').strip()
    if ref and not REF_RE.match(ref):
        err['git_ref'] = 'Branch or tag name has characters that are not allowed'
    out['git_ref'] = ref
    sub = str(d.get('requested_subdomain') or '').strip().lower()
    if sub:
        extra = {x.strip().lower() for x in os.environ.get('NEXUS_BLOCKED_NAMES', '').split(',') if x.strip()}
        if not SUB_RE.match(sub):
            err['requested_subdomain'] = 'Use 3 to 30 lowercase letters, digits or dashes, starting with a letter'
        elif sub in RESERVED_SUBDOMAINS or sub in EXACT_BLOCKED or sub in extra or any(b in sub for b in SUBSTR_BLOCKED):
            err['requested_subdomain'] = 'That name is not available. Choose another.'
        elif Tenant.objects.filter(schema_name=sub).exists() or Submission.objects.filter(
                requested_subdomain=sub).exclude(status__in=('rejected', 'archived')).exclude(pk=self_pk).exists():
            err['requested_subdomain'] = 'That name is already taken. Choose another.'
    out['requested_subdomain'] = sub
    return out, err


def _no_dockerfile(ref):
    return {'git_url': 'No Dockerfile found at the root of that public repository (branch %s). Only dockerized projects '
                       'can be hosted. See the hosting rules.' % (ref or 'default')}


@api_view(['GET', 'POST'])
@permission_classes([AllowAny])
def submissions(request):
    if not _on():
        return _off()
    if request.method == 'GET':
        if not _staff(request):
            return Response({'detail': 'Admin only.'}, status=403)
        qs = Submission.objects.all()
        st = request.query_params.get('status')
        if st:
            qs = qs.filter(status=st)
        exist = set(Tenant.objects.values_list('schema_name', flat=True))
        rows = []
        for s in qs[:500]:
            d = _adm(s)
            d['site_exists'] = (s.tenant_schema in exist) if s.status == 'live' else None
            rows.append(d)
        return Response(rows)
    d = request.data
    if str(d.get('website') or '').strip():          # hidden trap field: only bots fill it
        return Response({'status': 'submitted', 'token': secrets.token_urlsafe(24)}, status=201)
    data, err = _clean(d)
    if err:
        return Response(err, status=400)
    since = timezone.now() - timedelta(hours=24)
    if Submission.objects.filter(email__iexact=data['email'], created_at__gte=since).count() >= PER_EMAIL_PER_DAY:
        return Response({'email': 'You have reached today\'s limit of %d submissions. Try again tomorrow.' % PER_EMAIL_PER_DAY}, status=400)
    if Submission.objects.filter(status__in=('submitted', 'needs_changes')).count() >= MAX_WAITING:
        return Response({'detail': 'The review queue is full. Please try again later.'}, status=400)
    chk = check_dockerfile(data['git_url'], data['git_ref'])
    if chk['found'] is False:
        return Response(_no_dockerfile(data['git_ref']), status=400)
    prob = _expose_problem(chk)
    if prob:
        return Response(prob, status=400)
    note = '; '.join(chk['warnings']) if chk['found'] else 'Could not verify the Dockerfile (GitHub unreachable); the admin will check.'
    sub = Submission.objects.create(token=secrets.token_urlsafe(24), dockerfile_found=chk['found'],
                                    expose_port=chk['port'], check_note=note[:300], **data)
    return Response({'id': sub.id, 'token': sub.token, 'status': sub.status, 'dockerfile_found': sub.dockerfile_found,
                     'port': sub.expose_port, 'warnings': chk['warnings'] or ([note] if not chk['found'] else [])}, status=201)


@api_view(['GET'])
@permission_classes([AllowAny])
def submission_status(request, token):
    if not _on():
        return _off()
    s = Submission.objects.filter(token=token).first()
    if not s:
        return Response({'detail': 'Not found.'}, status=404)
    return Response(_pub(s))


@api_view(['POST'])
@permission_classes([AllowAny])
def submission_resubmit(request, token):
    """After 'needs changes', the student fixes the repo and sends it back for review."""
    if not _on():
        return _off()
    s = Submission.objects.filter(token=token).first()
    if not s:
        return Response({'detail': 'Not found.'}, status=404)
    if s.status != 'needs_changes':
        return Response({'detail': 'This submission is not waiting for changes.'}, status=400)
    merged = {k: getattr(s, k) for k in ('title', 'description', 'student_name', 'email', 'roll_no', 'department',
                                         'guide', 'stack', 'git_url', 'git_ref', 'requested_subdomain')}
    for k in ('description', 'git_url', 'git_ref'):
        if k in request.data:
            merged[k] = request.data.get(k)
    data, err = _clean(merged, self_pk=s.pk)
    if err:
        return Response(err, status=400)
    chk = check_dockerfile(data['git_url'], data['git_ref'])
    if chk['found'] is False:
        return Response(_no_dockerfile(data['git_ref']), status=400)
    prob = _expose_problem(chk)
    if prob:
        return Response(prob, status=400)
    for k, v in data.items():
        setattr(s, k, v)
    s.dockerfile_found, s.expose_port = chk['found'], chk['port']
    s.check_note = ('; '.join(chk['warnings']) if chk['found'] else 'Could not verify the Dockerfile; the admin will check.')[:300]
    s.status = 'submitted'
    s.save()
    return Response(_pub(s))


@api_view(['POST'])
def submission_review(request, pk):
    if not _on():
        return _off()
    if not _staff(request):
        return Response({'detail': 'Admin only.'}, status=403)
    s = Submission.objects.filter(pk=pk).first()
    if not s:
        return Response({'detail': 'Not found.'}, status=404)
    action = str(request.data.get('action') or '')
    note = str(request.data.get('note') or '').strip()[:1000]
    table = {'approve': 'approved', 'reject': 'rejected', 'changes': 'needs_changes', 'archive': 'archived'}
    if action not in table:
        return Response({'detail': 'action must be approve, reject, changes or archive'}, status=400)
    if action in ('reject', 'changes') and not note:
        return Response({'detail': 'A note is required so the student knows why.'}, status=400)
    if action == 'approve' and s.status not in ('submitted', 'needs_changes', 'approved'):
        return Response({'detail': 'Cannot approve a submission that is %s.' % s.status}, status=400)
    s.status, s.review_note = table[action], note
    s.reviewed_by, s.reviewed_at = request.user.get_username(), timezone.now()
    s.save()
    if action == 'archive':
        _close_reports(s, s.reviewed_by)
    audit(s.reviewed_by, 'review.' + action, '%s (#%d)' % (s.title[:60], s.pk), note)
    return Response(_adm(s))


@api_view(['POST'])
def submission_link(request, pk):
    """Record that an approved submission is now hosted as the tenant `schema_name`."""
    if not _on():
        return _off()
    if not _staff(request):
        return Response({'detail': 'Admin only.'}, status=403)
    s = Submission.objects.filter(pk=pk).first()
    if not s:
        return Response({'detail': 'Not found.'}, status=404)
    schema = str(request.data.get('schema_name') or '').strip()
    if s.status != 'approved':
        return Response({'detail': 'Only an approved submission can be marked live.'}, status=400)
    if not Tenant.objects.filter(schema_name=schema).exists():
        return Response({'detail': 'No such tenant.'}, status=400)
    s.status, s.tenant_schema = 'live', schema
    s.expires_at = _new_expiry()
    s.save()
    audit(request.user.get_username(), 'site.live', 'site %s - %s (#%d)' % (schema, s.title[:60], s.pk))
    return Response(_adm(s))


@api_view(['GET'])
@permission_classes([AllowAny])
def showcase(request):
    """Public gallery: only live submissions whose site still exists. No email, roll number or review notes."""
    if not _on():
        return _off()
    rows = list(Submission.objects.filter(status='live').exclude(tenant_schema='').order_by('-updated_at')[:200])
    exist = set(Tenant.objects.filter(schema_name__in=[x.tenant_schema for x in rows]).values_list('schema_name', flat=True))
    return Response([{'title': x.title, 'description': (x.description or '')[:300], 'student_name': x.student_name,
                      'department': x.department, 'stack': x.stack, 'site': x.tenant_schema, 'live_url': _live_url(x),
                      'since': x.updated_at.isoformat()} for x in rows if x.tenant_schema in exist])


@api_view(['POST'])
def submission_renew(request, pk):
    """Extend a live site by another NEXUS_SITE_TTL_DAYS, counted from its current expiry (or from now if that has passed)."""
    if not _on():
        return _off()
    if not _staff(request):
        return Response({'detail': 'Admin only.'}, status=403)
    s = Submission.objects.filter(pk=pk).first()
    if not s:
        return Response({'detail': 'Not found.'}, status=404)
    if s.status != 'live':
        return Response({'detail': 'Only a live site can be renewed.'}, status=400)
    new = _new_expiry(s.expires_at)
    if new is None:
        return Response({'detail': 'Sites do not expire on this install (NEXUS_SITE_TTL_DAYS is not set).'}, status=400)
    s.expires_at = new
    s.save()
    audit(request.user.get_username(), 'site.renew', 'site %s - %s (#%d)' % (s.tenant_schema, s.title[:60], s.pk), 'until %s' % new.date())
    return Response(_adm(s))


@api_view(['POST'])
@permission_classes([AllowAny])
def report_site(request):
    """Public: flag a showcase site. Stored for the admin; no email is sent."""
    if not _on():
        return _off()
    d = request.data
    if str(d.get('website') or '').strip():  # honeypot: pretend it worked
        return Response({'ok': True})
    site = str(d.get('site') or '').strip().lower()
    reason = str(d.get('reason') or '').strip()
    contact = str(d.get('contact') or '').strip()[:200]
    if not 10 <= len(reason) <= 500:
        return Response({'reason': 'Please say what is wrong, in 10 to 500 characters.'}, status=400)
    sub = Submission.objects.filter(status='live', tenant_schema=site).exclude(tenant_schema='').first() if site else None
    if not sub:
        return Response({'detail': 'That site is not in the showcase.'}, status=404)
    ip = _ip_hash(request)
    if SiteReport.objects.filter(ip_hash=ip, created_at__gte=timezone.now() - timedelta(hours=24)).count() >= 5:
        return Response({'detail': 'You have sent several reports today. Please try again tomorrow.'}, status=429)
    if SiteReport.objects.filter(status='open').count() >= 500:
        return Response({'detail': 'The report inbox is full right now. Please try again later.'}, status=429)
    if SiteReport.objects.filter(submission=sub, status='open').count() >= 20:
        return Response({'ok': True})  # already plenty open for this site
    SiteReport.objects.create(submission=sub, site=site, reason=reason, contact=contact, ip_hash=ip)
    return Response({'ok': True}, status=201)


@api_view(['POST'])
def report_resolve(request, pk):
    if not _on():
        return _off()
    if not _staff(request):
        return Response({'detail': 'Admin only.'}, status=403)
    r = SiteReport.objects.filter(pk=pk).first()
    if not r:
        return Response({'detail': 'Not found.'}, status=404)
    action = str(request.data.get('action') or '')
    if action not in ('dismiss', 'actioned'):
        return Response({'detail': 'action must be dismiss or actioned'}, status=400)
    r.status = 'dismissed' if action == 'dismiss' else 'actioned'
    r.handled_by, r.handled_at = request.user.get_username(), timezone.now()
    r.save()
    audit(r.handled_by, 'report.' + action, 'site %s (report #%d)' % (r.site, r.pk), r.reason[:200])
    return Response({'ok': True})


@api_view(['GET'])
def audit_log(request):
    """Admin only: the 200 most recent audit entries, newest first."""
    if not _staff(request):
        return Response({'detail': 'Admin only.'}, status=403)
    return Response([{'id': a.id, 'when': a.created_at.isoformat(), 'actor': a.actor, 'action': a.action,
                      'target': a.target, 'detail': a.detail} for a in AuditEntry.objects.order_by('-id')[:200]])
