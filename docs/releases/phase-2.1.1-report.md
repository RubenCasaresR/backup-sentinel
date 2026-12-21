# Informe de Fase 2.1.1 — Light Mode & Architecture Review

Fecha: 2026-12-07. Ámbito: documentación, auditoría estática y preparación de
pruebas. **No se ejecutaron contenedores, benchmarks, suites pesadas ni
conexiones externas durante esta fase.**

## 1. Resumen ejecutivo

La Fase 2.1.1 queda completada en su parte documental y de revisión estática.
Se documentaron el protocolo pull FTPS, el almacenamiento local, el modelo de
amenazas y el despliegue futuro; se preparó un plan de ejecución escalonado
A–H y se corrigieron defectos de estado y de cobertura de herramientas.

La Fase 2.1 **no se declara completa**: siguen pendientes las pruebas Docker
SQL 25/26/30, el benchmark SQL de 1 GiB y la repetición de regresiones tras el
incidente de apagados. El hold de recursos sigue activo y Docker está detenido.

## 2. Estado Git y cambios

- Rama `main` sin commits: `## No commits yet on main`.
- `git ls-files` = 0; todo el proyecto está sin rastrear.
- No se hicieron `commit`, `push`, `amend` ni cambios de configuración Git.
- Cambios de esta fase:
  - Nuevos: `docs/architecture/pull-transfer-protocol.md`,
    `docs/architecture/local-storage-design.md`,
    `docs/security/local-threat-model.md`,
    `docs/operations/local-deployment-guide.md`,
    `docs/testing/phase-2.1.1-staged-test-plan.md` y este informe.
  - Actualizado: `docs/operations/neubox-preflight.md` (rol local-first y
    límites de la simulación FTPS).
  - Corregidos: `scripts/benchmark_job.py` (detección de estado `stale`),
    `scripts/security_review.py` (`sentinel_pull`/`sentinel-publish`),
    `scripts/workspace_review.py` (bit ejecutable) y `tests/test_phase2.py`
    (test 37 tolera informe de benchmark incompleto sin fallar).
  - Corregido previamente en la revisión: patrón pgrep de
    `docs/operations/light-mode.md`.
- Trabajo anterior no commiteado que se conserva: implementación local-first,
  perfiles Compose, documentación base de 2.1 y evidencias.

## 3. Entorno y recursos

- Equipo: Ryzen 5 5600G, 16 GB RAM, Gigabyte B550 AORUS ELITE AX V2, gráfica
  integrada, Windows + WSL2 Ubuntu 24.04, Docker Desktop.
- WSL: 7,982,911,488 bytes totales; 1,299,460,096 usados; 6,069,850,112 libres;
  6,683,451,392 disponibles; swap 2 GiB sin uso.
- Disco WSL `/`: 1,081,101,176,832 bytes totales; 1,012,204,187,648 libres (2%
  usado).
- Docker: daemon **detenido**; error `failed to connect ... dockerDesktopLinuxEngine`
  (npipe no encontrado). No se inició.
- Procesos de benchmark/supervisor: ninguno.
- Estado del hold: activo en `.lab/phase21/RESOURCE-HOLD` (PAUSED; no lanzar
  benchmarks, cargas en segundo plano ni reiniciar el laboratorio; conservar
  datos y evidencias; requiere autorización explícita).

## 4. Arquitectura y alcance revisado

Flujo local-first: productor captura, cifra con age, firma con Ed25519 y publica
un bundle de cinco archivos; FTPS de solo lectura entrega el ciphertext; el
trabajador local valida identidad, firmas, hash, antigüedad, cuota y journal, y
publica con `renameat2(RENAME_NOREPLACE)`; la recuperación usa una identidad age
local. El receptor HTTPS de Fase 2 queda como componente heredado opcional.

Perfiles verificados con `docker compose config --services`:

- Núcleo (4): `seed`, `source-db`, `restore-db`, `agent`.
- `--profile local` (10): los 4 anteriores más `agent-b`, `publisher-a`,
  `publisher-b`, `ftps`, `download-worker`, `local-recovery`.
- `--profile https-lab` (6): núcleo más `receiver`, `remote-recovery`.

No se modificaron ajustes globales de Docker Desktop/WSL, puertos del host,
credenciales reales ni NEUBOX.

## 5. Auditoría estática

Método: lectura del código y documentos, parseo AST de 48 archivos Python,
`docker compose config --services` para los tres perfiles, comprobación de
enlaces Markdown (31 documentos, 0 roto), revisión de límites/montajes y
verificación de que `benchmark_job.py status` no escribe el estado.

| Área | Clasificación | Evidencia / límite |
|---|---|---|
| Perfiles y dependencias Compose | IMPLEMENTED; STATICALLY VERIFIED | Conteos 4/10/6; sin daemon |
| Validación de configuración del worker | IMPLEMENTED; RUNTIME VERIFIED pre-pausa | Casos 01–35 locales: 32 PASS |
| Aislamiento de claves por montaje | IMPLEMENTED; STATICALLY VERIFIED; RUNTIME VERIFIED pre-pausa | Compose y caso 10/Docker previo |
| FTPS TLS control+datos, jaula RO | IMPLEMENTED; RUNTIME VERIFIED pre-pausa | Casos 01–06, 31, 33 |
| age y Ed25519 | IMPLEMENTED; RUNTIME VERIFIED pre-pausa | Suite 2.1 y Fase 2 |
| Gestión de claves (custodia/rotación) | PARTIAL | Archivos 0600; sin HSM/escrow |
| Reanudación y checkpoints | IMPLEMENTED; RUNTIME VERIFIED pre-pausa | Casos 08/09/18/32 |
| Publicación atómica sin reemplazo | IMPLEMENTED; RUNTIME VERIFIED pre-pausa | Casos 21/23/34; Fase 2 39 |
| Path traversal y validación de bundle | IMPLEMENTED; RUNTIME VERIFIED pre-pausa | Casos 12/24; Fase 1 |
| ACK local | IMPLEMENTED; RUNTIME VERIFIED pre-pausa | Casos 28/29 |
| Acumulación remota acotada | PARTIAL | `max_pending`/presupuesto, sin poda ni ACK consumido por hosting |
| Almacenamiento local y disco externo | PARTIAL | Identidad/mount guard; desconexión física no probada |
| Docker SQL 25/26/30 | BLOCKED | Daemon detenido; incidente abierto |
| Benchmark SQL 10/100/500/1024 MiB | PARTIAL/BLOCKED | 3 PASS; 1 GiB pendiente |
| Receptor HTTPS heredado | IMPLEMENTED; RUNTIME VERIFIED pre-pausa | 47 PASS / 1 BLOCKED histórico |
| Autoarranque | NOT IMPLEMENTED | Solo diseño en la guía |
| Dashboard y alertas | NOT IMPLEMENTED | Solo recomendaciones |
| Protección ransomware/WORM | PARTIAL | Sin WORM ni copia offline automática |
| Restauración del propio producto | NOT IMPLEMENTED | Deuda documentada |

Defectos corregidos:

1. `benchmark_job.py status` reportaba `running` con PID 3150 inexistente.
   Ahora comprueba el proceso y reporta `stale`; el archivo de estado no se
   modifica (hash idéntico antes/después: `37e565a1...797`).
2. `security_review.py` no cubría `sentinel_pull` en Ruff/Bandit ni
   `sentinel-publish` en Bash/ShellCheck.
3. `workspace_review.py` no verificaba el bit ejecutable de `sentinel-publish`.
4. `test_37_progressive_performance` fallaba si el informe Docker tenía solo
   los primeros casos; ahora valida el prefijo y hace skip si está incompleto.
5. El patrón pgrep de `light-mode.md` podía auto-coincidir con su propio comando.

El fix del test 37 está **STATICALLY VERIFIED** (AST), no re-ejecutado: la
validación funcional requerirá el grupo H.

## 6. Documentación generada

- [Protocolo pull FTPS](../architecture/pull-transfer-protocol.md): bundle,
  firmas, TLS, reanudación, límites, estados y no implementado.
- [Repositorio local](../architecture/local-storage-design.md): layout,
  journal, admisión, staging, commit, cuotas, fallos y límites físicos.
- [Modelo de amenazas local](../security/local-threat-model.md): activos,
  fronteras, tabla de amenazas/controles/estado y riesgos residuales.
- [Guía de despliegue local](../operations/local-deployment-guide.md):
  topología, preparación, arranque, autoarranque futuro, discos, claves,
  ransomware, alertas y recuperación del propio producto.
- [Preflight NEUBOX](../operations/neubox-preflight.md): rol de hosting,
  advertencia de simulación FTPS y límites del diagnóstico pasivo.
- [Plan escalonado A–H](../testing/phase-2.1.1-staged-test-plan.md): comandos,
  dependencias, recursos, aceptación, interrupción y parada.

Se conservan y enlazan los documentos previos de 2.1: arquitectura local-first,
modo ligero, plan de pruebas y ADR.

## 7. Estrategia de optimización de recursos

Principios, **sin aplicar cambios globales**:

- Ejecutar un perfil y un grupo a la vez; nunca `local` y `https-lab` juntos.
- Mantener solo los servicios necesarios; parar tras cada grupo. No usar
  `down -v` ni borrar volúmenes.
- Empezar por pruebas host de bajo coste (B–E) antes de Docker (F/G).
- Benchmarks solo tras autorización reforzada, de menor a mayor tamaño y con
  puerta de espacio libre real.
- Mantener el repositorio en disco dedicado y no llenar el disco del sistema.
- Preservar evidencias y fixtures; no podar sin autorización.

Límites propuestos para un futuro `compose.override` (no aplicados):

| Servicio | RAM | vCPU |
|---|---|---|
| `source-db`, `restore-db` | 768 MiB c/u | 1.0 |
| `agent`, `agent-b` | 192 MiB c/u | 0.5 |
| `publisher-a`, `publisher-b` | 192 MiB c/u | 0.5 |
| `ftps` | 128 MiB | 0.25 |
| `download-worker` | 384 MiB | 0.5 |
| `local-recovery` | 384 MiB | 0.5 |
| `receiver` | 256 MiB | 0.5 |
| `remote-recovery` | 384 MiB | 0.5 |
| `seed` | 192 MiB | 0.5 |

Los benchmarks pueden requerir más memoria en MariaDB; se ajustará de forma
temporal y explícita, nunca en la configuración global. El equipo muestra
7.98 GB en WSL, por lo que la estrategia es secuencial y conservadora.

## 8. Plan de pruebas escalonado

| Grupo | Contenido | Servicios | Estimación | Aceptación |
|---|---|---|---|---|
| A | Regresión Fase 1 (39) | Núcleo | 1.5–2.5 GB; 5–10 min | 39 PASS |
| B | Cifrado/claves (15) | Host + núcleo opcional | <1 GB; 1–3 min | 14+1 PASS |
| C | HTTPS heredado (29) | Host | <1 GB; 2–5 min | 29 PASS |
| D | FTPS (8) | Host | <300 MB; <1 min | 8 PASS |
| E | Almacenamiento local (24) | Host | <500 MB; 2–4 min | 24 PASS |
| F | MariaDB Docker (25/30; 35/38) | `local` / `https-lab` | 2.5–4 GB; 5–10 min | PASS |
| G | Recuperación sin origen (26; 36 opcional) | `local` / `https-lab` | 2.5–4 GB; 2–5 min | PASS |
| H | Benchmarks archivos/SQL | Host / `https-lab` | 3–4 GB; disco hasta ~3.3 GB | 4/4 o BLOCKED justificado |

Detalle de comandos y paradas seguras en el
[plan escalonado](../testing/phase-2.1.1-staged-test-plan.md). No ejecutar A–H
mientras el hold esté activo.

## 9. Riesgos, limitaciones y deuda

- **Incidente eléctrico sin causa raíz**: prioridad máxima. No hay evidencia
  suficiente para atribuirlo a fuente, refrigeración o software.
- Sin pruebas runtime posteriores a la pausa; los resultados 32 PASS/3 BLOCKED
  y 47 PASS/1 BLOCKED son históricos y deben repetirse.
- NEUBOX real no probado; el FTPS es una simulación. No hay credenciales reales.
- Sin retención automática, poda remota ni procesamiento de ACK en el hosting.
- Sin WORM, snapshots, SAI ni copia offline automática; el worker puede escribir
  en el repositorio.
- Claves de laboratorio en archivos planos 0600; sin HSM/escrow ni passphrase.
- Sin autoarranque, dashboard, alertas ni restauración del propio Backup
  Sentinel.
- Disco externo físico, apagón y desconexión en caliente no probados.
- Docker Desktop/WSL es dependencia operativa; el VHDX puede crecer y requiere
  control de espacio.
- El repositorio no tiene commits; no hay historial Git que sirva como respaldo.
- El benchmark quedó interrumpido: 10/100/500 MiB PASS, 1 GiB pendiente; el
  estado persistido decía `running` y ahora se interpreta como `stale` sin
  reescribirlo.

## 10. Próximos comandos exactos

**No ejecutar todavía.** Tras revisión eléctrica y autorización explícita:

1. Confirmar hold y estado:

   ```bash
   cat .lab/phase21/RESOURCE-HOLD
   .lab/venv/bin/python scripts/benchmark_job.py status
   docker info
   ```

2. Solo el operador, con autorización, retira el hold y arranca el núcleo:

   ```bash
   rm .lab/phase21/RESOURCE-HOLD
   docker compose -p backup-sentinel-lab up -d --wait
   ```

3. Ejecutar A y parar; después B, C, D y E en orden. Para F/G usar el perfil
   correspondiente y parar antes de cambiar de perfil. H solo con autorización
   reforzada y espacio libre verificado:

   ```bash
   .lab/venv/bin/python scripts/benchmark_job.py start --host-free-bytes <bytes>
   ```

Los comandos completos, evidencias y criterios de interrupción están en el
plan escalonado. El agente no retirará el hold ni iniciará Docker sin una
instrucción explícita del usuario.

## 11. Evidencia y estado operativo

- RESOURCE-HOLD: activo; 4 líneas; sin cambios.
- Docker: detenido, sin contenedores en ejecución.
- `.lab/phase21/benchmark-job.json`: estado reportado `stale`, PID 3150,
  iniciado 2026-12-04T18:31:11Z; archivo preservado sin escritura.
- Benchmarks preservados: 10/100/500 MiB PASS; 1 GiB pendiente.
- Suites históricas preservadas: Fase 1 39 PASS; Fase 2 47 PASS/1 BLOCKED;
  local-first 32 PASS/3 BLOCKED.
- Documentación: 31 archivos Markdown, 0 enlaces locales roto.
- Git: 0 archivos rastreados, sin commits.
- No se borraron datos, objetos, fixtures ni evidencias.

## 12. Veredicto

**Fase 2.1.1: COMPLETADA en documentación, auditoría estática y preparación
operativa. NO certificada en ejecución.**

**Fase 2.1: NO COMPLETA.** El código local-first está implementado y
parcialmente verificado antes de la pausa, pero faltan las pruebas Docker SQL,
el benchmark de 1 GiB y la repetición de regresiones. El veredicto de producción
sigue bloqueado por el incidente de apagados, la ausencia de pruebas runtime
posteriores y las limitaciones de retención, claves y protección ransomware.

Recomendación: revisar alimentación/estabilidad del equipo; si se autoriza,
ejecutar A–G de forma secuencial y conservadora, y H solo después. No usar datos
reales ni NEUBOX hasta completar esas puertas.
