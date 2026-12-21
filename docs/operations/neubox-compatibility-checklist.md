# Checklist de compatibilidad NEUBOX — Fase 10.1

- Estado: **preparado para una ejecución futura autorizada; NOT_EXECUTED**
- Ámbito: diagnóstico pasivo y observación manual; sin respaldo, exportación,
  transferencia, instalación ni cambio de configuración.
- Base histórica: [integración NEUBOX](../architecture/neubox-integration.md),
  [perfil de ejecución](../architecture/neubox-runtime-profile.md) y
  [preflight existente](neubox-preflight.md).

## 1. Reglas de seguridad

No ejecutar este checklist sin autorización expresa del titular de la cuenta.
Mientras no exista esa autorización:

1. No iniciar sesión en NEUBOX ni en cPanel.
2. No ejecutar respaldos, `mysqldump`, `mariadb-dump`, TAR, `du`, `find` recursivo
   ni lecturas de contenido de sitios.
3. No descargar, subir, mover, renombrar ni borrar archivos.
4. No crear cuentas FTP, tareas Cron, bases, usuarios SQL ni tokens.
5. No leer `.env`, `wp-config.php`, `.my.cnf`, `.curlrc`, logs de aplicación,
   correo ni ficheros de clientes.
6. No usar `sudo`, `root`, UAPI/WHM API, PHP para eludir JailShell, `curl -k` ni
   un canal FTPS sin TLS en datos.
7. No pegar credenciales, claves, cookies, URLs con token ni datos de clientes en
   el chat, tickets, documentos o Git.
8. Registrar solo hechos observados. Una herramienta presente no demuestra que
   el flujo completo funcione.

El operador debe confirmar por escrito qué cuenta, ruta y ventana están
autorizadas. Los identificadores reales se mantienen fuera de los documentos
versionados.

## 2. Qué se necesita antes de empezar

- Acceso confirmado a cPanel o terminal/SSH del hosting, sin elevación.
- Autorización para ejecutar únicamente comandos de lectura.
- Una cuenta de lectura de base de datos con privilegios mínimos, solo si el
  diagnóstico SQL se autoriza por separado.
- Ventana y límite de duración; no ejecutar junto a tareas pesadas.
- Espacio local para guardar una salida de texto sanitizada.
- Copia del preflight en una ruta privada solo si subir ese archivo está
  autorizado; si no, usar el bloque manual de la sección 4.
- Ninguna clave privada age, clave de firma de producción ni credencial de
  cPanel en el equipo de diagnóstico.

## 3. Observación manual en cPanel

Registrar sin copiar datos de negocio:

| Comprobación | Dónde se observa | Dato a registrar | Estado inicial |
|---|---|---|---|
| Terminal/SSH | cPanel, herramientas de desarrollo | Disponible o no | UNKNOWN |
| Cron | cPanel, tareas Cron | Disponible; no crear ninguna | CONFIRMED HISTORICAL / UNKNOWN |
| Cuota y uso | cPanel, uso de disco | Cuota, usado, libre; inodos si existe | UNKNOWN |
| Espacio temporal | cPanel, uso de disco | Libre y posibilidad de directorio privado | UNKNOWN |
| PHP CLI | cPanel, versión de PHP | Versión; no se usa para la captura | CONFIRMED HISTORICAL / UNKNOWN |
| MariaDB | cPanel, bases de datos | Motor, versión, tamaño lógico y privilegios | UNKNOWN |
| FTPS | cPanel, cuentas FTP | Host, puerto, TLS, jail y permisos | UNKNOWN |
| SSH | cPanel, acceso SSH | Habilitado o no | UNKNOWN |
| SSL/TLS | cPanel, SSL/TLS | Certificado válido para el host FTPS | UNKNOWN |
| Copias de seguridad del proveedor | cPanel | Solo informativo; no confundir con este flujo | UNKNOWN |

No abrir phpMyAdmin para "comprobar" datos. Si se necesita el inventario SQL,
se hace con la cuenta mínima y en una prueba separada autorizada.

La referencia histórica de una cuenta concreta, su dominio, sus rutas y sus
tamaños no se reproduce en este documento. Los datos aportados por el usuario no
están confirmados por la documentación del repositorio y deben medirse de nuevo.
No usar el tamaño histórico para decidir que hay espacio suficiente.

## 4. Inventario pasivo reutilizable

### 4.1 Preflight existente

Si el repositorio o una copia autorizada del preflight está presente en una ruta
privada, ejecutar solo:

```bash
bash /ruta/privada/backup-sentinel/agent/bin/neubox-preflight inventory
```

No ejecutar todavía `shared-hosting-v1` ni `transfer-only-v1` como si fueran una
prueba real. `inventory` enumera herramientas y versiones, no lee sitios, no
consulta bases, no usa red y no escribe archivos. El perfil
`shared-hosting-v1` devuelve 11 si falta algo; un 0 solo acredita comprobaciones
pasivas, no compatibilidad.

### 4.2 Bloque manual equivalente

Si no se puede subir el preflight, pegar el siguiente bloque en la terminal
autorizada. No crea archivos, no usa red, no lee configuraciones de usuario y no
consulta SQL. Requiere revisar y sanear la salida antes de compartirla.

```bash
#!/usr/bin/env bash
set -u
export LC_ALL=C
printf '%s\n' 'schema=neubox-readiness-1'
printf 'uid=%s\n' "$(id -u 2>/dev/null || printf unavailable)"
printf 'gid=%s\n' "$(id -g 2>/dev/null || printf unavailable)"
printf 'shell=%s\n' "${SHELL:-unavailable}"
printf 'bash=%s\n' "${BASH_VERSION:-unavailable}"
printf 'uname=%s\n' "$(uname -srm 2>/dev/null || printf unavailable)"
printf 'pwd=%s\n' "$PWD"
printf 'node_scope=%s\n' "$(hostname 2>/dev/null || printf unavailable)"
printf 'ulimit_nofile=%s\n' "$(ulimit -n 2>/dev/null || printf unavailable)"
printf 'ulimit_nproc=%s\n' "$(ulimit -u 2>/dev/null || printf unavailable)"
printf 'arg_max=%s\n' "$(getconf ARG_MAX 2>/dev/null || printf unavailable)"
printf 'open_max=%s\n' "$(getconf OPEN_MAX 2>/dev/null || printf unavailable)"
printf 'disk_blocks=%s\n' "$(df -Pk . 2>/dev/null | tail -n 1 || printf unavailable)"
printf 'disk_inodes=%s\n' "$(df -Pi . 2>/dev/null | tail -n 1 || printf unavailable)"

for tool in bash python3 jq flock setsid sha256sum stat realpath tar gzip \
  mariadb mariadb-dump age age-keygen openssl curl crontab scp ssh uapi; do
  if command -v "$tool" >/dev/null 2>&1; then
    case "$tool" in
      openssl) version=$(openssl version 2>/dev/null || true) ;;
      mariadb|mariadb-dump) version=$("$tool" --no-defaults --version 2>/dev/null || true) ;;
      curl) version=$(curl --disable --version 2>/dev/null || true) ;;
      *) version=$("$tool" --version 2>/dev/null || true) ;;
    esac
    version=${version%%$'\n'*}
    printf 'tool.%s=present\n' "$tool"
    printf 'version.%s=%s\n' "$tool" "${version:-unavailable}"
  else
    printf 'tool.%s=absent\n' "$tool"
  fi
done

if command -v python3 >/dev/null 2>&1; then
  python3 -I -S -c 'import ctypes, fcntl, gzip, hashlib, hmac, json, pathlib, resource, tarfile; print("python_stdlib=true")' 2>/dev/null || printf '%s\n' 'python_stdlib=false'
  python3 -I -S -c 'import os; print("python_posix_fallocate=" + str(hasattr(os, "posix_fallocate")))' 2>/dev/null || printf '%s\n' 'python_posix_fallocate=false'
  python3 -I -S -c 'import os; print("python_no_follow=" + str(hasattr(os, "O_NOFOLLOW")))' 2>/dev/null || printf '%s\n' 'python_no_follow=false'
fi

if command -v openssl >/dev/null 2>&1; then
  algorithms=$(openssl list -public-key-algorithms 2>/dev/null || true)
  case "$algorithms" in
    *ED25519*) printf '%s\n' 'openssl_ed25519=true' ;;
    *) printf '%s\n' 'openssl_ed25519=false' ;;
  esac
  ciphers=$(openssl list -cipher-algorithms 2>/dev/null || true)
  case "$ciphers" in
    *CHACHA20*|*chacha20*) printf '%s\n' 'openssl_chacha20=true' ;;
    *) printf '%s\n' 'openssl_chacha20=unknown' ;;
  esac
fi

if command -v curl >/dev/null 2>&1; then
  features=$(curl --disable --version 2>/dev/null || true)
  case "$features" in
    *SSL*) printf '%s\n' 'curl_ssl=true' ;;
    *) printf '%s\n' 'curl_ssl=false' ;;
  esac
  case "$features" in
    *https*) printf '%s\n' 'curl_https=true' ;;
    *) printf '%s\n' 'curl_https=false' ;;
  esac
fi

printf '%s\n' 'data_accessed=false'
printf '%s\n' 'network_used=false'
printf '%s\n' 'writes_performed=false'
printf '%s\n' 'cron_read=false'
printf '%s\n' 'note=versions_and_presence_only; no_compatibility_conclusion'
```

No usar `--no-defaults` con un CNF real en este bloque: aquí solo se consulta la
versión del binario. No ejecutar `mariadb` sin opciones, porque leería
`.my.cnf`. No ejecutar `crontab -l` en esta fase: muestra trabajos y metadatos
del negocio. La columna `crontab` del inventario es solo presencia del binario.

## 5. Matriz que se debe rellenar

Copiar el resultado sanitizado en una tabla local. No pegar secretos.

| Capacidad | Método | Estado a asignar | Evidencia mínima |
|---|---|---|---|
| Bash | `version.bash` | CONFIRMED CURRENT / UNKNOWN | versión y ejecución del bloque |
| Cron | cPanel y `tool.crontab` | CONFIRMED CURRENT / UNKNOWN | captura de la pantalla, sin datos |
| Python 3.12 | `version.python3` | CONFIRMED CURRENT / UNKNOWN | versión y `python_stdlib` |
| Módulos POSIX | `python_stdlib`, `python_posix_fallocate` | CONFIRMED CURRENT / UNKNOWN | booleanos |
| tar/gzip | versiones | CONFIRMED CURRENT / UNKNOWN | versión |
| `mariadb-dump` | versión | CONFIRMED CURRENT / UNKNOWN | versión; no ejecutar dump |
| Cliente MariaDB | versión | CONFIRMED CURRENT / UNKNOWN | versión; no conectar |
| Privilegios SQL | prueba separada | UNKNOWN / BLOCKED | solo si se autoriza |
| age | versión | CONFIRMED CURRENT / UNKNOWN | versión y `min` |
| OpenSSL/Ed25519 | versión y algoritmo | CONFIRMED CURRENT / UNKNOWN | `openssl_ed25519` |
| cURL/TLS | features | CONFIRMED CURRENT / UNKNOWN | `curl_ssl`, `curl_https`; sin red |
| FTPS explícito | prueba autorizada | UNKNOWN / BLOCKED | TLS control+datos, PASV, jail |
| Cuenta FTPS read-only | cPanel + prueba | UNKNOWN / BLOCKED | no puede escribir/borrar |
| `posix-fallocate` | Python y prueba de escritura | UNKNOWN / BLOCKED | no reservar en esta fase |
| `renameat2`/fsync | prueba de laboratorio | UNKNOWN | no asumir por el proveedor |
| Cuota/espacio/inodos | cPanel y `df` | CONFIRMED CURRENT / UNKNOWN | valores medidos |
| Límites de proceso | `ulimit`, `getconf` | CONFIRMED CURRENT / UNKNOWN | valores |
| CPU/RAM/duración | cPanel, no benchmark | UNKNOWN | no extrapolar |
| `mysql.proc`/rutinas | SQL autorizado | UNKNOWN / BLOCKED | error o concesión visible |
| SSH/UAPI/SCP | UI y presencia | UNKNOWN / RESTRICTED | no usar para eludir |
| Retención remota | inspección conceptual | NOT_IMPLEMENTED | no hay borrado |

Estados permitidos: `CONFIRMED HISTORICAL`, `CONFIRMED CURRENT`, `UNKNOWN`,
`INCOMPATIBLE`, `BLOCKED`. No usar "compatible" para un resultado parcial.

## 6. Criterios de bloqueo inmediato

Detener el diagnóstico y no intentar adaptaciones no autorizadas si:

- no hay terminal y no se puede obtener la información por cPanel;
- se requiere `sudo`, root, UAPI, WHM o una instalación;
- falta Python 3.12, `age`, `openssl` con Ed25519 o `mariadb-dump`;
- la cuenta no puede reservar espacio o está por encima del umbral seguro;
- el filesystem no permite un directorio privado y una publicación segura;
- el FTPS no ofrece TLS en control y datos, o la cuenta no es de solo lectura;
- SQL exige privilegios de administración o no permite leer las rutinas
  necesarias;
- el proveedor limita el tiempo de ejecución por debajo de la ventana estimada;
- aparece cualquier dato de clientes, credencial, clave o token en la salida;
- el operador no puede garantizar una ventana sin DDL ni tareas pesadas.

Un bloqueo se documenta; no se sortea con PHP, `curl -k`, gzip sin cifrado ni
copias locales del sitio.

## 7. Sanitización antes de compartir

Sustituir por marcadores:

- nombre de cuenta, dominio, subdominio, host e IP del servidor;
- rutas de `home`, `public_html`, aplicación y bases;
- nombres de bases, tablas, usuarios SQL, tareas Cron y ficheros;
- cualquier email, nombre de cliente o dato de negocio;
- identificadores de certificados, credenciales y tokens.

Conservar solo: versiones, booleanos, límites, estados, mensajes de error
generales y cifras de capacidad redondeadas si no identifican al cliente.
Revisar dos veces el texto antes de adjuntarlo a un ticket.

## 8. Resultado esperado de esta fase

El entregable es una tabla sanitizada y un veredicto explícito. En Fase 10.1 el
resultado previsto es **NOT_EXECUTED**: no se contactó el hosting y no se
declara compatibilidad. La ejecución real requiere autorización separada y
queda fuera del alcance de este documento.
