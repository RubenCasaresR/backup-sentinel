# Criterios de aceptación — Fase 10.2

- Fecha: 2026-12-15
- Base: `b9460cc`
- Objetivo: cerrar la validación técnica local y dejar una decisión explícita,
  sin declarar compatibilidad no probada.
- Principio: un criterio solo pasa con evidencia reproducible; una intención, un
  documento histórico o un “debería funcionar” no cuentan como PASS.

## 1. Criterios obligatorios

| ID | Criterio | Evidencia exigida | Estado |
|---|---|---|---|
| AC-10.2-01 | Existe una matriz de dependencias con estados `CONFIRMED`, `DOCUMENTED`, `UNVERIFIED` y `UNSUPPORTED`, y distingue detección de verificación | `docs/architecture/neubox-dependency-matrix.md` con tabla y referencias | MET |
| AC-10.2-02 | Existe un informe de compatibilidad que evalúa las alternativas A–E y no declara compatibilidad sin pruebas | `docs/releases/phase-10.2-compatibility-report.md` | MET |
| AC-10.2-03 | El diagnóstico PHP es CLI-only, no usa red, no accede a BD, no ejecuta procesos y no crea endpoints | Test estático de `agent/bin/neubox-diagnose.php` | MET |
| AC-10.2-04 | El diagnóstico exige un workdir absoluto, fuera del webroot y no symlink; crea un subdirectorio de ejecución `0700` y limpia el fixture | Revisión del script y test estático | MET |
| AC-10.2-05 | El diagnóstico produce JSON con schema, `network_used: false`, `business_data_accessed: false`, `paths_redacted: true` y códigos de salida definidos | Test estático y smoke test local | MET |
| AC-10.2-06 | El diagnóstico pasa lint de PHP | `php -l` con PHP 8.5.1 local | MET (no es PHP 8.2 del hosting) |
| AC-10.2-07 | La utilidad FTPS exige `--execute` y un archivo de autorización válido con expiración | Tests `test_ftps_plan_does_not_read_credentials_or_connect` y `test_ftps_execute_requires_authorization_file` | MET |
| AC-10.2-08 | La utilidad FTPS valida TLS, exige `prot_p`, usa modo pasivo y `MLSD`, y no escribe ni borra en remoto | Test local de fixture y revisión del código | MET |
| AC-10.2-09 | La utilidad FTPS verifica SHA-256 y falla con un hash incorrecto | Test local de SHA correcto e incorrecto | MET |
| AC-10.2-10 | La utilidad FTPS rechaza una CA no confiable | `test_ftps_local_fixture_rejects_untrusted_ca` | MET |
| AC-10.2-11 | La contraseña y la CA no aparecen en stdout/stderr | Asserts de los tests locales | MET |
| AC-10.2-12 | El fixture remoto queda intacto después de las pruebas locales | Asserts de contenido y listado del directorio | MET |
| AC-10.2-13 | Existe un manual cPanel reproducible para una ejecución única por Cron, con limpieza posterior | `docs/operations/neubox-cpanel-diagnostic-runbook.md` | MET |
| AC-10.2-14 | Existe un análisis de riesgos con riesgos bloqueantes y residuales | `docs/security/phase-10.2-risk-analysis.md` | MET |
| AC-10.2-15 | Existe un plan 10.3 que no implementa un agente definitivo y define gates | `docs/releases/phase-10.3-adaptation-plan.md` | MET |
| AC-10.2-16 | Existe un informe final de 10 puntos con pruebas, restricciones, riesgos, instrucciones, recomendación y GO/NO-GO | `docs/releases/phase-10.2-report.md` | MET |
| AC-10.2-17 | No se usaron credenciales reales, datos de negocio, respaldos reales ni conexiones a NEUBOX | Revisión de comandos, tests y `git status` | MET |
| AC-10.2-18 | No se modificó ni se eliminó `RESOURCE-HOLD`; no se desplegó nada | `git status`; `.lab/phase21/RESOURCE-HOLD` presente | MET |
| AC-10.2-19 | Las pruebas locales pasan y no se declara la suite completa | `pytest tests/test_phase102_hosting_tools.py -q`: 5 passed, 1 skipped; lint separado | MET |
| AC-10.2-20 | La compatibilidad del hosting y la producción siguen NO-GO | Informe de compatibilidad y veredictos | MET |
| AC-10.2-21 | No se crea commit ni push no solicitado | `git status`, `git log` | MET |

## 2. Criterios bloqueados por falta de autorización

No se consideran fallos de implementación; son gates que requieren una cuenta
real y permiso explícito:

| ID | Criterio | Estado | Requisito |
|---|---|---|---|
| AC-10.2-B01 | Ejecutar el diagnóstico en NEUBOX por Cron y obtener JSON real | BLOCKED | Autorización, Cron, binario PHP 8.2 |
| AC-10.2-B02 | Verificar PDO MySQL, OpenSSL, ZipArchive, zlib y límites reales | BLOCKED | Acceso al hosting |
| AC-10.2-B03 | Verificar FTPS real con CA, `MLSD`, pasivo y SHA-256 | BLOCKED | Cuenta FTPS, fixture sintético, autorización |
| AC-10.2-B04 | Verificar que la cuenta FTPS rechaza escrituras y borrados | BLOCKED | Autorización separada para una prueba de denegación |
| AC-10.2-B05 | Exportar una base de datos de prueba y validar su restauración | BLOCKED | BD de prueba, privilegios y autorización |
| AC-10.2-B06 | Medir cuota, inodos, CPU, RAM y tiempo de Cron con un fixture | BLOCKED | Hosting y ventana de prueba |
| AC-10.2-B07 | Validar age/Ed25519/OpenSSL en el hosting | BLOCKED | Evidencia de binarios y permisos |

## 3. Evidencia local registrada

| Comprobación | Comando | Resultado |
|---|---|---|
| Sintaxis PHP | `D:\php\php.exe -l agent/bin/neubox-diagnose.php` | PASS |
| Smoke test PHP | ejecución local con PHP 8.5.1 | JSON válido; `blocked` por permisos Windows; no representativo |
| Lint Python | `.lab/venv/bin/ruff check scripts/neubox_ftps_check.py tests/test_phase102_hosting_tools.py` | PASS |
| Compilación Python | `.lab/venv/bin/python -m py_compile scripts/neubox_ftps_check.py tests/test_phase102_hosting_tools.py` | PASS |
| Pruebas 10.2 | `.lab/venv/bin/python -m pytest tests/test_phase102_hosting_tools.py -q` | 5 passed, 1 skipped |
| PHP en WSL | `command -v php` | no disponible; el lint se hizo con PHP de Windows |
| Git | `git status`; `git log -1` | sin commit/push; HEAD `b9460cc` |

El test omitido es el lint PHP dentro de pytest. No se considera un PASS del
hosting; el lint equivalente se ejecutó por separado.

## 4. Definition of Done

La Fase 10.2 se cierra cuando:

1. todos los AC locales están `MET`;
2. los gates `BLOCKED` están declarados como pendientes de autorización;
3. el informe final contiene los 10 puntos exigidos;
4. no hay secretos ni datos reales en los artefactos;
5. `RESOURCE-HOLD` sigue activo;
6. producción e integración real siguen en NO-GO;
7. no se ha creado un commit ni un push sin solicitud.

## 5. Referencias

- [Matriz de dependencias](../architecture/neubox-dependency-matrix.md)
- [Informe de compatibilidad](../releases/phase-10.2-compatibility-report.md)
- [Manual cPanel](../operations/neubox-cpanel-diagnostic-runbook.md)
- [Análisis de riesgos](../security/phase-10.2-risk-analysis.md)
- [Plan 10.3](../releases/phase-10.3-adaptation-plan.md)
- [Informe final 10.2](../releases/phase-10.2-report.md)
