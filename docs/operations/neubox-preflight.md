# Diagnóstico pasivo para futura autorización NEUBOX

## Rol en la arquitectura local-first

NEUBOX sigue siendo el hosting de los sitios y sistemas respaldados. En la
arquitectura local-first, el productor publica paquetes cifrados en el
almacenamiento del hosting y el PC local los descarga por FTPS de solo lectura;
el hosting no ejecuta lógica de Backup Sentinel. El servidor FTPS del proyecto
es una simulación de laboratorio: **no se ha probado interoperabilidad real con
NEUBOX, ni se han usado credenciales reales**.

Este preflight sigue siendo pasivo y no se ejecutó en el proveedor. Sus
comprobaciones de herramientas no sustituyen las pruebas específicas de FTPS
(TLS en control y datos, modo pasivo, puertos, cuota, cuenta de solo lectura,
retención y hora). Esas pruebas requieren una autorización separada y no están
implementadas en este script.

**No se ejecutó este procedimiento en el proveedor.** El script está preparado para Cron, pero la autorización de una prueba real es una actividad posterior.

```bash
bash /ruta/backup-sentinel/agent/bin/neubox-preflight inventory
bash /ruta/backup-sentinel/agent/bin/neubox-preflight shared-hosting-v1
bash /ruta/backup-sentinel/agent/bin/neubox-preflight transfer-only-v1
```

Inventario devuelve JSON incluso si faltan herramientas. Los perfiles devuelven 11 si faltan requisitos/versiones; 0 solo acredita esas comprobaciones pasivas, no habilita un piloto ni prueba captura/transferencia. No se requiere PHP, Python o jq para generar el inventario Bash. Si Bash tampoco está disponible, el script no puede ejecutarse.

El diagnóstico usa command -v, --version, listas de algoritmos OpenSSL y features de cURL. MariaDB se invoca con `--no-defaults`, cURL con `--disable`; así no lee .my.cnf/.curlrc ni credenciales implícitas. Python, si existe, usa `-I -S` y solo importa stdlib. No abre .env, configuraciones del agente, bases ni directorios del sitio. No exporta SQL, crea temporales, consulta cuota ni realiza conexiones de red.

Ejemplo **ilustrativo, no instalado** de tarea Cron, con salida a directorio privado previamente autorizado:

```cron
PATH=/usr/local/bin:/usr/bin:/bin
0 3 * * 0 /bin/bash /ruta/agente/agent/bin/neubox-preflight inventory >> /ruta/privada/preflight.log 2>&1
```

El operador crea el log/directorio privado con umask 077 y modo 0700/0600. El script no crea ni redirige archivos por sí mismo. No usar `backup-sentinel doctor` como sustituto de este diagnóstico: doctor valida configuración/credenciales y se conecta a la base; requiere una autorización diferente.

Interpretar resultados contra [el inventario de requisitos](../architecture/neubox-runtime-profile.md). Una herramienta ausente no autoriza sudo, instalación no permitida, elusión de JailShell ni fallback sin cifrado. Si las dependencias son incompatibles, documentar el bloqueo y acordar un perfil soportado en otra fase. La presencia de algoritmos no demuestra compatibilidad del flujo ni concede privilegios SQL.
