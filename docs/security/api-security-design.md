# Diseño de seguridad de la API

## Alcance y modelo de confianza

La API es una herramienta administrativa local de desarrollo. El límite de
confianza es el equipo local y el proceso del operador. No está diseñada para
Internet, redes compartidas ni producción.

Este documento nació con la Fase 3 y se actualiza con los controles de la Fase 7.
El modelo detallado de autenticación, RBAC y sesiones está en
[authentication-rbac.md](authentication-rbac.md).

Controles implementados:

- Escucha obligatoria en `127.0.0.1`; `SENTINEL_LOCAL_ONLY` no puede desactivarse.
- Comprobación de cliente local (`127.0.0.1`, `::1`, `localhost`; `TestClient` para pruebas).
- Autenticación Argon2id, sesiones de servidor y RBAC deny-by-default.
- CSRF en mutaciones y validación de `Origin`; CORS restringido a orígenes locales explícitos.
- Cabeceras `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`, `Referrer-Policy: no-referrer` y `X-Frame-Options: DENY`.
- `X-Request-ID` por petición.
- Errores sin trazas ni secretos.
- Sin operaciones reales.
- Sin borrado de entidades operativas ni auditoría; solo revocación de sesiones.

La comprobación de cliente local no sustituye autenticación. Un proxy mal configurado o un cliente remoto con acceso a la red podría intentar eludirla; por eso la API no debe publicarse.

## Autenticación y autorización

Desde Fase 7 la autenticación es obligatoria y no existe modo deshabilitado:

- `SENTINEL_AUTH_MODE` solo acepta `enabled`; otro valor impide el arranque.
- Login con Argon2id, bloqueo temporal y cambio obligatorio de contraseña.
- Sesiones de servidor con cookie `HttpOnly`; solo se persiste el SHA-256 del
  token.
- RBAC global deny-by-default con permisos declarados por ruta. Una ruta
  `/api/v1` sin declaración falla cerrada y la validación de cobertura impide el
  arranque.
- CSRF obligatorio en mutaciones y validación de `Origin`.
- Administración de usuarios, roles, reseteo de contraseña y revocación de
  sesiones.
- Autorización efectiva en backend; los permisos del frontend son solo de
  presentación.

No hay SSO, MFA, aislamiento por tenant ni integración con un proveedor de
identidades. Toda afirmación de “API segura para producción” seguiría siendo
incorrecta.

## Validación de entrada

- Pydantic con `extra="forbid"` para impedir mass assignment.
- Hosts y dominios: hostname/IP, sin esquemas, rutas, puertos, credenciales ni caracteres de control.
- Referencias de credenciales: `secret-ref://<scope>/<key>` sin `..`.
- Directorios y destinos: referencias relativas, sin `..`, rutas absolutas, backslashes, query ni fragmentos.
- Destinos de restauración obligatoriamente bajo `restore/`.
- Listas con máximo de elementos.
- Ventanas de política con horas válidas y `timezone=UTC`.
- Búsqueda y ordenamiento con control de caracteres y allowlist de columnas.
- UUID tipados por FastAPI.

## Credenciales y secretos

- La API no recibe contraseñas ni claves: solo una referencia.
- `credentials_reference` es write-only; la respuesta expone `credentials_configured`.
- La auditoría no incluye la referencia.
- La semilla demo usa referencias ficticias `secret-ref://demo/...`; no son credenciales válidas.
- No se escriben secretos en logs.

## Base de datos

- SQLite independiente de las bases del receptor.
- `PRAGMA foreign_keys=ON`.
- Consultas parametrizadas por SQLAlchemy; no se concatena SQL del usuario.
- `sort` se resuelve contra un diccionario de columnas permitidas.
- Restricciones `CHECK` y unicidad complementan la validación de aplicación.
- No se usan cascadas destructivas para entidades administrativas.

## Auditoría

- Eventos append-only en `audit_events`.
- Acciones de creación/actualización/simulación registradas con actor, entidad, resultado, request ID y detalles redactados.
- No hay endpoints para modificar o borrar auditoría.
- El único `DELETE` es la revocación de sesiones; no afecta a la evidencia.

## Simulación y modo real

- `execution_mode=REAL` devuelve 403.
- La fábrica de adaptadores rechaza REAL.
- Los artefactos y jobs llevan `execution_mode=SIMULATED`.
- No hay llamadas a FTPS/SFTP/SSH/OpenSSL/DB reales.
- Las capacidades y verificaciones son declaradas simuladas.

## Riesgos residuales

1. Sin TLS ni protección contra un proceso local malicioso.
2. Rate limiting limitado al bloqueo de login; no hay límites distribuidos.
3. Sin PostgreSQL ejecutado.
4. Sin pruebas de penetración ni revisión externa.
5. Sin SSO/MFA ni aislamiento por tenant.
6. La inmutabilidad de auditoría es lógica, no física.
7. CORS local no es una frontera de seguridad.
8. El dataset demo puede inducir a confundir métricas simuladas con reales si la UI no muestra el modo.

## Requisitos antes de producción

- TLS, proxy endurecido, rate limiting general y segmentación de red.
- PostgreSQL probado con migraciones y backups.
- Gestión de secretos externa, SSO/MFA y revisión de identidades.
- Revisión de amenazas, pruebas de penetración y E2E.
- Adaptadores reales aislados y autorizados.
- Separación estricta demo/real en UI y API.
- Aprobación operativa y plan de recuperación.
