# Rendimiento progresivo — Fase 2

Ejecución: 2026-12-04T16:21:35.044874+00:00.

**Alcance: archivos + tar/gzip + age + firma + HMAC/HTTPS/cURL + descifrado + verificación y restauración de archivos reales. SQL no fue benchmarkeado.** El gate 37 permanece BLOCKED hasta ejecutar performance_docker.py satisfactoriamente.

Datos: 50% ceros, 25% texto repetido y 25% binarios aleatorios. La segunda medición usa los mismos orígenes solo en lectura para conservar las fuentes y reducir consumo adicional. La generación inicial y ambas series se conservan en .lab. Sin red externa ni datos empresariales.

| Original MiB | Comprimido bytes | Cifrado bytes | Crear s | Cifrar s | Transferir s | Verificar s | Descifrar s | Restaurar s | MiB/s | RSS KiB | Disco pico bytes | Estado |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 10 | 2636820 | 2653000 | 0.102 | 0.115 | 0.376 | 0.030 | 0.091 | 0.111 | 6.721 | 62356 | 31592902 | PASS archivos |
| 100 | 26351805 | 26374632 | 0.945 | 0.602 | 1.426 | 0.270 | 0.745 | 1.091 | 17.640 | 62756 | 315210174 | PASS archivos |
| 500 | 131749992 | 131790440 | 5.292 | 3.409 | 8.898 | 1.425 | 5.501 | 5.314 | 14.125 | 62628 | 1575700351 | PASS archivos |
| 1024 | 269823668 | 269900312 | 12.519 | 13.471 | 23.005 | 2.843 | 8.428 | 17.499 | 11.189 | 62912 | 3226977056 | PASS archivos |

## Interpretación

RSS es el high-water del proceso más grande del caso, no el agregado simultáneo ni cgroup peak. Disco es el conjunto completo de trabajo, incluidas fuentes retenidas, muestreado a 100 ms y al final; no solo temporales descartables. Crear excluye generar datos; transferir incluye protocolo, bloques, fsync y finalize; verificar es una verificación adicional del paquete descifrado.

Se comprobaron hashes de los archivos originales y restaurados. Las rutas de recuperación y objetos remotos de cada caso están en phase-2-evidence.json. Los tiempos son de loopback WSL, no ancho de banda real del hosting ni estimaciones de RPO/RTO empresariales.

El script exige espacio real disponible del volumen Windows que respalda WSL, además del espacio Linux, un techo lógico y reserva de 3 GiB; no se intentó llenar un disco. Las pruebas de poco almacenamiento usan presupuesto/quota y permisos simulados. Fuentes e históricos no se eliminan.

## Pendiente SQL/Docker

BLOCKED: no se ejecutó benchmark de creación/restauración MariaDB ni cgroup memory en Docker. El script preparado añade tablas InnoDB de tamaños progresivos y mide GNU time, dump y recuperación real. No se generan cifras para etapas no ejecutadas.
