# Perfil de ejecución compartido y dependencias

Estados respecto a NEUBOX, basados **solo** en la auditoría aportada por el usuario. CONFIRMED no equivale a compatibilidad funcional de esta versión; no se hicieron conexiones al proveedor.

| Dependencia/capacidad | Estado | Uso y requisito |
|---|---|---|
| Cron | CONFIRMED | Invocación directa de Bash; no se instaló ningún job |
| Bash / versión | UNVERIFIED | Perfil exige Bash 5; JailShell no prueba su versión |
| GNU tar 1.34 | CONFIRMED | Captura; laboratorio 1.35. Opciones exactas pendientes |
| gzip | CONFIRMED | Captura; laboratorio 1.12 |
| mariadb-dump 11.4.13 | CONFIRMED | Exportación; no informa versión del servidor |
| mariadb cliente | UNVERIFIED | Inventarios, motores y conexión del núcleo local; no reemplazar por suposiciones |
| Python >=3.12 | UNVERIFIED | Núcleo y transporte stdlib; dependencia bloqueante si falta |
| fcntl/resource/ctypes/hashlib/hmac/json/pathlib/tarfile/gzip | UNVERIFIED | Módulos POSIX/stdlib del Python instalado; no paquetes pip en el remitente |
| jq >=1.6 | UNVERIFIED | Bash local; no requerido por transporte o recuperación de cifrado |
| flock | UNVERIFIED | Lock del núcleo Bash; transporte usa fcntl equivalente del kernel |
| setsid | UNVERIFIED | Gestión de grupos del núcleo Bash |
| sha256sum | UNVERIFIED | Dependencia del núcleo existente; transporte utiliza hashlib |
| stat / realpath | UNVERIFIED | Dependencias del núcleo; transporte valida con pathlib/os.stat |
| date, mv, cmp, rm, mkdir, tr, cat, dirname | UNVERIFIED | Utilidades del núcleo y bootstrap Bash |
| mktemp | OPTIONAL | Inventariado; no requerido: UUID + mkdir/O_EXCL y modo privado |
| timeout | OPTIONAL | Inventariado; límites por subprocess, alarm POSIX y cURL, no una alternativa sin deadline |
| age >=1.1 | UNVERIFIED | Obligatorio para cifrado autenticado; no fallback plaintext |
| age-keygen | OPTIONAL | Solo administración offline del laboratorio, no genera identidades de recuperación en hosting |
| OpenSSL | CONFIRMED | Versión/Ed25519/pkeyutl -rawin no confirmados; perfil exige >=3.0 |
| cURL | CONFIRMED | Solo HEAD saliente fue probado. Perfil exige >=8.4, HTTPS y SSL; POST/PUT grandes pendientes |
| CA/TLS y escritura privada | UNVERIFIED | Validación de CA y permisos 0600/0700; no se acepta curl -k |
| fsync/directorios y renameat2 NOREPLACE | UNVERIFIED | Semántica Linux obligatoria, se falla si no está disponible; no downgrade a mv inseguro |
| Cuota individual/espacio temporal | UNVERIFIED | El 90% de uso auditado no permite asumir capacidad. Presupuesto lógico no descubre cuota real |
| Privilegios SQL de rutinas/eventos | UNVERIFIED | Dependen del servidor y las concesiones, no del cliente dump |
| SCP ejecutable | CONFIRMED | Transporte OPTIONAL y no implementado; transferencia real no comprobada |
| SSH entrante / tokens de API | UNVERIFIED | No requeridos por el protocolo push HTTPS |
| UAPI y procesos desde PHP | RESTRICTED | No usados, no se intenta eludir restricciones |
| PHP/Sodium | OPTIONAL | No usados para iniciar ni cifrar respaldos |
| FastAPI/Uvicorn/cryptography/SQLite servidor | OPTIONAL | No requeridos en hosting; obligatorios solo en receptor/entorno central |
| Restic/S3 | OPTIONAL | Futuros adaptadores, sin integración real |

## Perfiles implementados

- **shared-hosting-v1**: configuración del motor seguro y diagnóstico de todas las dependencias del flujo de captura + transferencia. Mantiene los controles del núcleo; si falta una dependencia, se rechaza.
- **transfer-only-v1**: subperfil de diagnóstico para enviar un paquete local ya verificado. Requiere Bash, Python POSIX, age, OpenSSL y cURL; no agrega jq, cliente MariaDB, flock ni setsid al transporte. No convierte una captura incompatible en compatible.
- **inventory**: enumera pasivamente incluso cuando faltan dependencias; no habilita ejecución segura.

El diagnóstico comprueba versiones mínimas y módulos sin user site (`python -I -S`); no prueba escritura, syscalls de publicación, credenciales, conexiones SQL o HTTPS de negocio. Para eso se necesitaría una prueba posterior autorizada, que no forma parte de esta entrega.

## Distribución de responsabilidades

En hosting: captura Bash/dump, validación del perfil, cifrado age con destinatario público, firma con clave propia de agente y cURL por bloques. En central: recepción, límites/cuotas, verificación de firmas, almacenamiento y journal. En un entorno de recuperación separado: claves privadas age, descifrado, verificación de paquete e importación SQL aislada.

El inventario SQL del núcleo no puede trasladarse silenciosamente a central si no hay acceso al origen: se perdería su verificación de motores/consistencia. No se ha implementado un perfil de captura sin Python o sin mariadb. Si el proveedor no admite los requisitos, el piloto sigue bloqueado; no se ejecuta PHP, UAPI ni un cifrado improvisado para sortearlo.

La simulación Docker usa usuario no root, origen RO, rootfs RO, tmpfs, ninguna capability para remitentes, red interna y roles con mounts separados. Las pruebas locales también simulan PATH sin dependencias y perfil incompatible. **La ejecución de esos nuevos contenedores sigue pendiente del daemon Docker.**
