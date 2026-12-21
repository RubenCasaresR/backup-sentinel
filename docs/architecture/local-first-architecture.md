# Arquitectura local-first — Fase 2.1

## Objetivo

El sitio local inicia la recuperación. El hosting remoto solo conserva paquetes
cifrados y firmados; nunca decide cuándo se descargan ni puede leer su contenido.
El flujo sustituye el envío push de Fase 2 por una descarga pull autenticada por
FTPS, sin puertos entrantes en el sitio local.

## Flujo

```text
productor-a/b (sitio remoto simulado)
    captura archivos + SQL  ->  cifra con age  ->  firma Ed25519
    ->  publica payload.age, transfer.json/sig y publication.json/sig en ready/

ftps (jail de solo lectura)
    sirve ready/ por FTPS con TLS de control y datos obligatorio

download-worker (sitio local)
    lista objetos -> descarga -> valida metadatos y firmas -> verifica hash
    -> publica en el repositorio local (renameat2 RENAME_NOREPLACE)
    -> escribe ACK firmado (cleanup_authorized=false)

local-recovery (sitio local)
    recupera con identidad age privada -> verifica -> restaura archivos/SQL
```

## Componentes

| Componente | Responsabilidad | No puede |
|---|---|---|
| `agent/bin/sentinel-publish` | Ejecuta captura, cifra, firma y publica un objeto | Leer el repositorio local, descargar, borrar remoto |
| `sentinel_pull/publisher.py` | Reserva extents con `posix-fallocate`, aplica límites de tamaño/tiempo, ensambla el paquete | Tener claves age privadas o acceso al almacenamiento local |
| `infrastructure/lab/ftps_server.py` | FTPS con TLS 1.2+, cuentas jail de solo lectura, REST configurable | Escribir en `ready/` o descifrar paquetes |
| `sentinel_pull/worker.py` | Descarga por streaming, reanudación con REST o reinicio, verificación y publicación local | Borrar objetos remotos, usar `ftp://` claro o `-k` |
| `sentinel_pull/repository.py` | Journal SQLite, identidad de volumen, cuotas, staging y commit durable | Aceptar un objeto sin verificar |
| `local-recovery` | Descifra con identidad age y restaura en destino nuevo | Ver el origen ni las claves de firma del productor |

## Invariantes de seguridad

1. **TLS obligatorio**: CA de laboratorio verificada; sin `ssl._create_unverified_context`
   ni equivalentes. Control y datos cifrados.
2. **Identidad y ruta**: el `object_id` debe ser UUID canónico y coincidir con
   `agent_id` y `system_id` esperados por la cuenta del trabajador.
3. **Metadatos canónicos**: JSON único por clave, sin duplicados, con límite de
   16 KiB; se exige igualdad byte a byte con la forma canónica.
4. **Firma Ed25519**: cubre `transfer.json` y `publication.json`; la publicación
   incluye `descriptor_sha256`, identidad y secuencia.
5. **Anti-replay**: `(agent_id, system_id, object_id)` y
   `(agent_id, system_id, sequence)` son únicos en el journal; un objeto ya
   admitido debe coincidir en descriptor, firma y hash de publicación.
6. **Ventana temporal**: `publication.json` se acepta dentro de `max_age_seconds`;
   un reloj adelantado más de 120 s se rechaza.
7. **Tamaño y cuota**: límites de objeto, cuota global y reserva de disco se
   comprueban antes y durante la descarga. La cuenta desconocida o no
   garantizable se rechaza: la reserva remota debe ser `posix-fallocate`.
8. **Confirmación sin borrado**: el ACK se firma localmente y siempre lleva
   `cleanup_authorized=false`; `sentinel-pull cleanup` falla deliberadamente.
9. **Aislamiento de claves**: las identidades age privadas viven solo en
   `recovery-keys/`; los publicadores, FTPS y download worker no las montan.
10. **Fallo cerrado**: un objeto incompleto, alterado, duplicado o fuera de
    política se rechaza; nunca se promueve parcialmente al repositorio.

## Durabilidad

- `sentinel_core/durable.py` hace `fsync` de datos y directorios y publica con
  `renameat2(RENAME_NOREPLACE)`: nunca reemplaza un objeto existente.
- El journal usa WAL con `synchronous=FULL`; el commit registra primero el
  estado local y luego el ACK.
- El staging está en `.incomplete/`; solo se promueve después de validar
  estructura, firmas, hash y formato age.
- La identidad de volumen (`.volume.json` + `st_dev`) impide escribir en un
  disco desmontado o distinto.
- Esto no demuestra resistencia física ante corte eléctrico del host o del
  disco, ni sustituye un UPS o almacenamiento externo.

## Estado de aceptación (honesto)

- Suite local `tests/test_phase21.py`: 32 PASS y 3 bloqueados por requerir
  Docker SQL, ejecutada antes de la pausa por apagados del equipo.
- Casos Docker `tests/docker_phase21.py` 25/26/30: pendientes de reactivación.
- Benchmark Docker SQL: 10, 100 y 500 MiB PASS con restauración MariaDB real;
  1 GiB no ejecutado. Benchmark de archivos: 4/4 PASS hasta 1 GiB.
- Laboratorio detenido y `.lab/phase21/RESOURCE-HOLD` activo. Ver
  [modo ligero](../operations/light-mode.md) y
  [registro del incidente](../testing/phase-2.1-resource-incident.md).

No se declara GO de Fase 2.1 hasta cerrar esos gates y repetir las regresiones
con autorización explícita.
