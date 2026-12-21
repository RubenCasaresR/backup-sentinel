# Plan escalonado de ejecución — Fase 2.1.1

## Reglas generales

- **No ejecutar todavía.** El hold `.lab/phase21/RESOURCE-HOLD` sigue activo y
  Docker está detenido. Este plan se activa solo tras revisar el incidente
  eléctrico y recibir autorización explícita.
- Un grupo a la vez, en orden. No solapar los perfiles `local` y `https-lab`, ni
  dos benchmarks. Entre grupos: parar servicios, comprobar que no quedan
  procesos y dejar enfriar el equipo.
- Detener de inmediato ante apagón, olor a quemado, reinicio espontáneo, LED de
  placa anómalo, errores de I/O, OOM o cualquier señal de inestabilidad.
- No borrar evidencias. Cada ejecución escribe en un directorio nuevo bajo
  `.lab/phase2.1.1/<grupo>/`; los resultados históricos no se sobrescriben.
- No usar `docker compose down -v`, no eliminar volúmenes y no limpiar
  `.lab/phase21`/`.lab/phase2`.
- Los tiempos, RAM y disco son **estimaciones conservadoras**, no garantías.

## Evidencia mínima por grupo

Guardar en `.lab/phase2.1.1/<grupo>/`:

- Comando exacto, fecha/hora, salida completa y código de salida.
- `docker compose ... ps -a` antes y después, si aplica.
- Logs/JUnit de pytest o JSON del caso Docker.
- RAM/disco libres antes y después; incidencias observadas.
- No copiar claves privadas ni credenciales a la evidencia.

---

## Grupo A — Regresión Fase 1

- **Servicios**: núcleo (`seed`, `source-db`, `restore-db`, `agent`).
- **Dependencias**: Docker operativo, imágenes construidas,`.lab/phase21`
  material presente.
- **Comando**:

```bash
mkdir -p .lab/phase2.1.1/a
docker compose -p backup-sentinel-lab up -d --wait
.lab/venv/bin/python scripts/migrate_lab_privileges.py
python3 tests/run.py > .lab/phase2.1.1/a/run.log 2>&1
echo $? > .lab/phase2.1.1/a/exit-code
docker compose -p backup-sentinel-lab ps -a > .lab/phase2.1.1/a/ps.txt
docker compose -p backup-sentinel-lab stop
```

- **Recursos estimados**: 2 MariaDB + agente, ~1.5–2.5 GB RAM, 2–4 vCPU,
  5–10 min, disco temporal mínimo.
- **Aceptación**: 39 PASS, 0 FAIL, 0 BLOCKED; sin reinicios ni errores de I/O.
- **Interrupción**: si el equipo se apaga o falla, no reiniciar en caliente.
  Al volver, comprobar el hold, preservar `run.log` y no relanzar hasta
  autorización.
- **Parada segura**: `docker compose -p backup-sentinel-lab stop`; no usar
  `down -v`.

---

## Grupo B — Cifrado, firmas y claves (host + aislamiento Docker)

- **Servicios**: host; opcionalmente núcleo para el caso 10.
- **Dependencias**: `.lab/phase2` material, `age`, OpenSSL y `.lab/venv`.
- **Comando**:

```bash
mkdir -p .lab/phase2.1.1/b
.lab/venv/bin/python -m pytest tests/test_phase2.py \
  -k "test_01 or test_02 or test_03 or test_04 or test_05 or test_06 or test_07 or test_08 or test_09 or test_39 or test_40 or test_46 or test_47 or test_48" \
  --basetemp=.lab/phase2.1.1/b/basetemp \
  --junitxml=.lab/phase2.1.1/b/junit.xml -q -ra \
  > .lab/phase2.1.1/b/run.log 2>&1
echo $? > .lab/phase2.1.1/b/exit-code
```

Con Docker núcleo activo, añadir el aislamiento de montajes:

```bash
.lab/venv/bin/python -m pytest tests/test_phase2.py::test_10_recovery_private_keys_not_on_agent \
  --basetemp=.lab/phase2.1.1/b/basetemp-10 -q -ra \
  > .lab/phase2.1.1/b/test10.log 2>&1
```

- **Recursos estimados**: <500 MB para el host; +1 GB con núcleo; 1–3 min.
- **Aceptación**: 14 PASS en el bloque host y 1 PASS en el caso 10. Si el
  daemon no está disponible, el caso 10 queda BLOCKED, no PASS.
- **Interrupción**: Ctrl+C; comprobar que no queden `uvicorn` ni procesos
  `age`/`openssl` huérfanos.
- **Parada segura**: terminar pytest; `docker compose -p backup-sentinel-lab stop`
  si se usó el núcleo.

---

## Grupo C — Transferencia HTTPS heredada

- **Servicios**: solo host; el fixture arranca un receptor uvicorn efímero en
  loopback.
- **Dependencias**: grupo B superado; `.lab/phase2` material.
- **Comando**:

```bash
mkdir -p .lab/phase2.1.1/c
.lab/venv/bin/python -m pytest tests/test_phase2.py \
  -k "test_11 or test_12 or test_13 or test_14 or test_15 or test_16 or test_17 or test_18 or test_19 or test_20 or test_21 or test_22 or test_23 or test_24 or test_25 or test_26 or test_27 or test_28 or test_29 or test_30 or test_31 or test_32 or test_33 or test_34 or test_41 or test_42 or test_43 or test_44 or test_45" \
  --basetemp=.lab/phase2.1.1/c/basetemp \
  --junitxml=.lab/phase2.1.1/c/junit.xml -q -ra \
  > .lab/phase2.1.1/c/run.log 2>&1
echo $? > .lab/phase2.1.1/c/exit-code
```

- **Recursos estimados**: <1 GB RAM, 1–2 vCPU, 2–5 min.
- **Aceptación**: 29 PASS; sin fugas de plaintext ni secretos en logs.
- **Interrupción**: Ctrl+C; verificar que el puerto efímero quedó cerrado y que
  no hay uvicorn residual.
- **Parada segura**: terminar pytest; no requiere Docker.

---

## Grupo D — Transporte FTPS

- **Servicios**: solo host; fixture FTPS efímero.
- **Dependencias**: `.lab/phase21` material y CA/claves de laboratorio.
- **Comando**:

```bash
mkdir -p .lab/phase2.1.1/d
.lab/venv/bin/python -m pytest tests/test_phase21.py \
  -k "test_01 or test_02 or test_03 or test_04 or test_05 or test_06 or test_31 or test_33" \
  --basetemp=.lab/phase2.1.1/d/basetemp \
  --junitxml=.lab/phase2.1.1/d/junit.xml -q -ra \
  > .lab/phase2.1.1/d/run.log 2>&1
echo $? > .lab/phase2.1.1/d/exit-code
```

- **Recursos estimados**: <300 MB RAM, <1 min.
- **Aceptación**: 8 PASS; TLS obligatorio en control y datos, sin fallback claro.
- **Interrupción**: Ctrl+C; verificar procesos pyftpdlib/openssl residuales.
- **Parada segura**: terminar pytest.

---

## Grupo E — Almacenamiento local y descarga

- **Servicios**: solo host; FTPS efímero del fixture.
- **Dependencias**: grupos A y D superados; `.lab/phase21` material.
- **Comando**:

```bash
mkdir -p .lab/phase2.1.1/e
.lab/venv/bin/python -m pytest tests/test_phase21.py \
  -k "test_07 or test_08 or test_09 or test_10 or test_11 or test_12 or test_13 or test_14 or test_15 or test_16 or test_17 or test_18 or test_19 or test_20 or test_21 or test_22 or test_23 or test_24 or test_27 or test_28 or test_29 or test_32 or test_34 or test_35" \
  --basetemp=.lab/phase2.1.1/e/basetemp \
  --junitxml=.lab/phase2.1.1/e/junit.xml -q -ra \
  > .lab/phase2.1.1/e/run.log 2>&1
echo $? > .lab/phase2.1.1/e/exit-code
```

- **Recursos estimados**: <500 MB RAM, 1 vCPU, 2–4 min; fixtures pequeñas.
- **Aceptación**: 24 PASS; journal consistente, sin publicación de parciales y
  sin reemplazo de históricos.
- **Interrupción**: Ctrl+C; revisar `.incomplete` del directorio temporal; no
  reutilizar basetemp.
- **Parada segura**: terminar pytest; no borrar evidencias.

---

## Grupo F — Integración MariaDB con Docker

### F1 — Local-first (perfil local)

- **Servicios**: `seed`, `source-db`, `restore-db`, `agent`, `agent-b`,
  `publisher-a`, `publisher-b`, `ftps`, `download-worker`, `local-recovery`.
- **Comando**:

```bash
mkdir -p .lab/phase2.1.1/f
docker compose -p backup-sentinel-lab --profile local up -d --wait
.lab/venv/bin/python tests/docker_phase21.py --case 25 > .lab/phase2.1.1/f/case25.json 2> .lab/phase2.1.1/f/case25.err
.lab/venv/bin/python tests/docker_phase21.py --case 30 > .lab/phase2.1.1/f/case30.json 2> .lab/phase2.1.1/f/case30.err
docker compose -p backup-sentinel-lab --profile local ps -a > .lab/phase2.1.1/f/ps.txt
docker compose -p backup-sentinel-lab --profile local stop
```

- **Recursos estimados**: 10 servicios, 2.5–4 GB RAM, 2–4 vCPU, 5–10 min,
  disco <2 GiB.
- **Aceptación**: ambos casos PASS; inventario SQL restaurado coherente;
  claves privadas ausentes en el agente.
- **Interrupción**: no reiniciar en caliente; preservar logs; inspeccionar
  journal antes de reintentar.
- **Parada segura**: `docker compose --profile local stop`; nunca `down -v`.

### F2 — Receptor HTTPS legado (perfil https-lab)

- **Servicios**: `seed`, `source-db`, `restore-db`, `agent`, `receiver`,
  `remote-recovery`.
- **Comando**:

```bash
docker compose -p backup-sentinel-lab --profile https-lab up -d --wait
.lab/venv/bin/python tests/docker_phase2.py --case 35 > .lab/phase2.1.1/f/case35.json 2> .lab/phase2.1.1/f/case35.err
.lab/venv/bin/python tests/docker_phase2.py --case 38 > .lab/phase2.1.1/f/case38.json 2> .lab/phase2.1.1/f/case38.err
docker compose -p backup-sentinel-lab --profile https-lab ps -a > .lab/phase2.1.1/f/ps-https.txt
docker compose -p backup-sentinel-lab --profile https-lab stop
```

- **Recursos estimados**: 6 servicios, 2–3.5 GB RAM, 2–4 vCPU, 3–8 min.
- **Aceptación**: casos 35 y 38 PASS; restauración SQL y pipeline completo.
- **Parada segura**: igual que F1; no ejecutar F1 y F2 a la vez.

---

## Grupo G — Recuperación sin disponibilidad del origen

### G1 — Local-first, sin hosting

- **Servicios**: perfil local; el caso detiene `ftps`, `source-db` y
  `publisher-a` durante la recuperación y los reinicia al final.
- **Comando**:

```bash
docker compose -p backup-sentinel-lab --profile local up -d --wait
.lab/venv/bin/python tests/docker_phase21.py --case 26 > .lab/phase2.1.1/g/case26.json 2> .lab/phase2.1.1/g/case26.err
docker compose -p backup-sentinel-lab --profile local stop
```

- **Recursos estimados**: 2.5–4 GB RAM, 2–4 vCPU, 2–5 min.
- **Aceptación**: PASS con origen y productor detenidos; restauración de
  archivos y SQL desde ciphertext local; sin montajes de origen.

### G2 — HTTPS legado, sin base de origen (opcional de regresión)

- **Servicios**: perfil https-lab.
- **Comando**:

```bash
docker compose -p backup-sentinel-lab --profile https-lab up -d --wait
.lab/venv/bin/python tests/docker_phase2.py --case 36 > .lab/phase2.1.1/g/case36.json 2> .lab/phase2.1.1/g/case36.err
docker compose -p backup-sentinel-lab --profile https-lab stop
```

- **Aceptación**: PASS; no se exige para el flujo local-first, pero conserva la
  regresión de la Fase 2.
- **Interrupción/parada**: igual que F.

---

## Grupo H — Rendimiento (solo con autorización reforzada)

### H1 — Archivos/cifrado/TLS (sin Docker)

- **Precondición**: hold retirado; revisión eléctrica completada; equipo
  estable en reposo; copia del informe anterior en
  `.lab/phase2.1.1/h/prior-performance.json` (el script sobrescribe
  `.lab/phase2/performance.json`).
- **Comando** (sustituir `<bytes-libres-C>` por el valor real):

```powershell
(Get-PSDrive C).Free
```

```bash
mkdir -p .lab/phase2.1.1/h
.lab/venv/bin/python scripts/performance_phase2.py --host-free-bytes <bytes-libres-C> \
  > .lab/phase2.1.1/h/file-benchmark.log 2>&1
echo $? > .lab/phase2.1.1/h/file-benchmark-exit
```

- **Recursos estimados**: hasta ~3.3 GB de disco pico para 1 GiB; RSS del
  proceso principal ~63 MB medidos en 500 MiB; 1–2 vCPU; varios minutos.
- **Aceptación**: 4/4 PASS (10, 100, 500 MiB y 1 GiB) o BLOCKED explícito por
  presupuesto de disco; nunca intentar llenar el disco.
- **Interrupción**: si el equipo falla, no reiniciar el benchmark; preservar
  `performance-runs/` y anotar el caso en curso.

### H2 — SQL/MariaDB con Docker

- **Precondición**: H1 aprobado; espacio libre suficiente; autorización
  específica para 1 GiB; hold retirado.
- **Servicios**: núcleo + perfil https-lab (`seed`, `source-db`, `restore-db`,
  `agent`, `receiver`, `remote-recovery`).
- **Comando**:

```bash
docker compose -p backup-sentinel-lab --profile https-lab up -d --wait
.lab/venv/bin/python scripts/benchmark_job.py start --host-free-bytes <bytes-libres-C>
.lab/venv/bin/python scripts/benchmark_job.py status
docker compose -p backup-sentinel-lab --profile https-lab stop
```

- **Recursos estimados**: 3–4 GB RAM, 2–4 vCPU, disco temporal ~1.7 GB para
  500 MiB y ~3.2 GB para 1 GiB, además de fixtures; 10–20 min.
- **Aceptación**: casos 10/100/500 MiB/1 GiB PASS; `sql_recovery_benchmarked`
  verdadero; estado final `finished`, nunca `stale` ni `running` sin proceso.
- **Interrupción**: el supervisor persiste el estado y reanuda; si el equipo se
  apaga, `status` debe reportar `stale`. No relanzar sin inspeccionar el
  journal y el espacio.
- **Parada segura**: `docker compose --profile https-lab stop`; no borrar
  `.lab/phase2/performance-docker.json` ni las fixtures retenidas.

---

## Criterio de cierre

La Fase 2.1.1 se considerará verificada cuando A–G estén PASS y H esté PASS o
BLOCKED por una causa explícitamente aceptada. Cualquier FAIL, apagón o estado
`stale` obliga a detener la secuencia, preservar evidencias y volver a revisar
hardware antes de continuar. Ver
[registro del incidente](phase-2.1-resource-incident.md) y
[plan de pruebas 2.1](phase-2.1-test-plan.md).
