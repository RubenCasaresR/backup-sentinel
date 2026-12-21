# Integración de transferencia segura — Fase 8.2

- Fecha: 2026-12-10
- Ámbito: laboratorio local aislado `.lab/phase82`
- Estado: **IMPLEMENTADO Y DEMOSTRADO LOCALMENTE**
- Restricción vigente: `RESOURCE-HOLD` en `.lab/phase21/RESOURCE-HOLD`

## 1. Objetivo

La Fase 8.2 conecta el motor files-only de Fase 8.1 con un recorrido físico
pequeño que añade cifrado age, firma Ed25519, transferencia FTPS real, descarga,
cuarentena, almacenamiento cifrado, catálogo y auditoría. No habilita integración
empresarial ni producción.

La operación se ejecuta una sola vez por solicitud, dentro de un workspace
aislado, con límites de tamaño y sin servicios persistentes. El servidor FTPS
nace y muere dentro de la misma ejecución.

## 2. Límites de seguridad

| Límite | Valor |
|---|---|
| Origen máximo | 10 MiB |
| Archivos máximos | 100 |
| Tamaño total del laboratorio | 64 MiB |
| Ejecuciones simultáneas | 1 |
| Timeout de transferencia | 60 s |
| Protocolo | FTPS loopback con TLS obligatorio |
| Modo de ejecución | `LOCAL_LAB` |
| Persistencia | SQLite local del laboratorio |

No se usan Docker, MariaDB, PostgreSQL, NEUBOX, cloud, credenciales
empresariales, `sudo`, configuración global ni dependencias nuevas. No se
declara borrado seguro: la limpieza de staging o de verificaciones parciales es
best-effort y el host conserva acceso físico a los datos.

## 3. Componentes

| Componente | Responsabilidad |
|---|---|
| `backend/app/lab/secure_workspace.py` | Rutas aisladas, límites, hold y validación de `phase82` |
| `backend/app/lab/secure.py` | Claves, TLS, paquete, manifiesto, FTPS, descarga, descifrado, cuarentena, catálogo y auditoría |
| `backend/app/lab/secure_cli.py` | `prepare`, `run`, `status` y `verify` |
| `infrastructure/lab/ftps_server.py` | Servidor FTPS efímero local con TLS obligatorio |
| `sentinel_pull/worker.py` | Descarga idempotente y verificación del bundle de cinco archivos |
| `sentinel_remote/common.py` | Descriptor canónico, hashes y publicación atómica |
| Binarios `.lab/tools/usr/bin/age` | Cifrado y descifrado age X25519 |

## 4. Separación de confianza

El laboratorio usa cuatro identidades separadas:

| Material | Ubicación | Uso |
|---|---|---|
| Ed25519 de origen | `keys/origin/signing-private.pem` | Firma del manifiesto seguro exterior |
| Ed25519 del worker | `keys/worker/ack-private.pem` | Firma de recibo de descarga/publicación |
| age X25519 del receptor | `keys/receiver/identity.agekey` | Descifrado fuera del origen |
| Ed25519 pública confiada | `keys/trust/trusted-signing-public.pem` | Ancla de confianza del preflight |

La clave pública de confianza del origen se copia a `keys/trust` y se registra
por SHA-256 en `keys/trust/trust.json`. La clave privada de firma no se copia al
worker ni al repositorio final. El receptor solo dispone de la identidad age
necesaria para recuperar el contenido.

Todas las claves y directorios del laboratorio usan permisos privados. El
workspace fuerza `0700` en directorios y `0600` en archivos de clave. El CLI
aplica `umask 077`.

## 5. Formato del paquete

### 5.1 Payload cifrado

1. El motor 8.1 produce `files.tar.gz`, `manifest.json` y `checksums.sha256` en
   staging.
2. Esos tres archivos se empaquetan en un TAR intermedio.
3. El TAR se cifra con age usando el destinatario X25519 del receptor.
4. El resultado es `payload.age`.

El `manifest.json` interior conserva el contrato 8.1 y declara
`encryption.applied=false`; describe el origen files-only, no el contenedor
cifrado. El SHA-256 y el tamaño del ciphertext se declaran en el manifiesto
seguro exterior.

### 5.2 Bundle FTPS

La raíz remota contiene exactamente:

```text
<backup_id>.manifest.json
<backup_id>.manifest.sig
<backup_id>/payload.age
<backup_id>/transfer.json
<backup_id>/transfer.sig
<backup_id>/publication.json
<backup_id>/publication.sig
```

`payload.age` es el único artefacto de contenido. `transfer.json` y
`publication.json` son descriptores firmados de la transferencia y de la
publicación local. El bundle de cinco archivos que consume `sentinel_pull` no se
modifica ni se amplía con metadatos nuevos.

### 5.3 Manifiesto seguro exterior

`secure-manifest.json` usa el formato
`backup-sentinel-secure-transfer/1` y el tipo
`backup-sentinel-secure-local-lab`. Declara, entre otros campos:

- `backup_id`, `created_at` y formato;
- algoritmo age, `key_id` y estado de cifrado;
- algoritmo Ed25519 y `key_id` de firma;
- nombre, SHA-256 y tamaño de `payload.age`;
- SHA-256 del archivo de checksums, del archivo interior y del manifiesto 8.1;
- número de archivos, directorios y bytes del contenido plano;
- advertencias de alcance local.

El manifiesto no enumera nombres de archivos de origen. Se firma en formato
canónico con Ed25519. La firma se publica como
`secure-manifest.sig`.

## 6. Flujo de ejecución

```text
prepare
  -> claves, CA/TLS, fixtures, SQLite y configuración FTPS
run --authorized
  -> solicitud idempotente por clave
  -> QUEUED -> RUNNING
  -> paquete files-only + TAR + age
  -> manifiesto exterior + firma Ed25519
  -> publicación del bundle firmado en outgoing
  -> RUNNING -> ENCRYPTING
  -> servidor FTPS efímero en localhost
  -> preflight: descarga del manifiesto y verificación de firma
  -> worker: descarga y verificación de los cinco archivos
  -> ENCRYPTING -> TRANSFERRING
  -> verificación local de manifiesto, ciphertext y descriptor
  -> TRANSFERRING -> VERIFYING
  -> descifrado age y comparación física contra el origen
  -> publicación atómica de siete archivos en repository
  -> catálogo SQLite y auditoría
  -> VERIFYING -> COMPLETED
  -> servidor FTPS detenido
```

La firma del manifiesto se verifica **antes** de confiar en sus metadatos y antes
de invocar la descarga. El worker vuelve a verificar la integridad y las firmas
del bundle. El descifrado solo se intenta después de que el ciphertext coincide
con el SHA-256 declarado.

## 7. Almacenamiento final

El repositorio final contiene:

```text
repository/<backup_id>/
  payload.age
  transfer.json
  transfer.sig
  publication.json
  publication.sig
  secure-manifest.json
  secure-manifest.sig
```

No contiene `files.tar.gz`, el manifiesto 8.1 ni el TAR intermedio en claro. El
staging y las extracciones de verificación sí contienen material plano temporal
bajo `.lab/phase82`; están protegidos por permisos privados y no forman parte del
repositorio cifrado.

El artefacto de catálogo usa `execution_mode=LOCAL_LAB`,
`encryption_status=ENCRYPTED`, `authenticity_status=VERIFIED`,
`verification_status=VERIFIED`, `recovery_status=NOT_REQUESTED` y
`storage_reference=<backup_id>/payload.age`.

## 8. Cuarentena

Una verificación fallida no registra un artefacto válido. El bundle descargado o
remoto se copia a `quarantine/<backup_id>-<sufijo>/` junto con `reason.json`.
La entrada conserva `registered=false` y `counted_valid=false`, con el motivo y
el mensaje acotado. Las copias están limitadas por tamaño y no se contabilizan
como respaldo.

La cuarentena busca preservar evidencia de fallo, no reparar ni reintentar
automáticamente. Un reintento requiere una clave de idempotencia nueva y una
autorización explícita.

## 9. Catálogo, RPO y restauración

Los artefactos `LOCAL_LAB` quedan excluidos de:

- `artifact_is_recoverable()` del servicio de restauraciones;
- `_is_recoverable()` del motor de almacenamiento;
- la consulta de artefactos recuperables del monitor RPO.

Por tanto, una copia local cifrada y verificada no cuenta como recuperación
empresarial ni satisface RPO. La restauración simulada de un artefacto
`LOCAL_LAB` se bloquea con `artifact_not_verified`.

## 10. Auditoría

La ejecución registra, como mínimo:

- `lab.secure.requested`;
- `lab.secure.started`;
- `lab.secure.encrypted`;
- `lab.secure.transfer.started`;
- `lab.secure.download.verified`;
- `lab.secure.signature.verified`;
- `lab.secure.decrypted`;
- `lab.secure.artifact.published`;
- `lab.secure.completed`;
- `lab.secure.reverified` cuando se vuelve a verificar.

Los detalles incluyen identificadores, algoritmos, hashes, tamaños, TLS y modo,
pero no claves privadas, contraseñas ni material de recuperación.

## 11. Compatibilidad y no objetivos

El formato 8.2 no es compatible con el paquete files+database esperado por
`sentinel_remote.crypto.seal` ni con el verificador del agente empresarial. No se
crea un `database.sql.gz` ficticio ni se declara una integración no demostrada.

No forman parte de esta fase:

- identidad empresarial, KMS, HSM o vault;
- base de datos real o NEUBOX;
- retención destructiva, inmutabilidad o WORM;
- restauración empresarial;
- observabilidad externa;
- operación continua o servidor FTPS permanente;
- Fase 8.3.

## 12. Limitaciones

- Solo se ha demostrado el recorrido pequeño files-only del laboratorio.
- El host y el usuario del laboratorio tienen acceso a claves y material plano
  temporal; no se afirma aislamiento frente a un administrador local.
- No se ha probado apagón físico, corrupción de disco, borrado seguro ni
  recuperación multi-región.
- El RPO permanece `UNKNOWN` si no existe otro artefacto recuperable para el
  sistema.
- La integración empresarial y producción siguen siendo **NO-GO**.
