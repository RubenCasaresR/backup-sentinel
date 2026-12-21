# Matriz de pruebas — Fase 10.3.1

- Fecha: 2026-12-17
- Base Git: `b9460cc`
- Estado: **DISEÑO HISTÓRICO 10.3.1 — EJECUCIÓN 10.3.2 REGISTRADA EN NUEVA MATRIZ**
- Documento asociado: [Diseño del agente PHP](../architecture/neubox-php-agent-design.md)
- Actualización 2026-12-17: la matriz ejecutada de 10.3.2 está en
  [phase-10.3.2-test-matrix.md](phase-10.3.2-test-matrix.md); este documento se
  conserva como contrato de diseño histórico y no debe usarse como estado actual.
- Restricción: `RESOURCE-HOLD` activo; sin NEUBOX real, Docker, credenciales,
  datos reales ni conexiones remotas.

## 1. Cómo leer esta matriz

Esta matriz define las pruebas que deberán implementarse en 10.3.2, 10.3.3 y
10.3.4. No se ha escrito código PHP de agente ni un verificador local nuevo, por
lo que no hay resultados de pruebas de implementación. Los estado posibles de
cada caso son:

`pendiente` (no implementado), `ejecutado` (con evidencia), `aprobado`,
`fallido` u `omitido` (con motivo). No se permite marcar `aprobado` sin salida
reproducible.

Los fixtures son sintéticos. No se usan datos, archivos, bases ni credenciales de
entorno real. Las pruebas FTPS, si se ejecutan en fases posteriores, usan
solo loopback con certificados y credenciales efímeras. No se ejecuta Docker ni
MariaDB de laboratorio sin autorización expresa; las pruebas SQL pueden usar
mocks/fixtures de archivos para el agente y una instancia local solo si se
autoriza en 10.3.4.

## 2. Configuración, CLI y capacidades

| ID | Caso | Oráculo esperado | Fase | Tipo | Estado |
|---|---|---|---|---|---|
| CFG-01 | Configuración mínima válida con rutas privadas | Aceptada; sin secretos en la salida | 10.3.2 | Unitaria | pendiente |
| CFG-02 | Campo desconocido, tipo incorrecto o ausente | Rechazo `config_invalid`; sin procesar | 10.3.2 | Unitaria | pendiente |
| CFG-03 | JSON con claves duplicadas | Rechazo; no usar la última clave | 10.3.2 | Unitaria | pendiente |
| CFG-04 | Ruta relativa, `..`, null, control o no canónica | Rechazo `path_invalid` | 10.3.2 | Unitaria | pendiente |
| CFG-05 | Configuración o clave dentro de `public_html` | Rechazo `path_web_visible` | 10.3.2 | Unitaria | pendiente |
| CFG-06 | Archivo secreto con modo distinto de `0600` o symlink | Rechazo `secret_file_insecure` | 10.3.2 | Unitaria | pendiente |
| CFG-07 | Invocación por SAPI web | Termina sin procesar ni revelar rutas | 10.3.2 | Integración | pendiente |
| CFG-08 | `site_id`, `source_id`, `agent_id` inválidos | Rechazo de identificadores | 10.3.2 | Unitaria | pendiente |
| CAP-01 | Probe con Sodium, ZipArchive, PDO, OpenSSL presentes (fixture) | Reporte `available`, sin secretos | 10.3.2 | Unitaria | pendiente |
| CAP-02 | Probe sin Sodium | `sodium=missing`; bloquea publicación | 10.3.2/10.3.3 | Unitaria | pendiente |
| CAP-03 | Probe con `disable_functions`/`proc_open` restringido | Reporta `unsupported`; no intenta eludir | 10.3.2 | Unitaria | pendiente |
| CAP-04 | Espacio libre insuficiente | `insufficient_space`; no crea staging publicable | 10.3.2 | Unitaria/integración | pendiente |
| LOCK-01 | Dos ejecuciones concurrentes | Solo una adquiere lock; la otra falla `lock_busy` | 10.3.2 | Integración | pendiente |
| LOCK-02 | Lock obsoleto de ejecución interrumpida | No se rompe automáticamente; comando explícito auditado | 10.3.2 | Integración | pendiente |
| LOCK-03 | Salida normal o con error | El lock propio se libera; no se borra un lock ajeno | 10.3.2 | Integración | pendiente |

## 3. Captura de archivos

| ID | Caso | Oráculo esperado | Fase | Tipo | Estado |
|---|---|---|---|---|---|
| FILE-01 | Árbol sintético con archivos, ocultos y subdirectorios permitidos | ZIP contiene exactamente los miembros esperados; orden determinista | 10.3.2 | Unitaria/integración | pendiente |
| FILE-02 | Directorio permitido ausente o fuera de raíz | Rechazo de configuración; no se omite en silencio | 10.3.2 | Unitaria | pendiente |
| FILE-03 | Exclusión configurada de caché o directorio de respaldo | No aparece en el ZIP; no hay recursión | 10.3.2 | Integración | pendiente |
| FILE-04 | `backup_root`, `staging_root` o `ready/` dentro de origen | Excluidos o rechazados; nunca autoincluidos | 10.3.2 | Integración | pendiente |
| FILE-05 | Archivo con `../`, ruta absoluta o nombre con salto de línea | Rechazo; no se archiva | 10.3.2 | Unitaria | pendiente |
| FILE-06 | Symlink a archivo externo | Rechazo `symlink_rejected`; no se sigue | 10.3.2 | Integración | pendiente |
| FILE-07 | Symlink interno o cadena de symlinks | Rechazo bajo política v1 `reject` | 10.3.2 | Integración | pendiente |
| FILE-08 | Socket, FIFO, dispositivo | Rechazo `special_file_rejected` | 10.3.2 | Integración | pendiente |
| FILE-09 | Archivo no legible | Fallo `source_unreadable`; no se genera respaldo parcial silencioso | 10.3.2 | Integración | pendiente |
| FILE-10 | Archivo mayor que el límite o total excedido | Fallo `size_limit_exceeded`; staging no publicable | 10.3.2 | Unitaria | pendiente |
| FILE-11 | Demasiados archivos/miembros | Fallo de límite antes de agotar memoria | 10.3.2 | Unitaria | pendiente |
| FILE-12 | Archivo cambia de tamaño/fecha durante la captura | Warning o fallo según política; nunca afirmar snapshot consistente | 10.3.2 | Integración | pendiente |
| FILE-13 | ZIP resultante con nombre duplicado o miembro corrupto | El verificador local lo rechaza antes de extraer | 10.3.4 | Contrato | pendiente |
| FILE-14 | ZIP bomba sintética (ratio/miembros/tamaño expandido) | Rechazo por límites de expansión; sin extracción | 10.3.4 | Seguridad | pendiente |
| FILE-15 | Directorio vacío o árbol vacío válido | ZIP verificable o política explícita; sin crash | 10.3.2 | Unitaria | pendiente |

## 4. Wrapper SQL y exportación de base de datos

| ID | Caso | Oráculo esperado | Fase | Tipo | Estado |
|---|---|---|---|---|---|
| SQL-01 | `prepare` válido | Crea trabajo privado y plan; no ejecuta procesos desde PHP | 10.3.2 | Unitaria | pendiente |
| SQL-02 | `prepare` con base que no cumple patrón permitido | Rechazo; el wrapper no la usa | 10.3.2 | Unitaria | pendiente |
| SQL-03 | Wrapper con `mariadb-dump` simulado exitoso | Llama `finalize`; job completo | 10.3.2 | Integración mock | pendiente |
| SQL-04 | Dump con exit code distinto de cero | `fail` con `database_dump_failed`; manifiesto no completo | 10.3.2 | Integración mock | pendiente |
| SQL-05 | Dump vacío o truncado sin marcador final | Rechazo `dump_incomplete` | 10.3.2 | Unitaria | pendiente |
| SQL-06 | Dump con bytes de error en stderr | No se registran secretos; se rechaza por código/tamaño/marcador | 10.3.2 | Unitaria | pendiente |
| SQL-07 | Contraseña en archivo de opciones `0600` | No aparece en argv, logs, JSON ni auditoría | 10.3.2 | Inspección/prueba | pendiente |
| SQL-08 | Opciones SQL con directiva inesperada | Rechazo de archivo de opciones | 10.3.2 | Unitaria | pendiente |
| SQL-09 | BD con vistas, triggers, rutinas y eventos; permisos insuficientes | `database_objects_unsupported`/`database_privileges_insufficient`; no omisión silenciosa | 10.3.2/10.3.4 | Contrato | pendiente |
| SQL-10 | BD con solo tablas InnoDB y opciones base validadas | Dump aceptado con alcance/warnings documentados | 10.3.2/10.3.4 | Contrato | pendiente |
| SQL-11 | Tabla no transaccional presente | Warning/limitación o bloqueo según política; no afirmar consistencia InnoDB total | 10.3.2 | Contrato | pendiente |
| SQL-12 | Wrapper invocado sin `proc_open` | PHP no intenta ejecutar; wrapper es el único ejecutor | 10.3.2 | Estática/runtime | pendiente |
| SQL-13 | Dump sintético restaurado en instancia aislada (si 10.3.4 lo autoriza) | Datos, NULL, UTF-8, fechas y PK coinciden | 10.3.4 | Integración local | pendiente/condicionada |
| SQL-14 | Dump con `DEFINER`/rutinas no permitidas | No se importa en producción; restauración aislada con controles existentes | 10.3.4 | Seguridad | pendiente/condicionada |

## 5. Manifiesto y canonicalización

| ID | Caso | Oráculo esperado | Fase | Tipo | Estado |
|---|---|---|---|---|---|
| MAN-01 | Manifiesto `FULL` con dos artefactos completos | Aceptado; todos los campos obligatorios presentes | 10.3.2/10.3.3 | Unitaria | pendiente |
| MAN-02 | `backup_type=FILES` sin artefacto de BD, y viceversa | Conjunto exacto permitido | 10.3.3 | Unitaria | pendiente |
| MAN-03 | Artefacto ausente, extra o nombre desconocido | Rechazo `manifest_artifacts_invalid` | 10.3.3 | Unitaria | pendiente |
| MAN-04 | `status` distinto de `complete` o `errors` no vacío | No publicable / rechazo | 10.3.3 | Unitaria | pendiente |
| MAN-05 | Tiempo de finalización anterior al de inicio o sin `Z` | Rechazo | 10.3.3 | Unitaria | pendiente |
| MAN-06 | UUID o identificadores inválidos | Rechazo | 10.3.3 | Unitaria | pendiente |
| MAN-07 | Hash con formato incorrecto o tamaño incoherente | Rechazo | 10.3.3 | Unitaria | pendiente |
| MAN-08 | JSON con clave duplicada, campo extra o espacios | Rechazo por no canónico | 10.3.3 | Contrato | pendiente |
| MAN-09 | Manifiesto > 64 KiB o warning > 512 bytes | Rechazo de límite | 10.3.3 | Unitaria | pendiente |
| MAN-10 | Vectores canónicos PHP↔Python (ASCII, acentos, `/`, `\u`, enteros, booleanos) | Bytes idénticos byte a byte | 10.3.3/10.3.4 | Interop | pendiente |
| MAN-11 | Firma válida con dominio correcto | `verify=true` | 10.3.3 | Unitaria | pendiente |
| MAN-12 | Firma sobre dominio incorrecto o manifiesto alterado | `verify=false`; rechazo antes de descifrar | 10.3.3 | Seguridad | pendiente |

## 6. Criptografía y claves

| ID | Caso | Oráculo esperado | Fase | Tipo | Estado |
|---|---|---|---|---|---|
| CRY-01 | Round-trip secretstream de archivo pequeño | Plaintext idéntico; tag final válido | 10.3.3 | Unitaria | pendiente |
| CRY-02 | Round-trip con múltiples chunks y bloque exacto de 1 MiB | Sin pérdida; sin bytes extra | 10.3.3 | Unitaria | pendiente |
| CRY-03 | Archivo vacío | Formato/tag manejado de forma definida | 10.3.3 | Unitaria | pendiente |
| CRY-04 | Clave de contenido incorrecta | Rechazo de autenticación; sin plaintext publicado | 10.3.3 | Seguridad | pendiente |
| CRY-05 | Alteración de cabecera, cuerpo o tag final | Rechazo; staging eliminado | 10.3.3 | Seguridad | pendiente |
| CRY-06 | Truncamiento en cabecera, chunk intermedio y cola | Rechazo; nunca aceptar tag ausente | 10.3.3 | Seguridad | pendiente |
| CRY-07 | Bytes añadidos después del tag final | Rechazo | 10.3.3 | Seguridad | pendiente |
| CRY-08 | `box_seal` con clave pública receptora correcta/incorrecta | Solo la privada correcta recupera la clave de contenido | 10.3.3 | Unitaria | pendiente |
| CRY-09 | Firma Ed25519 con clave correcta/incorrecta/alterada | Verifica solo la correcta; ID de clave obligatorio | 10.3.3 | Unitaria | pendiente |
| CRY-10 | Clave de firma y clave de cifrado separadas | IDs y materiales no se reutilizan | 10.3.3 | Inspección | pendiente |
| CRY-11 | Interop PHP↔Python con libsodium aprobado | Ciphertext/firma verificables en ambos sentidos | 10.3.3/10.3.4 | Interop | pendiente |
| CRY-12 | Sodium ausente en PHP | Bloqueo de publicación; sin fallback | 10.3.3 | Negativa | pendiente |
| CRY-13 | Clave retirada pero histórica | Descifrado de histórico permitido; nuevas capturas usan ID nuevo | 10.3.4 | Rotación | pendiente |
| CRY-14 | Clave privada de recuperación ausente o incorrecta | Fallo claro; sin publicar plaintext; no hay bypass | 10.3.4 | Negativa | pendiente |

## 7. Publicación, staging y limpieza

| ID | Caso | Oráculo esperado | Fase | Tipo | Estado |
|---|---|---|---|---|---|
| PUB-01 | Flujo completo en filesystem local temporal | `ready/<backup_id>/` contiene exactamente los cuatro archivos esperados | 10.3.3 | Integración | pendiente |
| PUB-02 | Fallo antes del manifiesto | No hay objeto aceptable en `ready/`; staging privado registrado | 10.3.3 | Integración | pendiente |
| PUB-03 | Manifiesto publicado antes que un artefacto (simulación) | Verificador local rechaza objeto incompleto | 10.3.3/10.3.4 | Contrato | pendiente |
| PUB-04 | Target `ready/<id>` ya existe | Fallo `publish_target_exists`; no sobrescribe historia | 10.3.3 | Integración | pendiente |
| PUB-05 | Staging y destino en filesystems distintos | Backend no asume rename; falla o usa backend explícito gateado | 10.3.3 | Unitaria/integración | pendiente |
| PUB-06 | Interrupción entre publicación de artefactos y manifiesto | Sin promoción local; limpieza/recuperación documentada | 10.3.3 | Integración | pendiente |
| PUB-07 | Limpieza de staging propio antiguo | Solo borra `staging/<uuid>/` propio y no activo | 10.3.3 | Integración | pendiente |
| PUB-08 | Limpieza con symlink o ruta externa | Rechazo; nunca sigue enlaces ni borra fuera de raíz | 10.3.3 | Seguridad | pendiente |
| PUB-09 | Dos ejecuciones publicando a la vez | Lock impide solapamiento; sin corrupción | 10.3.3 | Integración | pendiente |
| PUB-10 | Cuota/espacio lleno durante publicación | Fallo sin manifiesto completo; sin borrar respaldo previo | 10.3.3 | Integración | pendiente |
| PUB-11 | Intento de retención remota sin ACK válido | Operación no habilitada; `cleanup` remoto no borra | 10.3.3 | Negativa | pendiente |
| PUB-12 | `ready/` contiene `.part` o entrada extra | Verificador local rechaza el objeto | 10.3.4 | Contrato | pendiente |

## 8. Transporte FTPS y verificación local

| ID | Caso | Oráculo esperado | Fase | Tipo | Estado |
|---|---|---|---|---|---|
| FTP-01 | Loopback con CA válida, TLS y `prot_p` | Lista/descarga correcta; sin FTP claro | 10.3.3/10.3.4 | Loopback | pendiente |
| FTP-02 | Hostname o CA incorrectos | Rechazo `tls_verify_failed`; no descarga | 10.3.4 | Loopback | pendiente |
| FTP-03 | Certificado caducado o autofirmado no confiable | Rechazo | 10.3.4 | Loopback | pendiente |
| FTP-04 | Descarga interrumpida y reanudación con offset | Reanuda sin mezclar contenido; valida hash final | 10.3.4 | Loopback | pendiente |
| FTP-05 | Servidor no soporta REST | Reinicia desde cero; no usa archivo mezclado | 10.3.4 | Loopback mock | pendiente |
| FTP-06 | Objeto cambia durante descarga | Rechazo `remote_changed`; no publica | 10.3.4 | Loopback mock | pendiente |
| FTP-07 | Sustitución de artefacto y manifiesto por atacante FTP | Firma/hash local rechazan salvo clave de firma comprometida | 10.3.4 | Contrato | pendiente |
| FTP-08 | Borrado remoto entre listado y descarga | Fallo controlado, alerta y sin corrupción local | 10.3.4 | Loopback mock | pendiente |
| FTP-09 | Límite de tamaño/metadatos excedido | Rechazo antes de consumir memoria/disco | 10.3.4 | Contrato | pendiente |
| FTP-10 | `MLSD` no disponible o nombre no UUID | No procesa; error registrado (no asumir capacidades) | 10.3.4 | Loopback mock | pendiente |

## 9. Journal, anti-replay e integración

| ID | Caso | Oráculo esperado | Fase | Tipo | Estado |
|---|---|---|---|---|---|
| JRN-01 | Primera ingesta válida | Se registra manifest_hash, hashes, identidad y secuencia | 10.3.4 | Integración local | pendiente |
| JRN-02 | Mismo `backup_id` y mismos bytes firmados | Idempotente; no duplica artefactos ni secuencia | 10.3.4 | Integración local | pendiente |
| JRN-03 | Mismo `backup_id` con manifiesto/bytes distintos | Rechazo `backup_id_collision` | 10.3.4 | Integración local | pendiente |
| JRN-04 | Secuencia ya aceptada con otro `backup_id` | Rechazo `sequence_replay` | 10.3.4 | Integración local | pendiente |
| JRN-05 | Secuencia menor a la máxima aceptada | Rechazo; no rollback silencioso | 10.3.4 | Integración local | pendiente |
| JRN-06 | Hueco de secuencia | Alerta/reconciliación; no aceptar como normal sin política | 10.3.4 | Integración local | pendiente |
| JRN-07 | `site_id`, `source_id` o `agent_id` ajenos a la cuenta | Rechazo antes de descargar artefactos | 10.3.4 | Contrato | pendiente |
| JRN-08 | Clave de firma desconocida o rotada | Rechazo con clave desconocida; histórica permitida solo si está en trust store | 10.3.4 | Contrato | pendiente |
| JRN-09 | Objeto verificado existente revalidado | Se comprueba de nuevo; alteración local falla en cerrado | 10.3.4 | Integración local | pendiente |
| JRN-10 | ACK local | `disposition=stored_verified`, `cleanup_authorized=false`, firma válida | 10.3.4 | Contrato | pendiente |
| JRN-11 | Ingesta en backend con `REAL` | Sigue rechazada; catálogo solo registra metadatos verificados | 10.3.4 | Integración API | pendiente/condicionada |
| JRN-12 | Auditoría de aceptación/rechazo | Evento sanitizado, sin contraseñas, claves ni SQL; RBAC aplicado | 10.3.4 | Integración API | pendiente/condicionada |

## 10. Restauración y regresión

| ID | Caso | Oráculo esperado | Fase | Tipo | Estado |
|---|---|---|---|---|---|
| RST-01 | Descifrado y extracción ZIP en destino vacío aislado | Archivos, permisos y hashes coinciden | 10.3.4 | Local, sintético | pendiente |
| RST-02 | Extracción con ruta maliciosa/symlink en ZIP | Rechazo antes de escribir fuera del destino | 10.3.4 | Seguridad | pendiente |
| RST-03 | SQL sintético en MariaDB aislada (si autorizado) | Esquema/datos esperados; sin red; usuario restringido | 10.3.4 | Local, condicionada | pendiente |
| RST-04 | SQL con `LOCAL INFILE`/comandos de cliente | Bloqueados por opciones de restauración | 10.3.4 | Seguridad | pendiente |
| REG-01 | Pruebas existentes de `sentinel_pull`/protocolo v1 | No se alteran ni se rompen por el nuevo protocolo | 10.3.4 | Regresión local | pendiente/condicionada |
| REG-02 | Lint PHP 8.2-compatible y revisión estática | Sin errores de sintaxis; sin funciones de proceso prohibidas | 10.3.2/10.3.4 | Estática | pendiente |

## 11. Criterios de salida de la matriz

- Todo caso crítico (CFG, CAP, LOCK, FILE, SQL, MAN, CRY, PUB, FTP, JRN) debe
  tener evidencia reproducible y estado explícito.
- Cualquier `fallido` bloquea la subfase correspondiente; no se sustituye por
  "limitación conocida" sin aprobación y actualización de riesgos.
- Los casos condicionados a MariaDB o dependencias locales solo se ejecutan con
  autorización expresa; no se instala nada ni se inicia Docker/MariaDB para
  completar esta matriz.
- Las pruebas de loopback no se presentan como validación de NEUBOX; un piloto
  real requiere autorización y una matriz de campo separada.
- No se ejecutará ninguna prueba contra NEUBOX en 10.3.1, 10.3.2, 10.3.3 ni
  10.3.4 sin una instrucción explícita posterior.
