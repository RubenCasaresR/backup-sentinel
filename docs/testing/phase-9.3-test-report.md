# Resultado de pruebas — Fase 9.3

- Fecha: 2026-12-11
- Ámbito: recuperación integral de archivos y MariaDB en `LOCAL_LAB`
- Estado: **PASS LOCAL_LAB** para el fixture; producción, NEUBOX e integración
  empresarial **NO-GO**
- Restricción: `RESOURCE-HOLD` activo; sin Docker, PostgreSQL, NEUBOX, `REAL`,
  benchmarks ni servicios persistentes

## 1. Resumen

| Validación | Resultado |
|---|---|
| Pruebas focalizadas 9.3 | **7 passed** en 27,48 s |
| Pruebas focalizadas 9.1+9.2+9.3 | **62 passed** en 70,06 s |
| Ruff focalizado | PASS |
| `py_compile` focalizado | PASS |
| Smoke sintético de captura/recuperación | PASS, sin contacto con el origen |
| Captura oficial de archivos | PASS: 5 archivos, 1.077 bytes, 0,133 s |
| Captura oficial MariaDB | PASS: 6 tablas, 23 filas, 10.440 bytes, 0,839 s |
| Recovery Set oficial | PASS: 2 miembros, firma y pin `VERIFIED` |
| Copia aislada | PASS: `VERIFIED`, mismo dispositivo |
| Recuperación integral | **PASS LOCAL_LAB**: archivos + MariaDB + consistencia |
| Recuperación de archivos | PASS: 5 archivos, 1.077 bytes, 0,223 s |
| Recuperación MariaDB | PASS: 6 tablas, 23 filas, 0,647 s |
| Consistencia archivos/BD | PASS: 4/4 controles |
| RTO observado | 3,241 s |
| RPO observado | 0,0 s, base sin escrituras; no es medición de producción |
| Suite completa de 199 pruebas | NOT RUN después de los cambios físicos |
| Docker / PostgreSQL / NEUBOX / REAL | BLOCKED por hold y alcance |
| Frontend | NOT RUN; no hubo cambios de frontend |

La advertencia observada es la deprecación conocida de
`fastapi.testclient`/`httpx`. No se repitió la suite completa; la evidencia
post-fix es la ejecución focalizada 9.1+9.2+9.3.

## 2. Comandos ejecutados

```bash
.lab/venv/bin/python -m pytest backend/tests/test_phase93_integral_recovery.py -q
.lab/venv/bin/python -m pytest \
  backend/tests/test_phase91_file_recovery.py \
  backend/tests/test_phase92_database_backup.py \
  backend/tests/test_phase93_integral_recovery.py -q
.lab/venv/bin/python -m py_compile \
  backend/app/lab/phase93.py \
  backend/tests/test_phase93_integral_recovery.py
.lab/venv/bin/ruff check \
  backend/app/lab/phase93.py \
  backend/tests/test_phase93_integral_recovery.py
```

CLI oficial:

```bash
PYTHONPATH=. .lab/venv/bin/python -m backend.app.lab.phase93 \
  --root .lab/phase93 prepare --authorized
PYTHONPATH=. .lab/venv/bin/python -m backend.app.lab.phase93 \
  --root .lab/phase93 capture-files --authorized
PYTHONPATH=. .lab/venv/bin/python -m backend.app.lab.phase93 \
  --root .lab/phase93 capture-database --authorized
PYTHONPATH=. .lab/venv/bin/python -m backend.app.lab.phase93 \
  --root .lab/phase93 build-set --authorized
PYTHONPATH=. .lab/venv/bin/python -m backend.app.lab.phase93 \
  --root .lab/phase93 verify-set --set-id 2b973511-29eb-40b0-8a4e-b7287f80d0af
PYTHONPATH=. .lab/venv/bin/python -m backend.app.lab.phase93 \
  --root .lab/phase93 recover-integral \
  --set-id 2b973511-29eb-40b0-8a4e-b7287f80d0af --authorized
```

## 3. Cobertura focalizada

Archivo: `backend/tests/test_phase93_integral_recovery.py`.

| Área | Prueba | Resultado |
|---|---|---|
| Identidad común, captura y reportes | `test_prepare_and_capture_create_common_identity_and_reports` | PASS |
| Set exacto `files` + `database` | `test_recovery_set_contains_exactly_files_and_database` | PASS |
| Pin incorrecto, manifiesto alterado y miembro ausente | `test_recovery_set_rejects_tampering_and_wrong_pin` | PASS |
| Recuperación de archivos sin captura ni origen | `test_file_recovery_does_not_need_capture_or_origin` | PASS |
| Custodia y CNF de destino reescritos; sin clave privada de origen | `test_database_recovery_setup_uses_custody_and_expected_fixture` | PASS |
| Consistencia archivos/BD 4/4 | `test_consistency_checks_compare_files_and_database` | PASS |
| Drift de base detectado | `test_consistency_detects_database_drift` | PASS |

La prueba de CNF de destino comprueba `host=localhost`, `protocol=socket`,
`socket=<recovery>/mariadb.sock` y la ausencia de rutas `capture/database`.

## 4. Qué se prueba realmente

- Firma, verificación y pin de confianza del Recovery Set.
- Manifiesto canónico, roles exactos y hashes de los dos miembros.
- Detección de pin incorrecto, manifiesto alterado y bundle ausente.
- Recuperación de archivos con evidencia de origen eliminada.
- Construcción del workspace de recuperación, custodia e inventario esperado.
- Reescritura de opciones de base hacia el socket de destino.
- Comparación de archivos recuperados con la base recuperada.
- Detección de drift en el total del pedido.

Sustituciones deliberadas en pruebas unitarias:

- La ejecución física de MariaDB se sustituye por un ejecutor falso en
  `test_database_recovery_setup_uses_custody_and_expected_fixture`.
- Las consultas de consistencia se sustituyen por respuestas controladas en las
  dos pruebas de consistencia.

La demostración física oficial se ejecutó aparte, con MariaDB real y datos
ficticios. Las pruebas unitarias no sustituyen esa demostración.

## 5. Evidencia física oficial

### 5.1 Artefactos

| Rol | Artefacto | SHA-256 | Tamaño |
|---|---|---|---|
| Archivos | `96760f58-aef5-46bc-b34f-66de0016df6a` | `83f9ff9bb35350f017c2988010cca54697a34e38eedc8bd6ac95e894c6689823` | 10.440 bytes |
| MariaDB | `ddac8b4c-fa42-45a5-8baa-7e617ca9cbbe` | `fe32d01508dec3df86ba820c3f7578731ead811577768e60a075307141e929d0` | 10.440 bytes |

- Archivos: 5 archivos, 5 directorios, 1.077 bytes, 0,133 s.
- MariaDB: 6 tablas, 23 filas, 4 FKs, 1 vista, 1 trigger, 1 procedimiento,
  1 función, 1 evento, 0,839 s.
- Inventario MariaDB:
  `e68500d79443d660895e22bf13dab12e17b5bea26dc0ef3ee053989a5bdb68b0`.

### 5.2 Recovery Set

- Set ID: `2b973511-29eb-40b0-8a4e-b7287f80d0af`.
- Pin: `be6688cc16808f1c3693c333abec4d2be5ef5d95bd0d70213c0fcae9d2573450`.
- Manifiesto: SHA-256
  `76b67c725460075c70762ac949a990bda74ed5a39cf673f5832d9063dd058947`.
- Firma: SHA-256
  `523071d63ac5fe8359b586d5912fd10fba52ac7f69cd6d8b2b57a5d892f914a7`.
- Miembros: `database` con manifiesto
  `417a12129749cc744ce5b61b35085e0f53c8eaa41dc6266e57f3d789a8b949be`;
  `files` con manifiesto
  `a26d0e795f740c87fbd36d028fc8cd2627bc92fedae77efdc05965eeec589071`.
- Set y copia aislada: `VERIFIED`, mismos hashes de manifiesto, firma y miembros.

### 5.3 Recuperación

- Archivos: solicitud `16724b63-101b-4e9f-a9e2-ae9f50812cba`, `COMPLETED`,
  `VERIFIED`, 5 archivos, 1.077 bytes, 0,223 s.
- MariaDB: solicitud `57502f4e-4eab-4cd8-8e10-c96d5766c840`, `COMPLETED`,
  `VERIFIED`, 6 tablas, 23 filas, 0,647 s.
- Consistencia: `application_system_identity`, `files_products_match_database`,
  `order_document_matches_database` e `inventory_files_match_database` en PASS.
- `source_database_contacted: false`;
  `source_files_used_for_recovery: false`;
  `origin_private_signing_key_required: false`.

## 6. Entorno y recursos

- MariaDB portátil `10.11.14-MariaDB-0ubuntu0.24.04.1`.
- Preflight: 7.613 MiB de RAM, 6.136 MiB disponibles, 942 GiB libres, 12 CPUs,
  load 0,16, sin procesos ni sockets 9.3.
- Durante la recuperación: MariaDB RSS ~104 MiB y 6.054 MiB disponibles.
- Al cierre: 6.138 MiB disponibles, 942 GiB libres y ningún `mariadbd`.
- Uso de `.lab/phase93`: `240.008.980` bytes; datadirs de origen y recuperación
  de 114 MiB cada uno.
- Sin `sudo`, `apt install`, `dpkg -i`, systemd, Docker, XAMPP ni NEUBOX.

## 7. Pruebas no ejecutadas y límites

- No se repitió la suite completa de 199 pruebas después de los cambios
  físicos; sólo se ejecutaron las 62 focalizadas.
- No se probó una base real, grande, concurrente, bloqueada, caída del proceso
  ni una segunda versión de MariaDB.
- No se probó PITR, binlogs, réplica, renombrado de esquema ni snapshot atómico.
- No se probó restauración de la identidad age desde una custodia externa.
- No se probó almacenamiento físicamente independiente ni réplica fuera del
  dispositivo.
- No se probó la aplicación empresarial, el scheduler integral, la API pública
  ni la interfaz visual.
- El RTO no incluye inicialización, arranque previo del destino ni recuperación
  del sistema operativo.
- La ventana `961.446 s` del set abarca captura de archivos y captura MariaDB;
  incluye preparación manual y no es una ventana atómica.
