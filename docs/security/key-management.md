# Gestión de claves, rotación y pérdida total

## Separación de roles

| Material | Agente | Receptor | Recuperación/offline |
|---|---|---|---|
| Destinatario público age | Sí | ID visible | Inventario público |
| Identidad privada age v1/v2 | **No** | **No** | Sí, 0600 |
| Clave privada Ed25519 del agente | Solo la propia, 0600 | No | Escrow opcional de firma por política |
| Claves públicas de firma históricas | La propia | Por agente | Trust store fijado offline |
| Secreto HMAC por credencial | Solo el propio | Registro privado | No requerido para descifrar |
| CA/certificado TLS público | Sí | Sí | Inventario de confianza |
| Clave TLS del receptor | No | Sí | Custodia central separada |
| CA privada del laboratorio | No | No | `.lab/phase2/offline`, no montada |

Las claves son ficticias aleatorias, generadas por age-keygen/OpenSSL/secrets; no se codifican valores privados en fuentes, argv o logs. Las rutas de archivos no son el contenido secreto. Directorios 0700, archivos 0600. `.lab` y extensiones de claves se excluyen de Git y del build context.

## Rotación

1. Generar nueva identidad age fuera del agente y asignarle un key ID nuevo; distribuir únicamente el destinatario público.
2. Usar el nuevo destinatario en capturas nuevas. Conservar las identidades antiguas mientras exista cualquier histórico que las necesite. No recifrar ni sobrescribir un histórico silenciosamente.
3. Para firma, generar Ed25519 nuevo por agente, registrar pública e ID, cambiar la configuración del remitente y retirar la autorización de la clave anterior para nuevas recepciones. El trust store offline conserva públicas históricas para verificar respaldos existentes.
4. Para transporte, crear credencial/HMAC nuevo, distribuirla por canal administrativo y revocar la anterior en el registro. La revocación se aplica a solicitudes posteriores; no borra backups ya recibidos. Las sesiones idempotentes no dependen del ID antiguo de credencial.

Las pruebas ejercitan destinatario/firma v2, recuperación con v1 histórica, clave incorrecta, credencial revocada y continuación con credencial v2. La configuración de claves es administración de archivos, no una API administrativa implementada.

## Recuperación si se pierde toda la plataforma central

Antes de un piloto real deben existir **dos copias offline independientes** de las identidades históricas de recuperación, el inventario key ID/destinatario, el trust store de claves públicas de agentes y una copia verificable de código/documentación. Custodios y ubicaciones deben ser distintos del VPS y del almacenamiento de backups. Mantener los kits cifrados con una herramienta establecida y comprobar su apertura en un entorno limpio; la contraseña/llave del kit no puede vivir solo en la plataforma perdida.

En un host de recuperación limpio: recuperar el kit offline y una copia del repositorio cifrado; validar el inventario confiable de claves públicas; elegir la identidad histórica según encryption_key_id; ejecutar `sentinel-remote recover`; luego `backup-sentinel verify` y `restore` con credenciales nuevas de una instancia independiente. No se necesitan el agente original, HMAC, base de catálogo, clave TLS antigua ni SQLite del receptor para descifrar un directorio completo.

La entrega demuestra recuperación del paquete con material separado por directorios/mounts, no custodia física externa real. No se escribieron claves fuera del directorio autorizado ni se contrataron medios/servicios. Sin copias de claves offline efectivas, perder todas las identidades age hace irrecuperables los datos; no existe puerta trasera ni restablecimiento administrativo de ese cifrado.
