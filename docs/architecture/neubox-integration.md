# Integración NEUBOX — Fase 10.1

- Fecha: 2026-12-11
- Base Git: `b9460cc` (`feat: complete database and integral disaster recovery engines`)
- Estado: **diseño y preparación local; integración real NO-GO / NOT_CONFIRMED**
- Restricción: `RESOURCE-HOLD` activo; sin conexión a NEUBOX, sin respaldos,
  restauraciones o transferencias reales.

## 1. Objetivo y límites

Preparar la integración mínima entre el agente existente, el almacenamiento del
hosting compartido y la recuperación local-first, sin desplegar ni contactar el
proveedor en esta fase. La compatibilidad con NEUBOX no se deduce de la
documentación histórica ni de las pruebas locales.

No forman parte de esta fase: crear una cuenta o servicio, instalar paquetes,
usar `sudo`, modificar Cron, abrir puertos, configurar FTPS remoto, ejecutar
respaldos con datos de la empresa, descargar información de Sede Demo, crear
claves de producción, publicar la API o declarar un RPO/RTO empresarial.

## 2. Evidencia disponible y confianza

La auditoría histórica aportada por el usuario, recogida en
[neubox-compatibility.md](neubox-compatibility.md) y
[neubox-runtime-profile.md](neubox-runtime-profile.md), indica:

- Cron disponible y JailShell;
- GNU tar 1.34, gzip y `mariadb-dump` 11.4.13;
- PHP CLI 8.2.36 con funciones de procesos restringidas;
- cURL con una prueba HTTPS saliente y OpenSSL;
- UAPI no utilizable para el flujo y SCP real sin probar.

Los documentos históricos etiquetan esas capacidades como datos de auditoría del
proveedor, no como compatibilidad funcional de esta versión. Python 3.12, `jq`,
`flock`, `setsid`, `age`, los módulos POSIX, los privilegios SQL, la cuota, la
escritura privada, `posix-fallocate`, la semántica de publicación y el FTPS
explícito permanecen **UNKNOWN** o **BLOCKED**.

No se encontró en el repositorio ni en `.lab` una ejecución del preflight en
NEUBOX. Las únicas preflight locales son de las fases 9.2 y 9.3. Por tanto:

- **No hay evidencia actual de compatibilidad NEUBOX.**
- La auditoría histórica solo es una lista de hipótesis a verificar.
- Ningún resultado de laboratorio se extrapola al hosting.

Las referencias históricas de Sede Demo (dominio, cuenta, rutas y tamaños) no
están reproducidas en la documentación versionada y no se incorporan aquí. No
deben considerarse vigentes ni usarse para dimensionar cuota, ventana o RPO.
Deben medirse de nuevo en una fase autorizada.

## 3. Arquitectura objetivo

```text
Cuenta compartida (NEUBOX/cPanel)
  captura autorizada de archivos + MariaDB
        |
        +--> paquete schema 1 en claro, temporal y privado
        +--> cifrado age con destinatario público
        +--> firma Ed25519 del descriptor y de la publicación
        +--> ready/<object_id>/ con cinco archivos
        |
  FTPS explícito, solo lectura, TLS en control y datos
        |
  PC local (download-worker)
        +--> descarga reanudable y validación de firmas/hash
        +--> repositorio local cifrado con publicación atómica
        +--> recuperación con identidad age privada y confianza fijada
        +--> archivos en destino nuevo + MariaDB aislada
```

El hosting no descifra, no restaura, no conserva la identidad age privada y no
decide cuándo se recupera. El equipo local no abre puertos entrantes ni confía
en el proveedor para validar la autenticidad.

## 4. Componentes reutilizados

| Componente | Uso previsto | Límite actual |
|---|---|---|
| `agent/bin/neubox-preflight` | Inventario pasivo de herramientas y versiones | No prueba escritura, SQL, FTPS, cuota ni syscalls; no se ejecutó en NEUBOX |
| `agent/bin/sentinel-publish` + `sentinel_pull/publisher.py` | Captura, cifrado age, firma y publicación `ready/` | Requiere un perfil de dependencias aún no confirmado |
| `agent/bin/sentinel-remote` | Alternativa push HTTPS y recuperación offline | No es el flujo local-first principal ni está desplegado en NEUBOX |
| `sentinel_pull/worker.py` | Descarga FTPS, reanudación, verificación y commit local | Solo probado con FTPS de laboratorio |
| `sentinel_pull/repository.py` | Journal, cuotas, identidad de volumen y staging | No sustituye almacenamiento físico independiente |
| `sentinel_pull/publisher.py` | Reserva, límites, manifiesto y paquete cifrado | No se ha ejecutado bajo JailShell ni con MariaDB real del proveedor |
| `sentinel_remote/crypto.py` | age, Ed25519 y recuperación sin origen | No custodia claves ni implementa HSM/KMS |
| `agent/bin/backup-sentinel` | Captura/verificación/restauración del formato schema 1 | Exige Python, jq, flock, setsid y cliente MariaDB; perfil remoto no confirmado |
| Recuperación 9.1–9.3 | Archivos, MariaDB y Recovery Set verificable | PASS LOCAL_LAB; no es recuperación empresarial |

No se crea un segundo agente ni un formato criptográfico alternativo. Si el
perfil no cumple, el flujo se bloquea; no se usa plaintext, `openssl enc` sin
autenticación ni un cifrado improvisado como atajo.

## 5. Perfil mínimo de ejecución

El camino preferido es `sentinel-publish capture`, porque produce directamente
el paquete cifrado y firmado que el trabajador local puede descargar. Para
ejecutarlo en el hosting se necesitan, como mínimo:

- Bash, Python 3.12 con stdlib POSIX, tar, gzip y `mariadb-dump`;
- cliente `mariadb` para el inventario y el preflight SQL;
- age oficial, OpenSSL con Ed25519/`pkeyutl -rawin`, y `fcntl`/`posix-fallocate`;
- una raíz temporal privada con espacio reservable y cuota suficiente;
- acceso SQL de solo lectura a la base autorizada;
- un mecanismo de publicación/rename compatible con el filesystem;
- Cron o un disparador manual autorizado, sin secretos en la línea de comandos.

`backup-sentinel` exige además `jq`, `flock`, `setsid` y un cliente MariaDB; es
el perfil más amplio y hoy no es desplegable sin confirmar todas esas
dependencias.

`neubox-preflight shared-hosting-v1` comprueba parte de este perfil, pero no
acredita el flujo completo. `transfer-only-v1` solo sirve para un paquete ya
producido y no convierte una captura incompatible en compatible.

## 6. Configuración remota necesaria

Antes de un piloto deben existir, fuera de Git y con permisos privados:

- una configuración de captura con raíz de origen, directorios autorizados,
  exclusiones justificadas, base lógica y ruta de opciones SQL;
- una política con raíces disjuntas, hosts SQL de origen/recuperación distintos
  y límites de operación;
- un destinatario age público y su `encryption_key_id`;
- una clave privada Ed25519 del agente, su clave pública, un `signing_key_id` y
  el pin local de la clave pública;
- una cuenta FTPS de solo lectura, su CA/trust y un directorio remoto privado;
- límites de tamaño, tiempo, pendientes y temporales alineados con la cuota.

No existe todavía una plantilla NEUBOX específica de `sentinel-publish`; crearla
y validarla es un gate posterior. No se copian credenciales, claves ni rutas de
producción en este repositorio.

## 7. Flujo propuesto

1. Un operador autorizado ejecuta el inventario pasivo y registra el resultado
   sanitizado.
2. Solo si el perfil completo pasa, se prepara una captura manual con una ventana
   autorizada.
3. El publicador crea un staging privado, ejecuta inventario antes/después,
   captura archivos y MariaDB, cifra con age y firma los metadatos.
4. El objeto se promueve a `ready/<object_id>/` sin reemplazar objetos
   existentes. Un fallo deja el staging fuera de `ready/`.
5. El trabajador local lista el objeto, descarga metadatos y ciphertext, verifica
   firma, hash y ventana temporal, y publica en el repositorio local con
   `RENAME_NOREPLACE`.
6. La recuperación local valida el paquete, descifra con la identidad privada,
   extrae archivos a un destino nuevo e importa MariaDB en una instancia aislada.
7. Se conserva evidencia sanitizada y no se borra el objeto remoto ni el origen.

## 8. Seguridad y separación de claves

- La identidad age privada **nunca** reside en el hosting ni en el repositorio
  local activo; se custodia offline y se usa solo en recuperación.
- La clave privada Ed25519 del agente puede residir en el hosting para firmar,
  pero su pública se fija en el equipo local. Una clave filtrada puede firmar
  paquetes falsos dentro de su scope; debe rotarse.
- FTPS exige TLS en control y datos, CA verificada, hostname correcto y cuenta
  con el mínimo privilegio. No se acepta `ftp://`, `-k`, certificado ignorado ni
  canal de datos claro.
- La cuenta de lectura no debe poder publicar, renombrar ni borrar objetos. Si
  cPanel no permite imponer esa separación, el piloto se bloquea.
- No se registran contraseñas, claves, tokens, contenido SQL ni rutas
  empresariales en logs, documentos o Git.
- La rotación mantiene IDs y claves públicas históricas; perder todas las
  identidades age hace irrecuperables los datos cifrados.

## 9. Consistencia y capacidad

La captura actual usa inventario SQL antes/después y falla si cambian los datos
visibles, pero no congela DDL, archivos web ni escrituras concurrentes. No existe
una transacción única entre filesystem y MariaDB. Cualquier afirmación de
consistencia fuerte requiere ventana de mantenimiento, coordinación de la
aplicación y evidencia específica.

La captura materializa archivos completos y temporales; no es streaming. El
histórico de utilización del hosting no autoriza a asumir espacio. Antes de un
piloto se deben medir cuota, inodos, espacio libre, tamaño de origen, tamaño de
temporales y capacidad de la copia local. La copia local en el mismo equipo no
es una segunda ubicación física.

## 10. Adaptaciones pendientes y decisiones

| Necesidad | Estado | Decisión |
|---|---|---|
| Perfil completo en JailShell | UNKNOWN | Ejecutar diagnóstico autorizado; no instalar dependencias |
| Configuración NEUBOX de captura | NOT_IMPLEMENTED | Diseñar plantilla privada y revisarla antes de usarla |
| FTPS explícito y cuenta read-only | UNKNOWN | Validar en un gate separado; bloquear si no hay TLS/aislamiento |
| Publicación/rename en el filesystem | UNKNOWN | Probar en laboratorio autorizado; no usar `mv` inseguro |
| Reserva y cuota reales | UNKNOWN | Medir; no extrapolar del laboratorio |
| SQL `mysql.proc`/rutinas | UNKNOWN | Probar con cuenta mínima; bloquear si no hay rutinas |
| Programación | BLOCKED | Cron solo tras autorización separada; sin scheduler persistente |
| Retención/borrado remoto | NOT_IMPLEMENTED | No implementar en este piloto |
| Alertas y autoarranque | NOT_IMPLEMENTED | Fuera del piloto mínimo |
| Custodia física independiente | NOT_IMPLEMENTED | Bloqueo para producción |

## 11. Criterio de salida

La integración solo puede pasar a un piloto cuando el diagnóstico actual, un
paquete de prueba y una recuperación local hayan sido verificados por el
operador. Hasta entonces el veredicto es **NEUBOX compatibility NOT_CONFIRMED**,
**minimum FTPS NOT_EVALUATED**, **Sede Demo pilot NO-GO** y **production
NO-GO**. Ver el [checklist operativo](../operations/neubox-compatibility-checklist.md),
el [runbook del piloto](../operations/pilot-cpanel-runbook.md) y el
[informe de readiness](../releases/phase-10.1-readiness.md).
