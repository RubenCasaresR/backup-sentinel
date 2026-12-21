# Matriz de dependencias NEUBOX — Fase 10.2

- Fecha: 2026-12-15
- Base Git: `b9460cc` (`feat: complete database and integral disaster recovery engines`)
- Estado: **auditoría local PASS; compatibilidad NEUBOX NOT_ESTABLISHED**
- Restricción: `RESOURCE-HOLD` activo; sin conexión a NEUBOX, cPanel, FTPS real,
  base de datos, respaldos ni datos de negocio.

## 1. Cómo leer esta matriz

Estados permitidos:

| Estado | Significado |
|---|---|
| `CONFIRMED` | Hecho actual confirmado por el proveedor o por una ejecución local reproducible. No implica que el flujo completo funcione. |
| `DOCUMENTED` | Capacidad declarada en la auditoría histórica del proveedor o en documentación del repositorio; no verificada en la cuenta actual. |
| `UNVERIFIED` | Requisito plausible o necesario, sin evidencia actual de presencia, permisos o comportamiento. |
| `UNSUPPORTED` | Capacidad ausente, restringida o sin una ruta soportada por la arquitectura actual. |

La columna **Verificación** distingue una herramienta detectada o documentada de
una capacidad realmente probada:

- `provider`: confirmación actual del proveedor.
- `history`: auditoría histórica aportada por el usuario.
- `repo`: dependencia observada en el código.
- `local`: prueba local aislada de Fase 10.2.
- `none`: no ejecutada en la cuenta actual.

No se usa “compatible” para un resultado parcial. Una herramienta presente no
acredita el flujo completo ni concede permisos SQL.

## 2. Hechos actuales del proveedor

La confirmación actual es: **sin SSH, sin terminal de cPanel, sin Git, sin
Python, sin Node.js y sin firewall avanzado**. El ticket del proveedor está
cerrado; no se harán nuevas consultas en esta fase.

Esto invalida el despliegue del agente remoto actual, que exige Python 3.12 y
ejecución de procesos. No convierte a PHP, Cron o FTPS en una ruta compatible:
solo los convierte en candidatos que deben diagnosticarse por separado.

## 3. Capacidades del hosting

| Capacidad | Estado | Evidencia | Verificación | Consecuencia |
|---|---|---|---|---|
| cPanel (interfaz) | CONFIRMED | Confirmación actual; existe terminal de cPanel pero está deshabilitado | provider | Solo quedan operaciones manuales y Cron; no hay shell interactiva |
| Terminal / SSH | UNSUPPORTED | Confirmación actual | provider | No ejecutar Bash, Python, Git ni scripts de forma interactiva |
| Git | UNSUPPORTED | Confirmación actual | provider | No hay `git pull`, despliegue ni actualización desde el hosting |
| Python 3.12 | UNSUPPORTED | Confirmación actual | provider | `backup-sentinel`, `sentinel-publish`, `sentinel-remote` y el worker no pueden ejecutarse en el hosting |
| Node.js | UNSUPPORTED | Confirmación actual | provider | El frontend no se ejecuta en el hosting; no es dependencia del flujo de datos |
| Firewall avanzado | UNSUPPORTED | Confirmación actual | provider | No se puede configurar ni asumir un rango de puertos pasivos FTPS |
| Cron | DOCUMENTED | Auditoría histórica | history | Único disparador remoto posible; no se ha verificado en la cuenta actual |
| Bash / JailShell | DOCUMENTED | Auditoría histórica | history | Solo podría invocarse vía Cron; la versión y restricciones actuales son UNVERIFIED |
| PHP CLI 8.2.36 | DOCUMENTED | Auditoría histórica | history | Candidato para diagnóstico; no se ha invocado en la cuenta actual |
| PHP vía Cron | UNVERIFIED | Requisito del diagnóstico 10.2 | none | Depende de Cron y del binario PHP; no confirmado |
| Extensiones PHP | UNVERIFIED | Requisito del diagnóstico | none | PDO/PDO MySQL, OpenSSL, ZipArchive, zlib, Phar y hash deben medirse |
| Funciones de proceso PHP | UNVERIFIED | Auditoría histórica las describe restringidas | history | No se usan para el diagnóstico; no se intenta eludir la restricción |
| `open_basedir` / límites PHP | UNVERIFIED | Requisito del diagnóstico | none | Puede bloquear el directorio privado, la memoria o el tiempo de ejecución |
| GNU tar 1.34 | DOCUMENTED | Auditoría histórica | history | Opciones, permisos y JailShell no probados |
| gzip | DOCUMENTED | Auditoría histórica | history | Versión actual y comportamiento no probados |
| `mariadb-dump` 11.4.13 | DOCUMENTED | Auditoría histórica | history | Privilegios de rutinas/eventos y DEFINER no probados |
| Cliente `mariadb` | UNVERIFIED | Requerido por inventario del núcleo | repo | Sin cliente no hay inventario de motores ni verificación de consistencia |
| `age` | UNVERIFIED | Requerido por el publicador y la recuperación | repo | No hay evidencia de binario; sin age no hay cifrado autenticado aprobado |
| OpenSSL | DOCUMENTED | Auditoría histórica | history | Ed25519 y `pkeyutl -rawin` no verificados |
| cURL/HTTPS | DOCUMENTED | Auditoría histórica; solo una prueba HEAD | history | No es el transporte principal del flujo local-first |
| SCP | UNSUPPORTED | Requiere SSH; SSH está ausente | provider | El dato histórico de SCP ejecutable ya no es una ruta actual |
| UAPI / WHM API | UNVERIFIED | Auditoría histórica indica UAPI fallido/restringido | history | No se usa; no hay evidencia de que esté habilitada ni de que cubra el flujo |
| FTPS explícito | UNVERIFIED | Requisito del transporte pull | none | No se ha probado AUTH TLS, PBSZ/PROT ni TLS en datos |
| TLS de control y datos | UNVERIFIED | Requisito de seguridad | none | Debe verificarse con CA, hostname y `prot_p`; no se acepta TLS opcional |
| `MLSD` | UNVERIFIED | Requerido por `sentinel_pull/worker.py` | repo | Sin `MLSD` el worker no enumera objetos |
| `REST` / reanudación | UNVERIFIED | Requerido por el worker | repo | La reanudación es una capacidad del servidor, no del cliente |
| Cuenta FTPS de solo lectura | UNVERIFIED | Requisito de seguridad | none | No se asume; una cuenta con escritura/borrado bloquea el piloto |
| Puertos pasivos FTPS | UNVERIFIED | Sin firewall avanzado configurable | provider | Debe probarse el rango real; no se abre nada en esta fase |
| Copias de cPanel | DOCUMENTED | Función del panel | history | Solo contingencia manual; no es cifrado, incremental ni integrado |
| Privilegios SQL mínimos | UNVERIFIED | Dependen de la cuenta y del servidor | none | Rutinas, eventos y `mysql.proc` pueden bloquear la exportación |
| Cuota, espacio e inodos | UNVERIFIED | No medidos en la cuenta actual | none | No se extrapola el uso histórico ni el tamaño de un fixture |
| CPU/RAM/tiempo de Cron | UNVERIFIED | No medidos | none | Los límites del hosting pueden invalidar una captura o un diagnóstico |
| `posix-fallocate` (sistema) | UNVERIFIED | Requerido por el publicador | repo | Sin reserva real no se puede garantizar el espacio temporal |
| `posix-fallocate` (PHP) | UNSUPPORTED | PHP no expone esa llamada | repo | La ruta PHP no puede replicar la reserva del publicador |
| `renameat2` / `RENAME_NOREPLACE` (sistema) | UNVERIFIED | Requerido por la publicación local | repo | No se asume semántica atómica del filesystem |
| `renameat2` / `RENAME_NOREPLACE` (PHP) | UNSUPPORTED | PHP `rename` no ofrece no-reemplazo | repo | La ruta PHP no puede replicar la publicación segura actual |
| SQLite local | CONFIRMED | Verificado en el entorno local | local | Solo aplica al receptor local; no al hosting |
| Producción | UNSUPPORTED | Sin custodia externa, RPO/RTO ni auditoría | none | Sigue NO-GO |

## 4. Dependencias por componente

### 4.1 Componentes remotos actuales

| Componente | Dependencias observadas | Estado en NEUBOX | Verificación | Observación |
|---|---|---|---|---|
| `agent/bin/backup-sentinel` | Bash, Python 3.12, `jq`, `tar`, `gzip`, `mariadb`, `mariadb-dump`, `sha256sum`, `flock`, `setsid`, `date`, `realpath`, `stat`, `mv`, `cmp`, `rm`, `mkdir`, `tr`, `cat`, `dirname` | UNSUPPORTED | repo | Python está ausente; además hay dependencias no confirmadas. No se adapta en esta fase |
| `agent/bin/sentinel-publish` | Bash, Python 3.12, `tar`, `gzip`, `mariadb`, `mariadb-dump`, `age`, `openssl`, `fcntl`, `posix-fallocate` | UNSUPPORTED | repo | Es el publicador del flujo pull; no puede ejecutarse sin Python y age |
| `agent/bin/sentinel-remote` | Bash, Python 3.12, `age`, `openssl`, `curl`, `dirname` | UNSUPPORTED | repo | Es un push HTTPS alternativo, no el flujo pull; tampoco ejecutable |
| `agent/bin/neubox-preflight` | Bash y utilidades del sistema | DOCUMENTED | history | No se ejecutó en NEUBOX; no sustituye el diagnóstico PHP/FTPS |
| `sentinel_pull/publisher.py` | Python, `tar`, `gzip`, `mariadb-dump`, `age`, `openssl`, `fcntl`, `posix-fallocate`, `renameat2` | UNSUPPORTED | repo | Su perfil remoto no existe en la cuenta actual |
| `sentinel_remote/crypto.py` | `age`, `openssl`, Python `tarfile` | UNVERIFIED | repo | age no está confirmado; OpenSSL histórico no acredita Ed25519 |
| `sentinel_remote/client.py` | Python, `curl`, HTTPS con CA | UNVERIFIED | repo | No es el transporte principal y no se probó contra NEUBOX |
| `sentinel_pull/worker.py` | Python 3.12, `cryptography`, `ftplib`, TLS, `fcntl`, SQLite local | UNVERIFIED | repo | Se ejecuta en el PC local, no en el hosting; requiere un paquete remoto que hoy no puede producirse |
| `sentinel_pull/repository.py` | Python, SQLite, `fsync`, `renameat2`, volumen local | CONFIRMED | local | Verificado en laboratorio local; no demuestra almacenamiento independiente |
| `infrastructure/lab/ftps_server.py` | `pyftpdlib`, `pyOpenSSL` | CONFIRMED | local | Servidor de laboratorio; no es NEUBOX |
| `scripts/neubox_ftps_check.py` | Python 3.12 stdlib, FTPS explícito | CONFIRMED | local | Prueba local loopback; no sustituye una prueba real autorizada |
| `agent/bin/neubox-diagnose.php` | PHP 8.2+ CLI, extensiones hash/openssl/PDO/zip/zlib | UNVERIFIED | repo | Script nuevo; lint local con PHP 8.5.1; no ejecutado en NEUBOX |

### 4.2 Dependencias del receptor local

El receptor local no se propone ejecutar en NEUBOX. Sus dependencias actuales
incluyen Python 3.12, `cryptography`, SQLite, `fcntl`, `fsync`, `renameat2`,
OpenSSL y, para recuperación, `age` y una identidad privada fuera de línea. El laboratorio
9.3 acreditó un PASS LOCAL_LAB, no una instalación de producción ni una segunda
ubicación física.

### 4.3 Dependencias ausentes del código

- **SSH/SCP/SFTP:** no hay importaciones ni llamadas de transporte SSH en el
  código del agente. `scp` solo aparece en documentación histórica y en las
  capacidades de cURL; no es una dependencia del flujo.
- **FTP claro:** el worker usa `ftplib.FTP_TLS` con `prot_p()` y `set_pasv(True)`;
  no se encontró `ftplib.FTP` sin TLS en el flujo de producción.
- **Git/Node:** no son dependencias de ejecución del agente; Git solo aparece en
  documentación y el frontend es local.
- **Docker/MariaDB de laboratorio:** son dependencias de pruebas, no del
  hosting.
- **UAPI:** no hay código que lo use; no se intenta eludir la restricción.

## 5. Lo que realmente se ha verificado

| Verificación | Resultado | Alcance |
|---|---|---|
| Python local | CONFIRMED | 3.12.3 en WSL; no es el Python del hosting |
| PHP local | CONFIRMED | 8.5.1 CLI en Windows; solo lint, no es PHP 8.2 de NEUBOX |
| pytest local 10.2 | CONFIRMED | 5 passed, 1 skipped; sin servicios externos |
| FTPS loopback 10.2 | CONFIRMED | TLS explícito, CA, `prot_p`, `MLSD`, descarga y SHA-256 |
| PHP diagnóstico en NEUBOX | NOT_EXECUTED | Requiere autorización y Cron |
| FTPS real en NEUBOX | NOT_EXECUTED | Requiere autorización, cuenta y CA |
| Captura real de archivos/BD | NOT_EXECUTED | Sin perfil remoto ni autorización |
| Restauración real | NOT_EXECUTED | Solo laboratorio local |

## 6. Decisión de dependencias para Fase 10.3

No se adopta una dependencia nueva ni se declara compatibilidad. El único camino
que puede avanzar sin eludir restricciones es:

1. ejecutar el diagnóstico PHP por Cron, con autorización;
2. ejecutar la utilidad FTPS contra un fixture sintético, con autorización;
3. comprobar por separado, si se autoriza, que la cuenta FTPS no puede escribir
   ni borrar;
4. decidir si existe una ruta de captura/exportación que no dependa de Python,
   de age ni de una criptografía improvisada.

Si cualquiera de esos gates falla, el flujo remoto sigue **NO-GO**. No se
sustituye age por una codificación casera, no se usa FTP claro, no se desactiva
TLS y no se implementa un segundo agente en esta fase.

## 7. Referencias

- [Integración NEUBOX](neubox-integration.md)
- [Perfil de ejecución](neubox-runtime-profile.md)
- [Compatibilidad histórica](neubox-compatibility.md)
- [Diagnóstico PHP](../../agent/bin/neubox-diagnose.php)
- [Utilidad FTPS local](../../scripts/neubox_ftps_check.py)
- [Manual de ejecución cPanel](../operations/neubox-cpanel-diagnostic-runbook.md)
- [Criterios de aceptación](../testing/phase-10.2-acceptance-criteria.md)
