# Informe final — Fase 10.2

- Fecha: 2026-12-15
- Base Git: `b9460cc` (`feat: complete database and integral disaster recovery engines`)
- Alcance: validación técnica autónoma de hosting compartido NEUBOX
- Veredicto global: **LOCAL TOOLING PASS — HOSTING COMPATIBILITY NOT_ESTABLISHED — PRODUCTION NO-GO**
- Restricción: `RESOURCE-HOLD` activo; sin conexión a NEUBOX ni uso de datos reales.

## 1. Estado inicial

El repositorio estaba en `b9460cc`, sin remotos ni push, con los cuatro documentos
de Fase 10.1 aún sin trackear y con los artefactos `typescript` y
`frontend/tsconfig.tsbuildinfo` presentes. No existía ningún artefacto de Fase
10.2 ni un commit de esta fase. El laboratorio 9.3 constaba como PASS LOCAL_LAB,
no como validación de producción.

## 2. Hallazgos

- NEUBOX confirmó ausencia de SSH, terminal de cPanel, Git, Python, Node.js y
  firewall avanzado. El agente remoto actual, basado en Python/Bash, es
  `UNSUPPORTED` en esa cuenta.
- No se encontró dependencia de SSH/SCP/SFTP en el código del agente; solo
  referencias históricas. El transporte real es FTPS con `FTP_TLS`, `prot_p`,
  `MLSD` y `RETR`.
- La exportación remota depende de `mariadb-dump`; no existe una ruta PHP
  equivalente implementada ni una garantía de consistencia de BD.
- El cifrado actual depende de age/Ed25519/OpenSSL. No hay evidencia de age en
  NEUBOX ni en el WSL local, y no se acepta una criptografía casera.
- La publicación local usa `posix-fallocate` y `renameat2`, que PHP estándar no
  expone. No se declara paridad entre una futura ruta PHP y el publicador actual.
- El diagnóstico PHP y la utilidad FTPS se diseñaron para reducir superficie:
  CLI-only, sin red/BD/procesos, directorio privado, autorización explícita y
  sin escrituras/borrados remotos.
- Una herramienta documentada o detectada no se consideró capacidad verificada.
  La matriz usa `CONFIRMED`, `DOCUMENTED`, `UNVERIFIED` y `UNSUPPORTED` con
  evidencia separada.

## 3. Archivos creados y modificados

Creados:

- `agent/bin/neubox-diagnose.php`
- `scripts/neubox_ftps_check.py`
- `tests/test_phase102_hosting_tools.py`
- `docs/architecture/neubox-dependency-matrix.md`
- `docs/releases/phase-10.2-compatibility-report.md`
- `docs/operations/neubox-cpanel-diagnostic-runbook.md`
- `docs/security/phase-10.2-risk-analysis.md`
- `docs/testing/phase-10.2-acceptance-criteria.md`
- `docs/releases/phase-10.3-adaptation-plan.md`
- `docs/releases/phase-10.2-report.md`

No se modificó ningún archivo existente. Los documentos 10.1 siguen sin trackear
y no se tocaron. No se creó commit ni push.

## 4. Pruebas locales

| Prueba | Resultado |
|---|---|
| `php -l` sobre el diagnóstico, con PHP 8.5.1 | PASS; solo avisos de MIB de SNMP, sin errores de sintaxis |
| `ruff check scripts/neubox_ftps_check.py tests/test_phase102_hosting_tools.py` | PASS |
| `py_compile` de ambos archivos Python | PASS |
| `pytest tests/test_phase102_hosting_tools.py -q` | **5 passed, 1 skipped in 1.83s** |

El skip es el lint PHP dentro de pytest porque no hay `php` en WSL. El lint se
ejecutó aparte con el PHP de Windows. No se ejecutó la suite completa ni pruebas
de carga; por tanto, no se declara una ausencia global de regresiones.

Las pruebas FTPS usan solo loopback y certificados/credenciales efímeros:
verifican TLS, `prot_p`, `MLSD`, SHA-256 correcto, detección de SHA incorrecto,
rechazo de CA no confiable y ausencia de escrituras/borrados remotos. No son una
prueba de NEUBOX.

## 5. Restricciones y límites

- No se contactó a NEUBOX, no se abrió cPanel y no se usó FTPS real.
- No se usaron credenciales, archivos, bases de datos ni respaldos reales.
- No se ejecutó el diagnóstico en PHP 8.2 ni con las extensiones del hosting.
- No se verificaron certificado, cuenta de solo lectura, puertos pasivos,
  cuota, inodos, CPU, RAM ni tiempo de Cron de NEUBOX.
- No se validó age/Ed25519 en el hosting.
- No se midió RTO/RPO ni se realizó una restauración real.
- El smoke test PHP en Windows quedó `blocked` por semántica de permisos; no es
  representativo del hosting.

## 6. Riesgos

Los riesgos bloqueantes son: incompatibilidad por falta de Python (R-01), cuenta
FTPS no demostrada como solo lectura (R-05), ausencia de exportación de BD
consistente (R-08), ausencia de cifrado remoto aprobado (R-09), falta de paridad
de publicación atómica (R-10) y falta de evidencia de producción/restauración
(R-16). El detalle y las mitigaciones están en
`docs/security/phase-10.2-risk-analysis.md`.

Riesgos residuales aceptados solo para laboratorio: usar PHP 8.5.1 en lugar de
8.2, FTPS loopback en lugar de NEUBOX y no medir recursos del hosting. No son
aceptables para producción.

## 7. Instrucciones exactas de cPanel

Procedimiento completo en
`docs/operations/neubox-cpanel-diagnostic-runbook.md`. Resumen operativo:

1. Con autorización escrita, crear `/home/USUARIO/private/backup-sentinel-diagnostic/`
   y `work/` con permisos `0700`, fuera de `public_html`.
2. Subir `agent/bin/neubox-diagnose.php`, fijarlo en `0600` y comprobar el
   propietario.
3. En **Cron Jobs**, programar una única ejecución. Sustituir `PHP_BIN` por la
   ruta absoluta de PHP 8.2 que muestre cPanel y `USUARIO` por el usuario real:

```sh
PHP_BIN /home/USUARIO/private/backup-sentinel-diagnostic/neubox-diagnose.php --work-dir=/home/USUARIO/private/backup-sentinel-diagnostic/work > /home/USUARIO/private/backup-sentinel-diagnostic/diagnostic.json 2> /home/USUARIO/private/backup-sentinel-diagnostic/diagnostic.err; printf '%s\n' "$?" > /home/USUARIO/private/backup-sentinel-diagnostic/exit-code.txt
```

4. Descargar `diagnostic.json`, `diagnostic.err` y `exit-code.txt`; revisar y
   sanitizar `stderr`.
5. Eliminar inmediatamente el Cron, el script, el workdir y las salidas.
6. Interpretar `0` como PASS, `2` como invocación inválida y `3` como bloqueo.
   No desactivar `open_basedir`, `disable_functions` ni TLS para forzar un PASS.

## 8. Recomendación para Fase 10.3

Ejecutar una validación de campo autorizada y acotada (PHP por Cron + FTPS con
fixture + prueba separada de denegación de escritura + exportación de BD de
prueba + cifrado/custodia + restauración del fixture). **No implementar todavía
un agente definitivo** ni prometer una fecha de producción. Si los gates de
10.3 fallan, NEUBOX no soporta el flujo remoto y solo queda una contingencia
manual documentada.

## 9. GO/NO-GO

| Ámbito | Veredicto |
|---|---|
| Herramientas locales 10.2 | GO LOCAL |
| Diagnóstico PHP en NEUBOX | BLOCKED: falta autorización y Cron |
| FTPS sintético en NEUBOX | BLOCKED: falta autorización y cuenta |
| Agente remoto actual | NO-GO: Python no disponible |
| Integración end-to-end | NO-GO: no hay captura remota probada |
| Restauración real | NO-GO: solo evidencia local |
| Producción | NO-GO: sin custodia independiente, cifrado remoto probado ni RTO/RPO |

## 10. Confirmación de RESOURCE-HOLD

`RESOURCE-HOLD` sigue activo. No se eliminó ni modificó. No se conectó a NEUBOX,
no se desplegó nada, no se usaron credenciales ni datos reales y no se creó
commit ni push. Los artefactos 10.1 y los archivos de esta fase permanecen sin
trackear; cualquier inclusión en Git requiere una instrucción explícita.

## Referencias

- [Matriz de dependencias](../architecture/neubox-dependency-matrix.md)
- [Informe de compatibilidad](phase-10.2-compatibility-report.md)
- [Manual cPanel](../operations/neubox-cpanel-diagnostic-runbook.md)
- [Análisis de riesgos](../security/phase-10.2-risk-analysis.md)
- [Criterios de aceptación](../testing/phase-10.2-acceptance-criteria.md)
- [Plan 10.3](phase-10.3-adaptation-plan.md)
