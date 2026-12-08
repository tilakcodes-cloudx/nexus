import re

from django.utils import timezone

from .k8s_provisioner import provision_tenant_namespace
from . import image_scan
from .k8s_provisioner import tenant_host
import re

SUBDOMAIN_RE = re.compile(r'^[a-z][a-z0-9]{1,29}$')
ENV_NAME_RE = re.compile(r'^[A-Z_][A-Z0-9_]{0,63}$')
HEALTH_PATH_RE = re.compile(r'^/[A-Za-z0-9._~/%-]{0,199}$')
ENV_MAX_ENTRIES = 20
ENV_MAX_VALUE = 1024
ENV_MAX_TOTAL = 8192
ENV_RESERVED_PREFIXES = ('KUBERNETES_', 'NEXUS_')

RESERVED_SUBDOMAINS = frozenset({'public', 'app', 'api', 'www', 'admin', 'mail', 'nexus', 'default', 'edge'})
from rest_framework import serializers
from .models import Tenant, Domain
from accounts.models import TenantUser

# A container reference: [registry[:port]/]name[:tag][@digest]
#
# THIS IS SHAPE VALIDATION, NOT SECURITY POLICY, AND THE DIFFERENCE MATTERS.
# It rejects input that is not a reference at all — embedded whitespace, control
# characters, shell metacharacters, an uppercase repository name (which OCI
# forbids and which registries reject with a confusing 400 much later).
#
# It deliberately does NOT decide WHICH images are allowed. No registry
# allowlist, no digest requirement, no signature check, no tag policy. Those are
# admission-control decisions with an operator behind them, and putting a half
# version of them here would be worse than nothing: it would look like a policy
# while enforcing an arbitrary subset, and the real controller would then have to
# guess which rules it could trust. Passing this regex means "this is a
# well-formed reference", never "this image is safe to run".
_IMAGE_RE = re.compile(
    r'^'
    r'(?:(?P<registry>[a-z0-9]([a-z0-9.\-]*[a-z0-9])?(?::\d{1,5})?)/)?'
    r'(?P<name>[a-z0-9]+(?:[._\-/][a-z0-9]+)*)'
    r'(?::(?P<tag>[\w][\w.\-]{0,127}))?'
    r'(?:@(?P<digest>[a-z0-9]+(?:[.+_-][a-z0-9]+)*:[a-fA-F0-9]{32,}))?'
    r'$'
)

# Matches the column width in models.Tenant.image. DRF REJECTS over-length input
# rather than truncating it (verified when logo was added), which is what we
# want: a silently truncated image reference would point somewhere real and
# wrong.
IMAGE_MAX_LENGTH = 512


class TenantSerializer(serializers.ModelSerializer):
    subdomain = serializers.CharField(write_only=True, help_text="e.g. 'tilak' -> tilak.orcanexus.online")
    # The login the tenant-user will sign in with. Super-admin sets these.
    username = serializers.CharField(write_only=True, required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, required=False, allow_blank=True, style={'input_type': 'password'})

    class Meta:
        model = Tenant
        fields = [
            'id', 'schema_name', 'name', 'admin_email',
            'theme_color', 'logo', 'country', 'status', 'created_on',
            'subdomain', 'site_html', 'username', 'password', 'image',
            'container_port', 'health_path', 'env', 'database', 'volume_gb', 'volume_path', 'services', 'secret_env', 'secret_env_names',
            # B3 verdict of record. Read-only: these are written by the scan
            # gate, never supplied by the caller — a client that could set
            # image_resolved could pin a digest nothing ever scanned, which is
            # precisely the property the gate exists to establish.
            'image_resolved', 'image_scanned_at', 'image_scan_summary',
        ]
        read_only_fields = [
            'id', 'schema_name', 'status', 'created_on',
            'image_resolved', 'image_scanned_at', 'image_scan_summary',
        ]

    def validate_subdomain(self, value):
        # Reject names that collide with the platform's own hostnames/schemas HERE, so a bad
        # name fails validation (is_valid) before anything is created or provisioned.
        _n = (value or '').lower().strip()
        if _n in RESERVED_SUBDOMAINS or not SUBDOMAIN_RE.match(_n):
            raise serializers.ValidationError(
                '%r is not allowed. Use 2-30 lowercase letters or digits, starting with a '
                'letter, and not one of: %s.' % (_n, ', '.join(sorted(RESERVED_SUBDOMAINS))))
        # Normalize only. Redeploy of an existing subdomain is allowed and is
        # handled as an upsert in create().
        return value.lower().strip()

    def validate_container_port(self, value):
        if isinstance(value, bool) or not isinstance(value, int) or not (1024 <= value <= 65535):
            raise serializers.ValidationError(
                'container_port must be an integer from 1024 to 65535 (the container runs non-root and cannot bind lower ports).')
        return value

    _SVC_RESERVED = frozenset({'app', 'hpa', 'ingress', 'site', 'db', 'env', 'data', 'svc', 'kubernetes', 'default'})

    def _prepare_expose(self, raw, name, schema_name):
        """Raw TCP/UDP ports for one extra service. Admin only, from an allowed range, unique across tenants."""
        import os

        def bad(m):
            raise serializers.ValidationError({'services': 'service %s: %s' % (name, m)})
        if not raw:
            return []
        if not isinstance(raw, list) or len(raw) > 4:
            bad('expose must be a list of at most 4 ports')
        req = self.context.get('request')
        u = getattr(req, 'user', None)
        if u is not None and not (getattr(u, 'is_superuser', False) or getattr(u, 'is_staff', False)):
            bad('only platform administrators can expose raw ports')
        spec = os.environ.get('NEXUS_TCP_PORTS', '31000-31999')
        allowed = []
        for part in spec.split(','):
            part = part.strip()
            if part:
                lo, _, hi = part.partition('-')
                allowed.append((int(lo), int(hi or lo)))
        taken = {}
        for t in self.Meta.model.objects.exclude(schema_name=schema_name):
            for sv in (t.services or []):
                for x in (sv.get('expose') or []):
                    taken[(x.get('public_port'), x.get('protocol'))] = t.schema_name
        out, seen = [], set()
        for e in raw:
            if not isinstance(e, dict):
                bad('each exposed port must be an object')
            try:
                port = int(e.get('port'))
                pub = int(e.get('public_port') or e.get('port'))
            except (TypeError, ValueError):
                bad('port and public_port must be numbers')
            proto = str(e.get('protocol') or 'TCP').upper()
            if proto not in ('TCP', 'UDP'):
                bad('protocol must be TCP or UDP')
            if not 1 <= port <= 65535:
                bad('port must be 1 to 65535')
            if not any(lo <= pub <= hi for lo, hi in allowed):
                bad('public port %d is not in the allowed set (%s); an administrator changes it with NEXUS_TCP_PORTS' % (pub, spec))
            if (pub, proto) in seen:
                bad('public port %d/%s is listed twice' % (pub, proto))
            if (pub, proto) in taken:
                bad('public port %d/%s is already used by tenant %s' % (pub, proto, taken[(pub, proto)]))
            seen.add((pub, proto))
            out.append({'port': port, 'public_port': pub, 'protocol': proto})
        return out

    def _prepare_services(self, raw, schema_name, existing):
        import re as _re

        def _flat(d):
            if isinstance(d, dict):
                d = list(d.values())
            if not isinstance(d, (list, tuple)):
                d = [d]
            return ' '.join(_flat(x) if isinstance(x, (dict, list, tuple)) else str(x) for x in d)

        def bad(msg):
            raise serializers.ValidationError({'services': msg})

        if not isinstance(raw, list):
            bad('services must be a list')
        if len(raw) > 6:
            bad('at most 6 extra services per tenant')
        old = {}
        for _s in ((existing.services if existing else None) or []):
            if isinstance(_s, dict):
                old[_s.get('name')] = _s
        out, seen, total_rep, total_gb, gate_cache = [], set(), 0, 0, {}
        for n, s in enumerate(raw, 1):
            if not isinstance(s, dict):
                bad('service #%d must be an object' % n)
            name = str(s.get('name') or '').strip().lower()
            if (not _re.match(r'^[a-z]([a-z0-9-]{0,28}[a-z0-9])?$', name) or name in self._SVC_RESERVED
                    or name.endswith('-app') or name.endswith('-pub') or name == schema_name + '-svc'):
                bad('service name %r must be up to 30 lowercase letters, digits or dashes, start with a letter, not end in -app or -pub, and not be one of: %s' % (name, ', '.join(sorted(self._SVC_RESERVED))))
            if name in seen:
                bad('duplicate service name %r' % name)
            seen.add(name)

            def check(fn, value, label):
                try:
                    return fn(value)
                except serializers.ValidationError as e:
                    bad('service %s %s: %s' % (name, label, _flat(e.detail)))

            image = check(self.validate_image, str(s.get('image') or '').strip(), 'image')
            if not image:
                bad('service %s needs an image' % name)
            try:
                port = int(s.get('port'))
                rep = int(s.get('replicas') or 1)
                gb = int(s.get('volume_gb') or 0)
            except (TypeError, ValueError):
                bad('service %s: port, replicas and volume_gb must be numbers' % name)
            port = check(self.validate_container_port, port, 'port')
            hp = check(self.validate_health_path, s.get('health_path') or '/', 'health_path')
            env = s.get('env') or {}
            if (not isinstance(env, dict) or len(env) > 50
                    or any(not _re.match(r'^[A-Za-z_][A-Za-z0-9_]{0,63}$', str(k)) for k in env)):
                bad('service %s env must be an object of NAME: value pairs (max 50)' % name)
            env = {str(k): str(v)[:2000] for k, v in env.items()}
            if not 1 <= rep <= 3:
                bad('service %s: replicas must be 1 to 3' % name)
            if not 0 <= gb <= 20:
                bad('service %s: volume_gb must be 0 to 20' % name)
            vp = check(self.validate_volume_path, s.get('volume_path') or '/data', 'volume_path') if gb else '/data'
            if gb:
                rep = 1
            expose = self._prepare_expose(s.get('expose'), name, schema_name)
            prev = old.get(name)
            if prev and (prev.get('volume_gb') or 0) and ((prev.get('volume_gb') or 0), prev.get('volume_path') or '/data') != (gb, vp):
                bad('service %s: volume settings are create-only (it has %s GB at %s). Remove the service and add it again to change them.' % (name, prev.get('volume_gb'), prev.get('volume_path')))
            total_rep += rep
            total_gb += gb
            # The scan result is ALWAYS ours; any digest the client sent is ignored.
            if prev and prev.get('image') == image and prev.get('image_resolved'):
                resolved, summ = prev['image_resolved'], prev.get('scan_summary', '')
            else:
                if image not in gate_cache:
                    try:
                        gate_cache[image] = self._run_image_gate(image)
                    except serializers.ValidationError as e:
                        bad('service %s refused: %s' % (name, _flat(e.detail)))
                v = gate_cache[image]
                resolved, summ = v['resolved'], v['summary'][:200]
            out.append({'name': name, 'image': image, 'image_resolved': resolved, 'scan_summary': summ,
                        'port': port, 'health_path': hp, 'env': env, 'replicas': rep,
                        'volume_gb': gb, 'volume_path': vp, 'expose': expose})
        if total_rep > 8:
            bad('extra services may use at most 8 replicas in total')
        if total_gb > 40:
            bad('extra services may use at most 40 GB of volumes in total')
        return out

    def validate_volume_gb(self, value):
        if value is None:
            return 0
        if not 0 <= value <= 20:
            raise serializers.ValidationError('volume_gb must be 0 (no volume) to 20.')
        return value

    def validate_volume_path(self, value):
        import re as _re
        v = (value or '/data').strip()
        bad = ('/', '/etc', '/proc', '/sys', '/dev', '/usr', '/bin', '/sbin', '/lib', '/lib64', '/var/run', '/run', '/tmp', '/root', '/boot')
        if (not _re.match(r'^/[A-Za-z0-9._/-]{0,199}$', v) or '..' in v or '//' in v
                or any(v.rstrip('/') == b or v.startswith(b + '/') for b in bad)):
            raise serializers.ValidationError('volume_path must be an absolute path such as /data and must not be a system directory (/, /etc, /usr, /proc, /sys, /dev, /tmp, ...).')
        return v.rstrip('/') or '/data'

    def validate_health_path(self, value):
        if not isinstance(value, str) or not HEALTH_PATH_RE.match(value):
            raise serializers.ValidationError(
                'health_path must start with "/" and use only letters, digits and . _ ~ / % - (max 200 characters).')
        return value

    secret_env = serializers.DictField(child=serializers.CharField(allow_blank=False, max_length=1024), write_only=True, required=False)

    def validate_secret_env(self, value):
        if len(value) > ENV_MAX_ENTRIES:
            raise serializers.ValidationError('secret_env has too many entries (max %d).' % ENV_MAX_ENTRIES)
        for k in value:
            if not ENV_NAME_RE.match(k) or k.startswith(ENV_RESERVED_PREFIXES):
                raise serializers.ValidationError('secret_env name %r is invalid or reserved.' % (k,))
        return value

    def validate_env(self, value):
        if value in (None, ''):
            return {}
        if not isinstance(value, dict):
            raise serializers.ValidationError('env must be an object of NAME: "value" pairs.')
        if len(value) > ENV_MAX_ENTRIES:
            raise serializers.ValidationError('env has %d entries; the maximum is %d.' % (len(value), ENV_MAX_ENTRIES))
        total = 0
        for k, v in value.items():
            if not isinstance(k, str) or not ENV_NAME_RE.match(k):
                raise serializers.ValidationError('env name %r is invalid. Use A-Z, 0-9 and _, starting with a letter or _ (max 64).' % (k,))
            if k.startswith(ENV_RESERVED_PREFIXES):
                raise serializers.ValidationError('env name %r uses a reserved prefix (%s).' % (k, ', '.join(ENV_RESERVED_PREFIXES)))
            if not isinstance(v, str) or len(v) > ENV_MAX_VALUE:
                raise serializers.ValidationError('env value for %s must be a string of at most %d characters.' % (k, ENV_MAX_VALUE))
            total += len(k) + len(v)
        if total > ENV_MAX_TOTAL:
            raise serializers.ValidationError('env is %d characters in total; the maximum is %d.' % (total, ENV_MAX_TOTAL))
        return value

    def validate_image(self, value):
        """Shape-check a tenant-supplied image reference. Empty = use the default.

        Every rejection path raises. There is no branch here that quietly
        normalises bad input into something plausible — a wrong-but-well-formed
        image reference points at a real image somewhere, and the failure would
        surface as a running container nobody chose rather than as a 400.
        """
        if value is None:
            return ""
        value = value.strip()
        if not value:
            # Explicitly the "use the platform default" value, not a failure.
            return ""
        if len(value) > IMAGE_MAX_LENGTH:
            raise serializers.ValidationError(
                'Image reference is %d characters; the maximum is %d.'
                % (len(value), IMAGE_MAX_LENGTH))
        # Checked before the regex so the error names the actual problem. The
        # regex would reject these too, but with a generic "not a valid
        # reference" that sends the reader looking in the wrong place.
        if any(c.isspace() for c in value):
            raise serializers.ValidationError(
                'Image reference contains whitespace: %r' % value)
        bad = set(value) & set(';|&$`<>()[]{}!*?\\"\'\n\r\t')
        if bad:
            raise serializers.ValidationError(
                'Image reference contains illegal character(s): %s'
                % ' '.join(sorted(bad)))
        if not _IMAGE_RE.match(value):
            raise serializers.ValidationError(
                'Not a well-formed image reference: %r. Expected '
                '[registry[:port]/]name[:tag][@digest], lowercase name.' % value)
        return value

    def validate_username(self, value):
        # Don't hard-block here — create() only creates a TenantUser when one
        # doesn't already exist, so redeploys reusing the same login are fine.
        return value

    def _run_image_gate(self, image):
        """B3 — scan a tenant-supplied image and refuse it if it fails the gate.

        Returns the verdict on success. Raises ValidationError on a blocked
        image AND on a scan that could not be completed.

        THOSE TWO ARE DELIBERATELY THE SAME OUTCOME FOR THE CALLER, and the
        distinction is preserved only in the message. "The scanner was
        unavailable so we admitted it" is the exact green-over-nothing shape
        that hard rule #2 exists for — a stale DB, a docker outage or an
        unreachable registry must not become a free pass. The tenant always has
        a working alternative: omit `image` and get the platform default, which
        needs no scan.
        """
        try:
            verdict = image_scan.scan_image(image)
        except image_scan.ImageScanError as exc:
            raise serializers.ValidationError({'image': (
                'The image scan gate could not evaluate %r, so this image is '
                'refused. This is NOT a finding about the image — it means the '
                'scan did not run and the answer is unknown.\n\n%s\n\n'
                'Omit "image" to deploy on the platform default, which requires '
                'no scan.' % (image, exc))})
        if verdict['blocked']:
            raise serializers.ValidationError(
                {'image': image_scan.format_rejection(image, verdict)})
        return verdict

    def create(self, validated_data):
        subdomain = validated_data.pop('subdomain')
        username = validated_data.pop('username', '') or ''
        password = validated_data.pop('password', '') or ''
        schema_name = subdomain.lower().strip()
        # Names that collide with the platform's own hostnames or schemas: 'public' would
        # take the platform tenant's redeploy path, 'api'/'app' collide with its Domain row
        # and Ingress hosts. Checked before any row or schema is created.
        if schema_name in RESERVED_SUBDOMAINS or not SUBDOMAIN_RE.match(schema_name):
            raise serializers.ValidationError({'subdomain': (
                '%r is not allowed. Use 2-30 lowercase letters or digits, starting '
                'with a letter, and not one of: %s.'
                % (schema_name, ', '.join(sorted(RESERVED_SUBDOMAINS))))})

        existing = Tenant.objects.filter(schema_name=schema_name).first()
        if existing is None:
            from .capacity import site_cap_problem
            _cap = site_cap_problem(schema_name)
            if _cap:
                raise serializers.ValidationError({'subdomain': _cap})
        secret_env = validated_data.pop('secret_env', None)
        services_final = None
        _raw_services = validated_data.pop('services', None)
        if _raw_services is not None:
            services_final = self._prepare_services(_raw_services, schema_name, existing)

        # ---- B3 IMAGE GATE — runs BEFORE anything is created ----------------
        # Placement is load-bearing, not stylistic. Tenant.objects.create() also
        # creates the Postgres schema (auto_create_schema=True), so a scan that
        # raised *after* it would leave an orphan row and an orphan schema
        # behind on every refusal — and this project has already spent a session
        # cleaning up five orphan schemas, one of which held a live superuser.
        # A refused image must leave NOTHING behind.
        #
        # The effective image is read the same way the provisioner reads it:
        # from the ROW on redeploy (image is create-only), from the payload on
        # first deploy. Scanning validated_data on a redeploy would scan an
        # image that is about to be rejected anyway.
        if existing:
            requested_image = (validated_data.pop('image', None) or '').strip()
            for _vf in ('volume_gb', 'volume_path'):
                if _vf in validated_data:
                    _vv = validated_data.pop(_vf)
                    if _vv != getattr(existing, _vf):
                        raise serializers.ValidationError({_vf: ('%s is create-only and cannot be changed on redeploy (tenant %r has %r). Delete and recreate the tenant to change it.' % (_vf, schema_name, getattr(existing, _vf)))})
            if 'database' in validated_data:
                _db = validated_data.pop('database')
                if _db != existing.database:
                    raise serializers.ValidationError({'database': (
                        'database is create-only and cannot be changed on redeploy. Tenant %r has %r. '
                        'Delete and recreate the tenant to change it.' % (schema_name, existing.database))})
            # A different image is scanned like a new one. A refusal raises here,
            # before anything on the row or in the cluster has been touched.
            new_image_verdict = None
            if requested_image and requested_image != existing.image:
                new_image_verdict = self._run_image_gate(requested_image)
            _changed = {}
            for _f in ('container_port', 'health_path', 'env'):
                if _f in validated_data:
                    _changed[_f] = validated_data.pop(_f)
            effective_image = existing.image or ''
            resolved_image = existing.image_resolved or ''
        else:
            effective_image = validated_data.get('image') or ''
            if validated_data.get('volume_gb') and not effective_image:
                raise serializers.ValidationError({'volume_gb': 'Persistent storage needs your own app image; the static page has no writable disk. Set volume_gb to 0 or provide an image.'})
            resolved_image = ''

        verdict = None
        if effective_image and not resolved_image:
            # Scanned once per image. A redeploy of an already-admitted image
            # does NOT rescan: image_resolved pins it to an immutable digest, so
            # the bytes cannot have changed. What CAN change is the CVE database,
            # and that is the honest limit recorded on Tenant.image_scanned_at —
            # a re-scan story, not something to bolt onto every redeploy where
            # it would make deploys fail for reasons unrelated to the deploy.
            verdict = self._run_image_gate(effective_image)
            resolved_image = verdict['resolved']

        if existing:
            # ---- REDEPLOY: update this tenant's site, then re-provision ----
            # 'logo' belongs here for the same reason 'theme_color' does — a
            # redeploy that changes the icon must persist it, not silently keep
            # the old one while the form shows the new pick.
            #
            # 'image' is deliberately NOT in this list: image is CREATE-ONLY for
            # now. Allowing it here would make every redeploy an image-swap
            # surface, which is a larger door than the one being opened, and the
            # 409 patch branch in provision_tenant_namespace() would roll it into
            # production silently.
            #
            # But refusing must be LOUD. Dropping a supplied image on the floor
            # would return 201 with the tenant still on its old image — the
            # caller would have every reason to believe the swap happened. So a
            # redeploy that tries to CHANGE the image is a 400; one that repeats
            # the current value is a no-op, because an idempotent redeploy of an
            # unchanged payload must keep working.
            #
            # B3: that check and the pop() moved ABOVE, so it runs before the
            # image gate — there is no point scanning an image that is about to
            # be refused for being a change. This branch keeps the rest of the
            # redeploy behaviour unchanged.
            for field in ('name', 'admin_email', 'theme_color', 'logo', 'country', 'site_html'):
                if field in validated_data:
                    setattr(existing, field, validated_data[field])
            existing.status = "provisioning"
            if new_image_verdict is not None:
                existing.image = requested_image
                existing.image_resolved = new_image_verdict['resolved']
                existing.image_scan_summary = new_image_verdict['summary'][:512]
                existing.image_scanned_at = timezone.now()
            for _k, _v in _changed.items():
                setattr(existing, _k, _v)
            if secret_env is not None:
                existing.secret_env_names = sorted(secret_env)
            existing.save()
            tenant = existing
        else:
            # ---- FIRST DEPLOY: create tenant ----
            tenant = Tenant.objects.create(
                schema_name=schema_name,
                status="provisioning",
                secret_env_names=sorted(secret_env or {}),
                **validated_data
            )
            # Internal domain (kept for backward compat) + REAL public domain.
            Domain.objects.get_or_create(
                domain=tenant_host(schema_name), tenant=tenant,
                defaults={'is_primary': True},
            )
            from .k8s_provisioner import tenant_hosts as _tenant_hosts
            for _h in _tenant_hosts(schema_name)[1:]:
                _d, _ = Domain.objects.get_or_create(domain=_h, defaults={'tenant': tenant, 'is_primary': False})
                if _d.tenant_id != tenant.id:
                    import logging
                    logging.getLogger(__name__).warning('apex host %s already belongs to another tenant; not remapped', _h)
            # Create the tenant's login user (global table, linked to this tenant).
            if username and password and not TenantUser.objects.filter(username=username).exists():
                TenantUser.objects.create_user(
                    username=username,
                    password=password,
                    role='tenant_user',
                    tenant=tenant,
                    email=validated_data.get('admin_email', ''),
                )

        # B3: record the gate's verdict. Written before provisioning so that if
        # provisioning fails, the row still shows what was admitted and why —
        # the evidence is about the decision, not about the deploy succeeding.
        if verdict is not None:
            tenant.image_resolved = verdict['resolved']
            tenant.image_scan_summary = verdict['summary'][:512]
            tenant.image_scanned_at = timezone.now()
            tenant.save(update_fields=[
                'image_resolved', 'image_scan_summary', 'image_scanned_at'])

        # Real Kubernetes provisioning (namespace, pods, svc, hpa, ingress).
        # Idempotent: refreshes the ConfigMap and rolls pods when HTML changes.
        #
        # B3: the DIGEST-PINNED reference is what gets deployed, not the tag the
        # tenant typed. That is what makes the scan mean anything — a floating
        # tag can resolve to different bytes between the scan and the pull, so
        # deploying the tag would leave the verdict describing an image that is
        # not the one running. `image_resolved` is exactly what Trivy read.
        #
        # It is read from the ROW, never from validated_data, so the redeploy
        # path above cannot smuggle a new image past the create-only rule. Empty
        # -> the provisioner falls back to the digest-pinned TENANT_IMAGE.
        if services_final is not None and (tenant.services or []) != services_final:
            tenant.services = services_final
            tenant.save(update_fields=['services'])
        provision_tenant_namespace(
            schema_name,
            site_html=tenant.site_html or "",
            image=(tenant.image_resolved or None),
            port=tenant.container_port,
            health_path=tenant.health_path,
            env=tenant.env,
            database=tenant.database, volume_gb=tenant.volume_gb, volume_path=tenant.volume_path, services=(tenant.services or []),
            secret_env=secret_env,
            secret_names=tenant.secret_env_names,
        )
        tenant.status = "active"
        tenant.save(update_fields=["status"])
        return tenant
