# Compatibilidad con NEUBOX: evidencia y pendientes

No se realizaron conexiones al hosting real, al dominio de referencia ni a bases empresariales. Lo descrito como confirmado en el proveedor procede de la auditoría suministrada por el usuario, no de pruebas de esta implementación.

| Capacidad | Auditoría suministrada de NEUBOX | Laboratorio efectivo | Estado del agente en proveedor |
|---|---|---|---|
| Bash / Cron | Cron funcional, JailShell | Bash 5.2.21, ejecución directa | Bash y restricciones exactas por comprobar |
| GNU tar | 1.34 | 1.35 | Opciones/permisos pendientes de prueba real autorizada |
| gzip | Disponible | 1.12 | Versión y comportamiento por comprobar |
| mariadb-dump | 11.4.13 | 11.4.14 | Normalización DEFINER y privilegios por comprobar |
| Cliente mariadb | No detallado | 11.4.14 | Disponibilidad y opciones por comprobar |
| SHA-256/coreutils | Arquitectura objetivo | coreutils 9.4 | Binarios y opciones por comprobar |
| flock / setsid | No confirmado | util-linux 2.39.3 | Dependencia adicional no comprobada |
| Python 3.12 | No confirmado | 3.12.3 | Dependencia adicional bloqueante para un piloto si falta |
| jq | No confirmado | jq-1.7 | Dependencia adicional no comprobada |
| cURL/HTTPS saliente | Disponible, HTTP 200 auditado | cURL 8.5.0, no transferencias | No implementado transporte |
| PHP | CLI 8.2.36, funciones de procesos restringidas | No requerido | El agente no llama PHP ni evade restricciones |
| SSH/UAPI/SCP/API tokens | SSH sin confirmar, UAPI falló, SCP real sin probar | No usado | No se presupone disponible |

## Condiciones antes de cualquier piloto futuro

1. Autorización separada para diagnóstico mínimo; no forma parte de esta fase.
2. Comprobar Python, jq, flock, setsid, mariadb y todas las opciones usadas bajo JailShell. Si faltan, diseñar un perfil de agente alternativo o acordar dependencias permitidas; no eludir restricciones.
3. Verificar permisos mínimos SQL. Este laboratorio requiere `SELECT` en `mysql.proc` para que mariadb-dump lea definiciones de rutinas. Un hosting compartido puede denegarlo: se debe reportar como bloqueo, nunca respaldar silenciosamente sin rutinas.
4. Determinar cuota individual, espacio disponible real y directorios indispensables. El 90% de utilización auditado impide asumir espacio local suficiente. El formato actual materializa archivos completos y temporales; no es todavía una solución de streaming para espacio limitado.
5. Proteger criptográficamente respaldos reales y establecer destino independiente, autenticación, retención y restauraciones periódicas.
6. Definir una ventana de mantenimiento/consistencia de aplicación, RPO y RTO basados en restauraciones medidas.

**Compatibilidad verificada: solo este laboratorio. Compatibilidad exacta con NEUBOX: no demostrada.** La información de Sede Demo es referencia arquitectónica; no existe configuración ni credenciales reales para ese hosting en el repositorio.

## Fase 2

El [inventario actualizado](neubox-runtime-profile.md) clasifica dependencias y separa captura, transporte y recuperación. age permanece UNVERIFIED y no tiene downgrade plaintext. SHOW CREATE ROUTINE es una alternativa de menor alcance en servidores que lo soportan, no una inferencia a partir del cliente 11.4.13; su migración de laboratorio está preparada y pendiente de ejecución. El [diagnóstico pasivo](../operations/neubox-preflight.md) no se ejecutó en NEUBOX.
