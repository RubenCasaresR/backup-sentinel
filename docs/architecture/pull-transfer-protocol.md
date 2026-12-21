# Protocolo pull FTPS — Fase 2.1

## Alcance y estado

Este documento describe el flujo **implementado** entre el productor remoto, el
hosting de solo lectura y el trabajador local. Sustituye el envío push HTTPS como
flujo principal; el receptor HTTPS de Fase 2 se conserva como componente
opcional. **El servidor FTPS actual es una simulación de laboratorio**: no se ha
probado interoperabilidad real con NEUBOX.

Clasificación global: **IMPLEMENTED** en código; **RUNTIME VERIFIED** en la suite
local antes de la pausa (32 PASS, 3 BLOCKED por Docker SQL); la integración
Docker completa y el rendimiento SQL están **BLOCKED** hasta reactivar el
laboratorio con autorización.

## Roles y fronteras

```text
[publisher-a/b]  --escribe ready/-->  [FTPS jail RO]  <--descarga TLS--  [download-worker]
   cifra age                                                                    |
   firma Ed25519                                                                v
   reserva extents                                                    [repositorio local]
                                                                               |
                                                                      [local-recovery]
```

- El productor no conoce el repositorio local ni la identidad age privada.
- El servidor FTPS no descifra, no escribe y no procesa ACK.
- El trabajador no tiene clave de firma del productor ni identidad age.
- La recuperación es independiente y usa la identidad age y el archivo de
  confianza locales.

## Objeto publicado en el hosting

Ruta relativa dentro de `remote_root`:

```text
<object_id>/
  payload.age        # tar cifrado con age; contiene el paquete schema 1
  transfer.json      # descriptor canónico
  transfer.sig       # Ed25519 de los bytes exactos de transfer.json
  publication.json   # compromiso de publicación y secuencia
  publication.sig    # Ed25519 de los bytes exactos de publication.json
```

`object_id` es un UUID canónico en minúsculas. El trabajador exige que el
directorio remoto contenga exactamente esos cinco nombres; cualquier otro
contenido se rechaza. El hosting no debe publicar objetos parciales: el
productor los construye en `.incomplete/` y los promueve con un rename sin
reemplazo.

### Descriptor

Claves exactas de `transfer.json`, formato `backup-sentinel-transfer/1`:

| Campo | Validación |
|---|---|
| `format` | Constante `backup-sentinel-transfer/1` |
| `object_id` | UUID canónico; debe coincidir con el directorio |
| `agent_id`, `system_id` | Identificador seguro; debe coincidir con la cuenta |
| `encryption_key_id`, `signing_key_id` | Identificador seguro |
| `payload_size` | Entero >0; <= límite del objeto y <= 8 GiB de formato |
| `payload_sha256` | 64 hex minúsculas |
| `chunk_size` | 1 KiB–8 MiB; <=100000 bloques |

### Publicación

`publication.json`, formato `backup-sentinel-pull/1`, contiene `agent_id`,
`system_id`, `object_id`, `signing_key_id`, `created_at` UTC con `Z`,
`sequence` entero positivo y `descriptor_sha256`. Debe coincidir con el
descriptor; la firma cubre sus bytes canónicos. La secuencia es única por
`(agent_id, system_id)` en el journal local.

### ACK local

El trabajador escribe `acks/<cuenta>-<object_id>.json` y `.sig`. Formato
`backup-sentinel-local-ack/1`, campos `receipt_id`, identidad, hashes, hora,
`disposition=stored_verified` y `cleanup_authorized=false`. **El ACK no se envía
al hosting en esta implementación** y no autoriza borrado; `sentinel-pull
cleanup` falla deliberadamente.

## Reglas de serialización

- JSON UTF-8 con claves ordenadas, separadores compactos, `ensure_ascii` y
  newline final (`canonical`).
- Se rechazan claves duplicadas y metadatos de más de 16 KiB.
- Se exige igualdad byte a byte entre el archivo recibido y su forma canónica.
- Los textos se validan contra expresiones estrictas; no se interpolan rutas sin
  validar.

## Transporte FTPS

Implementado en `sentinel_pull/worker.py` e `infrastructure/lab/ftps_server.py`:

- `FTP_TLS` con contexto que carga el CA del laboratorio; sin desactivar
  verificación ni usar `-k`. Hostname verificado (`ftps` en Docker,
  `localhost` en la suite local).
- TLS mínimo 1.2; control y datos cifrados obligatorios
  (`tls_control_required=True`, `tls_data_required=True`). Un canal de datos
  claro se rechaza.
- Modo pasivo; puertos pasivos configurables; se rechazan direcciones de datos
  de terceros y puertos privilegiados.
- Cuenta con jaula por usuario y permisos de solo lectura (`perm='elr'`); no hay
  `STOR`, borrado ni renombrado remoto.
- Listado por `MLSD`; tamaño con `TYPE I` + `SIZE`; descarga con `RETR`.
- Límites de servidor de laboratorio: 16 conexiones, 8 por IP, timeout 30 s.
  No hay rate limiting de autenticación en el servidor de laboratorio.

## Secuencia de descarga

1. `MLSD` del `remote_root`; se aceptan solo directorios con UUID canónico y se
   limita el número de candidatos.
2. Se descargan `transfer.json` y `transfer.sig`; se valida el descriptor, la
   identidad, el tamaño y la firma.
3. Se descargan `publication.json` y `publication.sig`; se valida formato,
   identidad, hash del descriptor, firma y ventana temporal.
4. Se comprueba el tamaño remoto de `payload.age` antes de descargar.
5. Se descarga en streaming a `.incomplete/<token>/payload.age.part` con
   checkpoints durables cada 1 MiB (offset + estado en journal).
6. Al terminar se verifica SHA-256 contra el descriptor, se valida la estructura
   del paquete y se renombra a `payload.age` dentro del staging.
7. `LocalRepository.commit` valida de nuevo, sincroniza y publica el directorio
   completo con `renameat2(RENAME_NOREPLACE)`.
8. Se marca el objeto como `verified` en el journal y se escribe el ACK firmado.

## Reanudación e interrupciones

- El offset confirmado se persiste en el journal con `fsync` periódico. Un
  reinicio del trabajador o del equipo reanuda desde ese offset.
- Si el servidor no soporta `REST` (respuesta 500/501/502/504), el trabajador
  reinicia la descarga desde cero, trunca el parcial y registra
  `restart_without_rest`. No se promueve un archivo mezclado.
- Antes y después de `RETR` se vuelven a leer y validar los metadatos; si el
  objeto remoto cambió, se rechaza y se reinicia.
- Un fallo de integridad o de transporte deja el objeto `incomplete`; los
  reintentos están acotados por `attempts` (1–5) con espera exponencial máxima
  de 4 s.
- Un objeto `verified` existente se revalida; si el archivo local fue alterado o
  falta, el trabajador falla en cerrado y no sobrescribe.
- La pérdida total de energía puede dejar temporales; no se promueven
  automáticamente y requieren inspección del operador.

## Límites efectivos

| Parámetro | Valor implementado |
|---|---|
| Metadatos | 16 KiB por archivo |
| Objeto | 2 GiB por cuenta en el laboratorio; 8 GiB de formato |
| Bloque de descarga | 4 KiB–1 MiB configurable; 256 KiB por defecto en laboratorio |
| Intentos | 1–5 |
| Timeout | 1–120 s |
| Antigüedad de publicación | 60 s–10 años configurable; 366 días en laboratorio |
| Concurrencia de cuentas | 1–4 |
| Repositorio local | `max_bytes` y `reserve_bytes` configurables; 8 GiB/256 MiB en laboratorio |
| Hosting | `max_pending` 1–32; `max_temp_bytes`; presupuesto por artefacto |
| Reserva remota | Obligatoria `posix-fallocate`; cuota desconocida se rechaza |

## Errores y estados

Estados del journal: `pending`, `downloading`, `incomplete`, `verified`,
`rejected`. El trabajador registra eventos en `events.log` (cuenta, objeto,
código, offset) sin credenciales ni claves. Un fallo de autenticación TLS o de
firma marca `rejected` y no reintenta; un fallo de red/integridad queda
`incomplete` y puede reintentarse. La CLI devuelve código distinto de cero si el
ciclo acumula fallos y `cleanup` siempre falla.

## No implementado

- Procesamiento del ACK por el hosting y retención automática.
- Borrado remoto, cuarentena o reemplazo de objetos.
- Interoperabilidad real con NEUBOX; solo se ha usado FTPS de laboratorio.
- Rotación automática de credenciales FTPS o de claves de firma.
- Notificaciones, dashboard o API administrativa.
- Prueba de caída eléctrica real del host o del disco.

## Evidencia

Suite local `tests/test_phase21.py` (32 PASS, 3 BLOCKED antes de la pausa) y
casos Docker 25/26/30 pendientes. Resultados y condiciones en
[plan de pruebas 2.1](../testing/phase-2.1-test-plan.md) y
[registro del incidente](../testing/phase-2.1-resource-incident.md).
