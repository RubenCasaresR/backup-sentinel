# ADR-0001 — Arquitectura local-first con descarga pull

- Estado: aceptada para Fase 2.1; aceptación final pendiente de pruebas.
- Fecha: 2026-12-07.
- Contexto: Fase 2 usaba envío push desde el agente hacia un receptor HTTPS. El
  sitio remoto simulaba NEUBOX; el receptor no puede decidir cuándo se recupera
  el sitio local y expone un servicio entrante. Además, el incidente de
  estabilidad del equipo obliga a operar con presupuestos de recursos menores.

## Decisión

El sitio local inicia la recuperación mediante un trabajador que descarga por
FTPS con TLS obligatorio desde un directorio de solo lectura del hosting. El
productor cifra con age y firma con Ed25519; el paquete se publica sin reemplazo.
El trabajador verifica identidad, metadatos canónicos, firmas, antigüedad,
tamaño, cuota y hash antes de promover el cifrado a un repositorio local con
journal SQLite. La limpieza remota no se implementa; el ACK lleva
`cleanup_authorized=false`.

## Alternativas descartadas

1. **Mantener push HTTPS como flujo principal**: el sitio remoto controla el
   inicio y necesita un servicio entrante; no cumple el objetivo local-first.
2. **FTP claro o TLS opcional**: permite lectura/manipulación en tránsito.
3. **Borrado remoto automático tras el ACK**: destruye la copia de custodia y
   complica la recuperación ante corrupción local.
4. **Descarga directa a la base de datos**: elimina el paso de verificación y
   publicación durable; impide la recuperación offline.
5. **Dependencia de un proveedor cloud**: fuera de alcance y de las restricciones
   de datos ficticios y operación local.

## Consecuencias

- El sitio local debe tener un proceso y credenciales FTPS; el hosting solo
  sirve archivos cifrados y no necesita claves privadas age.
- La reanudación depende de REST o de reinicio seguro; ambos conservan la
  integridad y no promueven parciales.
- El repositorio local crece sin retención automática; la cuota y la reserva de
  disco deben dimensionarse antes de operar.
- La disponibilidad del hosting se convierte en una dependencia de la descarga,
  no de la captura; el productor puede seguir publicando objetos.
- El incidente de estabilidad del equipo limita la ejecución de pruebas y el
  benchmark; la aceptación queda condicionada a la revisión de hardware.

## Referencias

- [Arquitectura local-first](../architecture/local-first-architecture.md)
- [Plan de pruebas 2.1](../testing/phase-2.1-test-plan.md)
- [Modo ligero](../operations/light-mode.md)
- Código: `sentinel_pull/`, `infrastructure/lab/ftps_server.py`, `compose.yaml`.
