"""Audit trail helper. A failure to write the audit row must never block the action being audited,
so it is logged and swallowed."""
import logging

from .models import AuditEntry

log = logging.getLogger(__name__)


def audit(actor, action, target='', detail=''):
    try:
        AuditEntry.objects.create(actor=str(actor or '')[:150], action=str(action)[:40],
                                  target=str(target or '')[:120], detail=str(detail or '')[:500])
    except Exception:
        log.exception('audit write failed: %s %s %s', actor, action, target)
