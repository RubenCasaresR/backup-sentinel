# Modelo de seguridad del almacenamiento — Fase 4

## Alcance

Modelo para el motor administrativo local de almacenamiento y catálogo. No
sustituye el modelo de seguridad de Fase 2.1 ni el análisis de la API. Desde
Fase 7 la API aplica autenticación, RBAC y CSRF; sigue siendo local, no apta para
producción y sin operaciones reales.

## Activos

- Metadatos de ubicaciones, artefactos y copias.
- Archivos pequeños autorizados dentro de raíces configuradas.
- Alertas, informes de reconciliación y eventos de auditoría.
- Evidencias históricas de fases anteriores.

## Actores y fronteras

- Operador local autenticado con acceso al host WSL.
- API local en proceso, con sesión/RBAC pero sin TLS.
- Sistema de archivos y raíces configuradas.
- Disco externo o montaje simulado.
- Futuro lector de catálogo/frontend, aún no implementado.

## Amenazas y controles

| Amenaza | Control en Fase 4 | Límite |
|---|---|---|
| Traversal o ruta absoluta | Referencia relativa validada y raíz autorizada | No sustituye aislamiento del host |
| Symlink hacia fuera de la raíz | Rechazo de symlinks en raíz y componentes | Carrera TOCTOU no auditada formalmente |
| Dispositivo incorrecto | Identidad declarada comparada con marcador/`st_dev`; bloqueo | Solo simulación y rutas locales |
| Suplantación de archivo | Tamaño y SHA-256 contra catálogo | SHA-256 no autentica origen |
| Huérfano malicioso | No se adopta; se reporta para revisión | El operador puede adoptarlo manualmente |
| Copia en el mismo disco | Se advierte en documentación; no se valida independencia física | Riesgo residual |
| Borrado por retención | Solo dry-run; `403` si se pide ejecutar | No hay aprobación de dos personas |
| Agotamiento de disco | Umbrales, reserva mínima y bloqueo de escrituras | No reserva espacio a nivel de kernel |
| Fuga de secretos | No se leen claves; credenciales siguen write-only | Auditar logs y permisos del host |
| Modificación de auditoría | Append-only por API | No hay WORM ni firma de eventos |

## Controles de archivos

- Directorios de ubicación con modo 0700 cuando los crea el motor.
- Archivos de copia temporales privados y publicación sin sobrescritura.
- `fsync` de archivo y directorio tras publicar.
- Verificación de tamaño/SHA-256 antes de marcar una copia como `VERIFIED`.
- Rechazo de referencias con sufijos `.part`/`.incomplete` en reconciliación.

## Riesgos residuales

- La comprobación de cliente local no es autenticación; desde Fase 7 se exige
  además una sesión con permiso `storage.write`.
- Sin TLS ni rate limiting general.
- Sin análisis antivirus, cuotas por proceso ni aislamiento de disco.
- Sin pruebas de fallo físico, corrupción del VHDX o pérdida eléctrica.
- El catálogo no es una cadena de custodia forense.
- Las capacidades simuladas no son mediciones reales.

## Recomendaciones antes de producción

Añadir TLS y límites de red; validar permisos y unidades reales; usar
dispositivos independientes; añadir firmas de manifiesto y verificación
criptográfica; diseñar aprobación y doble control para retención real; probar
fallos físicos y recuperación; y realizar revisión de seguridad externa.
