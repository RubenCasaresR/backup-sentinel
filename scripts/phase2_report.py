#!/usr/bin/env python3
"""Publish executed evidence; BLOCKED is never promoted to PASS."""
import datetime
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
LAB=ROOT/'.lab/phase2'
os.umask(0o077)
os.environ['PATH']=str(ROOT/'.lab/tools/usr/bin')+':'+str(Path(sys.executable).parent)+':'+os.environ['PATH']


def load(path):
    return json.loads(path.read_text())


def totals(results):
    return {status:sum(r['status']==status for r in results) for status in ('PASS','FAIL','BLOCKED')}


def command(args):
    result=subprocess.run(args,cwd=ROOT,check=False,capture_output=True,text=True,timeout=30)
    return {'command':args,'returncode':result.returncode,'stdout':result.stdout.strip(),'stderr':result.stderr.strip()}


results=[]
for case in ET.parse(LAB/'junit.xml').iter('testcase'):
    match=re.match(r'test_(\d+)_',case.attrib['name'])
    if not match:
        continue
    skipped=case.find('skipped')
    failed=case.find('failure') is not None or case.find('error') is not None
    results.append({'id':int(match[1]),'test':case.attrib['name'],'status':'BLOCKED' if skipped is not None else ('FAIL' if failed else 'PASS'),'seconds':float(case.attrib.get('time',0)),'detail':skipped.attrib.get('message','') if skipped is not None else ('See private JUnit failure; no secret-bearing traceback published.' if failed else '')})
results.sort(key=lambda r:r['id'])
baseline=load(ROOT/'docs/testing/phase-1-baseline.json')
regression=load(ROOT/'.lab/test-results.json')
regression_results=[{key:r[key] for key in ('id','test','status','seconds')} for r in regression['results']]
unchanged_tests=hashlib.sha256((ROOT/'tests/run.py').read_bytes()).hexdigest()==baseline['files']['tests/run.py']
snapshot_valid=hashlib.sha256((ROOT/'.lab/phase1-baseline.tar.gz').read_bytes()).hexdigest()==baseline['archive_sha256']
assert unchanged_tests and snapshot_valid, 'Baseline/original test suite unexpectedly changed.'
source_paths=[]
for directory in ('agent','sentinel_core','sentinel_remote','receiver','storage','scripts','tests'):
    source_paths.extend(p for p in (ROOT/directory).rglob('*') if p.is_file() and '__pycache__' not in p.parts and (p.suffix in ('.py','.txt','.lock') or p.parent.name=='bin'))
source_paths.extend(ROOT/p for p in ('compose.yaml','infrastructure/lab/Dockerfile','infrastructure/lab/receiver.Dockerfile','infrastructure/lab/init.sql','infrastructure/lab/seed.py','requirements-phase2.txt','requirements-phase2.lock'))
hashes={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(source_paths))}
changed=[name for name,sha in baseline['files'].items() if (ROOT/name).exists() and hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=sha]
security=load(LAB/'security-review.json')
bandit=security['bandit']
findings=[{key:r[key] for key in ('filename','line_number','test_id','issue_severity','issue_confidence','issue_text')} for r in bandit['results']]
dependencies=[{'name':d['name'],'version':d['version'],'advisories':[v['id'] for v in d.get('vulns',[])]} for d in security['dependency_audit']['dependencies']]
initial=load(LAB/'dependency-audit-initial.json') if (LAB/'dependency-audit-initial.json').exists() else {'dependencies':[]}
initial_issues=[{'name':d['name'],'version':d['version'],'advisories':[v['id'] for v in d.get('vulns',[])]} for d in initial['dependencies'] if d.get('vulns')]
performance=load(LAB/'performance.json') if (LAB/'performance.json').exists() else {'results':[]}
docker_performance=load(LAB/'performance-docker.json') if (LAB/'performance-docker.json').exists() else None
versions={name:command(args) for name,args in {'python':['python3','--version'],'age':['age','--version'],'openssl':['openssl','version'],'curl':['curl','--disable','--version'],'bash':['bash','--version'],'shellcheck':['shellcheck','--version']}.items()}
mandatory=[r for r in results if r['id']<=38]
additional=[r for r in results if r['id']>38]
advisories=sum(len(d['advisories']) for d in dependencies)
go=totals(regression_results)['PASS']==39 and len(mandatory)==38 and totals(mandatory)['PASS']==38 and totals(results)['FAIL']==0 and totals(results)['BLOCKED']==0 and advisories==0 and not any(f['issue_severity']=='HIGH' for f in findings) and all(r['returncode']==0 for r in security['checks'] if r['name']!='Bandit unfiltered')
phase1_raw=totals(regression_results)
static=[{k:v for k,v in r.items() if k in ('name','command','returncode','files')} for r in security['checks']]
packages={name:importlib.metadata.version(name) for name in ('fastapi','uvicorn','starlette','cryptography','pytest','pip','ruff','bandit','pip-audit')}
evidence={'schema_version':1,'generated_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'verdict':'GO_LOCAL_DEVELOPMENT_ONLY' if go else 'NO-GO','production_authorized':False,'baseline':{'snapshot_sha256':baseline['archive_sha256'],'snapshot_valid':snapshot_valid,'original_tests_sha256':baseline['files']['tests/run.py'],'original_tests_unchanged':unchanged_tests},'phase1_regression':{'executed_at':regression['executed_at'],'raw_summary':phase1_raw,'gate':'BLOCKED' if phase1_raw['PASS']!=39 else 'PASS','reason':'Docker Desktop daemon and WSL integration unavailable; raw failures are infrastructure errors' if phase1_raw['PASS']!=39 else '', 'results':regression_results},'phase2':{'mandatory_summary':totals(mandatory),'additional_summary':totals(additional),'summary':totals(results),'results':results},'performance_files_only':performance,'performance_docker_sql':docker_performance,'static_checks':static,'bandit_findings_unfiltered':findings,'bandit_metrics':bandit['metrics']['_totals'],'bandit_triage':'B404/B603/B607/B606: declared executables and argv without shell, trusted operator PATH. B608: source metadata encoded as hex or backtick-escaped identifiers; no HTTP interpolation. Kept as warnings, not a clean scan.','dependency_audit':dependencies,'initial_dependency_findings_corrected':initial_issues,'python_packages':packages,'binary_versions':versions,'modified_baseline_files':changed,'source_sha256':hashes,'git_status':command(['git','status','--short','--branch']),'git_diff':command(['git','diff']),'git_cached_diff':command(['git','diff','--cached']),'original_phase1_evidence_preserved':hashlib.sha256((ROOT/'docs/testing/phase-1-evidence.json').read_bytes()).hexdigest()==baseline['files']['docs/testing/phase-1-evidence.json']}
if (LAB/'workspace-review.json').exists():
    evidence['workspace_review']=load(LAB/'workspace-review.json')
out=ROOT/'docs/testing'
(out/'phase-2-evidence.json').write_text(json.dumps(evidence,indent=2,ensure_ascii=False)+'\n')
lines=['# Informe de pruebas Fase 2','',f'Generado UTC: {evidence["generated_at"]}.','',f'**Veredicto: {evidence["verdict"]}. Producción no autorizada.**','',
       '## Regresión original','',f'Intento bruto: **{phase1_raw["PASS"]} PASS, {phase1_raw["FAIL"]} FAIL, {phase1_raw["BLOCKED"]} BLOCKED**. Los comandos Docker no llegaron a ejecutarse. El gate completo permanece BLOCKED; no se reutilizan los 39 PASS históricos. Suite original y snapshot verificados por hash.','',
       '## Pruebas nuevas ejecutadas','',f'Obligatorias 01–38: **{totals(mandatory)}**. Adicionales: **{totals(additional)}**. Total: **{totals(results)}**. Los skips de pytest se traducen a BLOCKED, no PASS.','',
       '| ID | Caso | Estado | Segundos |','|---|---|---|---:|']
for r in results:
    lines.append(f'| {r["id"]} | {r["test"]} | {r["status"]} | {r["seconds"]:.3f} |')
lines+=['','## Bloqueos específicos','']
for r in results:
    if r['status']!='PASS':
        lines.append(f'- Caso {r["id"]}: {r["detail"]}')
lines+=['','## Alcance de la evidencia','',
        'Los casos de criptografía/transporte usan age, OpenSSL, cURL, TLS y SQLite reales. Los fixtures de paquetes de esa suite son sintéticos y no se presentan como SQL exportado. Los casos 35/36/38 exigen MariaDB real; el 10 exige mounts Docker, y el 37 benchmark completo con SQL. No hubo TestClient, curl -k ni resultados simulados etiquetados PASS.','',
        'Se ejecutaron conexiones TLS reales, clave incorrecta, ciphertext con firma exterior recalculada pero AEAD inválido, firma manipulada, replay, acceso cruzado, revocación/rotación, interrupción/reanudación, SIGKILL/reinicio y ACK perdido al cerrar TLS sin leer. Se probó reconciliación después de rename durable antes del commit, no-replace concurrente y error de fsync/pipeline.','',
        '## Análisis estático y dependencias','', '| Comprobación | Código real |','|---|---:|']
for record in static:
    lines.append(f'| {record["name"]} | {record["returncode"]} |')
lines+=['',f'Bandit conserva **{len(findings)} avisos**, sin supresiones: {bandit["metrics"]["_totals"]["SEVERITY.HIGH"]} HIGH, {bandit["metrics"]["_totals"]["SEVERITY.MEDIUM"]} MEDIUM, {bandit["metrics"]["_totals"]["SEVERITY.LOW"]} LOW. Código 1 significa findings; no se declara escaneo limpio.','',
        'Triage: subprocess/exec usa binarios declarados y listas argv, no shell interpolado; se exige PATH de operador confiable. Las tres alertas SQL están en consultas de inventario con literales codificados a hex e identificadores con backticks escapados, sin entrada HTTP. El funcionamiento SQL con privilegio nuevo aún necesita Docker.','',
        f'pip-audit final: **{advisories} entradas de advisories conocidos**. Se corrigieron los avisos de cryptography 49.0.0 y pip 24.0 actualizando a {packages["cryptography"]}/{packages["pip"]}; el primer resultado se preserva privadamente y se resume en JSON. Esta auditoría no cubre CVEs de todo el sistema operativo.','',
        '## Versiones Python finales','', '| Paquete | Versión |','|---|---|']
for name,version in packages.items():
    lines.append(f'| {name} | {version} |')
lines+=['','## Evidencias y reproducción','',
        'Ver [plan](phase-2-test-plan.md), [regresión](phase-1-regression-review.md), [rendimiento](performance-report.md), [JSON completo](phase-2-evidence.json) y [README](../../README.md). Los binarios, fuentes ficticias, claves y ciphertext permanecen en .lab, excluidos de Git. Los hashes del núcleo ejecutado y los cambios respecto a la línea base se publican sin material secreto.','',
        'No se conectó al hosting, no se cambió Docker/Git global, no se usó sudo, no se creó commit/push y no se borraron recursos ajenos. El servicio HTTPS de pruebas se detuvo al finalizar.','',
        '## Estado de Git','', '```text',evidence['git_status']['stdout'],'```','']
(out/'phase-2-test-report.md').write_text('\n'.join(lines))
perf=['# Rendimiento progresivo — Fase 2','',f'Ejecución: {performance.get("executed_at","no ejecutada")}.','',
      '**Alcance: archivos + tar/gzip + age + firma + HMAC/HTTPS/cURL + descifrado + verificación y restauración de archivos reales. SQL no fue benchmarkeado.** El gate 37 permanece BLOCKED hasta ejecutar performance_docker.py satisfactoriamente.','',
      'Datos: 50% ceros, 25% texto repetido y 25% binarios aleatorios. La segunda medición usa los mismos orígenes solo en lectura para conservar las fuentes y reducir consumo adicional. La generación inicial y ambas series se conservan en .lab. Sin red externa ni datos empresariales.','',
      '| Original MiB | Comprimido bytes | Cifrado bytes | Crear s | Cifrar s | Transferir s | Verificar s | Descifrar s | Restaurar s | MiB/s | RSS KiB | Disco pico bytes | Estado |',
      '|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|']
for r in performance.get('results',[]):
    if r['status']=='PASS':
        perf.append(f'| {r["original_bytes"]/1024**2:.0f} | {r["compressed_bytes"]} | {r["encrypted_bytes"]} | {r["creation_seconds"]:.3f} | {r["encryption_seconds"]:.3f} | {r["transfer_seconds"]:.3f} | {r["verification_seconds"]:.3f} | {r["decryption_seconds"]:.3f} | {r["restoration_seconds"]:.3f} | {r["transfer_mib_per_second"]:.3f} | {r["max_process_rss_kib"]} | {r["peak_working_disk_bytes"]} | PASS archivos |')
    else:
        perf.append(f'| {r["original_bytes"]/1024**2:.0f} | — | — | — | — | — | — | — | — | — | — | — | {r["status"]} |')
perf+=['','## Interpretación','',
       'RSS es el high-water del proceso más grande del caso, no el agregado simultáneo ni cgroup peak. Disco es el conjunto completo de trabajo, incluidas fuentes retenidas, muestreado a 100 ms y al final; no solo temporales descartables. Crear excluye generar datos; transferir incluye protocolo, bloques, fsync y finalize; verificar es una verificación adicional del paquete descifrado.','',
       'Se comprobaron hashes de los archivos originales y restaurados. Las rutas de recuperación y objetos remotos de cada caso están en phase-2-evidence.json. Los tiempos son de loopback WSL, no ancho de banda real del hosting ni estimaciones de RPO/RTO empresariales.','',
       'El script exige espacio real disponible del volumen Windows que respalda WSL, además del espacio Linux, un techo lógico y reserva de 3 GiB; no se intentó llenar un disco. Las pruebas de poco almacenamiento usan presupuesto/quota y permisos simulados. Fuentes e históricos no se eliminan.','',
       '## Pendiente SQL/Docker','',
       'BLOCKED: no se ejecutó benchmark de creación/restauración MariaDB ni cgroup memory en Docker. El script preparado añade tablas InnoDB de tamaños progresivos y mide GNU time, dump y recuperación real. No se generan cifras para etapas no ejecutadas.','']
(out/'performance-report.md').write_text('\n'.join(perf))
print(json.dumps({'phase1_raw':phase1_raw,'phase2_mandatory':totals(mandatory),'phase2_total':totals(results),'file_performance':totals(performance.get('results',[])),'verdict':evidence['verdict']}))
