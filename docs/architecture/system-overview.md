# Arquitectura general — Fase 1

## Componentes y fronteras

```text
seed (inicializador ficticio, termina)
    └── volumen source ── lectura solamente ──> agent (UID 1000)
source-db ── usuario backup ──────────────────> agent
                                               ├── volumen backups (privado)
                                               ├── volumen recovery (privado)
                                               └── usuario restore ──> restore-db
source-db -> volumen source-db     restore-db -> volumen restore-db
```

Proyecto exclusivo `backup-sentinel-lab`. Una red Docker interna, sin `ports`, host networking, modo privilegiado ni socket Docker montado. El agente no sirve HTTP; su imagen hereda EXPOSE 3306 de la base, sin proceso que escuche ni puerto publicado. El único contenedor propio con UID 0 es `seed`, de vida corta, para inicializar propiedad de los volúmenes; sus capacidades se limitan a CHOWN, DAC_OVERRIDE y FOWNER. Los servidores oficiales usan su entrypoint y bajan al usuario mysql. El agente usa filesystem raíz de solo lectura, tmpfs y ninguna capability.

La simulación de hosting es un volumen con HTML/PHP/CSS/JS, imágenes/binarios ficticios, privados, ocultos, permisos, vacíos, nombres especiales y symlink interno. No ejecuta PHP ni necesita exponer un servidor web. El usuario de respaldos SQL no administra el servidor; el de recuperación solo administra el esquema `demo` en la instancia independiente. Los secretos administrativos solo se montan en los servidores SQL, nunca en el agente.

## Decisiones

1. Bash coordina procesos y señales. Python stdlib valida datos, JSON, inventarios y archivos tar; evita interpretar configuración y evita extracción permisiva. jq opera sobre datos JSON y logs.
2. Se conserva un único esquema por respaldo, con el mismo nombre en una instancia distinta. Cambiar el nombre sin un parser SQL completo rompe vistas/rutinas calificadas; se rechaza explícitamente.
3. Formato local autocontenido y versionado. La publicación es un rename en el mismo filesystem. No hay catálogo ni dependencias de FastAPI/PostgreSQL.
4. Los respaldos y temporales están fuera de las raíces web por política de raíces disjuntas. Nunca se siguen enlaces durante tar. Las verificaciones posteriores rechazan paquetes inseguros.
5. Restaura en un directorio nuevo y una base vacía; no intenta rollback global ni borrado destructivo cuando falla. Informa y conserva parciales aislados.
6. El inventario SQL antes/después hace este perfil conservador: rechaza cambios visibles durante el trabajo. Se prueba con datos quietos; no se vende como snapshot de aplicación.

## Contratos para fases posteriores

- **Productor**: ejecución identificada por UUID, salida de artefactos privados y manifiesto schema 1; éxito solo después de verificación y publicación.
- **Almacenamiento**: un consumidor futuro acepta únicamente directorios publicados, verifica antes de transferir y añade su propio recibo de almacenamiento sin modificar el respaldo original. El motor no llama proveedores directamente.
- **Catálogo/worker**: ingestión del manifiesto y códigos de salida; adaptadores futuros ejecutarán la misma CLI sin duplicar lógica de verificación.
- **Restauración**: consume formato versionado, política local de autorización y credenciales independientes; no depende del catálogo para recuperarse.
- **Streaming/restic/S3**: requerirán nuevos adaptadores y probablemente nueva versión de formato. La Fase 1 materializa tar y SQL completos; no promete streaming, deduplicación o compatibilidad directa con repositorios Restic.

Se omiten carpetas vacías `backend/`, `frontend/`, `worker/`, `storage/` y pruebas por categoría: las categorías están en el plan y una suite única comparte fixtures reales. Esto reduce infraestructura decorativa y no implementa componentes posteriores.

## Extensión Fase 2

`sentinel_remote/` añade cifrado, firma y transporte cURL; `receiver/` recibe por FastAPI HTTPS; `storage/` implementa un repositorio de ciphertext con contrato propio. `sentinel_core/` comparte publicación durable. El esquema local 1 se encapsula sin eliminar su recuperabilidad offline. Dos identidades de agente y un rol de recuperación separado están definidos en Compose. No hay plataforma administrativa ni cloud.

La implementación y pruebas TLS locales se detallan en [receiver-design](receiver-design.md), [protocolo](transfer-protocol.md) y [storage-design](storage-design.md).

## Extensión Fase 2.1 — local-first

El flujo principal pasa a ser pull: productores cifran y firman; un FTPS de solo
lectura aloja los paquetes; el trabajador descarga y verifica; el repositorio
local publica sin reemplazo y la recuperación usa la identidad age privada en el
sitio local. No hay borrado remoto ni puerto entrante local. Detalle en
[arquitectura local-first](local-first-architecture.md) y
[ADR-0001](../decisions/adr-local-first.md).

Estado verificado antes de la pausa: regresión Fase 1 re-ejecutada con 39 PASS;
suite Fase 2 con Docker 47 PASS y 1 BLOCKED; suite local-first 32 PASS y 3
BLOCKED (casos Docker SQL); benchmark SQL 10/100/500 MiB PASS y 1 GiB pendiente.
El laboratorio está detenido por apagados completos del equipo y existe
`.lab/phase21/RESOURCE-HOLD`; ver [modo ligero](../operations/light-mode.md) y
[registro del incidente](../testing/phase-2.1-resource-incident.md).
