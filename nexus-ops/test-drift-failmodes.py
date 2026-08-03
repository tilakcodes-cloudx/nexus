"""Prove the drift detector's failure paths FAIL. A check that cannot fail proves nothing."""
import os, sys, json, time, shutil, tempfile
sys.path.insert(0, '/home/orcab/nexus/backend')
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'nexus_core.settings')
os.chdir('/home/orcab/nexus/backend')
import django; django.setup()

from django.test import Client
from infra import drift

CACHE = drift.CACHE_PATH
BACKUP = CACHE + '.testbak'
results = []


def check(name, cond, detail=''):
    results.append((name, cond, detail))
    print('%-58s %s %s' % (name, 'PASS' if cond else '*** FAIL ***', detail))


def get():
    return Client().get('/api/infra/drift', HTTP_HOST='localhost').json()


shutil.copy(CACHE, BACKUP)
try:
    # 1. MISSING CACHE -> ok:false, never a clean verdict
    os.remove(CACHE)
    d = get()
    check('missing cache -> ok:false', d.get('ok') is False, str(d.get('stage')))
    check('missing cache -> no verdict rendered', 'verdict' not in d)
    check('missing cache -> real error text', 'never completed a run' in (d.get('error') or ''))
    check('missing cache -> signal1 still computed', d.get('signal1', {}).get('status') == 'CLEAN')

    # 2. STALE CACHE -> ok:false
    stale = json.load(open(BACKUP))
    stale['generated_at'] = time.time() - (drift.STALE_AFTER_SECONDS + 600)
    json.dump(stale, open(CACHE, 'w'))
    d = get()
    check('stale cache -> ok:false', d.get('ok') is False, str(d.get('stage')))
    check('stale cache -> says STALE', 'STALE' in (d.get('error') or ''))
    check('stale cache -> no verdict rendered', 'verdict' not in d)

    # 3. CACHED SIGNAL2 == UNKNOWN -> ok:false (must NOT be read as clean)
    unk = json.load(open(BACKUP))
    unk['generated_at'] = time.time()
    unk['signal2'] = {'status': 'UNKNOWN', 'exit_code': 1,
                      'error': 'simulated: cluster unreachable', 'summary': None}
    json.dump(unk, open(CACHE, 'w'))
    d = get()
    check('signal2 UNKNOWN -> ok:false', d.get('ok') is False, str(d.get('stage')))
    check('signal2 UNKNOWN -> surfaces real error',
          'cluster unreachable' in (d.get('error') or ''))
    check('signal2 UNKNOWN -> no verdict rendered', 'verdict' not in d)

    # 4. combine() is never optimistic
    check('combine(CLEAN,UNKNOWN) == UNKNOWN', drift.combine(['CLEAN', 'UNKNOWN']) == 'UNKNOWN')
    check('combine(CLEAN,DRIFT)   == DRIFT',   drift.combine(['CLEAN', 'DRIFT']) == 'DRIFT')
    check('combine(DRIFT,UNKNOWN) == UNKNOWN', drift.combine(['DRIFT', 'UNKNOWN']) == 'UNKNOWN')
    check('combine(None,CLEAN)    == UNKNOWN', drift.combine([None, 'CLEAN']) == 'UNKNOWN')
    check('combine(CLEAN,CLEAN)   == CLEAN',   drift.combine(['CLEAN', 'CLEAN']) == 'CLEAN')

    # 5. terraform exit 1 must map to UNKNOWN, not CLEAN.
    #    Point the plan at a directory with no terraform config.
    orig_dir = drift.TERRAFORM_DIR
    tmp = tempfile.mkdtemp()
    try:
        drift.TERRAFORM_DIR = tmp
        sig = drift.terraform_plan_signal()
        check('terraform error -> UNKNOWN (not CLEAN)', sig['status'] == 'UNKNOWN',
              'exit=%s' % sig.get('exit_code'))
        check('terraform error -> carries real error text', bool(sig.get('error')))
    finally:
        drift.TERRAFORM_DIR = orig_dir
        shutil.rmtree(tmp, ignore_errors=True)

    # 6. Signal 1 must RAISE on collection failure, never return an empty set.
    orig_kubectl = drift.KUBECTL_BIN
    try:
        drift.KUBECTL_BIN = '/nonexistent/kubectl'
        try:
            drift.live_tenant_namespaces()
            check('kubectl failure -> raises (no empty set)', False, 'returned instead')
        except Exception:
            check('kubectl failure -> raises (no empty set)', True)
        d = get()
        check('kubectl failure -> endpoint ok:false', d.get('ok') is False, str(d.get('stage')))
    finally:
        drift.KUBECTL_BIN = orig_kubectl

    # 7. NO-APPLY GUARANTEE
    for sub, flags in [('apply', ()), ('destroy', ('-auto-approve',)),
                       ('import', ('a', 'b')), ('state', ('rm', 'x'))]:
        try:
            drift._run_terraform(sub, *flags)
            check('no-apply: terraform %s refused' % sub, False, 'IT RAN')
        except drift.DriftGuardError:
            check('no-apply: terraform %s refused' % sub, True)
        except Exception as e:
            check('no-apply: terraform %s refused' % sub, False, 'wrong exc %r' % e)

    # Shell-injection attempt must be inert data, not a second command.
    try:
        drift._run_terraform('plan; terraform apply -auto-approve')
        check('no-apply: injected subcommand refused', False, 'IT RAN')
    except drift.DriftGuardError:
        check('no-apply: injected subcommand refused', True)

finally:
    shutil.move(BACKUP, CACHE)

print()
failed = [n for n, ok, _ in results if not ok]
print('%d/%d passed' % (len(results) - len(failed), len(results)))
if failed:
    print('FAILED: %s' % failed)
    sys.exit(1)
print('cache restored:', os.path.exists(CACHE))
