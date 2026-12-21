# Modelo de amenazas local-first — Fase 2.1

## Alcance

Protege un despliegue **local** que descarga respaldos de un hosting remoto
(NEUBOX o equivalente) y los conserva cifrados en un repositorio local. No cubre
un servicio SaaS, una plataforma administrativa ni datos reales de producción:
todo el material actual es ficticio y de laboratorio.

Activos principales:

- Datos de archivos y SQL en el hosting de origen.
- Paquetes `payload.age` en tránsito y en el repositorio local.
- Claves de firma Ed25519 del productor y clave de ACK del trabajador.
- Identidades age privadas de recuperación.
- Credenciales FTPS y archivos de opciones SQL.
- Journal, eventos, evidencias y configuración de política.
- El propio host Windows/WSL2, Docker Desktop y el VHDX.

## Fronteras de confianza

1. **Hosting**: un administrador del hosting o una cuenta comprometida puede
   leer, alterar, borrar o dejar de servir objetos.
2. **Red**: el canal FTPS cruza una red no confiable hasta el hosting.
3. **Host local**: malware, ransomware o un operador con privilegios puede
   modificar el repositorio, el journal y los binarios.
4. **Docker/WSL2**: Docker Desktop y el kernel/almacenamiento de WSL son parte
   de la base de confianza; no se asume aislamiento frente a un host
   comprometido.
5. **Operador**: ejecuta capturas, descargas y recuperaciones; puede equivocarse
   al elegir destinos o al limpiar.

## Amenazas y controles

| # | Amenaza | Control implementado | Estado | Riesgo residual |
|---|---|---|---|---|
| 1 | Manipulación de paquetes en el hosting | Firma Ed25519 de descriptor y publicación; SHA-256 del ciphertext; JSON canónico; verificación antes de publicar | RUNTIME VERIFIED pre-pausa (12, 13, 34; Fase 2 39) | El hosting puede borrar o retener objetos: DoS, no falsificación |
| 2 | Rollback a un paquete antiguo válido | Secuencia única por agente/sistema; `descriptor_sha256`; ventana temporal | RUNTIME VERIFIED pre-pausa (14) | Un rollback completo del hosting a un estado anterior y coherente no se detecta sin ancla externa monotónica |
| 3 | Path traversal o nombres maliciosos | UUID canónico; raíz remota absoluta sin `..`; jaula FTPS; bundle exacto; extracción con validación de miembros y symlinks | RUNTIME VERIFIED pre-pausa (12, 24; Fase 1) | Ninguno conocido en el flujo probado; revisar tras cambios |
| 4 | MITM o TLS degradado | TLS 1.2+ en control y datos; CA del laboratorio; hostname; sin FTP claro ni `-k`; rechazo de canal de datos claro | RUNTIME VERIFIED pre-pausa (01–05, 31) | CA y certificados de laboratorio; no se probó CA empresarial ni pinning |
| 5 | Credenciales FTPS robadas | Archivos 0600; hashes PBKDF2 en el servidor; no se registran secretos; cuentas separadas por agente; revocación por `enabled` | RUNTIME VERIFIED pre-pausa (05, 27, 33) | Sin MFA, sin rate limiting en el servidor de laboratorio, sin bóveda de secretos |
| 6 | Robo de clave de firma | Clave privada solo en el productor; el trabajador solo tiene claves públicas; rotación v1/v2 | PARTIAL | Una clave comprometida puede firmar paquetes maliciosos válidos; no hay HSM ni custodia externa |
| 7 | Robo de identidad age | Identidad privada solo en `recovery-keys` del sitio local; nunca en productores, FTPS ni worker | RUNTIME VERIFIED pre-pausa (Fase 2 10; montajes) | Archivos planos 0600 sin passphrase en el laboratorio; compromiso del host permite descifrar lo almacenado |
| 8 | Ransomware o borrado local | Journal y publicación sin reemplazo; `cleanup` remoto deshabilitado; recuperación montada en solo lectura | PARTIAL | El trabajador escribe en el repositorio; no hay WORM, snapshots ni copia offline automática |
| 9 | Agotamiento de disco/cuota | `max_bytes`, `reserve_bytes`, límites de objeto, `max_pending`, presupuesto de staging, límites FTPS | RUNTIME VERIFIED pre-pausa (16, 17; Fase 2 26, 27) | Sin alertas; un disco lleno detiene la descarga; el hosting puede bloquear nuevas capturas |
| 10 | Replay de solicitudes HTTPS (componente heredado) | HMAC, nonce persistente, ventana ±120 s, TTL, unicidad | RUNTIME VERIFIED pre-pausa (11–16; 47 PASS global) | No aplica al flujo FTPS pull; se conserva como legado |
| 11 | Fuga de secretos en logs | stdout/stderr acotados; eventos sin credenciales; errores genéricos; prueba específica | RUNTIME VERIFIED pre-pausa (27, Fase 2 34) | Logs del sistema/Docker pueden contener metadatos; no hay redacción centralizada |
| 12 | Cadena de suministro | Imágenes por digest; locks de Python; auditoría Bandit/pip-audit planificada | PARTIAL | No se ejecutó pip-audit en esta fase; las imágenes base pueden cambiar aguas arriba |
| 13 | Error del operador | Publicación sin reemplazo; destinos nuevos; restauración aislada; política de raíces disjuntas | RUNTIME VERIFIED pre-pausa (Fase 1; 24) | La limpieza manual o el montaje de un disco equivocado siguen siendo riesgos |
| 14 | Frontera Docker/WSL | Red interna sin puertos publicados; `cap_drop`, `no-new-privileges`, `read_only`, UID 1000; `seed` root de vida corta con capacidades limitadas | STATICALLY VERIFIED (Compose) | Docker Desktop y WSL son confianza del host; no hay aislamiento frente a root del host |
| 15 | Restauración del propio Backup Sentinel | No implementada | NOT IMPLEMENTED | Pérdida del proyecto, configuración o claves impediría recuperar |

## Supuestos

- El host y Docker Desktop no están comprometidos.
- La CA, claves y certificados de laboratorio no se usan en producción.
- El operador protege los archivos privados y no los copia a repositorios
  públicos.
- La hora del sistema es razonablemente correcta; la ventana temporal no es una
  defensa fuerte contra un reloj manipulado.

## Riesgos aceptados en laboratorio

- Claves privadas en archivos planos bajo `.lab/`, ignorados por Git.
- Servidor FTPS de laboratorio sin rate limiting ni hardening de producción.
- Almacenamiento en el mismo host físico; no hay copia geográfica.
- Sin dashboard, alertas ni automatización de retención.
- Sin prueba de apagón eléctrico real ni de desconexión física de disco.

## Recomendaciones antes de datos reales

1. Revisar alimentación/refrigeración del equipo y estabilizar el host.
2. Custodia offline de identidades age y claves de firma; evaluar HSM o
   contenedor cifrado con passphrase.
3. Copia inmutable/offline del repositorio y prueba de restauración completa.
4. Endurecer el servidor FTPS real (rate limiting, cuentas dedicadas, cuotas).
5. Automatizar alertas locales y verificación periódica `verify-local`.
6. Ejecutar la auditoría de dependencias y revisar hallazgos.
7. Probar restauración del propio Backup Sentinel desde una copia independiente.
8. Documentar y ensayar el procedimiento de rotación y recuperación de claves.

Ver [arquitectura local-first](../architecture/local-first-architecture.md),
[protocolo pull](../architecture/pull-transfer-protocol.md) y
[almacenamiento local](../architecture/local-storage-design.md).
