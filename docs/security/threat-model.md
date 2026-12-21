# Amenazas y límites de Fase 2

Activos: datos y metadatos cifrados, autenticidad del agente, secretos HMAC/firma/recuperación, journal, disponibilidad y evidencia de recuperación. Solo datos ficticios. Código, registro administrativo y UID del operador son de confianza; cliente, red y entradas HTTP no lo son.

| Amenaza | Control / evidencia |
|---|---|
| Lectura o alteración en tránsito | TLS verificado, age AEAD y firma de ciphertext |
| Cualquiera que conoce la clave pública age envía un falso respaldo | Firma Ed25519 independiente por agente |
| Replay / duplicación accidental | HMAC de contexto/cuerpo, ventana temporal, nonce persistente; idempotencia separada |
| Acceso cruzado / traversal | Filtro agente en consultas, IDs cerrados, UUID canónicos, scope de sistema, repositorio por principal |
| Bloques alterados, faltantes o duplicados distintos | Hash real del cuerpo, tamaño/índice, journal y hash final firmado |
| Caída/reinicio/ACK perdido | Datos fsync antes de offset, journal FULL, reconciliación tras rename, consulta idempotente |
| Agotamiento de capacidad | Reserva por objeto, máximo de sesiones, payload/bloques/metadatos/temporales, deadline y concurrencia |
| Comandos en SQL / tar malicioso | Firma antes de descifrar, nombres externos cerrados, validación interna, cliente SQL restringido |
| Exposición de claves privadas de recuperación | No montadas en remitentes ni receptor; permisos y exclusiones |
| Borrado por API | No existe DELETE de completos; cancelar retiene reserva y datos |

## Riesgos residuales

- Un agente comprometido puede firmar una captura incorrecta o dañina dentro de su scope. La firma autentica origen, no calidad ni inocuidad del SQL.
- Administrador Docker/host o UID con escritura puede borrar ciphertext/journal o robar claves de sus mounts. No hay WORM, Object Lock, HSM ni aislamiento físico real.
- Cuotas lógicas, memoria de contenedores y límites globales no dan equidad fuerte de CPU/red por agente ni HA frente a DoS. No hay rate limiter distribuido, catálogo ni orquestación multi-nodo.
- Las capturas originales en claro se retienen en el origen del laboratorio. No hay streaming directo de captura a cifrado ni eliminación automática de fuentes.
- No hay consistencia simultánea web/BD, captura de ACL/xattrs/UID originales ni garantías ante DDL concurrente. Inventarios pueden ser costosos en tablas grandes.
- fsync y tests de SIGKILL no prueban apagón físico, durabilidad del VHDX ni persistencia de otra región.
- El aislamiento de mounts y los 39 casos originales están pendientes de Docker; no se declara ausencia demostrada de regresiones SQL.
- No se comprobó compatibilidad en NEUBOX, cuota real, POST/PUT grandes, syscall o custodia externa de claves. No usar en producción.
- El contenedor heredado `agent` conserva credenciales SQL de restauración ficticias para ejecutar intactos los 39 tests originales; no conserva identidad privada age. Un despliegue real debe separar también esas credenciales de la captura. El rol `remote-recovery` ya demuestra el diseño de recuperación sin montar el origen, pendiente de verificación Docker.

Bandit se ejecuta sin suprimir reglas y conserva findings. Los tres avisos de construcción SQL se revisan: literales de nombres se codifican a hex y los identificadores se delimitan escapando backticks; valores de HTTP nunca se insertan en esas consultas. Los avisos de subprocess/exec corresponden a binarios declarados y argv sin shell. El PATH del operador debe ser confiable. No se presenta el escaneo como limpio; los resultados y su triage se publican en el informe de pruebas.
