#!/usr/bin/env python3
"""Real container tests. No external services, production data or global Docker operations."""
import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ['docker', 'compose', '-p', 'backup-sentinel-lab']
AGENT = 'agent/bin/backup-sentinel'
RESULTS = []
EVIDENCE = {}
CONFIG = json.loads((ROOT / '.lab/agent/config.json').read_text())


def compose(*args, check=True, input=None):
    p = subprocess.run(COMPOSE + list(args), cwd=ROOT, input=input, text=True, capture_output=True, timeout=180)
    if check and p.returncode:
        raise AssertionError(f'command failed ({p.returncode}): {p.stdout} {p.stderr}')
    return p


def execute(*args, check=True):
    return compose('exec', '-T', 'agent', *args, check=check)


def py(code, *args, check=True):
    return execute('python3', '-c', code, *args, check=check)


def sql(service, statement, check=True):
    return compose('exec', '-T', service, 'mariadb', '--defaults-file=/run/secrets/root_client', '-N', '-B', '-e', statement, check=check)


def conf(name, **updates):
    path = ROOT / '.lab/agent' / (name + '.json')
    path.write_text(json.dumps(CONFIG | updates))
    path.chmod(0o600)
    return '/config/' + path.name


def rejected(*args, code=None):
    result = execute(AGENT, *args, check=False)
    assert result.returncode != 0, 'unexpected success'
    if code is not None:
        assert result.returncode == code, f'expected {code}, got {result.returncode}: {result.stderr}'
    return result


def test(number, name, action):
    start = time.monotonic()
    requires_backup = {4, 5, 6, 7, 8, 9, 12, 13, 14, 22, 23, 24, 25, 26, 27, 28, 30, 37, 38, 39}
    if (number in requires_backup and globals().get('B') is None) or (number in (24, 25, 26) and 'recovery_report' not in EVIDENCE):
        RESULTS.append({'id': number, 'test': name, 'status': 'BLOCKED', 'seconds': 0, 'detail': 'Prerequisite backup or successful restoration failed; see earlier results.'})
        print(f'{number:02d} BLOCKED {name}', flush=True)
        return
    try:
        detail = action()
        status = 'PASS'
    except Exception as error:
        status, detail = 'FAIL', str(error)
    RESULTS.append({'id': number, 'test': name, 'status': status, 'seconds': round(time.monotonic()-start, 3), 'detail': str(detail or '')})
    print(f'{number:02d} {status} {name}' + (f': {detail}' if status != 'PASS' else ''), flush=True)


def assert_that(condition, message='assertion failed'):
    assert condition, message


def source_mutation(code):
    # A short-lived fixture container has RW source; agent always has RO source.
    return compose('run', '--rm', '--no-deps', 'seed', 'python3', '-c', code)


def backup():
    result = execute(AGENT, 'backup')
    path = result.stdout.strip()
    assert path.startswith('/backups/demo/')
    return path


def manifest(path):
    return json.loads(execute(AGENT, 'verify', '--backup', path).stdout)


def archive_assert(code):
    py('import tarfile,sys,hashlib; t=tarfile.open(sys.argv[1]+"/files.tar.gz"); ' + code, B)


def reset_restore():
    # Explicit fixture reset on the independent lab database only; never part of agent.
    sql('restore-db', "DROP DATABASE IF EXISTS demo; CREATE DATABASE demo; GRANT ALL PRIVILEGES ON demo.* TO 'sentinel_restore'@'%';")


def altered(kind):
    dest = '/backups/demo/security-' + str(uuid.uuid4())
    code = '''import pathlib,shutil,sys,json,hashlib,tarfile,io
src,dest,kind=sys.argv[1:]
shutil.copytree(src,dest)
p=pathlib.Path(dest)
if kind=='corrupt':
    with (p/'files.tar.gz').open('r+b') as f: f.seek(20); f.write(b'BROKEN')
elif kind=='partial':
    (p/'database.sql.gz').unlink()
elif kind=='manifest':
    m=json.loads((p/'manifest.json').read_text()); m['status']='failed'; (p/'manifest.json').write_text(json.dumps(m))
else:
    with tarfile.open(p/'files.tar.gz','w:gz') as t:
        x=tarfile.TarInfo({'traversal':'../escape','absolute':'/tmp/escape','symlink':'public_html/evil','hardlink':'public_html/evil','ancestor':'public_html/evil'}[kind])
        x.mode=0o600
        if kind in ('symlink','ancestor'): x.type=tarfile.SYMTYPE; x.linkname='/tmp'
        elif kind=='hardlink': x.type=tarfile.LNKTYPE; x.linkname='../escape'
        else: x.size=1
        t.addfile(x,io.BytesIO(b'x') if x.isfile() else None)
    m=json.loads((p/'manifest.json').read_text())
    for a in m['artifacts']:
        f=p/a['name']; a['size']=f.stat().st_size; a['sha256']=hashlib.sha256(f.read_bytes()).hexdigest()
    (p/'manifest.json').write_text(json.dumps(m))
    (p/'checksums.sha256').write_text(''.join(a['sha256']+'  '+a['name']+'\\n' for a in m['artifacts']))
print(dest)
'''
    py(code, B, dest, kind)
    return dest


def dependency_test():
    execute(AGENT, 'doctor')
    # A restricted PATH containing only bootstrap tools must fail dependency detection.
    py('import pathlib,os; p=pathlib.Path("/tmp/minpath"); p.mkdir(exist_ok=True); [(p/n).symlink_to("/usr/bin/"+n) for n in ("bash","dirname") if not (p/n).exists()]')
    r = execute('/usr/bin/env', 'PATH=/tmp/minpath', '/bin/bash', AGENT, 'doctor', check=False)
    assert r.returncode == 10
    return 'doctor succeeds; missing dependencies returns 10'


def unavailable():
    compose('stop', 'source-db')
    try:
        rejected('backup', code=21)
    finally:
        compose('start', '--wait', 'source-db')


def permissions():
    py('import os; os.chmod("/backups",0o500)')
    try:
        rejected('backup', code=11)
    finally:
        py('import os; os.chmod("/backups",0o700)')


def wrappers(name, body):
    py('from pathlib import Path; import sys; p=Path("/backups/.test-tools")/sys.argv[1]; p.mkdir(parents=True,exist_ok=True); f=p/"tar"; f.write_text(sys.argv[2]); f.chmod(0o700)', name, '#!/bin/bash\n' + body)
    return '/backups/.test-tools/' + name + ':/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin'


def generation_failure():
    path = wrappers('failbin', 'exit 77\n')
    r = execute('env', 'PATH=' + path, AGENT, 'backup', check=False)
    assert r.returncode == 20, (r.returncode, r.stdout, r.stderr)
    py('from pathlib import Path; import json; f=list(Path("/backups/demo/failed").glob("*/failure.json")); assert f and any(json.loads(p.read_text())["exit_code"]==20 for p in f)')


def interrupted():
    path = wrappers('slowbin', 'if [[ "$1" == --version ]]; then exec /usr/bin/tar --version; fi\necho $$ > /tmp/slow-child\nsleep 60\n')
    code = '''import subprocess,os,time,pathlib,json,signal,sys
p=subprocess.Popen(['env','PATH='+sys.argv[1],sys.argv[2],'backup'],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
marker=pathlib.Path('/tmp/slow-child'); marker.unlink(missing_ok=True)
for _ in range(300):
    if marker.exists(): break
    if p.poll() is not None: raise RuntimeError('backup exited before interruption')
    time.sleep(.1)
else: p.kill(); raise RuntimeError('timeout waiting for producer')
child=int(marker.read_text()); p.send_signal(signal.SIGTERM); out,err=p.communicate(timeout=15)
assert p.returncode==143,(p.returncode,err)
try: os.kill(child,0)
except ProcessLookupError: pass
else: raise RuntimeError('producer survived interruption')
assert any(json.loads(f.read_text())['exit_code']==143 for f in pathlib.Path('/backups/demo/failed').glob('*/failure.json'))
'''
    py(code, path, AGENT)


def concurrency():
    code = '''import subprocess,pathlib,time,sys,signal
lock=open('/backups/demo/.lock','w')
import fcntl
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
p=subprocess.run([sys.argv[1],'backup'],capture_output=True)
assert p.returncode==12,(p.returncode,p.stderr)
'''
    py(code, AGENT)


def preservation():
    before = manifest(B)
    newer = backup()
    assert newer != B
    assert manifest(B) == before
    EVIDENCE['second_backup'] = newer


def restore_files():
    reset_restore()
    result = execute(AGENT, 'restore', '--backup', B, '--target', TARGET)
    EVIDENCE['recovery_report'] = json.loads(result.stdout)
    py('import pathlib,sys,hashlib,os; s=pathlib.Path("/source"); t=pathlib.Path(sys.argv[1]); files=[p for p in s.rglob("*") if p.is_file() and not p.is_symlink() and "cache" not in p.parts]; assert files; [(lambda q: (q.read_bytes()==p.read_bytes() or (_ for _ in ()).throw(AssertionError(str(p)))))(t/p.relative_to(s)) for p in files]; assert os.readlink(t/"public_html/local-link")=="index.html"; print(len(files),"original files equal restored bytes")', TARGET)


def records():
    for table in ('customers', 'orders', 'audit'):
        a = sql('source-db', 'SELECT * FROM demo.' + table + ' ORDER BY id;').stdout
        b = sql('restore-db', 'SELECT * FROM demo.' + table + ' ORDER BY id;').stdout
        assert a == b
    assert sql('restore-db', 'SELECT COUNT(*) FROM demo.orders o LEFT JOIN demo.customers c ON o.customer_id=c.id WHERE c.id IS NULL;').stdout.strip() == '0'


def objects():
    for stmt in ('SELECT * FROM demo.customer_totals ORDER BY id;', 'CALL demo.order_count();'):
        assert sql('source-db', stmt).stdout == sql('restore-db', stmt).stdout
    # Transaction rolled back: prove trigger executes without changing recovered evidence.
    assert sql('restore-db', "START TRANSACTION; INSERT INTO demo.orders VALUES(99,1,1); SELECT COUNT(*) FROM demo.audit WHERE message='order:99'; ROLLBACK;").stdout.strip() == '1'
    assert sql('restore-db', "SELECT STATUS FROM information_schema.events WHERE event_schema='demo'; SELECT @@event_scheduler;").stdout.strip() == 'DISABLED\nOFF'
    assert sql('restore-db', 'INSERT INTO demo.orders VALUES(100,999,1);', check=False).returncode != 0


def traversal():
    for kind in ('traversal', 'absolute', 'symlink', 'hardlink', 'ancestor'):
        bad = altered(kind)
        rejected('verify', '--backup', bad, code=30)
        rejected('restore', '--backup', bad, '--target', '/restore/attack-' + kind, code=30)


def restore_source():
    reset_restore()
    rejected('restore', '--backup', B, '--target', '/source/public_html', code=40)
    rejected('restore', '--backup', B, '--target', '/tmp/unauthorized', code=40)


def secret_logs():
    py('from pathlib import Path; import sys; forbidden=[b"lab-backup-fictional",b"lab-restore-fictional",b"lab-root-fictional",b"exclusively-fictional"]; files=list(Path("/backups").rglob("execution.log"))+list(Path("/backups").rglob("manifest.json")); assert files; assert not any(s in p.read_bytes() for s in forbidden for p in files)')


def partials():
    rejected('verify', '--backup', altered('partial'), code=30)
    rejected('verify', '--backup', altered('manifest'), code=30)
    py('from pathlib import Path; import shutil,sys; p=Path("/backups/demo/.incomplete/stale-test"); p.mkdir(exist_ok=True); [(shutil.copy2(f,p/f.name)) for f in Path(sys.argv[1]).iterdir()]', B)
    rejected('verify', '--backup', '/backups/demo/.incomplete/stale-test', code=30)


def integral():
    b = backup()
    m = manifest(b)
    target = '/restore/e2e-' + str(uuid.uuid4())
    result = execute(AGENT, 'restore', '--backup', b, '--target', target)
    report = json.loads(result.stdout)
    assert report['database_inventory'] == m['database_inventory']
    records()
    objects()
    EVIDENCE['integral_backup'] = b
    EVIDENCE['integral_manifest'] = m
    EVIDENCE['integral_recovery'] = report


test(1, 'Dependencias presentes y ausentes', dependency_test)
test(2, 'Configuración válida', lambda: execute(AGENT, 'doctor'))
test(3, 'Configuración inválida e inyección inerte', lambda: rejected('backup', '--config', conf('invalid', system_id='$(touch /tmp/pwn)'), code=11))
# Dependent tests are BLOCKED if their real prerequisite fails, never fabricated PASS.
try:
    B = backup()
    EVIDENCE['backup'] = B
    EVIDENCE['manifest'] = manifest(B)
except Exception as error:
    B = None
    EVIDENCE['setup_error'] = str(error)
TARGET = '/restore/test-' + str(uuid.uuid4())

test(4, 'Respaldo de archivos', lambda: (assert_that(B is not None), archive_assert('assert len(t.getmembers()) > 10')))
test(5, 'Respaldo de base de datos', lambda: py('import gzip,sys; data=gzip.open(sys.argv[1]+"/database.sql.gz").read(); assert all(x in data for x in (b"CREATE TABLE",b"INSERT INTO",b"PROCEDURE",b"TRIGGER",b"EVENT"))', B))
test(6, 'Archivos ocultos', lambda: archive_assert('assert "public_html/.env" in t.getnames() and "public_html/.htaccess" in t.getnames()'))
test(7, 'Binarios conservados', lambda: archive_assert('assert t.extractfile("private/data.bin").read() == bytes(range(256))*128'))
test(8, 'Espacios y caracteres especiales', lambda: archive_assert('assert any("space & $" in x and "ñ" in x for x in t.getnames())'))
test(9, 'Exclusiones', lambda: archive_assert('assert not any("cache" in x for x in t.getnames())'))
test(10, 'Rutas autorizadas', lambda: rejected('backup', '--config', conf('unauthorized', source_root='/etc'), code=11))

def dangerous_source():
    source_mutation('from pathlib import Path; Path("/source/public_html/danger").symlink_to("/etc/passwd")')
    try:
        rejected('backup', code=11)
    finally:
        source_mutation('from pathlib import Path; Path("/source/public_html/danger").unlink()')

test(11, 'Rechazo de enlaces peligrosos', dangerous_source)
test(12, 'Manifiesto estructurado', lambda: assert_that(EVIDENCE['manifest']['schema_version'] == 1 and EVIDENCE['manifest']['status'] == 'complete'))
test(13, 'SHA-256 y gzip', lambda: manifest(B))
test(14, 'Corrupción detectada', lambda: rejected('verify', '--backup', altered('corrupt'), code=30))
test(15, 'Origen inexistente', lambda: rejected('backup', '--config', conf('missing', directories=['missing']), code=11))

def bad_credentials():
    p=ROOT/'.lab/agent/bad.cnf'; p.write_text('[client]\nhost=source-db\nprotocol=tcp\nuser=sentinel_backup\npassword=wrong-fictional\n'); p.chmod(0o600)
    r=rejected('backup', '--config', conf('bad-creds', db_options='/config/bad.cnf'), code=21)
    assert 'wrong-fictional' not in r.stderr

test(16, 'Credenciales incorrectas', bad_credentials)
test(17, 'Base no disponible', unavailable)
test(18, 'Destino sin permisos', permissions)
test(19, 'Fallo durante generación', generation_failure)
test(20, 'Interrupción y limpieza de procesos', interrupted)
test(21, 'Bloqueo concurrente', concurrency)
test(22, 'Preservación de respaldos', preservation)
test(23, 'Restauración y comparación de archivos', restore_files)
test(24, 'Restauración de base de datos', lambda: assert_that(EVIDENCE['recovery_report']['database_inventory'] == EVIDENCE['manifest']['database_inventory']))
test(25, 'Registros y claves foráneas', records)
test(26, 'Vistas, triggers, rutinas y eventos', objects)
test(27, 'Traversal, rutas absolutas y enlaces de paquete', traversal)
test(28, 'Rechazo de restauración sobre origen', restore_source)
test(29, 'Ausencia de secretos en logs y manifiestos', secret_logs)
test(30, 'Respaldos incompletos rechazados', partials)
test(31, 'Integral backup verify restore', integral)
test(32, 'ShellCheck', lambda: execute('shellcheck', AGENT))
test(33, 'Sintaxis Bash', lambda: execute('bash', '-n', AGENT))

def nontransactional():
    sql('source-db', 'CREATE TABLE demo.nontransactional (id INT) ENGINE=MyISAM;')
    try:
        rejected('backup', code=21)
    finally:
        sql('source-db', 'DROP TABLE demo.nontransactional;')

test(34, 'Rechazo de tablas no transaccionales', nontransactional)

def private_options():
    path = ROOT / '.lab/agent' / 'public-options.cnf'
    path.write_text((ROOT / '.lab/agent/backup.cnf').read_text())
    path.chmod(0o644)
    rejected('doctor', '--config', conf('public-options', db_options='/config/public-options.cnf'), code=11)

def pipeline_failure():
    path = wrappers('dumpfail', 'exec /usr/bin/tar "$@"\n')
    script = '#!/bin/bash\nif [[ "$1" == --version ]]; then exec /usr/bin/mariadb-dump --version; fi\nprintf partial\nexit 77\n'
    py('from pathlib import Path; import sys; p=Path("/backups/.test-tools/dumpfail/mariadb-dump"); p.write_text(sys.argv[1]); p.chmod(0o700)', script)
    r = execute('env', 'PATH=' + path, AGENT, 'backup', check=False)
    assert r.returncode == 21, (r.returncode, r.stderr)

test(35, 'Rechazo de secretos con permisos abiertos', private_options)
test(36, 'Fallo del productor SQL en pipeline', pipeline_failure)

def indirect_links():
    bad = altered('symlink')
    code = '''import tarfile,io,pathlib,json,hashlib,sys
p=pathlib.Path(sys.argv[1])
with tarfile.open(p/'files.tar.gz','w:gz') as t:
    for name in ('public_html','private'):
        e=tarfile.TarInfo(name); e.type=tarfile.DIRTYPE; e.mode=0o700; t.addfile(e)
    e=tarfile.TarInfo('private/data.bin'); e.size=1; e.mode=0o600; t.addfile(e,io.BytesIO(b'x'))
    for name,target in (('public_html/a','.'),('public_html/b','a/../../private/data.bin')):
        e=tarfile.TarInfo(name); e.type=tarfile.SYMTYPE; e.linkname=target; e.mode=0o777; t.addfile(e)
m=json.loads((p/'manifest.json').read_text())
for a in m['artifacts']:
    f=p/a['name']; a['size']=f.stat().st_size; a['sha256']=hashlib.sha256(f.read_bytes()).hexdigest()
(p/'manifest.json').write_text(json.dumps(m))
(p/'checksums.sha256').write_text(''.join(a['sha256']+'  '+a['name']+'\\n' for a in m['artifacts']))
'''
    py(code, bad)
    rejected('verify', '--backup', bad, code=30)

def sql_client_commands():
    bad = altered('symlink')
    code = '''import pathlib,sys,shutil,gzip,json,hashlib
p=pathlib.Path(sys.argv[1]); src=pathlib.Path(sys.argv[2]); shutil.copy2(src/'files.tar.gz',p/'files.tar.gz')
with gzip.open(p/'database.sql.gz','wb') as f: f.write(b'\\\\! touch /backups/SQL_COMMAND_EXECUTED\\n-- Dump completed on 2026-12-03\\n')
m=json.loads((p/'manifest.json').read_text())
for a in m['artifacts']:
    f=p/a['name']; a['size']=f.stat().st_size; a['sha256']=hashlib.sha256(f.read_bytes()).hexdigest()
(p/'manifest.json').write_text(json.dumps(m))
(p/'checksums.sha256').write_text(''.join(a['sha256']+'  '+a['name']+'\\n' for a in m['artifacts']))
'''
    py(code, bad, B)
    reset_restore()
    rejected('restore', '--backup', bad, '--target', '/restore/sql-attack-' + str(uuid.uuid4()), code=40)
    py('from pathlib import Path; assert not Path("/backups/SQL_COMMAND_EXECUTED").exists()')
    # Return the independent instance to a successfully verified recovery as final evidence.
    integral()

test(37, 'Escape indirecto mediante symlinks', indirect_links)
test(38, 'SQL alterado no ejecuta comandos locales', sql_client_commands)

def recovery_without_source():
    reset_restore()
    source_mutation('from pathlib import Path; r=Path("/source"); (r/"public_html").rename(r/"offline-public_html"); (r/"private").rename(r/"offline-private")')
    compose('stop', 'source-db')
    try:
        target = '/restore/offline-' + str(uuid.uuid4())
        cfg = conf('offline-recovery', db_options='/config/nonexistent-source-credentials.cnf')
        result = execute(AGENT, 'restore', '--backup', B, '--target', target, '--config', cfg)
        report = json.loads(result.stdout)
        assert report['database_inventory'] == EVIDENCE['manifest']['database_inventory']
        EVIDENCE['offline_recovery'] = {'target': target, 'report': report, 'conditions': 'source directories absent; source-db stopped; source credentials missing'}
    finally:
        source_mutation('from pathlib import Path; r=Path("/source"); (r/"offline-public_html").rename(r/"public_html"); (r/"offline-private").rename(r/"private")')
        compose('start', '--wait', 'source-db')

test(39, 'Recuperación sin archivos, BD ni credenciales del origen', recovery_without_source)

# Do not serialize command reprs, SQL or accidental exception contents containing credentials.
for result in RESULTS:
    if result['status'] == 'PASS':
        result['detail'] = ''
    else:
        for secret in ('lab-backup-fictional', 'lab-restore-fictional', 'lab-root-fictional'):
            result['detail'] = result['detail'].replace(secret, '[REDACTED]')
output = {'executed_at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'results': RESULTS, 'evidence': EVIDENCE}
(ROOT / '.lab/test-results.json').write_text(json.dumps(output, indent=2, ensure_ascii=False))
print(json.dumps({s: sum(r['status'] == s for r in RESULTS) for s in ('PASS', 'FAIL', 'BLOCKED')}))
sys.exit(1 if any(r['status'] != 'PASS' for r in RESULTS) else 0)
