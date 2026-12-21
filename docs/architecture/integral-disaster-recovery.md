# Recuperación integral de archivos y MariaDB — Fase 9.3

- Fecha: 2026-12-11
- Ámbito: sistema ficticio `phase93-integral-001` / `ventas_demo`, ejecución `LOCAL_LAB`
- Estado: **recuperación integral física de archivos y restauración lógica MariaDB
  PASS LOCAL_LAB**; consistencia transaccional, producción, NEUBOX e integración
  empresarial **NO-GO**
- Restricción: `RESOURCE-HOLD` activo; sin staging, commit ni push

## 1. Propósito

La Fase 9.3 agrupa dos artefactos ya verificables por separado —un paquete de
archivos de la Fase 9.1 y un paquete lógico MariaDB de la Fase 9.2— en un
**Recovery Set** autenticado y reproducible. El conjunto se firma, se copia a un
directorio aislado y se recupera sin contactar el origen ni necesitar su clave
privada de firma.

La validación física demuestra:

- restauración física de cinco archivos ficticios con hashes y permisos seguros;
- restauración lógica de `ventas_demo` en una instancia MariaDB separada;
- comparación posterior entre archivos recuperados y base recuperada;
- conservación de la evidencia, reportes y trazabilidad del conjunto.

No se declara una transacción distribuida entre filesystem y MariaDB. La captura
es una **captura lógica detenida** (`QUIESCED_LOGICAL_CAPTURE`); la consistencia
comprobada es lógica y de laboratorio, no transaccional entre motores.

## 2. Componentes

| Componente | Ruta | Responsabilidad |
|---|---|---|
| Orquestación 9.3 | `backend/app/lab/phase93.py` | Captura de archivos/BD, set, copia, recuperación integral, consistencia y CLI |
| Workspaces 9.3 | `backend/app/lab/phase93_workspace.py` | Layouts, límites y versiones de agente para captura, recuperación y verificación |
| Recovery Set | `backend/app/lab/recovery_set.py` | Construcción, firma canónica, verificación, copia aislada y límites |
| Sobre seguro | `backend/app/lab/secure.py` | age, Ed25519, publicación y verificación reutilizadas |
| Motor MariaDB 9.2 | `backend/app/lab/database_engine.py` y módulos `database_*` | Dump, inventario, solicitud, importación y verificación lógica |
| Recuperación de archivos 9.1 | `backend/app/lab/recovery_engine.py` y módulos asociados | Descifrado, validación y restauración física de archivos |
| Fixtures 9.3 | `backend/app/lab/fixtures/phase93_files/` | Cinco archivos ficticios y cinco directorios |
| Fixture MariaDB | `backend/app/lab/fixtures/phase92_ventas_demo.sql` | Seis tablas, 23 filas y objetos funcionales |
| Pruebas | `backend/tests/test_phase93_integral_recovery.py` | Siete pruebas focalizadas |
| Herramientas portátiles | `.lab/tools/mariadb/` | MariaDB 10.11.14 extraído y verificado, sin instalación global |

La CLI se ejecuta como módulo:

```bash
.lab/venv/bin/python -m backend.app.lab.phase93 --root .lab/phase93 status
```

## 3. Formato del Recovery Set

Formato `backup-sentinel-recovery-set/1`, manifiesto JSON canónico firmado con
Ed25519. El conjunto contiene exactamente dos miembros:

| Rol | Tipo | Contenido |
|---|---|---|
| `files` | `FILES` | bundle seguro de la Fase 9.1 |
| `database` | `DATABASE` | bundle seguro de la Fase 9.2 |

Layout:

```text
<set_id>/
  recovery-set.json
  recovery-set.sig
  trust/trusted-signing-public.pem
  files/<artifact_id>/...
  database/<artifact_id>/...
```

El manifiesto fija:

- `system_id` común y `capture.id`/`capture.label`;
- método `QUIESCED_LOGICAL_CAPTURE` y `cross_engine_transaction: false`;
- hashes de artefacto y de manifiesto por miembro;
- anclaje de confianza Ed25519 y checksum del pin;
- metadatos de cifrado age;
- `source_origin_private_key_required_for_recovery: false`;
- limitaciones explícitas de copia en el mismo dispositivo y consistencia no
  transaccional.

La firma del conjunto se crea al construir el set con la clave privada de firma
del laboratorio de captura. La recuperación sólo necesita la clave pública
incluida en `trust/` y el pin de confianza aprobado; no necesita esa clave
privada.

## 4. Flujo de captura

1. `prepare` crea un sistema lógico común, custodia de recuperación y pin de
   confianza.
2. `capture-files` produce el artefacto de archivos con la etiqueta
   `phase93-integral-001`.
3. La base `ventas_demo` se prepara en una instancia de origen con socket Unix
   privado y `--skip-networking`.
4. `capture-database` exporta con `mariadb-dump`, valida inventario y publica el
   artefacto de base.
5. El origen se detiene antes de construir y recuperar el set.
6. `build-set` verifica ambos artefactos, exige el mismo `system_id`, escribe el
   manifiesto canónico, lo firma y publica el set.
7. `copy_recovery_set` verifica el set de origen y lo copia a
   `isolated-copy/<set_id>`, que es la ubicación preferida por la recuperación.

## 5. Flujo de recuperación integral

1. Se verifica el set contra el pin de confianza y se comprueban los miembros.
2. `recover_files` descifra, valida el árbol y restaura físicamente los archivos
   bajo `recovery/files/restored/`.
3. `recover_database` copia credenciales al workspace de recuperación,
   reescribe las opciones para que apunten **sólo** al socket de destino, importa
   el dump y verifica inventario, hashes y consultas funcionales.
4. `verify_integral_consistency` compara los archivos recuperados con la base
   recuperada.
5. Se escriben reportes y se detiene la instancia de recuperación.

La recuperación usa la identidad age de custodia de recuperación. El workspace
de recuperación no copia `signing-private.pem` del origen.

## 6. Consistencia comprobada

| Control | Comparación |
|---|---|
| `application_system_identity` | `system_id` y `capture_label` del archivo de aplicación contra el set |
| `files_products_match_database` | Filas de `productos.csv` contra `productos` |
| `order_document_matches_database` | `Total` de `pedido-1.txt` contra `pedidos.total` |
| `inventory_files_match_database` | Movimientos de `movimientos.csv` contra `inventario_movimientos` |

Resultado de la ejecución oficial: 4/4 controles PASS, con
`cross_engine_transaction_claimed: false`. La prueba es válida para el fixture;
no valida una aplicación empresarial ni una transacción distribuida.

## 7. Claves y confianza

- Firma de artefactos y set: Ed25519; el set se firma al construirse.
- Verificación de recuperación: clave pública de `trust/` contrastada con
  `.lab/phase93/config/recovery-set-trust.json`.
- Cifrado: age X25519; la identidad de recuperación vive en
  `.lab/phase93/key-custody/recovery/identity.agekey`.
- El material de recuperación se instala en `recovery/**/keys/receiver/` y
  `recovery/**/keys/trust/`.
- La clave privada de firma del origen permanece en captura y no se requiere en
  recuperación.
- No se implementó criptografía propia, KMS ni HSM. No se probó la restauración
  de la identidad age desde una copia externa de custodia.

## 8. RPO y RTO

- **RPO observado:** `0.0 s`, con base
  `QUIESCED_LOGICAL_CAPTURE_WITHOUT_WRITES`; no es una medición de producción.
- **RTO observado:** `3.241 s` para archivos + base + consistencia, sin contar la
  preparación del sistema operativo, la inicialización de datadirs ni el arranque
  previo de la instancia de recuperación.
- La ventana `capture_window_seconds: 961.446` del set abarca desde el inicio de
  la captura de archivos hasta el fin de la captura MariaDB; incluye la
  preparación manual intermedia y **no** es una ventana atómica ni un RPO de
  producción.

## 9. Garantías y exclusiones

Incluido:

- dos artefactos verificados y ligados a un `system_id` común;
- manifiesto exacto, firma, pin de confianza y copia verificada;
- restauración física de archivos con integridad y permisos;
- restauración lógica MariaDB con inventario y consultas funcionales;
- recuperación sin contacto con el origen y sin su clave privada de firma;
- reportes, checkpoints y hashes de evidencia;
- límites de tamaño, tiempo y una operación a la vez.

Excluido:

- consistencia transaccional filesystem/MariaDB o snapshot atómico entre capas;
- recuperación de una aplicación empresarial, de su configuración o del sistema
  operativo;
- base real, datos personales, gran volumen, concurrencia, bloqueos, PITR,
  binlogs, réplica o conmutación por error;
- almacenamiento físicamente independiente, réplica fuera del dispositivo,
  KMS/HSM o custodia externa de claves;
- API pública, interfaz visual, automatización integral en scheduler y
  producción;
- NEUBOX, `REAL`, Docker, XAMPP o servicios persistentes.
