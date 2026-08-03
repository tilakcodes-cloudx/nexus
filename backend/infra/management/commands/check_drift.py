"""
Timer entry point for the NEXUS drift detector. READ ONLY.

Runs both signals, writes the result to drift.CACHE_PATH for /api/infra/drift
to serve, and encodes the verdict in its EXIT CODE so systemd can alert:

    0  CLEAN    Terraform still describes reality
    1  UNKNOWN  the detector could not tell  -> OnFailure fires
    2  DRIFT    real drift found             -> OnFailure fires

Both 1 and 2 are deliberately non-zero. `SuccessExitStatus=` is NOT set on the
unit, so systemd treats each as a failure and runs the OnFailure handler. The
tradeoff is accepted and worth stating: while drift is outstanding this alerts
every hour until someone reconciles it. That is the intended pressure — drift
that stops nagging is drift that gets forgotten, and this project has already
lost a tenant's isolation to exactly that.

This command NEVER reconciles anything. It cannot: see the no-apply guarantee
in infra/drift.py, which it re-proves on every run before doing any work.
"""

import json
import os
import tempfile

from django.core.management.base import BaseCommand

from infra import drift


class Command(BaseCommand):
    help = 'Detect drift between the live cluster, Django and Terraform. Read-only.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--print', action='store_true', dest='print_json',
            help='Also print the full result as JSON.')

    def handle(self, *args, **options):
        # Re-prove the no-apply guarantee before touching anything. If the
        # guard has been weakened, this run aborts rather than proceeding.
        try:
            refused = drift.assert_no_apply_path()
        except AssertionError as exc:
            self.stderr.write('FATAL: %s' % exc)
            raise SystemExit(1)
        self.stdout.write('no-apply guard OK (%d mutating subcommands refused)' % len(refused))

        result = drift.run_full_check()
        self._write_cache(result)

        s1 = result['signal1']
        s2 = result['signal2']
        verdict = result['verdict']

        self.stdout.write('signal1 (three-way diff): %s' % s1.get('status'))
        for name, items in (s1.get('findings') or {}).items():
            if items:
                self.stdout.write('  %s: %s' % (name, ', '.join(items)))
        if s1.get('error'):
            self.stdout.write('  error: %s' % s1['error'])

        self.stdout.write('signal2 (terraform plan): %s (exit=%s) %s'
                          % (s2.get('status'), s2.get('exit_code'),
                             s2.get('summary') or ''))
        if s2.get('error'):
            self.stdout.write('  error: %s' % s2['error'])
        for line in (s2.get('detail') or []):
            self.stdout.write('  %s' % line)

        self.stdout.write('VERDICT: %s' % verdict)

        if options.get('print_json'):
            self.stdout.write(json.dumps(result, indent=2))

        raise SystemExit({'CLEAN': 0, 'UNKNOWN': 1, 'DRIFT': 2}.get(verdict, 1))

    def _write_cache(self, result):
        """
        Atomic replace, so a reader never sees a half-written file and the API
        never has to guess whether a truncated JSON means "no drift".
        """
        path = drift.CACHE_PATH
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix='.drift-')
        try:
            with os.fdopen(fd, 'w') as fh:
                json.dump(result, fh, indent=2)
            os.replace(tmp, path)
        except Exception:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
