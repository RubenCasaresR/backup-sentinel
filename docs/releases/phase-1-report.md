# Entrega — Backup Sentinel Fase 1, versión 0.1.0

## Resumen ejecutivo y veredicto

**GO para continuar la siguiente fase de desarrollo local. No autoriza piloto ni producción.** El motor respalda y restaura archivos y una base MariaDB real del laboratorio aislado. Suite final ejecutada: **39 PASS, 0 FAIL, 0 BLOCKED**. Se incluyen los 31 escenarios obligatorios, análisis ShellCheck y bash -n, más seis casos adicionales. Las limitaciones de seguridad y compatibilidad pendientes se detallan abajo; no hay defectos críticos conocidos dentro del alcance de datos ficticios y entorno local confiable probado.

La evidencia exacta, hashes, tamaños, tiempos, matriz completa y versiones se encuentra en [phase-1-test-report.md](../testing/phase-1-test-report.md) y [phase-1-evidence.json](../testing/phase-1-evidence.json). Los resultados corresponden a ejecuciones reales, después de corregir los defectos de las primeras rondas.

## Entregables

```text
backup-sentinel/
├── agent/
│   ├── bin/backup-sentinel
│   ├── lib/sentinel.py
│   └── config/
│       ├── config.json.example
│       ├── policy.json.example
│       └── client.cnf.example
├── infrastructure/lab/
│   ├── Dockerfile
│   ├── seed.py
│   ├── init.sql
│   └── restore.sql
├── scripts/
│   ├── lab.py
│   └── report.py
├── tests/run.py
├── docs/
│   ├── architecture/
│   │   ├── system-overview.md
│   │   ├── agent-design.md
│   │   ├── backup-format.md
│   │   └── neubox-compatibility.md
│   ├── security/security-model.md
│   ├── testing/
│   │   ├── test-plan.md
│   │   ├── phase-1-test-report.md
│   │   └── phase-1-evidence.json
│   └── releases/phase-1-report.md
├── compose.yaml
├── .env.example
├── .gitignore
├── .gitattributes
├── .dockerignore
└── README.md
```

`.lab/` contiene configuraciones, secretos ficticios y resultados locales excluidos de Git. Los volúmenes contienen orígenes, respaldos y recuperación; no se añaden al repositorio. Se omiten carpetas vacías de componentes futuros y se consolidan categorías de pruebas en una suite, según [decisiones arquitectónicas](../architecture/system-overview.md).

## Funcionalidades verificadas

- Bash modular con auxiliar Python stdlib, configuración JSON estricta y política de autorización separada.
- Doctor y versiones, preflight SQL/archivos, credenciales por archivos privados, rechazo de motores no transaccionales.
- Tar/gzip de múltiples directorios, ocultos, permisos, binarios y nombres especiales, exclusiones y symlinks seguros.
- Dump InnoDB con rutinas, eventos, vistas, triggers y datos binarios; DEFINER normalizado a cuenta de restauración.
- UUID, logs JSON, bloqueo por sistema, pipefail, manejo de señales y grupos de procesos, staging/fallos segregados, publicación atómica sin retención destructiva.
- Manifiesto schema 1, tamaños, SHA-256 y CRC gzip, fin de dump, inventarios SQL.
- Recuperación en directorio nuevo e instancia independiente; valida paquetes antes de extraer/importar; compara bytes, permisos, registros, objetos y claves foráneas; informe final. Funciona sin directorios, base ni credenciales del origen disponibles.
- Casos negativos reales: SQL caído, credenciales erróneas, permisos, proceso interrumpido, pipeline fallido, corrupción, respaldo parcial, traversal y SQL alterado con comando local.

## Laboratorio y operación

Docker Engine 29.4.3, Compose 5.1.3, Git 2.43.0; contenedores basados en imagen oficial MariaDB fijada por digest. Binarios efectivos: MariaDB/dump 11.4.14, GNU tar 1.35, gzip 1.12, Bash 5.2.21, Python 3.12.3, jq-1.7, coreutils 9.4, util-linux 2.39.3, cURL 8.5.0 y ShellCheck 0.9.0.

Cuatro servicios: inicializador ficticio `seed`, `source-db`, `restore-db` y `agent`. Cinco volúmenes separados, red interna y cero puertos publicados. Agente UID/GID 1000, origen RO, rootfs RO y ninguna capability. No hay backend, frontend, cloud, restic ni servicios externos implementados.

```bash
python3 scripts/lab.py
docker compose -p backup-sentinel-lab build agent
docker compose -p backup-sentinel-lab up -d --wait
docker compose -p backup-sentinel-lab exec -T agent agent/bin/backup-sentinel doctor
BACKUP=$(docker compose -p backup-sentinel-lab exec -T agent agent/bin/backup-sentinel backup)
docker compose -p backup-sentinel-lab exec -T agent agent/bin/backup-sentinel verify --backup "$BACKUP"
# Solo con demo vacía en restore-db y TARGET nuevo:
docker compose -p backup-sentinel-lab exec -T agent agent/bin/backup-sentinel restore \
  --backup "$BACKUP" --target "/restore/manual-$(date -u +%Y%m%dT%H%M%S)"
python3 tests/run.py
python3 scripts/report.py
```

El README documenta cómo vaciar explícitamente solo el esquema ficticio de recuperación si ya contiene una restauración. El agente rechaza sobrescritura; no la realiza por sí mismo. Los respaldos anteriores permanecen conservados, incluidos los primeros intentos experimentales; los de versiones antiguas sin inventario no satisfacen el contrato final de schema 1 y no se deben promover.

## Evidencia de recuperación

La última recuperación validada contiene 11 archivos regulares, 5 directorios y un symlink (17 miembros del tar). Contenido de archivos y permisos coinciden con el respaldo; la suite además los comparó con el origen. Se recuperaron 2 clientes, 3 pedidos y 3 filas de auditoría, 1 vista, 1 trigger, 1 procedimiento, 1 evento desactivado y 1 FK, sin huérfanos. La vista y el procedimiento devolvieron lo mismo en ambos servidores. El trigger se ejercitó con rollback; una FK inválida fue rechazada. Scheduler permanece OFF.

El respaldo integral medido es de unos pocos KiB comprimidos y tarda aproximadamente dos segundos según el manifiesto; los bytes y tiempos exactos se registran en el informe generado, no se extrapolan al hosting real de aproximadamente 1.1 GB. La suma de los cinco archivos del directorio se mide por separado de la suma de artefactos.

## Defectos y correcciones

Primera ronda completa: 28/34 PASS y 6 FAIL. Se corrigieron privilegios de rutinas MariaDB, ausencia de --skip-definer, cabecera DEFINER versionada de eventos y estrategia de restauración del mismo esquema en instancia distinta. Se corrigió también la inyección de fallos de pruebas sobre tmpfs noexec, sin desactivar ese control. Segunda ronda: 36/36 PASS.

La revisión posterior reforzó resolución de symlinks por componentes, desactivación de comandos locales SQL/LOCAL INFILE y separación de secretos root del agente: 38/38 PASS. La revisión de Disaster Recovery desacopló la validación de origen de la restauración y añadió un caso con archivos ausentes, base detenida y credenciales inexistentes. Ronda final: 39/39 PASS. Detalles y resultados individuales en el informe de pruebas.

## Riesgos y límites pendientes

1. No apto para datos reales: sin cifrado/autenticación de manifiesto, copia externa/inmutable ni política de retención. SHA-256 detecta corrupción accidental, no un atacante con escritura coordinada.
2. Python 3.12, jq, mariadb, flock y setsid son requisitos adicionales por verificar en NEUBOX. GNU tar 1.35 y dump 11.4.14 difieren del 1.34/11.4.13 auditado. Sin compatibilidad exacta demostrada.
3. Lectura de mysql.proc para rutinas puede no estar permitida en hosting compartido. No ampliar privilegios ni omitir objetos silenciosamente para sortearlo.
4. No existe snapshot de aplicación web/BD. Los inventarios exigen datos estables y no prueban ausencia de toda concurrencia. Sin DDL concurrente; sin captura de ACL/xattrs/UID originales.
5. Inventarios en memoria, sin ensayos de carga empresarial, límites fuertes de descompresión, timeouts globales ni fsync/durabilidad eléctrica.
6. Staging huérfano tras SIGKILL requiere revisión manual. Recuperaciones fallidas se retienen aisladas; el agente no realiza rollback de archivos + SQL como transacción distribuida.
7. Destino SQL autorizado administrativamente; la comparación de hostname no es prueba criptográfica de independencia fuera de Docker. Solo respaldos locales de confianza.
8. No se activó ni ejecutó el evento programado; su definición y estado se validaron, manteniendo scheduler OFF.

## Restricciones respetadas y Git

No hubo conexión a NEUBOX ni al dominio de referencia, credenciales reales, modificación de otros proyectos, sudo, cambios globales, prune, push ni cloud. Todas las operaciones Docker usaron `-p backup-sentinel-lab` y recursos del laboratorio. Durante la creación inicial se reinicializaron exclusivamente volúmenes recién creados de este laboratorio después de un error de init; la suite final y el motor preservan respaldos anteriores.

Rama `main`, sin commits; archivos nuevos sin seguimiento. `.lab/`, secretos y binarios de respaldos ignorados. No se creó commit ni se realizó push; se requiere solicitud expresa. Estado exacto al cierre en el informe de pruebas.

## Recomendaciones de Fase 2 (sin implementar)

1. Cerrar perfil de compatibilidad del proveedor mediante diagnóstico autorizado y acotar dependencias permitidas; mantener alternativa local si faltan capacidades.
2. Diseñar cifrado autenticado, firma/HMAC del manifiesto, custodia/rotación de claves, transporte autenticado y almacenamiento externo independiente/inmutable.
3. Definir alcance completo de aplicación, ventana de consistencia, cuotas, streaming, RPO/RTO y pruebas de recuperación con volúmenes representativos ficticios.
4. Mejorar inventarios grandes, presupuestos de CPU/memoria/disco, deadlines, fsync y recuperación de jobs huérfanos.
5. Después, diseñar catálogo/worker/API y adaptadores de almacenamiento manteniendo contratos del motor y recuperación offline verificable.

**GO se limita a desarrollo local de la siguiente fase; despliegue empresarial: NO-GO.**
