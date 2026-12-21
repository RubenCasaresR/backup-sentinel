# Informe de compatibilidad NEUBOX — Fase 10.2

- Fecha: 2026-12-15
- Base: `b9460cc` (`feat: complete database and integral disaster recovery engines`)
- Alcance: validación técnica local y análisis de compatibilidad; **sin conexión a NEUBOX**
- Resultado: **LOCAL TOOLING PASS — HOSTING COMPATIBILITY NOT_ESTABLISHED — PRODUCTION NO-GO**
- Restricción: `RESOURCE-HOLD` activo; no se modificó el hosting ni se usaron credenciales o datos reales.

## 1. Resumen ejecutivo

El agente remoto actual **no puede desplegarse en NEUBOX** tal como está: requiere
Python 3.12 y ejecución de procesos, mientras que el proveedor confirmó que no
ofrece SSH, terminal de cPanel, Git, Python, Node.js ni firewall avanzado.

La Fase 10.2 no intenta convertir esa limitación en una compatibilidad ficticia.
Se han preparado dos instrumentos acotados:

1. un diagnóstico PHP CLI sin red, base de datos ni ejecución de procesos;
2. una utilidad Python para probar FTPS explícito contra un fixture sintético,
   con TLS validado, SHA-256 y sin escrituras ni borrados remotos.

Ambos pasan las pruebas locales disponibles. Ninguno se ha ejecutado contra
NEUBOX. Por tanto, no existe todavía evidencia de una ruta remota de captura,
exportación, cifrado y publicación que pueda recomendarse para producción.

## 2. Hechos confirmados y límites de la evidencia

### 2.1 Confirmado por el proveedor

- Sin SSH.
- Sin terminal de cPanel.
- Sin Git.
- Sin Python.
- Sin Node.js.
- Sin firewall avanzado.
- Ticket de soporte cerrado; no se harán nuevas consultas en esta fase.

### 2.2 Observado en el repositorio

- `backup-sentinel`, `sentinel-publish` y `sentinel-remote` son scripts Bash que
  invocan Python 3.12.
- El publicador usa `tar`, `gzip`, `mariadb-dump`, `age`, `openssl`, `fcntl` y
  `posix-fallocate`.
- El transporte pull usa `ftplib.FTP_TLS`, `prot_p()`, `MLSD`, `RETR` y
  `cryptography`; corre en el receptor local.
- La recuperación remota usa `age` y OpenSSL; no hay una implementación PHP
  equivalente.
- La publicación local usa `renameat2` y `fsync`; no existe una equivalencia
  segura en PHP con la API estándar.
- No se encontró una dependencia de SSH/SCP/SFTP en el código del agente. Las
  referencias a SCP son históricas.
- No se encontró FTP claro en el flujo de producción.

### 2.3 Documentado por la auditoría histórica, no verificado ahora

- Cron y JailShell.
- PHP CLI 8.2.36.
- tar 1.34, gzip y `mariadb-dump` 11.4.13.
- OpenSSL y cURL.
- UAPI restringido o fallido.
- Restricciones de funciones PHP.

Estos datos no se elevan a `CONFIRMED`. La cuenta actual puede tener otra
versión, otra configuración o ningún acceso efectivo.

## 3. Hallazgos técnicos

### 3.1 Incompatibilidad del agente actual

El núcleo remoto es Python-first. No es una cuestión de instalar una dependencia
menor: sin Python no hay ejecución del agente, del publicador ni del cliente de
recuperación. Un Cron que invoque Bash no crea Python. Una extensión PHP no
ejecuta el código Python existente.

**Consecuencia:** el agente actual es `UNSUPPORTED` en NEUBOX. No se propone
reescribirlo en esta fase.

### 3.2 Transporte

El flujo pull local está bien delimitado: FTPS explícito, TLS en control y datos,
validación de certificado, `MLSD` y descarga de un fixture. La utilidad 10.2
reproduce ese contrato contra un servidor loopback y verifica el SHA-256.

No se ha comprobado:

- el certificado y la CA del servidor de NEUBOX;
- el comportamiento de `MLSD` en la cuenta real;
- los puertos pasivos permitidos;
- la reanudación (`REST`);
- que la cuenta FTPS sea de solo lectura;
- el tiempo máximo de una transferencia.

**Consecuencia:** el FTPS local es `CONFIRMED` solo en laboratorio. En NEUBOX es
`UNVERIFIED`.

### 3.3 Exportación de base de datos

El publicador confía en `mariadb-dump` para el dump lógico y en `sentinel.py`
para el inventario y la validación del manifiesto. No hay un camino PHP
equivalente implementado. Incluso si PHP puede conectarse por PDO, eso no
resuelve:

- privilegios mínimos;
- rutinas, eventos y DEFINER;
- consistencia entre snapshot de archivos y dump;
- cifrado y firma del paquete;
- publicación atómica;
- restauración verificable.

La copia de cPanel puede servir como contingencia manual, pero no como sustituto
de un flujo automatizado, cifrado y auditado.

### 3.4 Criptografía e integridad

El diseño actual usa age X25519 y Ed25519/OpenSSL. No se encontró `age` en el
entorno WSL de pruebas ni evidencia de `age` en NEUBOX. Una implementación PHP
tendría que resolver, como mínimo:

- cifrado autenticado con una construcción establecida;
- gestión de identidad y clave privada fuera del hosting;
- firma y verificación;
- rotación y recuperación;
- compatibilidad con el receptor local;
- ausencia de secretos en el comando de Cron.

No se acepta una codificación casera, Base64 como “cifrado”, FTP claro ni
verificación TLS desactivada.

### 3.5 Atomicidad y recursos

`posix-fallocate` y `renameat2(RENAME_NOREPLACE)` son parte de la garantía local
de publicación. PHP estándar no expone esas operaciones. Tampoco se han medido
cuota, inodos, CPU, memoria, tiempo de Cron ni límites de `open_basedir`.

**Consecuencia:** una ruta PHP no puede declararse equivalente al publicador
actual sin un diseño nuevo y pruebas específicas.

### 3.6 Superficie y secretos

La confirmación de que no hay terminal ni SSH reduce la superficie de ejecución,
pero no elimina riesgos:

- un PHP accesible por web sería una superficie nueva;
- un Cron con contraseña en la línea de comandos filtraría secretos;
- un archivo de credenciales en `public_html` sería crítico;
- una CA o contraseña con permisos amplios debilitaría FTPS;
- los logs de Cron pueden contener rutas y errores.

El diagnóstico y la utilidad se diseñaron para reducir esa superficie, no para
demostrar que el hosting es seguro en general.

## 4. Alternativas evaluadas

| Alternativa | Estado | Ventajas | Bloqueos y riesgos | Decisión |
|---|---|---|---|---|
| A. Bash + PHP + Cron + FTPS | UNVERIFIED | Reutiliza Cron y el transporte FTPS; no exige Python | JailShell y Bash no confirmados; no hay age/Ed25519; exportación DB y atomicidad sin resolver; secreto en Cron | Solo diagnosticar; no adoptar aún |
| B. PHP + Cron + FTPS | UNVERIFIED | Encaja con PHP histórico y con Cron; permite medir extensiones | PHP CLI/extensions/permisos no verificados; no hay age; no hay `renameat2`/`posix-fallocate`; riesgo de endpoint web | Candidata principal a diagnóstico, no a implementación |
| C. UAPI/HTTPS | UNVERIFIED | Podría evitar FTPS y usar el panel | Auditoría histórica reporta UAPI fallido/restringido; permisos y credenciales no probados; no es el flujo actual | No recomendada sin evidencia nueva |
| D. FTPS + exportación independiente de BD | UNVERIFIED | Separa archivos y base de datos; reduce dependencia de un único mecanismo | Sigue necesitando un paquete remoto cifrado y consistente; no hay automatización probada | Contingencia de diseño |
| E. Copias manuales de cPanel | DOCUMENTED | Disponible sin desarrollo; útil para contingencia | No es incremental, no está integrada, cifrado/verificación no demostrados; RPO/RTO pobres | Solo contingencia manual, no producción |

## 5. Recomendación

La recomendación para Fase 10.3 es **no implementar un agente definitivo**. El
siguiente paso debe ser una validación autorizada y acotada:

1. ejecutar el diagnóstico PHP por Cron desde un directorio privado;
2. ejecutar la utilidad FTPS contra un fixture sintético;
3. comprobar, con autorización separada, si la cuenta FTPS rechaza escrituras y
   borrados;
4. revisar si existe una exportación de base de datos y una ruta criptográfica
   que no dependan de Python ni de age en el hosting.

Si esos gates no pasan, la conclusión es que NEUBOX no soporta el flujo remoto
actual y debe mantenerse una contingencia manual, sin declarar producción.

## 6. GO/NO-GO

| Ámbito | Veredicto | Razón |
|---|---|---|
| Herramientas locales 10.2 | GO LOCAL | Lint PHP, ruff, py_compile y pruebas locales pasan |
| Diagnóstico PHP en NEUBOX | BLOCKED | Requiere autorización, Cron y binario PHP |
| FTPS sintético en NEUBOX | BLOCKED | Requiere autorización, cuenta, CA y fixture |
| Compatibilidad del agente actual | NO-GO | Python no está disponible |
| Integración end-to-end | NO-GO | No existe captura remota probada |
| Restauración real | NO-GO | Solo hay evidencia de laboratorio local |
| Producción | NO-GO | Sin custodia independiente, cifrado remoto probado ni RTO/RPO |

## 7. Limitaciones de este informe

- No se ejecutó nada en NEUBOX.
- No se usaron credenciales reales.
- No se inspeccionaron archivos, bases de datos ni copias del cliente.
- No se midió rendimiento, cuota ni recuperación ante desastres.
- No se validó PHP 8.2 ni las extensiones del hosting.
- No se validó el certificado, la cuenta FTPS ni los puertos pasivos de NEUBOX.
- El PASS de laboratorio no es un PASS de producción ni una garantía de RPO/RTO.

## 8. Evidencia local 10.2

- `php -l` con PHP 8.5.1 sobre `agent/bin/neubox-diagnose.php`: PASS.
- Smoke test PHP en Windows: JSON válido, `blocked` por semántica de permisos;
  no representa al hosting.
- `ruff check scripts/neubox_ftps_check.py tests/test_phase102_hosting_tools.py`:
  PASS.
- `py_compile`: PASS.
- `pytest tests/test_phase102_hosting_tools.py -q`: **5 passed, 1 skipped**.
- El skip corresponde al lint PHP porque no hay `php` en WSL; se ejecutó aparte.
- FTPS loopback: TLS explícito, CA, `prot_p`, `MLSD`, descarga, SHA-256 correcto,
  detección de SHA incorrecto y rechazo de CA no confiable.

## 9. Referencias

- [Matriz de dependencias](../architecture/neubox-dependency-matrix.md)
- [Manual cPanel](../operations/neubox-cpanel-diagnostic-runbook.md)
- [Análisis de riesgos](../security/phase-10.2-risk-analysis.md)
- [Criterios de aceptación](../testing/phase-10.2-acceptance-criteria.md)
- [Plan 10.3](phase-10.3-adaptation-plan.md)
- [Informe final 10.2](phase-10.2-report.md)
