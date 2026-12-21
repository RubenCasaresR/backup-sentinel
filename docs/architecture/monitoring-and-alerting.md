# Monitorización, RPO y alertas

## 1. Enfoque

La monitorización de Fase 6 es local, administrativa y honesta sobre sus
límites. Solo la API y la base de datos local se comprueban realmente. Los
motores, agentes, almacenamiento declarado, NEUBOX y la verificación de
restauración son simulados o desconocidos.

Un componente ausente o no comprobado se muestra como `UNKNOWN`; nunca se
presenta como saludable por defecto.

## 2. Componentes

`ComponentKind` incluye 13 componentes:

1. `API`
2. `DATABASE`
3. `SCHEDULER`
4. `QUEUE`
5. `BACKUP_ENGINE`
6. `TRANSFER_ENGINE`
7. `VERIFICATION_ENGINE`
8. `RESTORE_ENGINE`
9. `PRIMARY_STORAGE`
10. `SECONDARY_STORAGE`
11. `AGENT`
12. `NEUBOX`
13. `RESTORE_VERIFICATION`

Estados: `HEALTHY`, `SIMULATED`, `UNKNOWN`, `DEGRADED`, `UNAVAILABLE` y
`DISABLED`.

Reglas destacadas:

- `API` y `DATABASE` se comprueban localmente.
- `SCHEDULER` es `SIMULATED` si hay schedules habilitados; sin schedules es
  `UNKNOWN`.
- `QUEUE` es `DEGRADED` si hay trabajos fallidos o en dead-letter.
- Los motores se marcan `SIMULATED` porque solo existen adaptadores simulados.
- `NEUBOX` permanece `UNKNOWN` hasta que se verifiquen credenciales y
  conectividad, algo fuera de esta fase.
- El peor estado de los componentes se calcula con un orden de severidad
  explícito.

Cada comprobación puede persistir una `ComponentHealthSnapshot`. La API devuelve
la última instantánea por componente o un `UNKNOWN` si nunca se comprobó.

## 3. RPO

El RPO se calcula por sistema activo usando el artefacto recuperable más
reciente. Un artefacto es recuperable solo si cumple:

- `encryption_status = ENCRYPTED`;
- `authenticity_status = VERIFIED`;
- `verification_status = VERIFIED`.

La edad se mide desde `last_verified_at` o, si falta, desde `created_at`. El
umbral por defecto es 24 horas:

- `HEALTHY`: edad menor al 75 % del umbral;
- `AT_RISK`: edad entre el 75 % y el umbral;
- `BREACHED`: edad mayor o igual al umbral;
- `NO_BACKUP`: no existe ningún artefacto;
- `UNKNOWN`: existe artefacto, pero no cumple las condiciones recuperables.

El RPO global es el peor estado de los sistemas. Un RPO `BREACHED` eleva el
estado global de monitorización al menos a `DEGRADED`.

Todo el cálculo es simulado y se basa en metadatos persistidos.

## 4. Alertas

Reglas implementadas:

- RPO en riesgo, incumplido o sin respaldo.
- Componente no disponible o degradado.
- Trabajos en dead-letter.
- Ocurrencias perdidas en las últimas 24 horas.

La deduplicación usa `category + title + system_id` entre alertas no resueltas.
Una alerta demo no acredita un incidente real.

Acciones:

- `ACKNOWLEDGE`: pasa una alerta abierta a `ACKNOWLEDGED`.
- `RESOLVE`: requiere evidencia de al menos 5 caracteres y pasa a `RESOLVED`.
- Resolver dos veces devuelve `409 alert_already_resolved`.
- Cada acción se audita.

## 5. Notificaciones

Las alertas pueden generar una notificación `IN_APP` con:

- `channel = IN_APP`;
- `delivery_status = STORED_LOCAL`;
- estado `UNREAD` o `READ`;
- `read_at` al marcarla como leída.

No se envían correos, SMS, webhooks ni mensajes a proveedores. La bandeja es
local y no prueba que una persona haya recibido el aviso.

## 6. Métricas

Las métricas son conteos de registros persistidos:

- sistemas totales/activos;
- trabajos por estado;
- artefactos verificados;
- alertas abiertas;
- notificaciones sin leer;
- trabajos en cola;
- schedules habilitados.

No son telemetría de producción ni series temporales. No hay Prometheus,
Grafana, retención de métricas ni alertas basadas en tasas.

## 7. API

```http
GET  /api/v1/monitoring/components
GET  /api/v1/monitoring/summary
GET  /api/v1/monitoring/rpo
POST /api/v1/monitoring/check
GET  /api/v1/alerts
GET  /api/v1/alerts/{id}
POST /api/v1/alerts
PATCH /api/v1/alerts/{id}
GET  /api/v1/notifications
PATCH /api/v1/notifications/{id}/read
```

`POST /api/v1/monitoring/check` ejecuta comprobaciones locales, persiste
instantáneas y evalúa reglas de alerta. No contacta sistemas externos.

## 8. Límites

- Sin monitorización externa, heartbeats reales, TLS, auth ni RBAC.
- Sin medición real de discos; la capacidad es declarada.
- Sin conectividad NEUBOX validada.
- Sin recuperación real; `RESTORE_VERIFICATION` es simulado.
- Sin notificaciones fuera de la aplicación.
- No apto para operación de producción.
