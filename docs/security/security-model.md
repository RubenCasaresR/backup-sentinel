# Modelo de seguridad — Fase 1

## Activos y confianza

Datos y secretos son exclusivamente ficticios. La cuenta Unix del agente, su código, la política local, la configuración administrativa y las instancias Docker del proyecto son confiables. La política es una autorización administrativa, no un mecanismo para restringir a quien ya controle ese mismo UID. Configuración JSON se trata como datos y se valida, nunca como shell.

El agente no usa root, no tiene capabilities ni acceso al socket Docker. Lee el origen mediante mount RO. Tiene escritura únicamente sobre volúmenes privados de respaldos/recuperación y tmpfs. Los secretos administrativos root solo están montados en servidores SQL; el agente recibe archivos de opciones de los usuarios dedicados. Su filesystem raíz y configuración montada son RO.

## Controles

- Umask 077. Directorios operativos 0700 y propietario del agente; opciones/política regulares, propietario correcto, 0600. Sin contraseñas en argumentos, logs o manifiestos.
- Lista cerrada de claves y opciones SQL; `init-command`, includes de opciones y otros parámetros no autorizados se rechazan. `--defaults-file` primero y protocolo TCP/endpoints contrastados con política.
- Entradas con identificadores restringidos; rutas relativas, canónicas y autorizadas. Comandos con arrays y quoting, sin eval/source. El shell del pipeline recibe rutas como parámetros posicionales, no interpoladas en código.
- Raíces de backup/restauración disjuntas del origen. Protección contra enlaces de salida y validación estricta del tar, incluida resolución componente a componente de symlinks.
- Lock persistente y UUID; no sobrescribe. Staging y fallos segregados. Logs JSON con eventos estables; stderr detallado de SQL/tar se suprime para evitar fuga de contenido.
- Verificación de hashes, tamaños, gzip y manifiesto antes de importar; extracción manual sin seguir enlaces.
- SQL restaurado con binary-mode, LOCAL INFILE desactivado, usuario limitado al esquema aislado y scheduler global OFF. El agente comprueba que no existan tablas, vistas, rutinas ni eventos antes de importar.
- Sin puertos publicados, host mounts ajenos al proyecto, modo privilegiado, socket Docker ni credenciales reales. Red interna. No se modifican Docker/Git globales.

## Privilegios SQL reales del laboratorio

Respaldo: `SELECT`, `SHOW VIEW`, `TRIGGER`, `EVENT` en `demo.*` y `SELECT` en `mysql.proc` para definiciones de rutinas en MariaDB. Sin INSERT/UPDATE/DELETE, FILE, SUPER, SET USER, LOCK TABLES ni privilegios de administración. El acceso a `mysql.proc` es lectura de metadatos de todas las rutinas; no se garantiza que NEUBOX pueda concederlo. No se deben reemplazar estas limitaciones por un usuario root.

Restauración: privilegios sobre `demo.*` únicamente en `restore-db`, necesarios para crear tablas/vistas/rutinas/triggers/eventos e importar datos. Sin privilegios globales, FILE ni SET USER. DDL DEFINER se normaliza a CURRENT_USER para no ampliar privilegios. Se conservan SQL SECURITY/definiciones; no se conservan identidades originales de definers.

Credenciales ficticias administrativas existen para inicializar/resetear fixtures. Solo el operador de pruebas utiliza el secreto de root mediante archivo privado montado en cada servidor. La CLI del agente no lo utiliza. Las contraseñas visibles en los SQL de inicialización son ficticias, no se deben reutilizar fuera del laboratorio.

## Riesgos y exclusiones explícitas

1. **SHA-256 no autentica.** No hay firma/HMAC, cifrado, autenticación del canal, almacenamiento externo, inmutabilidad ni copias geográficas. Datos reales prohibidos hasta resolverlos.
2. No hay aislamiento frente a código malicioso bajo el mismo UID ni contra un administrador Docker comprometido. La política de hosts depende del operador/DNS de confianza; comparar nombres distintos no prueba independencia física fuera del laboratorio.
3. Los paquetes se validan para rutas y enlaces, pero no hay límites fuertes de recursos contra bombas de compresión, archivos gigantes o manifiestos enormes. Solo se admiten respaldos locales confiables del laboratorio.
4. El SQL seguirá siendo código de base de datos: solo importar en la instancia dedicada, con cuenta restringida. Las definiciones de rutinas/eventos pueden contener acciones con efectos; los eventos no se activan automáticamente y la suite solo invoca rutinas ficticias conocidas.
5. Atomicidad de publicación no implica durabilidad ante pérdida eléctrica. Sin protocolo fsync ni recuperación automática de trabajos huérfanos.
6. No existe snapshot coherente simultáneo web/BD, ni garantía de inventario frente a cambios concurrentes que se reviertan entre consultas. DDL concurrente no admitido.
7. Los backups incluyen .env ficticios para probar inclusión de ocultos: en escenarios reales contendrían secretos y deben cifrarse. Los manifests también pueden revelar nombres de tablas.

La suite cubre las amenazas de Fase 1 reproducibles: traversal, escapes directos e indirectos, hardlinks inseguros, corrupción, credenciales inválidas, configuración con inyección inerte, secretos en logs, interrupción y ejecución concurrente. No equivale a pentest ni certificación de producción.

## Extensión Fase 2, sin aceptación empresarial

La capa remota añade age, firma Ed25519 independiente, HMAC/TLS y separación de material de recuperación. El código de inicialización reduce rutinas a SHOW CREATE ROUTINE en `demo.*`, sin concesiones globales; la migración real y regresión siguen bloqueadas por Docker. Se añadieron fsync/no-replace y presupuestos de expansión, sin garantías físicas no probadas. El modelo actual está en [criptografía](cryptography-model.md), [claves](key-management.md) y [amenazas](threat-model.md). Las limitaciones anteriores describen la línea base de Fase 1; no significan que el envío de Fase 2 carezca de cifrado/firma.
