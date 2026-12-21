# Fase 7.4 — Cierre administrativo y línea base local

- Fecha de ejecución: 2026-12-09
- Referencia UTC de la reparación: 2026-12-09T18:53:25Z
- Repositorio: `/ruta/al/proyecto/backup-sentinel`
- Rama: `main`, sin commits previos, sin remotos y sin hooks personalizados
- Estado: **REPARACIÓN EJECUTADA; COMMIT LOCAL AL CIERRE; SMOKE 7.3.3 PENDIENTE**
- Restricción vigente: `RESOURCE-HOLD` en `.lab/phase21/RESOURCE-HOLD`

Este informe registra la ejecución autorizada: se detuvieron los servicios con
el lanzador existente, se creó y validó un respaldo SQLite consistente, se
reparó de forma transaccional la programación de Negocio Demo y se dejó preparado el
primer commit local. No se reiniciaron servicios, no se levantó Docker, no se
ejecutaron pruebas pesadas y no se inició Fase 8. El commit local se crea al
final de esta fase; su hash se entrega por separado.

## 1. Resumen ejecutivo

La rama local contiene una base administrativa funcional con API, frontend,
pruebas, migraciones, documentación y motores de respaldo de fases anteriores.
También contiene datos de laboratorio, cachés y dos archivos temporales que no
deben entrar al primer commit.

La Fase 7.3.3 está implementada y verificada automáticamente. El cierre manual
de esa corrección sigue pendiente, por lo que el cierre administrativo global no
se declara completo.

La reparación de Negocio Demo se aplicó en una transacción única. El valor anterior
era `2026-12-10 19:16:25.873368` y el posterior es
`2026-12-14 03:00:00.000000`. Se conservaron las cinco ocurrencias, se añadió un
solo evento de auditoría y SQLite mantiene `integrity_check=ok` sin violaciones
de clave foránea.

El primer commit está inventariado y auditado. La identidad Git local ya es
válida y el conjunto seguro es de 381 archivos, incluido este informe. El commit
se crea al final de esta fase, sin push ni remotos.

Fase 8.1 dispone de motores parciales y bien separados, pero la integración
efectiva con la API administrativa no existe: los adaptadores reales están
bloqueados por diseño. El primer flujo integral de laboratorio requiere una
ventana posterior, dependencias locales y autorización expresa.

## 2. Alcance y no objetivos

### Incluido

- Verificar el estado administrativo y las regresiones de 7.3.
- Registrar el estado del smoke manual de 7.3.3.
- Detener los servicios con el lanzador y crear un respaldo SQLite consistente.
- Aplicar y verificar la reparación transaccional de Negocio Demo.
- Documentar las ocho pruebas omitidas.
- Inventariar candidatos Git, exclusiones y auditoría de secretos.
- Preparar y crear el primer commit local con el mensaje autorizado.
- Inventariar los motores existentes y planificar Fase 8.1.
- Emitir veredictos independientes.

### Excluido

- Nuevas funciones administrativas o cambios visuales.
- Reiniciar FastAPI o Vite.
- Ejecutar benchmarks, Docker, FTPS, MariaDB o pruebas pesadas.
- Publicar commits, configurar remotos, firmas Git o credenciales.
- Implementar Fase 8, adaptadores reales, retención o producción.
- Tratar datos empresariales, credenciales reales o respaldos reales.

## 3. Estado técnico y regresiones

La Fase 7.3.3 cerró la inestabilidad de la simulación de restauración sin
cambiar el diseño visual:

- `frontend/src/lib/restore.ts` centraliza estados terminales, elegibilidad,
  mensajes de error y el mensaje de restauración finalizada.
- `RestorationDetailPage.tsx` solo ofrece simulación con permiso, modo
  `SIMULATED` y estado no terminal, y entrega la solicitud completa al modal.
- `RestoreForm.tsx` bloquea dobles envíos con una referencia de guardia,
  presenta errores en español, invalida cachés y bloquea reintentos cuando la
  restauración ya es terminal.
- El API mock devuelve `409 restore_finished` para estados terminales y rechaza
  modos no simulados, en paridad con el backend.
- El backend ya definía `COMPLETED`, `FAILED`, `REJECTED` y `CANCELLED` como
  terminales y rechazaba transiciones inválidas; 7.3.3 añadió cobertura, no una
  segunda máquina de estados.

Regresiones registradas:

| Suite | Resultado |
|---|---|
| `pytest -q` en raíz | 195 passed, 8 skipped |
| `backend/tests` | 120 passed |
| Pruebas nuevas 7.3.3 backend | 3 passed |
| Frontend | 59 passed en 9 archivos |
| Pruebas nuevas 7.3.3 frontend | 8 passed |
| TypeScript, ESLint, Ruff y build Vite | PASS |

La primera ejecución completa de raíz tuvo un fallo transitorio en
`tests/test_phase2.py::test_08_rotation`; la prueba aislada pasó y una segunda
ejecución completa terminó con 195 passed y 8 skipped.

No se repitieron suites en Fase 7.4 por la restricción de recursos. El informe
`docs/releases/phase-7.3-final-closure.md` conserva el detalle de la corrección.

## 4. Confirmación manual de 7.3.3

No existe confirmación manual registrada de 7.3.3. Las Fases 7.3.1 y 7.3.2 sí
fueron confirmadas, incluida la corrección de foco, la creación de usuarios, la
cuenta demo, las cuatro cuentas y el diseño administrativo.

Checklist pendiente:

1. Abrir una restauración simulada elegible y confirmar que el modal funciona.
2. Confirmar que el botón **Simular** desaparece o se bloquea en estado
   terminal.
3. Confirmar el mensaje español ante una restauración ya finalizada.
4. Confirmar que no se ofrece reintento ni se duplica la solicitud.
5. Registrar fecha, usuario y resultado en este informe o en el cierre de 7.3.

Mientras el checklist no se confirme, el cierre administrativo permanece
parcial. No se debe atribuir a 7.3.3 una validación visual no realizada.

## 5. Reparación de Negocio Demo

### 5.1 Diagnóstico y resultado

| Campo | Valor antes de la reparación |
|---|---|
| ID | `bfed35a158e756cc91c3b441f35fb7bf` |
| Nombre | Respaldo semanal Negocio Demo |
| Tipo | `WEEKLY` |
| Zona | `UTC` |
| Hora local | `03:00` |
| Día | `0` (lunes) |
| Habilitado | Sí |
| `next_run_at` | `2026-12-10 19:16:25.873368` |
| `last_run_at` | `2026-12-03 19:16:25.873368` |
| Gracia de recuperación | 120 minutos |

El valor actual es jueves 10 de diciembre de 2026 a las 19:16 UTC. No
corresponde a lunes a las 03:00 UTC. Parece provenir de sumar siete días a
`last_run_at`, no de aplicar la definición semanal.

Cálculo de referencia con `next_for_schedule` desde `2026-12-09T18:37Z`:

| Campo | Valor propuesto |
|---|---|
| `next_run_at` | `2026-12-14T03:00:00+00:00` |
| Día local | Lunes 14 de diciembre de 2026 |
| Hora local | 03:00 UTC |

El valor debe recalcularse dentro de la transacción autorizada con la hora real
de aplicación. Si la autorización ocurre después del lunes 14 a las 03:00 UTC,
el resultado correcto será el lunes siguiente. No se debe copiar la fecha de
este informe como una constante.

Resultado real aplicado:

| Campo | Valor posterior |
|---|---|
| `next_run_at` | `2026-12-14 03:00:00.000000` |
| Referencia de cálculo | `2026-12-09T18:53:25Z` |
| `last_run_at` | Sin cambios: `2026-12-03 19:16:25.873368` |
| Ocurrencias | Sin cambios: 1 `COMPLETED`, 1 `FAILED`, 3 `MISSED` |
| Auditoría | Un evento nuevo `schedule.repair_next_run`, `SUCCESS` |
| Integridad | `ok`, sin violaciones de clave foránea |

### 5.2 Otras programaciones

| Programa | ID | Estado |
|---|---|---|
| Respaldo completo | `68e5b272e0484cbe8b01bde055bbb791` | Diario 02:00 America/Mexico_City, siguiente 2026-12-10T08:00Z; coherente |
| Respaldo nocturno Sede Demo | `d4015df1db4552f1b637c4da38831eb1` | Diario 02:30 Europe/Madrid, siguiente 2026-12-10T01:30Z; coherente |
| Respaldo semanal Negocio Demo | `bfed35a158e756cc91c3b441f35fb7bf` | Defectuoso; requiere reparación |
| Verificación HelpDesk | `9ab8e08eb206528fa8ed46ae292e8fa7` | Intervalo 360 minutos, siguiente futuro; sin acción inmediata |
| Cierre mensual manual Demo | `290a57d128045f56ab96e38c3496236d` | Manual y deshabilitado; sin `next_run_at` |

### 5.3 Política de ocurrencias vencidas

- El scheduler solo evalúa al invocar explícitamente el tick; no hay daemon.
- La reparación no debe crear, borrar ni editar ocurrencias históricas.
- Las tres ocurrencias `MISSED` existentes se conservan.
- Si la reparación se aplica antes de `2026-12-10T19:16:25Z`, no se crea una
  ocurrencia espuria del jueves.
- Si se aplica después, no se debe ejecutar un tick antes de reparar. Un tick
  crearía una ocurrencia basada en la fecha incorrecta.
- Si ya existiera una ocurrencia asociada al valor erróneo, no se elimina
  automáticamente; se documenta y se decide por separado.
- La reparación fija un próximo instante válido y futuro. No intenta compensar
  una ejecución perdida que nunca estuvo bien definida.
- `catch_up_grace_minutes` sigue perteneciendo a `run_due`; la reparación no
  cambia su significado.

### 5.4 Procedimiento ejecutado

1. Se detuvieron frontend y backend con `scripts/preview.sh stop`; no quedaron
   procesos administrativos ni puertos `8000`/`5173` activos.
2. Se confirmó que no había escritores sobre `admin.sqlite3`.
3. Se creó el respaldo con la API de backup de SQLite, no con una copia directa
   en caliente.
4. Se guardó el respaldo en `.lab/phase74/` con permisos `0600` y se calculó su
   SHA-256.
5. Se validó el respaldo con `PRAGMA integrity_check` y
   `PRAGMA foreign_key_check`.
6. Se abrió una transacción `BEGIN IMMEDIATE` sobre la base demo.
7. Se leyó la fila por ID y se comparó `next_run_at` con el valor conocido.
8. Se calculó `next_run_at` con `next_for_schedule` y la hora UTC real.
9. Se actualizaron solo la programación y `updated_at`; no se tocaron
   `last_run_at`, ocurrencias, cola, alertas ni notificaciones.
10. Se insertó un evento de auditoría con actor `maintenance:phase74`, acción
    `schedule.repair_next_run`, motivo y valores antes/después.
11. Se confirmó que la fila afectada era exactamente una y se hizo `COMMIT`.
12. Se validaron de nuevo integridad, claves foráneas y el valor resultante.

Idempotencia:

- Si `next_run_at` ya es el valor calculado, no se escribe y se registra un
  no-op.
- Si el valor no coincide con el esperado ni con el propuesto, se aborta.
- Una segunda ejecución no debe crear otra auditoría de cambio ni alterar otras
  filas.

Reversión:

- Cualquier fallo antes de `COMMIT` revierte la transacción.
- Si la validación posterior falla, se restaura el respaldo solo después de
  confirmar que no hay escrituras concurrentes.
- No se reinicia el servicio para la reparación.
- No se borra el respaldo ni se ocultan los datos de laboratorio.

### 5.5 Respaldo y evidencia

| Dato | Valor |
|---|---|
| Respaldo | `.lab/phase74/admin-before-negocio-demo-20261209T185246Z.sqlite3` |
| Tamaño | 733184 bytes |
| Permisos | `0600` |
| SHA-256 | `91a8c0942be6f24bdd51ff2a9b602a4297f25ee417f58f0bc488c5f02f04bfd7` |
| Integridad | `ok` |
| Claves foráneas | 0 violaciones |
| Estado de Negocio Demo en el respaldo | `2026-12-10 19:16:25.873368` |

El respaldo está dentro de `.lab/`, que está ignorado por Git. No se elimina ni
se incorpora al commit.

Una segunda ejecución del reparador devolvió `noop_already_repaired`, sin una
nueva actualización ni un segundo evento de auditoría. Esto confirma la
idempotencia.

## 6. Estado de SQLite

Estado final tras la reparación:

| Dato | Valor |
|---|---|
| Ruta | `.lab/preview/admin.sqlite3` |
| Tamaño | 733184 bytes |
| `PRAGMA integrity_check` | `ok` |
| Violaciones de clave foránea | 0 |
| Programaciones | 5 |
| Negocio Demo `next_run_at` | `2026-12-14 03:00:00.000000` |
| Ocurrencias | 1 `COMPLETED`, 1 `FAILED`, 3 `MISSED` |
| Trabajos de cola | 1 |
| Artefactos | 4 |
| Copias | 0 |
| Usuarios | 2 |
| Sistemas | 6 |
| Trabajos de respaldo | 6 |
| Alertas | 9 total: 6 `HIGH` abiertas, 2 `MEDIUM` abiertas, 1 `INFO` resuelta |
| Notificaciones | 6 |
| Eventos de auditoría | 23 |
| Evento de reparación | `10e211f2c82147e5844b7bffe2d9cbf5`, `SUCCESS` |

Solo se modificó la fila de Negocio Demo y se añadió su evento de auditoría. No se
alteraron ocurrencias, cola, alertas ni notificaciones. El respaldo previo se
conserva en `.lab/phase74/`.

## 7. Pruebas omitidas

Las ocho omisiones provienen de dependencias de Docker, MariaDB o FTPS, no de
fallos funcionales observados en las rutas que sí se ejecutaron. No se lanzaron
durante 7.4.

| ID exacto | Fase | Motivo | Dependencia | Bloqueo de producción |
|---|---|---|---|---|
| `tests/test_phase2.py::test_10_recovery_private_keys_not_on_agent` | 2 | Aislamiento de claves en contenedores no comprobado | Docker daemon y montajes del laboratorio | Parcial: evidencia de aislamiento de claves en contenedor |
| `tests/test_phase2.py::test_35_remote_encrypted_sql_restore` | 2 | Restauración SQL cifrada remota no ejecutada | Docker, MariaDB y receptor | Sí: recuperación SQL extremo a extremo sin validar |
| `tests/test_phase2.py::test_36_remote_restore_without_source` | 2 | Recuperación con origen ausente no ejecutada | Docker y MariaDB | Sí: recuperación real sin origen sin validar |
| `tests/test_phase2.py::test_37_progressive_performance` | 2 | Benchmark completo de Docker/MariaDB incompleto | Docker, MariaDB y reporte `.lab/phase2/performance-docker.json` | Parcial: capacidad y rendimiento SQL desconocidos |
| `tests/test_phase2.py::test_38_full_pipeline` | 2 | Pipeline integral remoto no ejecutado | Docker, MariaDB, receptor y claves de laboratorio | Sí: flujo completo de respaldo/restauración sin validar |
| `tests/test_phase21.py::test_25_mariadb_restore_local_ciphertext` | 2.1 | Restauración MariaDB desde ciphertext local no ejecutada | Docker, MariaDB y repositorio local | Sí: recuperación de base real sin validar |
| `tests/test_phase21.py::test_26_restore_without_hosting` | 2.1 | Restauración sin hosting de origen no ejecutada | Docker, MariaDB y configuración de recuperación | Sí: independencia del origen no validada |
| `tests/test_phase21.py::test_30_full_capture_ftps_restore` | 2.1 | Captura FTPS y restauración integral no ejecutadas | Docker, FTPS, MariaDB y claves de laboratorio | Sí: canal remoto y recuperación final sin validar |

Conclusión: la omisión no invalida las pruebas unitarias y de contrato, pero sí
impide declarar lista la recuperación SQL remota o la integración empresarial.

## 8. Inventario Git

### 8.1 Estado antes del commit

| Dato | Valor |
|---|---|
| Rama | `main` |
| Commits previos | 0 |
| Remotos | 0 |
| Archivos rastreados antes del staging | 0 |
| Candidatos no ignorados antes de este informe | 382 |
| Bytes de candidatos antes de este informe | 2408270 |
| Candidatos no ignorados después de este informe | 383 |
| Hooks personalizados | 0 |
| Identidad | Válida y no placeholder (`Responsable del proyecto`, correo configurado) |

Todos los candidatos estaban sin seguimiento. El primer commit es el commit
inicial de la rama local; su hash se entrega por separado porque no puede
formar parte de su propio árbol.

### 8.2 Exclusiones explícitas

| Archivo | Bytes | Motivo |
|---|---:|---|
| `typescript` | 156 | Salida accidental de `script`; no es código ni evidencia útil |
| `frontend/tsconfig.tsbuildinfo` | 3222 | Metadato generado por TypeScript; debe regenerarse |

Estos archivos no se preparan. No se modificó `.gitignore`; se propone añadir
`*.tsbuildinfo` y una regla específica para `typescript` en una tarea separada,
bajo autorización.

Ya están cubiertos por `.gitignore` raíz o por `frontend/.gitignore`:

- `.env`, `.env.local` y `*.local`.
- `.lab/`, `/backups/`, `*.sqlite*`, `*.log`, `*.pyc` y cachés.
- `*.pem`, `*.key`, `*.agekey`, `*.age`, `*.sig`, `*.crt`, `*.csr` y `*.cnf`
  salvo `*.cnf.example`.
- `*.tar.gz` y `*.sql.gz`.
- `frontend/node_modules/`, `frontend/dist/` y `frontend/coverage/`.

No se prepararán datos de `.lab`, bases SQLite, logs, claves, certificados,
respaldos, contraseñas, entornos reales, credenciales, artefactos de build ni
temporales.

### 8.3 Conjunto base seguro

Después de excluir los dos archivos indicados:

| Dato | Valor |
|---|---:|
| Archivos | 380 |
| Bytes | 2404892 |
| Equivalente aproximado | 2.29 MiB |
| Hallazgos fuertes de secretos | 0 |
| Enlaces simbólicos | 0 |
| Archivos modificables por cualquiera | 0 |

El informe presente es un archivo adicional que debe incluirse al preparar el
staging. El conjunto final será de 381 archivos antes de cualquier otro cambio
autorizado.

Distribución por directorio del conjunto base:

| Directorio | Archivos | Bytes |
|---|---:|---:|
| `./` | 10 | 37208 |
| `agent/bin/` | 4 | 12723 |
| `agent/config/` | 3 | 805 |
| `agent/lib/` | 2 | 23301 |
| `backend/` | 5 | 10750 |
| `backend/app/` | 3 | 15524 |
| `backend/app/adapters/` | 4 | 5010 |
| `backend/app/api/` | 2 | 1401 |
| `backend/app/api/v1/` | 22 | 47328 |
| `backend/app/core/` | 7 | 13716 |
| `backend/app/db/` | 3 | 1885 |
| `backend/app/models/` | 3 | 51947 |
| `backend/app/repositories/` | 3 | 18382 |
| `backend/app/schemas/` | 20 | 46916 |
| `backend/app/security/` | 6 | 22665 |
| `backend/app/services/` | 26 | 221919 |
| `backend/migrations/` | 2 | 2116 |
| `backend/migrations/versions/` | 4 | 69145 |
| `backend/tests/` | 17 | 134702 |
| `docs/architecture/` | 23 | 127516 |
| `docs/decisions/` | 1 | 2598 |
| `docs/design/` | 1 | 8595 |
| `docs/operations/` | 8 | 43858 |
| `docs/releases/` | 13 | 158394 |
| `docs/security/` | 8 | 37493 |
| `docs/testing/` | 20 | 161601 |
| `frontend/` | 11 | 222296 |
| `frontend/public/` | 1 | 476 |
| `frontend/src/` | 2 | 476 |
| `frontend/src/api/` | 2 | 21389 |
| `frontend/src/api/mock/` | 2 | 110341 |
| `frontend/src/app/` | 7 | 20667 |
| `frontend/src/components/charts/` | 1 | 6763 |
| `frontend/src/components/layout/` | 5 | 19714 |
| `frontend/src/components/ui/` | 16 | 20210 |
| `frontend/src/features/accounts/` | 3 | 24926 |
| `frontend/src/features/agents/` | 2 | 11482 |
| `frontend/src/features/alerts/` | 2 | 17426 |
| `frontend/src/features/audit/` | 1 | 6471 |
| `frontend/src/features/auth/` | 2 | 10688 |
| `frontend/src/features/automation/` | 2 | 26322 |
| `frontend/src/features/backups/` | 2 | 15992 |
| `frontend/src/features/dashboard/` | 1 | 15491 |
| `frontend/src/features/errors/` | 1 | 1204 |
| `frontend/src/features/jobs/` | 3 | 25517 |
| `frontend/src/features/monitoring/` | 1 | 10971 |
| `frontend/src/features/notifications/` | 1 | 9531 |
| `frontend/src/features/restorations/` | 3 | 29153 |
| `frontend/src/features/retention/` | 2 | 24104 |
| `frontend/src/features/security/` | 4 | 47099 |
| `frontend/src/features/settings/` | 1 | 8894 |
| `frontend/src/features/storage/` | 3 | 38612 |
| `frontend/src/features/systems/` | 3 | 30419 |
| `frontend/src/hooks/` | 3 | 819 |
| `frontend/src/lib/` | 5 | 13112 |
| `frontend/src/styles/` | 1 | 5763 |
| `frontend/src/types/` | 1 | 31121 |
| `frontend/tests/` | 10 | 45562 |
| `infrastructure/lab/` | 7 | 7651 |
| `receiver/` | 5 | 19922 |
| `scripts/` | 20 | 89939 |
| `sentinel_core/` | 2 | 2226 |
| `sentinel_pull/` | 8 | 38065 |
| `sentinel_remote/` | 6 | 21046 |
| `storage/` | 3 | 1724 |
| `tests/` | 5 | 73810 |

### 8.4 Auditoría de secretos

Se escanearon los 380 archivos base antes de este informe:

- Sin cabeceras de clave privada.
- Sin claves `AGE-SECRET-KEY`.
- Sin tokens AWS, GitHub, Slack o Google con formato real.
- Solo `.env.example`; no hay `.env` real entre candidatos.
- Sin symlinks ni archivos modificables por otros usuarios.
- Cuatro ejecutables esperados: los tres binarios del agente y
  `scripts/preview.sh`.
- Único archivo mayor de 100 KB: `frontend/package-lock.json`.

Once coincidencias de patrones genéricos resultaron ser valores sintéticos o
marcadores:

- `backend/tests/auth_helpers.py`.
- `backend/tests/test_phase721_admin_creation.py`, dos coincidencias.
- `backend/tests/test_phase72_integration.py`.
- `backend/tests/test_phase7_security.py`, cuatro coincidencias.
- `frontend/src/api/mock/api.ts`, dos marcadores de simulación.
- `frontend/tests/phase732.test.tsx`.

No se imprimieron ni se incorporaron valores sensibles. La auditoría no
sustituye un escaneo de historia, porque todavía no existe historial Git.

### 8.5 Preparación y mensaje de commit

La preparación se ejecuta solo con autorización expresa y usa una lista
explícita de pathspecs o un manifiesto revisado. No se usa `git add .`.

Secuencia ejecutada:

1. Generar el manifiesto exacto desde el conjunto de 380 archivos más este
   informe.
2. Revisar que las dos exclusiones y ninguna ruta de `.lab` estén presentes.
3. Confirmar que la identidad Git local es válida y no es un placeholder.
4. Preparar selectivamente desde el manifiesto.
5. Revisar `git diff --cached --name-only`, `--stat` y `--check`.
6. Repetir el escaneo de secretos sobre el índice preparado.
7. Crear un único commit inicial local.
8. No crear remoto, no hacer push y no crear etiquetas.

Mensaje autorizado y usado:

```text
feat: establish Backup Sentinel v0.7.0 local development preview
```

El commit se crea al final de esta fase. Su hash se comunica en la entrega
final y no se modifica el commit para incrustarlo.

## 9. Motores existentes para Fase 8.1

| Capacidad | Implementación actual | Estado | Integración administrativa |
|---|---|---|---|
| Agente Bash de respaldo | `agent/bin/backup-sentinel` | Implementado, versión 0.2.1; requiere MariaDB, tar, gzip, jq, flock y utilidades Unix | Ninguna |
| Archivos | tar + gzip con validación de rutas y extracción segura | Implementado y probado en laboratorio | Ninguna |
| Base de datos | `mariadb-dump`, normalización de `DEFINER`, inventarios antes/después | Implementado; recuperación Docker omitida | Ninguna |
| Manifiesto y checksums | `agent/lib/sentinel.py`; schema 1 | Implementado | Ninguna |
| Publicación local durable | `sentinel_core/durable.py` | Implementado | Ninguna |
| Cifrado age | `sentinel_remote/crypto.py` | Implementado | Ninguna |
| Firmas Ed25519 | `sentinel_remote`, `sentinel_pull/signatures.py` | Implementado con OpenSSL | Ninguna |
| Pull FTPS | `sentinel_pull/worker.py` | Implementado; prueba integral Docker omitida | Ninguna |
| Receptor | `receiver/app.py`, `receiver/storage.py` | Implementado | Ninguna |
| Repositorio de ciphertext | `storage/contracts.py`, `storage/local.py` | Contrato e implementación POSIX | Ninguna |
| Catálogo administrativo | `backend/app/services/catalog.py` y modelos | Metadatos simulados; registro desde archivo | Parcial; no consume manifiestos ni valida firmas |
| Cola y scheduler | `backend/app/services/queue.py`, `scheduler.py` | Simulados y explícitos | No llaman al agente |
| Adaptadores de motores | `backend/app/adapters/` | Solo simulados; `REAL` lanza `RealAdaptersDisabled` | Bloqueada por diseño |
| Restauración administrativa | `backend/app/services/simulation.py` | Simulada | No ejecuta el CLI real |

Brechas principales:

1. No existe un adaptador real que traduzca un trabajo administrativo a la CLI
   del agente.
2. No hay identidad de agente ni autenticación mutua entre API y agente.
3. El catálogo no ingiere manifiestos, firmas, checksums ni objetos cifrados.
4. El almacenamiento administrativo no publica ni reconcilia ciphertext en el
   repositorio local o receptor.
5. La restauración real no está orquestada desde la API ni usa el mismo estado
   de trabajo.
6. No hay gestión de claves fuera del laboratorio, rotación ni separación de
   funciones.
7. La cola y el scheduler no ejecutan trabajos reales de respaldo.
8. Faltan pruebas integrales con MariaDB, Docker, FTPS y recuperación sin origen.

## 10. Plan técnico de Fase 8.1

### 10.1 Objetivo

Demostrar un flujo integral local y reversible con archivos pequeños y datos
ficticios, sin NEUBOX, sin Internet, sin datos empresariales y sin afirmar
preparación de producción.

### 10.2 Precondiciones

- Autorización expresa y ventana de recursos separada de `RESOURCE-HOLD`.
- MariaDB/MariaDB-dump, age, OpenSSL, tar, gzip y Python disponibles en el
  laboratorio local.
- Claves efímeras de laboratorio fuera del repositorio.
- Sistemas y bases sintéticas, nunca datos de clientes.
- Respaldo previo de la base administrativa y del estado de laboratorio.
- Sin cambios visuales ni nuevas funciones de administración en esta etapa.

### 10.3 Flujo propuesto

1. Crear un sistema ficticio con tres archivos pequeños y una base MariaDB
   mínima de una tabla y dos filas, bajo `.lab/phase81/` ignorado.
2. Ejecutar `backup-sentinel doctor` y `backup-sentinel backup` con el perfil
   local; conservar manifiesto, checksums y log.
3. Validar schema 1, tar, gzip, inventario SQL e igualdad antes/después.
4. Sellar el paquete con age y firmar el descriptor con Ed25519.
5. Publicar en el repositorio local de ciphertext o en el receptor aislado;
   verificar firma antes de descifrar.
6. Registrar el artefacto con el servicio de catálogo existente o un adaptador
   mínimo de solo lectura; no alterar el contrato administrativo sin pruebas.
7. Restaurar en un directorio nuevo y una base vacía independiente; comparar
   bytes, permisos, hashes, filas y claves foráneas.
8. Confirmar que el origen no cambió y que no se sobrescribió ningún histórico.
9. Destruir únicamente recursos efímeros autorizados; conservar evidencia
   sanitizada y no borrar respaldos del laboratorio.

### 10.4 Criterios de aceptación

- Manifiesto schema 1 válido y checksums coincidentes.
- Firma verificada antes de descifrar.
- Archivos restaurados con hashes y permisos esperados.
- Base restaurada con inventario y claves foráneas válidas.
- Origen intacto; sin publicación parcial ni sobrescritura.
- Logs sin claves, contraseñas, tokens ni contenido de `.env`.
- Repetición idempotente del mismo objeto sin duplicar artefactos.
- Fallo controlado y reversible ante un paquete alterado.

### 10.5 Fuera de alcance

- Adaptador real de producción.
- Retención, deduplicación, inmutabilidad o alta disponibilidad.
- Integración con NEUBOX, S3, Restic o credenciales empresariales.
- Ejecución automática en segundo plano.
- Nuevas pantallas o cambios visuales.

## 11. RESOURCE-HOLD y operaciones reales

`RESOURCE-HOLD` sigue vigente. Durante Fase 7.4 no se ejecutaron Docker,
MariaDB, FTPS, benchmarks, restauraciones ni respaldos reales. FastAPI y Vite se
detuvieron con `scripts/preview.sh stop`; los puertos `8000` y `5173` quedaron
cerrados y no se reiniciaron automáticamente.

La liberación del hold y la ejecución de Fase 8.1 son decisiones distintas de la
reparación de Negocio Demo y del commit local.

## 12. Bloqueadores y decisiones requeridas

| Decisión | Estado / requisito |
|---|---|
| Smoke manual 7.3.3 | Pendiente de confirmación explícita del usuario |
| Reparación Negocio Demo | Ejecutada con respaldo, transacción y auditoría; verificada |
| Primer commit | Autorizado y ejecutado al cierre; hash entregado por separado |
| Fase 8.1 | No habilitada; requiere liberar recursos y autorizar dependencias locales |
| Integración empresarial | No habilitada; implementar identidad, claves, adaptadores, catálogo y pruebas omitidas |
| Producción | No habilitada; cerrar todos los bloqueadores y validar recuperación real |

## 13. Veredictos independientes

| Ámbito | Veredicto | Motivo |
|---|---|---|
| Cierre administrativo 7.3 | **NO CERRADO** | Smoke manual de 7.3.3 sin confirmación explícita |
| Reparación de Negocio Demo | **EJECUTADA Y VERIFICADA** | Valor corregido, una fila, auditoría y ocurrencias preservadas |
| Primer commit local | **EJECUTADO; HASH EN ENTREGA FINAL** | Conjunto selectivo de 381 archivos; identidad válida; sin remotos |
| Fase 8.1 de laboratorio | **PLANIFICADA, NO HABILITADA** | Faltan integración de motores, dependencias y ventana de recursos |
| Integración empresarial | **NO LISTA** | Pruebas remotas, identidad, claves y adaptadores reales ausentes |
| Producción | **NO LISTA** | Recuperación real, inmutabilidad, observabilidad y operación no validadas |

El cierre administrativo sigue bloqueado por el smoke manual. La reparación y el
commit local no habilitan Fase 8 ni una operación real.

## Anexo A. Candidatos base exactos (380 archivos)

Este anexo enumera el conjunto seguro antes de añadir el presente informe. Las
dos exclusiones del apartado 8.2 no aparecen. Este informe debe agregarse al
manifiesto de staging.

- `./` (10): `.dockerignore`, `.env.example`, `.gitattributes`, `.gitignore`, `README.md`, `compose.yaml`, `requirements-local.lock`, `requirements-local.txt`, `requirements-phase2.lock`, `requirements-phase2.txt`
- `agent/bin/` (4): `backup-sentinel`, `neubox-preflight`, `sentinel-publish`, `sentinel-remote`
- `agent/config/` (3): `client.cnf.example`, `config.json.example`, `policy.json.example`
- `agent/lib/` (2): `sentinel.py`, `sql_normalize.py`
- `backend/` (5): `README.md`, `__init__.py`, `alembic.ini`, `requirements-dev.txt`, `requirements.txt`
- `backend/app/` (3): `__init__.py`, `cli.py`, `main.py`
- `backend/app/adapters/` (4): `__init__.py`, `base.py`, `factory.py`, `simulated.py`
- `backend/app/api/` (2): `__init__.py`, `deps.py`
- `backend/app/api/v1/` (22): `__init__.py`, `accounts.py`, `agents.py`, `alerts.py`, `approvals.py`, `audit.py`, `auth.py`, `automation.py`, `backups.py`, `dashboard.py`, `health.py`, `jobs.py`, `monitoring.py`, `notifications.py`, `policies.py`, `restorations.py`, `retention.py`, `router.py`, `security_center.py`, `storage.py`, `systems.py`, `users.py`
- `backend/app/core/` (7): `__init__.py`, `config.py`, `errors.py`, `pagination.py`, `schedule_math.py`, `state_machine.py`, `time.py`
- `backend/app/db/` (3): `__init__.py`, `base.py`, `session.py`
- `backend/app/models/` (3): `__init__.py`, `entities.py`, `enums.py`
- `backend/app/repositories/` (3): `__init__.py`, `admin.py`, `base.py`
- `backend/app/schemas/` (20): `__init__.py`, `accounts.py`, `agents.py`, `alerts.py`, `approvals.py`, `audit.py`, `automation.py`, `backups.py`, `common.py`, `dashboard.py`, `errors.py`, `health.py`, `jobs.py`, `monitoring.py`, `policies.py`, `restorations.py`, `retention.py`, `security.py`, `storage.py`, `systems.py`
- `backend/app/security/` (6): `__init__.py`, `auth.py`, `middleware.py`, `passwords.py`, `rbac.py`, `validation.py`
- `backend/app/services/` (26): `__init__.py`, `accounts.py`, `alert_engine.py`, `alerts.py`, `audit.py`, `automation.py`, `catalog.py`, `common.py`, `dashboard.py`, `demo.py`, `dispatcher.py`, `jobs.py`, `metrics.py`, `monitoring.py`, `notifications.py`, `policies.py`, `queue.py`, `recovery.py`, `restorations.py`, `retry.py`, `rpo.py`, `scheduler.py`, `security.py`, `simulation.py`, `storage_engine.py`, `systems.py`
- `backend/migrations/` (2): `env.py`, `script.py.mako`
- `backend/migrations/versions/` (4): `18679ef42aad_initial_administrative_schema.py`, `6a1f2c3d4e5f_phase6.py`, `7b2c3d4e5f60_phase7_security_audit.py`, `874272c58c9c_phase.py`
- `backend/tests/` (17): `__init__.py`, `auth_helpers.py`, `conftest.py`, `factories.py`, `test_phase3_contract.py`, `test_phase3_flows.py`, `test_phase3_migrations.py`, `test_phase4_migration_data.py`, `test_phase4_storage.py`, `test_phase6_automation.py`, `test_phase6_migration_data.py`, `test_phase6_monitoring.py`, `test_phase721_admin_creation.py`, `test_phase72_integration.py`, `test_phase731_functional_hotfix.py`, `test_phase733_restore_stability.py`, `test_phase7_security.py`
- `docs/architecture/` (23): `agent-design.md`, `automation-engine.md`, `backup-catalog.md`, `backup-format.md`, `central-management-api.md`, `database-schema.md`, `engine-adapters.md`, `frontend-architecture.md`, `job-queue.md`, `job-state-machine.md`, `local-first-architecture.md`, `local-storage-design.md`, `monitoring-and-alerting.md`, `neubox-compatibility.md`, `neubox-runtime-profile.md`, `pull-transfer-protocol.md`, `receiver-design.md`, `retention-engine.md`, `scheduler-design.md`, `storage-design.md`, `storage-replication.md`, `system-overview.md`, `transfer-protocol.md`
- `docs/decisions/` (1): `adr-local-first.md`
- `docs/design/` (1): `backup-sentinel-design-system.md`
- `docs/operations/` (8): `external-storage-guide.md`, `frontend-light-development.md`, `light-development-guide.md`, `light-mode.md`, `local-automation-guide.md`, `local-deployment-guide.md`, `neubox-preflight.md`, `security-administration-guide.md`
- `docs/releases/` (13): `phase-1-report.md`, `phase-2-report.md`, `phase-2.1.1-report.md`, `phase-3-report.md`, `phase-4-report.md`, `phase-5-report.md`, `phase-6-report.md`, `phase-7-report.md`, `phase-7.2-local-api-integration.md`, `phase-7.3-final-closure.md`, `phase-7.3.1-functional-hotfix.md`, `phase-7.3.2-modal-focus-hotfix.md`, `v0.7.0-preview-readiness.md`
- `docs/security/` (8): `api-security-design.md`, `authentication-rbac.md`, `cryptography-model.md`, `key-management.md`, `local-threat-model.md`, `security-model.md`, `storage-security-model.md`, `threat-model.md`
- `docs/testing/` (20): `performance-report.md`, `phase-1-baseline.json`, `phase-1-evidence.json`, `phase-1-regression-review.md`, `phase-1-test-report.md`, `phase-2-evidence.json`, `phase-2-test-plan.md`, `phase-2-test-report.md`, `phase-2.1-baseline.json`, `phase-2.1-resource-incident.md`, `phase-2.1-test-plan.md`, `phase-2.1.1-staged-test-plan.md`, `phase-3-test-plan.md`, `phase-3-test-report.md`, `phase-4-test-plan.md`, `phase-4-test-report.md`, `phase-5-test-report.md`, `phase-6-test-report.md`, `phase-7-test-report.md`, `test-plan.md`
- `frontend/` (11): `.env.example`, `.gitignore`, `README.md`, `eslint.config.js`, `index.html`, `package-lock.json`, `package.json`, `postcss.config.js`, `tailwind.config.js`, `tsconfig.json`, `vite.config.ts`
- `frontend/public/` (1): `favicon.svg`
- `frontend/src/` (2): `globals.d.ts`, `main.tsx`
- `frontend/src/api/` (2): `client.ts`, `index.ts`
- `frontend/src/api/mock/` (2): `api.ts`, `data.ts`
- `frontend/src/app/` (7): `ApiModeProvider.tsx`, `App.tsx`, `AuthProvider.tsx`, `PreferencesProvider.tsx`, `ThemeProvider.tsx`, `providers.tsx`, `queryClient.ts`
- `frontend/src/components/charts/` (1): `DashboardCharts.tsx`
- `frontend/src/components/layout/` (5): `AppLayout.tsx`, `FooterStatus.tsx`, `Sidebar.tsx`, `Topbar.tsx`, `navigation.ts`
- `frontend/src/components/ui/` (16): `Badge.tsx`, `Card.tsx`, `DetailList.tsx`, `EmptyState.tsx`, `ErrorState.tsx`, `Field.tsx`, `JsonBlock.tsx`, `LoadingState.tsx`, `Modal.tsx`, `Notice.tsx`, `PageHeader.tsx`, `Pagination.tsx`, `Progress.tsx`, `SearchField.tsx`, `StatCard.tsx`, `Tabs.tsx`
- `frontend/src/features/accounts/` (3): `AccountDetailPage.tsx`, `AccountForm.tsx`, `AccountsPage.tsx`
- `frontend/src/features/agents/` (2): `AgentDetailPage.tsx`, `AgentsPage.tsx`
- `frontend/src/features/alerts/` (2): `AlertDetailPage.tsx`, `AlertsPage.tsx`
- `frontend/src/features/audit/` (1): `AuditPage.tsx`
- `frontend/src/features/auth/` (2): `ChangePasswordPage.tsx`, `LoginPage.tsx`
- `frontend/src/features/automation/` (2): `AutomationPage.tsx`, `ScheduleForm.tsx`
- `frontend/src/features/backups/` (2): `BackupDetailPage.tsx`, `BackupsPage.tsx`
- `frontend/src/features/dashboard/` (1): `DashboardPage.tsx`
- `frontend/src/features/errors/` (1): `NotFoundPage.tsx`
- `frontend/src/features/jobs/` (3): `JobDetailPage.tsx`, `JobForm.tsx`, `JobsPage.tsx`
- `frontend/src/features/monitoring/` (1): `MonitoringPage.tsx`
- `frontend/src/features/notifications/` (1): `NotificationsPage.tsx`
- `frontend/src/features/restorations/` (3): `RestorationDetailPage.tsx`, `RestorationsPage.tsx`, `RestoreForm.tsx`
- `frontend/src/features/retention/` (2): `PolicyForm.tsx`, `RetentionPage.tsx`
- `frontend/src/features/security/` (4): `ApprovalsPage.tsx`, `RolesPage.tsx`, `SecurityPage.tsx`, `UsersPage.tsx`
- `frontend/src/features/settings/` (1): `SettingsPage.tsx`
- `frontend/src/features/storage/` (3): `StorageDetailPage.tsx`, `StorageForm.tsx`, `StoragePage.tsx`
- `frontend/src/features/systems/` (3): `SystemDetailPage.tsx`, `SystemForm.tsx`, `SystemsPage.tsx`
- `frontend/src/hooks/` (3): `useApi.ts`, `useDebouncedValue.ts`, `useDocumentTitle.ts`
- `frontend/src/lib/` (5): `cn.ts`, `format.ts`, `restore.ts`, `status.ts`, `version.ts`
- `frontend/src/styles/` (1): `index.css`
- `frontend/src/types/` (1): `api.ts`
- `frontend/tests/` (10): `api.test.ts`, `app.test.tsx`, `components.test.tsx`, `lib.test.ts`, `phase6.test.ts`, `phase7.test.tsx`, `phase731.test.tsx`, `phase732.test.tsx`, `phase733.test.tsx`, `setup.ts`
- `infrastructure/lab/` (7): `Dockerfile`, `ftps_server.py`, `init.sql`, `local.Dockerfile`, `receiver.Dockerfile`, `restore.sql`, `seed.py`
- `receiver/` (5): `__init__.py`, `app.py`, `requirements.lock`, `requirements.txt`, `storage.py`
- `scripts/` (20): `baseline.py`, `benchmark_job.py`, `bootstrap_local.py`, `bootstrap_phase2.py`, `capture_phase21_baseline.py`, `dependency_summary.py`, `lab.py`, `lock_local.py`, `migrate_lab_privileges.py`, `performance_docker.py`, `performance_fixture.py`, `performance_phase2.py`, `phase2_report.py`, `prepare_performance_reuse.py`, `preview.sh`, `report.py`, `security_review.py`, `setup_local.py`, `setup_phase2.py`, `workspace_review.py`
- `sentinel_core/` (2): `__init__.py`, `durable.py`
- `sentinel_pull/` (8): `__init__.py`, `cli.py`, `limit_exec.py`, `protocol.py`, `publisher.py`, `repository.py`, `signatures.py`, `worker.py`
- `sentinel_remote/` (6): `__init__.py`, `age_limit.py`, `cli.py`, `client.py`, `common.py`, `crypto.py`
- `storage/` (3): `__init__.py`, `contracts.py`, `local.py`
- `tests/` (5): `docker_phase2.py`, `docker_phase21.py`, `run.py`, `test_phase2.py`, `test_phase21.py`
