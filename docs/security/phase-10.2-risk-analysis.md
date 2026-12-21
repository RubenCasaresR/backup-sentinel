# Análisis de riesgos — Fase 10.2

- Fecha: 2026-12-15
- Base: `b9460cc`
- Alcance: diagnóstico PHP, utilidad FTPS local, compatibilidad NEUBOX y decisión de Fase 10.3.
- Restricción: no se contactó NEUBOX; no se usaron credenciales, archivos ni bases de datos reales.
- Criterio: un riesgo solo se considera mitigado si existe una prueba reproducible;
  una recomendación documental no es una mitigación verificada.

## 1. Escala

| Nivel | Impacto |
|---|---|
| Crítico | Pérdida o exposición de datos, restauración inválida, cuenta comprometida o producción insegura |
| Alto | Bloqueo del flujo, pérdida de integridad, secreto expuesto o falsa sensación de compatibilidad |
| Medio | Retraso, operación manual adicional o evidencia incompleta |
| Bajo | Molestia operativa sin pérdida de integridad |

Probabilidad: `Alta`, `Media`, `Baja`. No se asignan probabilidades numéricas sin
datos de la cuenta real.

## 2. Registro de riesgos

| ID | Riesgo | Prob. | Impacto | Estado | Mitigación actual | Riesgo residual / siguiente acción |
|---|---|---|---|---|---|---|
| R-01 | El agente actual no se puede ejecutar porque NEUBOX no ofrece Python | Alta | Crítico | Confirmado | No se despliega; se declara `UNSUPPORTED` | El flujo remoto sigue sin existir; no implementar el agente en 10.2 |
| R-02 | El diagnóstico PHP se sube a `public_html` y queda accesible por web | Media | Crítico | Mitigado parcialmente | Guardia `PHP_SAPI === 'cli'`; manual exige directorio privado y permisos `0600` | Un error humano aún puede exponerlo; revisar ubicación antes de ejecutar |
| R-03 | El workdir del diagnóstico está dentro del webroot o es un symlink | Media | Alto | Mitigado | El script rechaza `public_html/www/htdocs/httpdocs/webroot` y symlinks; crea el subdirectorio de ejecución con `0700` y bloquea si el modo no se aplica | Si el hosting resuelve rutas de forma distinta, el resultado será `blocked`; no eludir |
| R-04 | FTPS acepta un certificado no confiable o degrada TLS | Media | Crítico | Mitigado solo en laboratorio | `FTP_TLS`, `prot_p`, CA explícita, verificación de hostname y pruebas de CA no confiable | No se ha probado el certificado de NEUBOX; no ejecutar sin CA y hostname correctos |
| R-05 | La cuenta FTPS puede escribir o borrar; no es de solo lectura | Media | Crítico | No verificado | La utilidad no escribe ni borra y declara `read_only_verified: false` | Debe probarse la denegación de escritura con autorización separada; sin eso, no hay piloto |
| R-06 | Los puertos pasivos FTPS están bloqueados o son impredecibles | Media | Alto | No verificado | Se probarán en Fase 10.3 con la cuenta real | Sin firewall avanzado, el rango debe documentarse y probarse; no asumir apertura |
| R-07 | Credenciales FTPS terminan en un comando de Cron, historial o log | Media | Crítico | No aplicable todavía | No se ha creado automatización remota; el manual prohíbe secretos en Cron | Cualquier diseño futuro debe usar archivo 0600 o variable segura; no implementado |
| R-08 | La exportación de BD es inconsistente o incompleta por privilegios, rutinas o DEFINER | Alta | Crítico | No resuelto | Se reconoce la dependencia de `mariadb-dump` y la validación de manifiesto | No hay ruta PHP equivalente; no se declara restauración de BD |
| R-09 | No hay cifrado autenticado aprobado en el hosting (age/Ed25519 ausentes) | Alta | Crítico | Bloqueante | No se implementa criptografía PHP; no se acepta FTP claro ni Base64 | Un paquete remoto no puede considerarse seguro; Fase 10.3 debe medir age/OpenSSL |
| R-10 | La ruta PHP no puede replicar `posix-fallocate` ni `renameat2` | Alta | Alto | Bloqueante para paridad | Se separa la ruta PHP de la publicación local | No declarar equivalencia con el publicador; requiere diseño nuevo y pruebas |
| R-11 | Cuota, inodos, CPU, memoria o tiempo de Cron agotan la ejecución | Media | Alto | No medido | El diagnóstico mide espacio y límites básicos; no ejecuta respaldos | Fase 10.3 debe medir con fixture sintético; no extrapolar el laboratorio |
| R-12 | El JSON o `stderr` filtran rutas, usuario, host o secretos | Media | Alto | Mitigado parcialmente | El script redacta rutas y no accede a BD; el manual exige revisar `diagnostic.err` | Un error nativo de PHP puede incluir rutas; sanitizar antes de compartir |
| R-13 | Una copia manual de cPanel queda sin cifrar o sin custodia externa | Alta | Crítico | No resuelto | Se clasifica solo como contingencia | No usar como respaldo de producción; definir cifrado, retención y destino |
| R-14 | Se usa UAPI/HTTPS para eludir la falta de terminal | Media | Alto | Evitado | No hay código UAPI; el manual lo prohíbe | No activar sin credenciales, permisos y revisión de seguridad |
| R-15 | Un PASS local se interpreta como compatibilidad de NEUBOX | Alta | Alto | Mitigado documentalmente | Matriz distingue `CONFIRMED LOCAL` de `UNVERIFIED`; informe declara `NOT_ESTABLISHED` | Revisar el lenguaje de cualquier informe futuro |
| R-16 | Se declara producción sin custodia independiente, RTO/RPO ni restauración real | Media | Crítico | No permitido | GO/NO-GO mantiene producción en NO-GO | Fase 10.3 no debe cambiar el veredicto sin evidencia |
| R-17 | Se reutilizan credenciales o artefactos del laboratorio | Baja | Alto | Mitigado | Pruebas con CA y contraseña efímeras; no se usan datos reales | Verificar que `.lab` y secretos no se versionen |
| R-18 | El PHP del hosting cambia de versión o extensiones entre pruebas | Media | Medio | No medido | El diagnóstico registra versión y extensiones | Reejecutar antes de cualquier adaptación; no fijar supuestos históricos |
| R-19 | El Cron de diagnóstico queda activo y se repite | Media | Medio | Mitigado por procedimiento | Ejecución única y eliminación inmediata | Verificar que el trabajo desapareció; revisar salidas duplicadas |
| R-20 | El fixture sintético se confunde con un respaldo real | Baja | Medio | Mitigado | Nombre y contenido aleatorios; no se usa BD ni archivos del sitio | No promover el fixture a evidencia de restauración |

## 3. Riesgos que bloquean Fase 10.3

No se puede iniciar una adaptación definitiva mientras existan estos bloqueos:

1. **R-01:** no hay ejecución remota viable.
2. **R-05:** no se ha demostrado que FTPS sea de solo lectura.
3. **R-08:** no hay exportación de BD consistente y verificable.
4. **R-09:** no hay cifrado remoto aprobado.
5. **R-10:** no hay paridad de publicación atómica.
6. **R-16:** no hay evidencia de producción ni de restauración real.

## 4. Riesgos aceptados temporalmente

Solo se aceptan para el laboratorio local:

- usar PHP 8.5.1 para lint, no PHP 8.2;
- usar un servidor FTPS loopback, no NEUBOX;
- no ejecutar la suite completa ni pruebas de carga;
- no medir cuota, inodos ni tiempos del hosting;
- no probar age en el entorno local.

Estos riesgos **no** son aceptables para producción ni para declarar
compatibilidad con NEUBOX.

## 5. Referencias

- [Matriz de dependencias](../architecture/neubox-dependency-matrix.md)
- [Informe de compatibilidad](../releases/phase-10.2-compatibility-report.md)
- [Manual cPanel](../operations/neubox-cpanel-diagnostic-runbook.md)
- [Criterios de aceptación](../testing/phase-10.2-acceptance-criteria.md)
- [Plan 10.3](../releases/phase-10.3-adaptation-plan.md)
