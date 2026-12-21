# Fase 10.1 — NEUBOX Compatibility & Pilot Readiness

- Fecha: 2026-12-11
- Base Git: `b9460cc2f0b3220bf4801f3c69e5c1e9c3bc11ac`
- Commit de recuperación: `feat: complete database and integral disaster recovery engines`
- Estado: **auditoría y preparación local PASS; NEUBOX y producción NO-GO**
- Restricción: `RESOURCE-HOLD`; sin contacto NEUBOX, respaldos, restauraciones,
  transferencias, Docker, MariaDB ni servicios persistentes.
- Entregables 10.1: sin commit; quedan en el árbol de trabajo a la espera de una
  autorización de commit separada.

## 1. Resumen ejecutivo

Se completó la auditoría del árbol pendiente y se creó el commit local de las
Fases 9.2/9.3. La revisión no encontró secretos, claves, credenciales, datos
empresariales ni cambios ajenos. El commit contiene 32 archivos y 8.080
inserciones; no se configuró ningún remoto ni se hizo push.

También se prepararon los cuatro documentos de Fase 10.1 y una matriz de
compatibilidad. **No se contactó NEUBOX ni Sede Demo.** La documentación
histórica no contiene una ejecución del preflight en el proveedor y los datos
históricos de Sede Demo no están corroborados por el repositorio. En
consecuencia, no se declara compatibilidad actual, no se ejecutó el diagnóstico
y no se autoriza ningún piloto real.

## 2. Auditoría Git y secretos

### 2.1 Estado y commit

- Historia: `b9460cc` → `721c121` → `87a98ed` → `d05976b`.
- `b9460cc`: 32 archivos, 8.080 inserciones, 72 eliminaciones.
- Incluye 6 archivos modificados, 24 nuevos y 2 fixtures de archivos de la Fase
  9.3.
- El staging fue selectivo; no se usó `git add .`.
- `git diff --cached --check`: PASS.
- No hay remotos configurados ni se hizo push.
- Excluidos: `.lab`, SQLite, claves, credenciales, datadirs, respaldos,
  artefactos cifrados, `typescript` y `frontend/tsconfig.tsbuildinfo`.
- Los dos artefactos de TypeScript siguen sin trackear; no se incluyeron.

### 2.2 Búsqueda de secretos

Se escanearon los 26 candidatos pendientes (6 modificados y 20 no trackeados),
excluyendo los dos artefactos TypeScript. No se encontraron:

- bloques de clave privada, `AGE-SECRET-KEY`, tokens GitHub/Slack/AWS, JWT,
  certificados PEM ni credenciales en URLs FTPS;
- correos, IPs públicas ni identificadores reales de Sede Demo en los archivos
  candidatos;
- archivos `.lab`, bases SQLite, `*.cnf`, `.env`, `*.pem` o `*.agekey` en el
  índice.

Hubo diez coincidencias de la heurística de asignación (`password`, `token`),
todas variables de código, valores de prueba o el marcador documental
`REEMPLAZAR_EN_ARCHIVO_PRIVADO`; no son secretos. No se detectaron cambios ajenos
ni defectos críticos que impidieran el commit.

La restricción histórica del informe 9.3 ("sin commit") quedó superada por la
autorización expresa de Fase 10.1; el contenido histórico no se editó.

## 3. Evidencia revisada

- [neubox-compatibility.md](../architecture/neubox-compatibility.md):
  compatibilidad solo de laboratorio; auditoría del usuario como fuente
  histórica; ninguna conexión al proveedor.
- [neubox-runtime-profile.md](../architecture/neubox-runtime-profile.md):
  dependencias, perfiles y límites del agente.
- [neubox-preflight.md](../operations/neubox-preflight.md): el procedimiento
  existente **no se ejecutó** en el proveedor.
- `.lab/phase92/` y `.lab/phase93/`: preflight de las pruebas 9.2/9.3, no de
  NEUBOX.
- [phase-9.3-report.md](phase-9.3-report.md) y
  [phase-9.3-test-report.md](../testing/phase-9.3-test-report.md): PASS
  LOCAL_LAB, no compatibilidad de hosting.

La documentación versionada no contiene el dominio, la cuenta, las rutas ni los
tamaños reales de Sede Demo; solo referencias de demostración. Los datos
históricos de capacidad aportados por el usuario no están corroborados, no se
registran y no se usan como capacidad medida. Deben verificarse en cPanel antes
de cualquier piloto.

## 4. Matriz de compatibilidad

Estados: `CONFIRMED HISTORICAL`, `CONFIRMED CURRENT`, `UNKNOWN`,
`INCOMPATIBLE`, `BLOCKED`. "Histórico" procede de la auditoría aportada por el
usuario; no equivale a una prueba de esta versión.

| Capacidad | Estado | Comentario |
|---|---|---|
| Bash / JailShell | CONFIRMED HISTORICAL | Versión y restricciones exactas UNKNOWN |
| Cron | CONFIRMED HISTORICAL | No se instaló ni se leyó; no asumir para el piloto |
| GNU tar 1.34 | CONFIRMED HISTORICAL | Opciones exactas y permisos por probar |
| gzip | CONFIRMED HISTORICAL | Versión efectiva por comprobar |
| `mariadb-dump` 11.4.13 | CONFIRMED HISTORICAL | Rutinas, eventos y DEFINER por probar |
| Cliente MariaDB | UNKNOWN | Necesario para inventario y preflight SQL |
| Python 3.12 | UNKNOWN | Dependencia bloqueante del agente actual |
| Módulos POSIX de Python | UNKNOWN | `ctypes`, `fcntl`, `gzip`, `hashlib`, `hmac`, `json`, `pathlib`, `resource`, `tarfile` |
| `jq` | UNKNOWN | Requerido por el núcleo amplio; no por el perfil pull mínimo |
| `flock` / `setsid` | UNKNOWN | Lock y grupos del núcleo; el transporte usa otras APIs |
| `sha256sum`, `stat`, `realpath` | UNKNOWN | Dependencias del núcleo |
| age | UNKNOWN | Obligatorio; sin fallback plaintext |
| OpenSSL | CONFIRMED HISTORICAL | Ed25519/`pkeyutl -rawin` UNKNOWN |
| cURL/HTTPS | CONFIRMED HISTORICAL | Solo HEAD auditado; no es el transporte pull principal |
| FTPS explícito | UNKNOWN | TLS en control y datos, PASV, puertos y CA por probar |
| Cuenta FTPS read-only y jail | UNKNOWN | No se presume; debe impedir escritura y borrado |
| `posix-fallocate` | UNKNOWN | Necesario para reservar; no probado en el hosting |
| `fsync` / `renameat2` | UNKNOWN | No asumir publicación segura |
| Privilegios SQL mínimos | UNKNOWN | `mysql.proc`/rutinas y eventos pueden bloquear |
| Cuota, espacio e inodos | UNKNOWN | El 90% de uso histórico no autoriza capacidad |
| Límites de proceso/tiempo | UNKNOWN | CPU/RAM/duración no medidos |
| SSH | UNKNOWN | No requerido por el flujo |
| UAPI / procesos desde PHP | INCOMPATIBLE | Restringido; no se usa ni se intenta eludir |
| SCP | CONFIRMED HISTORICAL | Ejecutable histórico; transferencia real no probada; opcional |
| Retención/borrado remoto | INCOMPATIBLE | No implementado por diseño; el ACK no autoriza limpieza |
| Automatización/scheduler | BLOCKED | Fuera del piloto mínimo y no instalado |
| Producción | BLOCKED | Sin datos actuales, custodia física, RPO/RTO ni auditoría empresarial |

No hay `CONFIRMED CURRENT` para ninguna capacidad del proveedor. La única
evidencia actual es local: suites 9.1–9.3 y auditoría de repositorio.

## 5. Componentes reutilizados y adaptaciones

| Componente | Reutilización | Adaptación necesaria |
|---|---|---|
| `agent/bin/neubox-preflight` | Inventario pasivo | Ejecutarlo en el hosting; complementar FTPS, cuota y SQL |
| `agent/bin/sentinel-publish` | Captura cifrada y firmada del flujo pull | Perfil, configuración y prueba bajo JailShell |
| `sentinel_pull/worker.py` | Descarga FTPS reanudable y verificación | CA/cuenta/jail reales; probar TLS y reanudación |
| `sentinel_pull/repository.py` | Journal y commit local | Almacenamiento local separado; no es disco independiente |
| `sentinel_remote` | age, Ed25519 y recuperación offline | Custodia de claves y trust store reales |
| `agent/bin/backup-sentinel` | Formato schema 1 y restauración | Perfil más amplio; no confirmado en NEUBOX |
| Motor 9.2 | Captura lógica MariaDB | Integración de solo-BD con el transporte no implementada |
| Recuperación 9.1–9.3 | Archivos, base y set firmado | Reutilizable en local; no acredita producción |

No se creó un segundo agente ni se cambió la criptografía. Una alternativa a
age tendría que ser una implementación establecida, con diseño y pruebas
separadas; no se admite una degradación automática.

## 6. Seguridad, claves y almacenamiento

- La identidad age privada no está en NEUBOX; se custodia offline. La clave de
  firma del agente puede estar en el origen, pero su pública se fija localmente.
- Se requiere FTPS con TLS verificado en control y datos, cuenta de lectura con
  jail y credenciales separadas de la publicación.
- No se aceptan `ftp://`, `curl -k`, certificados ignorados, contraseñas en
  argv/Cron, claves en Git ni logs con contenido de clientes.
- La publicación local usa staging y no reemplazo; no hay borrado remoto.
- La copia local no es una segunda ubicación física. Para producción se
  necesitan dos copias offline de claves/trust y almacenamiento independiente.
- No hay HSM/KMS, inmutabilidad, WORM, retención automática ni recuperación del
  propio Backup Sentinel implementadas.

## 7. Consistencia y rendimiento

La captura actual usa inventario SQL antes/después y falla si cambia; no congela
DDL, archivos web ni escrituras concurrentes. No existe atomicidad entre
filesystem y MariaDB. El RTO local 9.3 (`3,241 s`) y el RPO (`0,0 s` sin
escrituras) corresponden a un fixture pequeño y no se extrapolan.

No se ejecutaron benchmarks ni cargas. La cuota, el tiempo máximo, la CPU, la
memoria y la ventana del hosting son UNKNOWN y bloquean el piloto hasta medirse.

## 8. Plan de pilotos preparado

- **A — Conectividad FTPS:** objeto sintético, cuenta read-only, TLS, firmas,
  descarga y reanudación. No usa datos de Sede Demo y no demuestra captura.
- **B — Base de datos:** captura lógica, cifrado y restauración aislada. El
  perfil de solo-BD para hosting no está implementado; requiere un adaptador
  revisado o queda BLOCKED.
- **C — Integral:** archivos autorizados + base con el publicador pull,
  recuperación local y verificación. No ejecutado; depende de A y G1. B es
  opcional y puede quedar BLOCKED sin convertir C en un perfil de solo-BD.

Los perfiles están en [pilot-cpanel-runbook.md](../operations/pilot-cpanel-runbook.md).
No se autoriza ninguna ejecución real en esta fase.

## 9. Brechas y clasificación

| Área | Estado | Bloquea |
|---|---|---|
| Diagnóstico NEUBOX actual | NOT_EXECUTED | Conectividad y piloto |
| Perfil Python/age/SQL | UNKNOWN | Captura y piloto manual |
| FTPS read-only/TLS | NOT_EVALUATED | Piloto A |
| Cuota/espacio/tiempo | UNKNOWN | Piloto B/C |
| Adaptador de solo-BD | NOT_IMPLEMENTED | Piloto B |
| Consistencia fuerte | IMPLEMENTATION LIMIT | Afirmaciones de RPO/RTO |
| Custodia física externa | PENDING | Producción |
| Retención/alertas/autoarranque | NOT_IMPLEMENTED | Automatización |
| Recuperación del propio servicio | NOT_IMPLEMENTED | Producción |
| Operación con el PC apagado | PENDING | Producción y automatización |

Estas brechas no impiden la auditoría local, pero mantienen la integración real
y la producción en NO-GO.

## 10. Veredictos

| Veredicto | Estado | Base |
|---|---|---|
| Cierre local de Fase 10.1 | PASS LOCAL_AUDIT | Documentos y auditoría; sin conexión |
| Commit local 9.2/9.3 | PASS | `b9460cc`; sin push |
| Auditoría de secretos | PASS | 26 candidatos, 0 secretos reales |
| Diagnóstico NEUBOX | NOT_EXECUTED / BLOCKED | Falta autorización y ejecución |
| Compatibilidad NEUBOX confirmada | NOT_CONFIRMED / NO-GO | Solo evidencia histórica no actual |
| FTPS mínimo | NOT_EVALUATED / BLOCKED | Sin prueba real |
| Piloto MariaDB | NO-GO / BLOCKED | Adaptador y dependencias sin validar |
| Piloto completo Sede Demo | NO-GO / BLOCKED | A/B/C no ejecutados |
| Automatización | NO-GO / BLOCKED | Sin scheduler, alertas ni retención |
| Producción | NO-GO | Sin custodia física, RPO/RTO ni auditoría empresarial |

## 11. Estado del entorno

- `RESOURCE-HOLD` activo.
- Sin Docker, MariaDB, PostgreSQL, FTPS persistente, sockets ni listeners
  propios.
- Sin acceso a NEUBOX, Sede Demo, credenciales reales ni datos empresariales.
- Sin remotos Git ni push.
- Commit local `b9460cc2f0b3220bf4801f3c69e5c1e9c3bc11ac`.
- Documentos 10.1 sin commit; `typescript` y
  `frontend/tsconfig.tsbuildinfo` siguen excluidos.

## 12. Próxima acción mínima

El titular debe autorizar una ventana de solo lectura en cPanel y ejecutar el
[checklist](../operations/neubox-compatibility-checklist.md). La salida debe ser sanitizada y
sin credenciales. Solo después se podrá decidir si el perfil mínimo existe y si
procede preparar el piloto A. Hasta entonces:

**NEUBOX compatibility: NOT_CONFIRMED. Sede Demo pilot: NO-GO. Production:
NO-GO.**
