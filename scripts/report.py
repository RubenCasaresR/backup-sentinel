#!/usr/bin/env python3
"""Publish factual Phase 1 evidence from tests already executed; never synthesize PASS."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ['docker', 'compose', '-p', 'backup-sentinel-lab']


def command(args):
    return subprocess.run(args, cwd=ROOT, check=True, text=True, capture_output=True, timeout=60).stdout.strip()


data = json.loads((ROOT / '.lab/test-results.json').read_text())
evidence = data['evidence']
m = evidence.get('integral_manifest', evidence.get('manifest'))
if not m:
    raise SystemExit('No successful backup evidence. Run and repair tests before reporting.')
data['environment'] = {
    'docker': command(['docker', '--version']),
    'compose': command(COMPOSE + ['version']),
    'git': command(['git', '--version']),
    'git_status': command(['git', 'status', '--short', '--branch']),
    'shellcheck': command(COMPOSE + ['exec', '-T', 'agent', 'shellcheck', '--version']),
    'source_server': command(COMPOSE + ['exec', '-T', 'source-db', 'mariadb', '--defaults-file=/run/secrets/root_client', '-N', '-B', '-e', 'SELECT VERSION();']),
    'restore_server': command(COMPOSE + ['exec', '-T', 'restore-db', 'mariadb', '--defaults-file=/run/secrets/root_client', '-N', '-B', '-e', 'SELECT VERSION();']),
    'resources': command(COMPOSE + ['ps', '-a']),
}
core = ['agent/bin/backup-sentinel', 'agent/lib/sentinel.py']
effective = command(COMPOSE + ['exec', '-T', 'agent', 'sha256sum'] + core)
for line, name in zip(effective.splitlines(), core):
    assert line.split()[0] == hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), 'Running core differs from working tree; rebuild and rerun tests.'
data['core_sha256'] = effective
code = '''import json,sys,tarfile,pathlib
p=pathlib.Path(sys.argv[1]); entries=tarfile.open(p/'files.tar.gz').getmembers()
reports=[]
for f in pathlib.Path('/restore').glob('*/recovery-report.json'):
    d=json.loads(f.read_text())
    if d.get('status')=='restored' and d.get('files',{}).get('backup_id')==p.name: reports.append(str(f))
print(json.dumps({'backup_directory_bytes':sum(f.stat().st_size for f in p.iterdir()),'regular_files':sum(e.isfile() for e in entries),'directories':sum(e.isdir() for e in entries),'symlinks':sum(e.issym() for e in entries),'original_file_bytes':sum(e.size for e in entries if e.isfile()),'recovery_reports':reports}))
'''
backup_path = evidence.get('integral_backup', evidence['backup'])
data['artifact_measurements'] = json.loads(command(COMPOSE + ['exec', '-T', 'agent', 'python3', '-c', code, backup_path]))
counts = {s: sum(r['status'] == s for r in data['results']) for s in ('PASS', 'FAIL', 'BLOCKED')}
measure = data['artifact_measurements']
report = [
    '# Informe de pruebas — Backup Sentinel Fase 1', '',
    f"Ejecución real UTC: **{data['executed_at']}**.", '',
    f"**PASS: {counts['PASS']} · FAIL: {counts['FAIL']} · BLOCKED: {counts['BLOCKED']}**.", '',
    'Generado por `python3 scripts/report.py` a partir de `.lab/test-results.json`; no vuelve a ejecutar ni altera resultados.', '',
    '| ID | Prueba ejecutada | Estado | Duración (s) |', '|---|---|---|---:|',
]
for r in data['results']:
    report.append(f"| {r['id']} | {r['test']} | {r['status']} | {r['seconds']:.3f} |")
report += ['', '## Evidencia de respaldo y recuperación', '',
    f'- Respaldo inicial conservado: `{evidence.get("backup")}`.',
    f'- Segundo respaldo distinto: `{evidence.get("second_backup")}`.',
    f'- Último respaldo integral: `{backup_path}`.',
    f'- Inicio: `{m["started_at"]}`; fin de creación: `{m["finished_at"]}`.',
    f'- Duración declarada por manifiesto: **{m["duration_seconds"]:.6f} s** (inicio con resolución de un segundo; excluye preflight y verificación/publicación finales).',
    f'- Tamaño de los cinco archivos del directorio: **{measure["backup_directory_bytes"]} bytes**.',
    f'- Archivos regulares: **{measure["regular_files"]}**, directorios: **{measure["directories"]}**, symlinks: **{measure["symlinks"]}**; bytes originales de archivos: **{measure["original_file_bytes"]}**.',
    '- El motor comparó bytes/permisos contra el tar y registros/metadatos SQL contra el inventario del manifiesto. La suite comparó además archivos y registros contra los orígenes ficticios.', '',
    '| Artefacto | Bytes | SHA-256 |', '|---|---:|---|']
for a in m['artifacts']:
    report.append(f'| {a["name"]} | {a["size"]} | `{a["sha256"]}` |')
report += ['', 'Informes de recuperación presentes en el volumen:', '']
report += ['- `' + p + '`' for p in measure['recovery_reports']]
if 'offline_recovery' in evidence:
    report += ['', 'Recuperación adicional sin origen disponible:', '',
        '- Directorios de origen ausentes, source-db detenido y archivo de credenciales del origen inexistente.',
        '- Resultado: `' + evidence['offline_recovery']['report']['status'] + '`; inventario SQL idéntico al respaldo inicial.',
        '- Informe: `' + evidence['offline_recovery']['target'] + '/recovery-report.json`.',
        '- El servidor de origen y sus directorios se repusieron al terminar la prueba.', '']
report += ['', '| Tabla restaurada | Registros | Hash de registros |', '|---|---:|---|']
for table, detail in m['database_inventory']['tables'].items():
    report.append(f'| {table} | {detail["rows"]} | `{detail["sha256"]}` |')
report += ['', 'Objetos SQL verificados: 1 vista, 1 trigger, 1 procedimiento, 1 evento desactivado y 1 FK. La prueba ejecutó vista/procedimiento y trigger con rollback; una inserción con FK inválida fue rechazada. Scheduler OFF antes y después; el evento no se ejecutó.', '',
    '## Versiones efectivas', '', '| Herramienta | Versión registrada |', '|---|---|']
for key, value in m['tools'].items():
    report.append(f'| {key} | {value} |')
for key in ('docker', 'compose', 'git', 'source_server', 'restore_server'):
    report.append(f'| {key} | {data["environment"][key]} |')
report += ['', 'ShellCheck:', '```text', data['environment']['shellcheck'], '```', '',
    '## Defectos encontrados y correcciones', '',
    '1. MariaDB rechazó el privilegio MySQL SHOW ROUTINE: se utilizó lectura de mysql.proc para rutinas, sin privilegios administrativos.',
    '2. mariadb-dump 11.4.14 no soporta --skip-definer: normalizador acotado de cabeceras DDL hacia CURRENT_USER.',
    '3. Importación inicial falló por DEFINER en cabecera versionada de evento: se añadió el patrón efectivo, manteniendo la cuenta de restore sin SET USER.',
    '4. Renombrar el esquema no es seguro para referencias calificadas de vistas/rutinas: se exige el mismo nombre en instancia independiente.',
    '5. Los wrappers iniciales de fallos estaban en tmpfs noexec y no sustituían el ejecutable: pruebas corregidas para usar un volumen privado ejecutable, sin relajar tmpfs.',
    '6. Revisión de symlinks detectó riesgo en resolver .. antes de expandir enlaces: se implementó resolución por componentes y prueba adversarial con hashes recalculados.',
    '7. Se deshabilitaron comandos locales del cliente MariaDB y LOCAL INFILE; prueba de SQL alterado demuestra que no crea el archivo de ejecución.',
    '8. Secretos root del laboratorio separados del mount de configuración del agente.', '',
    '9. El preflight de restauración inicialmente dependía de archivos/credenciales de origen: se separó el perfil de recuperación y se probó con origen ausente/detenido.', '',
    'Historial: primera suite completa de 34 casos: 28 PASS y 6 FAIL; tras correcciones, 36/36; revisión de seguridad, 38/38; revisión DR final, 39/39. El resultado anterior no se presenta como válido.', '',
    '## Pendientes fuera del alcance local', '',
    '| Verificación | Estado | Causa |', '|---|---|---|',
    '| Compatibilidad efectiva NEUBOX/JailShell | BLOCKED | Conexión al proveedor prohibida en esta fase |',
    '| SCP, almacenamiento cloud, inmutabilidad | BLOCKED | No implementados ni autorizados en Fase 1 |',
    '| Cifrado/autenticación para datos reales | BLOCKED | Requisito previo a un futuro piloto, fuera del core local de esta entrega |', '',
    f'Estos pendientes no se incluyen en las {len(data["results"])} pruebas locales. No hubo operaciones de producción. Los tiempos de este fixture pequeño no son una estimación de RTO/RPO empresarial.', '',
    '## Evidencia reproducible', '',
    'Ver [plan](test-plan.md), [README](../../README.md) y [JSON completo](phase-1-evidence.json). El JSON conserva manifiestos, inventarios, informes y hashes del core ejecutado. Los secretos y artefactos binarios permanecen fuera de Git.', '',
    '## Estado del proyecto Docker', '', '```text', data['environment']['resources'], '```', '',
    '## Estado de Git al generar el informe', '', '```text', data['environment']['git_status'], '```', '',
    'No se crearon commits ni se hizo push. Los archivos nuevos permanecen sin seguimiento hasta una revisión y commit expresamente solicitados.', '',
    ('**Veredicto de pruebas: GO para continuar desarrollo local; no apto para producción.**' if counts['FAIL'] == counts['BLOCKED'] == 0 else '**Veredicto de pruebas: NO-GO hasta corregir FAIL/BLOCKED.**'), '',
]
for r in data['results']:
    if r['status'] != 'PASS':
        report += [f'### Caso {r["id"]}: {r["status"]}', '', r['detail'], '']
directory = ROOT / 'docs/testing'
(directory / 'phase-1-test-report.md').write_text('\n'.join(line.rstrip() for line in '\n'.join(report).split('\n')))
(directory / 'phase-1-evidence.json').write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n')
print(json.dumps(counts))
print('Report and evidence published in docs/testing/.')
