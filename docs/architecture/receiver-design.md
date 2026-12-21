# Receptor mínimo HTTPS

FastAPI recibe únicamente el protocolo v1. Uvicorn termina TLS con certificado exclusivo del laboratorio. No hay HTTP alternativo, usuarios administrativos, documentación OpenAPI pública ni puertos publicados en Compose. El receptor carece de identidades privadas age y de claves privadas de firma de agentes.

Componentes: `receiver/app.py` (límites y rutas), `receiver/storage.py` (autorización/journal), `storage/local.py` (objetos completos) y primitivas comunes de datos/durabilidad. Registro privado hot-reload: agentes habilitados, sistemas autorizados, claves públicas activas, credenciales HMAC revocables/rotables y cuotas. No se expone un endpoint para editarlo.

## Persistencia y concurrencia

SQLite WAL, synchronous FULL y transacciones BEGIN IMMEDIATE serializan cuotas, nonces, offsets y bloques. Solo se confirma un bloque después de fsync del payload y commit del journal. Una cola de datos no confirmados puede existir si cae el proceso entre ambos pasos: el siguiente PUT trunca únicamente esa cola hasta el offset confirmado y reenvía desde allí. No se truncan bloques confirmados ni fuentes.

Los cuerpos entrantes reservan tamaño lógico bajo transacción antes del primer await; la reserva temporal persiste como archivo sparse hasta completar o fallar. Esto evita exceder 64 MiB por solicitudes concurrentes. Un crash puede dejar un temporal que sigue contando: se rechaza por presupuesto hasta revisión manual, no se elimina información desconocida ni se promociona un parcial.

Los bloques duplicados idénticos son idempotentes; un hash/tamaño distinto para el mismo índice se rechaza. Publicación de un objeto exige offset total, tamaño, hash, firma y cabecera binaria age v1 válidos. El receptor no verifica AEAD porque no tiene identidad privada: la cabecera solo rechaza formatos obviamente incorrectos y no prueba la calidad de un agente comprometido. fsync del árbol y renameat2 NOREPLACE publican un directorio completo. Si se pierde el commit después de publicar, GET/finalize valida el directorio, reintenta fsync y reconstruye la confirmación. Las pruebas incluyen esta frontera y SIGKILL/reinicio reales del receptor local.

## Aislamiento y límites

Las consultas de sesión incluyen siempre su agente. Los objetos se separan por agente/sistema/UUID validados. Cuotas reservan la totalidad del objeto, incluyendo sesiones canceladas, para que cancelar no permita eludir capacidad. No hay borrado automático. La simulación limita memoria del receptor a 512 MiB; el proceso no usa root, capabilities, socket Docker o identidades de recuperación.

Se controla tamaño de cabeceras por servidor, cuerpo declarado/real por aplicación, deadline y concurrencia global. No se afirma aislamiento de CPU o equidad estricta entre agentes bajo un ataque autenticado: el rate limiting distribuido y HA quedan pendientes. La instancia es de un proceso; SQLite/FS local no son un catálogo distribuido.

El laboratorio principal está definido en Compose, pero su arranque y validación de mounts quedan BLOCKED por Docker no disponible. Las pruebas ejecutadas arrancan el mismo FastAPI/Uvicorn por TLS en loopback WSL con almacenamiento independiente dentro del proyecto. Esa evidencia es real y tiene un alcance distinto al contenedor no ejecutado.
