# Modelo criptográfico

## Primitivas establecidas

- **age X25519**, implementación oficial empaquetada por Ubuntu: cifrado autenticado del tar completo que contiene archivos, SQL, manifiesto, checksums y log. El formato age utiliza X25519/HKDF y ChaCha20-Poly1305 autenticado en streaming; no se implementan algoritmos propios.
- **Ed25519**, OpenSSL pkeyutl rawin, una clave de firma por agente y versión: firma el descriptor canónico con hash/tamaño del ciphertext, alcance e identificadores de claves. El receptor verifica con cryptography y la recuperación offline con OpenSSL.
- **HMAC-SHA256**, biblioteca estándar: autenticación de cada solicitud sobre método, ruta, cuerpo, agente, credencial, tiempo y nonce. El secreto de transporte es independiente de firma y de descifrado.
- **TLS >=1.2**, cURL con CA verificada, sin -k, redirecciones o proxy implícito. El certificado debe cubrir hostname y cadena.

El receptor no puede descifrar. La clave pública age no autentica al remitente; la firma sí lo autentica y se comprueba antes de descifrar. SHA-256 solo vincula contenido dentro de ese contexto autenticado. El sobre exterior contiene IDs de enrutamiento/tamaño, no metadatos empresariales detallados.

La captura local schema 1 todavía existe en claro en el agente: Fase 2 cifra antes de transferir y no la elimina automáticamente. En un hosting al 90% de uso, la coexistencia del paquete local y ciphertext exige presupuesto real; no se permite omitir cifrado para evitarlo.

## age no está confirmado en NEUBOX

Si age o Ed25519/pkeyutl no están disponibles, el perfil falla. No se ofrece un fallback a gzip, SHA sin firma, cifrado casero ni `openssl enc` CBC/CTR sin autenticación. OpenSSL enc no es una sustitución directa de age AEAD. Alternativas establecidas para una evaluación autorizada posterior incluyen CMS autenticado con una implementación y versión comprobadas o GnuPG con política moderna y verificación de firma; requieren un diseño/protocolo explícito y nuevas pruebas, no una degradación automática. No se afirma compatibilidad de esas alternativas con el proveedor.

## Validación y recursos

Firma/descriptor, tamaño/hash y age se verifican antes de publicar plaintext. Se consume la salida completa de age y su código final; un tar aparentemente válido no basta si falla el último bloque AEAD. Solo se aceptan cinco archivos regulares de nombres cerrados dentro del paquete externo. La publicación de plaintext usa staging propio, fsync y no-replace. Un fallo elimina únicamente ese staging nuevo, nunca el original ni un histórico.

La extracción del tar interno conserva los controles de rutas/enlaces de Fase 1. Se añadieron límites de expansión 4 GiB, 100000 miembros y longitud de ruta 4096. No se interpreta SQL como texto inocuo: solo se importa en el servidor aislado, con cuenta restringida, binary-mode, LOCAL INFILE desactivado y scheduler OFF.

La revisión de dependencias detectó avisos en cryptography 49.0.0 y pip 24.0; se actualizaron a 50.0.2 y 26.3 y se repitió pip-audit sin avisos conocidos en ese entorno. El advisory de PKCS7 no corresponde al cifrado age usado, pero se corrigió igualmente. Esto no constituye auditoría completa de vulnerabilidades del sistema operativo o de imágenes Docker.
