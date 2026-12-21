# Almacenamiento remoto simulado

El receptor escribe en una raíz independiente de las fuentes. En Docker se monta `.lab/phase2/remote` únicamente en receptor (RW) y recuperación (RO), nunca en agentes. Elegir bind privado facilita inspección y recuperación offline sin copiar claves a imágenes; sigue siendo almacenamiento del mismo host físico, no una copia geográfica.

```text
remote/
  journal.sqlite (+WAL)
  events.log
  incoming/UUID                # reservas temporales de bloque
  incomplete/session-UUID/     # ciphertext parcial + descriptor/firma
  complete/agent/system/object-UUID/
    payload.age
    transfer.json
    transfer.sig
    receipt.json
```

Cancelados permanecen incompletos y marcados en journal; el directorio `cancelled/` queda reservado para cuarentena manual, sin movimientos automáticos. Solamente complete es publicable. No existe API de borrado ni retención automática. Los históricos no se sobrescriben.

## Contrato de objetos

`storage/contracts.py` define ObjectKey validado e interfaz CipherRepository: `publish_verified(staged_directory,key) -> locator`, `locate(key) -> locator`. LocalCipherRepository implementa publicación POSIX durable sin reemplazo; la máquina de sesiones pertenece al receptor, no al repositorio de objetos. El locator es opaco en el contrato. LocalStore utiliza rutas porque es el adapter POSIX; un adapter remoto requerirá su reconciliación/recibos y descarga a staging, sin cambiar el protocolo del agente ni el formato cifrado.

Un futuro adapter S3 deberá realizar escritura condicional, verificar recibos/checksums y distinguir upload multipart de commit final. Un adapter Restic deberá registrar snapshot/repositorio y su verificación; no se declara que un archivo age sea ya un repositorio Restic.

## Durabilidad y límites

Se usa fsync de contenido/directorios y renameat2 RENAME_NOREPLACE, con journal SQLite FULL. No se confunde rename atómico con fsync ni con resistencia física a apagones. La prueba de crash después de rename verifica reconciliación lógica; no es una prueba de fallo del disco, VHDX o proveedor.

No hay inmutabilidad empresarial: un administrador del host o el UID del receptor con acceso al filesystem puede modificar/borrar los datos y el journal. El rechazo de DELETE de completos no es WORM/Object Lock. Se requerirán otra cuenta/fallo físico, política inmutable y pruebas de recuperación antes de datos reales.

## Compresión y deduplicación

Los artefactos gzip reducen bytes según compresibilidad. age usa aleatoriedad y cifra el paquete completo: dos capturas iguales no producen ciphertext idéntico; comprimir/cifrar antes de Restic/S3 disminuye considerablemente la deduplicación por contenido. La futura integración debe decidir si deduplica dentro de un repositorio cifrado confiable (por ejemplo Restic) o almacena sobres independientes; no prometer simultáneamente deduplicación óptima de ciphertext y aislamiento extremo de claves.
