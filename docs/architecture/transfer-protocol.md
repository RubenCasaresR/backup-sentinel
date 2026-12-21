# Protocolo Backup Sentinel Transfer v1

Solo HTTPS con CA verificada, sin redirecciones, secretos en URL ni desactivación TLS. JSON canónico UTF-8/ASCII escapado, claves ordenadas, separadores compactos y newline final. Claves duplicadas rechazadas. API deliberadamente sin administración ni UI.

## Sobre cifrado y autenticado

Directorio local sellado:

```text
UUID/
  payload.age       # tar cifrado con los cinco archivos schema 1, incluidos metadatos
  transfer.json     # descriptor mínimo canónico
  transfer.sig      # firma Ed25519 de los bytes exactos de transfer.json
  state.json        # solo local; no forma parte del paquete remoto
  transfer.lock     # solo local; inode persistente
```

Descriptor: `format=backup-sentinel-transfer/1`, object_id UUID canónico, agent_id, system_id, encryption_key_id, signing_key_id, payload_size, payload_sha256 y chunk_size. No incluye tablas, nombres web, credenciales ni manifiesto empresarial. Agent/system son identificadores de enrutamiento visibles; usar IDs opacos en un futuro piloto. Tamaño y patrón de tráfico también son visibles.

La firma autentica el descriptor y vincula el ciphertext, incluyendo el manifiesto cifrado. Conocer el destinatario público age no permite firmar. SHA-256 es un componente firmado, nunca prueba independiente de legitimidad.

## Autenticación de solicitudes

Cabeceras únicas obligatorias: X-Sentinel-Agent, X-Sentinel-Credential, X-Sentinel-Time, X-Sentinel-Nonce, X-Sentinel-SHA256, X-Sentinel-MAC y Content-Length. No se acepta query string. La credencial es un ID público; el secreto HMAC de 32 bytes nunca se envía.

Mensaje HMAC-SHA256 estándar, líneas unidas por `\n`, sin newline final:

```text
backup-sentinel-transfer/1
agent_id
credential_id
METHOD
/v1/ruta/exacta
unix_timestamp
nonce_hex_32
sha256_del_body
```

MAC en hexadecimal lowercase, comparación constante. Ventana de reloj ±120 s. El nonce se guarda por credencial en SQLite antes de procesar el cuerpo, con unicidad y expiración 240 s; persiste reinicios y cubre la ventana aceptada. Cada reintento genera timestamp/nonce/MAC nuevos. Esto usa HMAC estándar con canonicalización de protocolo, no un algoritmo criptográfico nuevo ni una afirmación de cumplimiento RFC 9421.

El hash del cuerpo se comprueba sobre los bytes realmente recibidos. Un MAC correcto sobre un hash incorrecto no permite publicar un bloque manipulado. Un nonce consumido en una solicitud inválida no se reutiliza.

## Operaciones

| Método/ruta | Semántica |
|---|---|
| POST /v1/transfers | `{descriptor,signature_base64}`. Autentica y autoriza agente/sistema, verifica firma y reserva cuota; devuelve session_id |
| PUT /v1/transfers/{session}/blocks/{index} | Cuerpo binario. Secuencial, tamaño exacto esperado, hash por bloque; dup idéntico idempotente |
| GET /v1/transfers/{session} | Progreso persistente y confirmación; sirve para reanudar y recuperar respuesta perdida |
| POST /v1/transfers/{session}/finalize | Exige todos los bytes, verifica tamaño/hash/firma, publica y confirma |
| DELETE /v1/transfers/{session} | Cancela incompleto. Retiene parcial y reserva; no borra históricos completos |

Inicializar otra vez el mismo agent/system/object con descriptor/firma idénticos devuelve la misma sesión. Datos distintos con el mismo objeto devuelven 409. UUID/identificadores se validan antes de construir rutas. Acceso cruzado a sesión devuelve 404; una firma de A presentada por B no autoriza iniciar en nombre de A.

## Límites y errores

Metadatos <=16 KiB, bloque entre 1 KiB y 8 MiB, como máximo 100000 bloques y ciphertext <=8 GiB en el formato; el registro impone límites menores por agente (laboratorio 2 GiB/objeto y 6 GiB acumulados). Cuota global lógica 12 GiB; 64 sesiones activas globales, concurrencia ASGI 8 y temporales entrantes 64 MiB reservados. Nonces vivos <=20000; deadline de cuerpo 30 s. El servidor es un servicio de transferencia pequeño, no un servicio HA escalado.

400 entrada/formato, 401 autenticación, 403 autorización/firma, 404 sesión inaccesible, 408 timeout, 409 replay/colisión/faltantes, 413 tamaño, 422 integridad, 429 límite, 507 almacenamiento/cuota. No se devuelve stderr SQL ni excepciones con rutas/secretos. No se habilitan access logs de Uvicorn.

El agente aplica conexión/operación con timeout, 1–5 intentos y backoff exponencial acotado (hasta 4 s). Reintenta errores de red, 408, 429 y 5xx transitorios declarados; no reintenta certificados inválidos ni permite plaintext. Una ejecución posterior consulta al servidor y recupera el offset confirmado, aunque no exista state.json.

## Estados y alcance

`generated` local → `encrypted` (publicación del sobre) → `transferring` → `incomplete` si se interrumpe → `remote_verified` tras confirmación. El evento de bytes recibidos no demuestra descifrado. `recover` publica `verified` solo después de firma, age y comprobación schema 1; `restore` publica `restored` únicamente tras recuperación y comprobaciones SQL. Errores se notifican como failed/código no cero. Los estados se representan por directorio validado, manifiesto, journal y/o state.json según la etapa; no existe un catálogo administrativo.

La recuperación offline lee el repositorio cifrado con autorización de operador; no requiere el secreto HMAC ni el remitente. No hay endpoint de restauración sobre el origen ni descarga pública.
