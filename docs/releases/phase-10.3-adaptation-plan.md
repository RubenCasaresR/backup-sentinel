# Plan de adaptación — Fase 10.3

- Fecha: 2026-12-15
- Base: `b9460cc`
- Estado de partida: Fase 10.2 local PASS; compatibilidad NEUBOX NOT_ESTABLISHED; producción NO-GO.
- Decisión: **no implementar un agente definitivo en esta fase**. Primero se
  ejecutan pruebas de campo autorizadas y se decide con evidencia.

## 1. Objetivo

Determinar si NEUBOX puede producir, cifrar y publicar un paquete de respaldo
verificable sin depender de Python ni de una criptografía improvisada. Si no
puede, documentar el bloqueo y mantener una contingencia manual, sin declarar
producción.

## 2. Fuera de alcance

- Escribir un segundo agente definitivo.
- Modificar el agente Python actual.
- Sustituir age/Ed25519 por una construcción casera.
- Usar FTP claro, desactivar TLS o desactivar `open_basedir`/`disable_functions`.
- Crear endpoints PHP accesibles por web.
- Probar con datos, bases de datos o respaldos reales.
- Aprobar producción sin custodia independiente, RTO/RPO y restauración real.
- Contactar al proveedor sin autorización.

## 3. Gates de decisión

Ningún gate se puede saltar. Un gate fallido detiene la rama correspondiente.

| Gate | Pregunta | Evidencia mínima | Si falla |
|---|---|---|---|
| G1 | ¿Existe autorización escrita y ventana? | Autorización, contacto, alcance | No ejecutar nada |
| G2 | ¿Cron invoca PHP CLI en un directorio privado? | JSON y exit code reales | No hay ruta remota; contingencia manual |
| G3 | ¿PHP 8.2 tiene las extensiones y límites necesarios? | JSON sanitizado del diagnóstico | Descartar PHP para captura |
| G4 | ¿FTPS explícito valida CA, `prot_p`, `MLSD` y pasivo? | Reporte de la utilidad contra fixture | No hay transporte pull |
| G5 | ¿La cuenta FTPS rechaza escrituras y borrados? | Prueba de denegación autorizada | No hay cuenta de solo lectura; no hay piloto |
| G6 | ¿Existe exportación de BD consistente y restaurable? | Dump de prueba, manifiesto y restauración local | No hay cobertura de BD |
| G7 | ¿Hay cifrado autenticado y custodia de claves fuera del hosting? | age/OpenSSL medidos, clave fuera de línea, verificación | No se acepta el paquete remoto |
| G8 | ¿Se puede publicar de forma atómica y con recursos acotados? | Prueba de espacio, límites, `fsync`/rename o diseño equivalente | No hay paridad con el publicador |
| G9 | ¿El end-to-end se restaura en un receptor limpio? | RTO/RPO del fixture, hashes y acta | No hay producción |
| G10 | ¿Hay custodia externa, monitoreo, retención y auditoría? | Diseño operativo aprobado | Producción sigue NO-GO |

## 4. Actividades

### 4.1 Fase 10.3A — Evidencia de campo

1. Confirmar autorización y alcance.
2. Ejecutar el manual cPanel y recoger el JSON sanitizado.
3. Ejecutar la utilidad FTPS contra un fixture sintético.
4. Solicitar, por separado, una prueba de denegación de escritura/borrado si el
   propietario la autoriza.
5. Medir tiempo, espacio, cuota e inodos con el fixture.
6. Registrar versiones de PHP, extensiones, OpenSSL, `mariadb-dump` y age.
7. Cerrar y limpiar Cron, script, salidas y fixture remoto.

**Salida:** informe de campo con PASS/FAIL por gate. No se implementa código.

### 4.2 Fase 10.3B — Diseño condicionado

Solo si G1–G5 pasan:

1. Diseñar un adaptador mínimo que use PHP CLI y Cron, sin endpoint web.
2. Definir un directorio privado de trabajo y un archivo de configuración 0600.
3. Resolver cifrado autenticado con una herramienta establecida y una clave
   fuera del hosting; si no existe, detener.
4. Definir exportación de BD consistente y su verificación.
5. Definir publicación atómica o aceptar una limitación documentada.
6. Definir restauración local y hashes de extremo a extremo.
7. Revisar el diseño contra la matriz y los riesgos.

**Salida:** diseño revisado, no implementado. Nada se despliega en esta fase.

### 4.3 Fase 10.3C — Implementación futura

Solo tras aprobar el diseño, con una fase separada y autorización explícita:

- implementar el adaptador;
- ejecutar pruebas de contrato;
- ejecutar un piloto con fixture;
- restaurar en un receptor limpio;
- medir RTO/RPO;
- decidir producción con evidencia.

## 5. Árbol de decisión

```text
G1 autorización
  └─ no → detener
G2 Cron/PHP
  └─ no → contingencia manual; no hay automatización
G3 extensiones/límites
  └─ no → descartar PHP para captura
G4 FTPS
  └─ no → no hay transporte pull
G5 solo lectura
  └─ no → no hay piloto
G6 BD
  └─ no → no hay cobertura de base de datos
G7 cifrado/custodia
  └─ no → no se acepta paquete remoto
G8 atomicidad/recursos
  └─ no → no hay paridad; limitar alcance
G9 restauración
  └─ no → no hay producción
G10 operación
  └─ no → producción NO-GO
```

## 6. Entregables de 10.3

- `docs/releases/phase-10.3-field-report.md` (cuando exista evidencia real).
- JSON sanitizado del diagnóstico, sin rutas ni usuario.
- Reporte FTPS contra fixture, sin contraseña ni CA.
- Matriz actualizada: `UNVERIFIED` → `CONFIRMED`/`UNSUPPORTED` solo con evidencia.
- Acta de restauración del fixture, si G6–G9 avanzan.
- Decisión GO/NO-GO por gate.
- Confirmación de limpieza remota y de `RESOURCE-HOLD`.

## 7. Criterios de parada

Detener y escalar si:

- no hay autorización;
- Cron no ejecuta PHP;
- el diagnóstico queda `blocked` por permisos o extensiones;
- FTPS no valida TLS o no soporta `MLSD`;
- no se puede demostrar solo lectura;
- no hay exportación de BD consistente;
- no hay cifrado aprobado;
- no hay restauración verificable;
- aparece cualquier dato real o credencial en la evidencia;
- el hosting queda con Cron, script o salidas residuales.

## 8. Recomendación

La recomendación es ejecutar **10.3A** como validación de campo y mantener el
flujo actual en local. No se debe prometer un agente PHP ni una fecha de
producción antes de G1–G10. Si G2–G5 fallan, la conclusión será que NEUBOX no
soporta el flujo remoto y que solo queda una contingencia manual documentada.

## 9. Referencias

- [Matriz de dependencias](../architecture/neubox-dependency-matrix.md)
- [Informe de compatibilidad](phase-10.2-compatibility-report.md)
- [Manual cPanel](../operations/neubox-cpanel-diagnostic-runbook.md)
- [Análisis de riesgos](../security/phase-10.2-risk-analysis.md)
- [Criterios de aceptación](../testing/phase-10.2-acceptance-criteria.md)
