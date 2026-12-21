# Guía de despliegue local — propuesta futura

## Estado

**Este documento es un diseño operativo; no se ha desplegado en producción.**
El laboratorio actual usa WSL2 con Docker Desktop y material ficticio. No hay
autoarranque, dashboard, alertas ni servicio systemd/Windows implementados. No
apliques estos pasos sin revisar antes el incidente de estabilidad y el hold de
recursos.

Objetivo: un PC de la empresa (Windows + WSL2/Docker Desktop) o un Linux local
descarga respaldos cifrados desde el hosting y los conserva en un disco local
dedicado, sin abrir puertos entrantes ni depender de un servidor propio.

## Topología prevista

```text
Hosting (NEUBOX)          PC local
  almacén FTPS RO   -->   Docker: download-worker
                          Docker: local-recovery (bajo demanda)
                          Volumen local: ciphertext + journal
                          Identidades age: custodia offline
```

- El hosting solo almacena objetos publicados; no ejecuta lógica de Backup
  Sentinel.
- El PC no expone FTPS, HTTPS ni puertos de administración a Internet.
- La recuperación se ejecuta en el mismo PC o en otro con la identidad age.

## Requisitos

### Hardware mínimo propuesto

- CPU x86-64 con 4 hilos; 16 GB de RAM (probado en Ryzen 5 5600G).
- Disco del sistema con espacio para Docker/WSL y VHDX.
- Disco dedicado o externo para el repositorio local; mejor si es distinto del
  disco de trabajo y se puede desconectar.
- SAI/UPS recomendado; el incidente actual hace obligatoria la revisión
  eléctrica antes de un piloto.

### Software

- Windows 10/11 con virtualización habilitada, WSL2 Ubuntu 24.04 y Docker
  Desktop con backend WSL2.
- Python 3.12, `age`, OpenSSL 3 y `flock` dentro de WSL (el bootstrap del
  laboratorio ya los prepara).
- Git no es necesario para ejecutar; sí para conservar el código.
- Reloj sincronizado; la ventana de publicación depende de la hora.

### Presupuesto de recursos

- Núcleo (seed + MariaDB origen + MariaDB restauración + agente): ~2 GB RAM,
  2 vCPU, temporal.
- Perfil local completo: ~3–4 GB RAM si se ejecutan todos los servicios; no
  mantener ambos MariaDB y todos los contenedores activos de forma permanente.
- Benchmark SQL: reservar al menos 4 GB RAM y 4 GiB de disco temporal por
  encima de las fixtures; ejecutar solo con autorización y de forma
  secuencial.
- WSL visible en el equipo de laboratorio: 7.98 GB totales. No ejecutar los
  perfiles local y https-lab a la vez ni benchmarks en paralelo.

## Preparación del host (futura)

Estos pasos **no se ejecutan en la fase actual**:

1. Revisar alimentación, temperatura y estabilidad del equipo; confirmar que no
   hay apagados con el equipo en reposo.
2. Instalar/actualizar Docker Desktop y la distribución WSL2 con autorización
   del responsable. Cambiar límites globales de Docker Desktop es una decisión
   del operador y no forma parte de este repositorio.
3. Copiar el proyecto a una ruta estable de WSL, por ejemplo
   `/home/<usuario>/backup-sentinel`.
4. Crear el entorno y dependencias:

   ```bash
   python3 -m venv .lab/venv
   .lab/venv/bin/pip install -r requirements.txt
   .lab/venv/bin/pip install -r requirements-dev.txt
   ```

5. Preparar el material local (solo laboratorio; no usar claves reales):

   ```bash
   .lab/venv/bin/python scripts/setup_local.py --lab-root .lab/phase21
   .lab/venv/bin/python scripts/bootstrap_local.py --lab-root .lab/phase21
   ```

6. Construir las imágenes del perfil que se vaya a usar:

   ```bash
   docker compose -p backup-sentinel-lab --profile local build
   ```

7. Verificar el perfil sin iniciar cargas:

   ```bash
   docker compose -p backup-sentinel-lab --profile local config --services
   ```

## Repositorio local en disco dedicado

Para producción se prevé:

1. Montar el disco en una ruta estable (por ejemplo `/mnt/backup-sentinel` o una
   letra de Windows traducida a WSL), con permisos para el UID 1000.
2. Configurar `storage.kind=external`, `mountpoint` y una ruta de repositorio
   dentro de ese montaje.
3. Crear `.volume.json` una sola vez con `volume init` y custodiar el
   `volume_id`.
4. Arrancar el trabajador solo si el montaje está presente. El guard falla en
   cerrado si el punto de montaje no existe o si cambia `st_dev`.

No se ha probado la desconexión física del disco. Antes de datos reales, simular
y ensayar: arranque sin disco, desconexión durante una descarga y reconexión.
No crear el repositorio en el filesystem raíz por accidente.

## Arranque y parada

### Manual (recomendado para el piloto)

```bash
docker compose -p backup-sentinel-lab --profile local up -d --wait
docker compose -p backup-sentinel-lab --profile local ps
docker compose -p backup-sentinel-lab --profile local stop
```

El trabajador se ejecuta como servicio de ciclo (`download-worker`) con
`restart: "no"` previsto; no se reinicia solo. Para un arranque operativo hay que
iniciarlo explícitamente y revisar el código de salida.

### Autoarranque (no implementado)

Opciones a evaluar, sin cambios en esta fase:

- Autoarranque de Docker Desktop al iniciar sesión (configuración global del
  usuario) más una tarea programada de Windows que ejecute
  `wsl.exe -d Ubuntu-24.04 --cd /home/<usuario>/backup-sentinel docker compose -p backup-sentinel-lab --profile local up -d --wait`.
- systemd dentro de WSL, si el equipo lo habilita, con una unidad que dependa
  del montaje del disco.
- En Linux nativo, unidad systemd con `RequiresMountsFor=` y `Restart=on-failure`
  acotado.

Cualquier autoarranque debe incluir: comprobación del volumen, espera de la red,
reintentos acotados con backoff, alerta si falla y prohibición de crear el
repositorio si el disco no está montado.

### Suspensión, apagado y pérdida de energía

- Suspender Windows puede congelar Docker y la descarga; al reanudar, el
  trabajador reanuda desde el último offset durable.
- Un apagado limpio debe ejecutar `docker compose stop`; si no, el journal y los
  fsync permiten reconciliar, pero no hay garantía física.
- Un corte eléctrico puede dejar temporales o un VHDX inconsistente. El
  trabajador no publica parciales; el operador debe revisar `.incomplete/` y
  `verify-local` antes de continuar.
- No se ha probado un corte real en este equipo; el incidente de apagados sigue
  abierto.

## Descarga atrasada y acumulación

Si el PC estuvo apagado, el hosting conserva los objetos publicados. Al arrancar,
el trabajador lista el directorio, omite los objetos ya verificados y descarga
los pendientes hasta `max_pending`. No hay prisa por descargar: la retención
remota depende de la cuota del hosting y del presupuesto del productor.

Riesgo: el hosting no se limpia automáticamente. El ACK es local y no autoriza
borrado. Si el productor se queda sin cuota, las nuevas capturas fallan; el
operador debe aumentar cuota o archivar objetos **con un procedimiento manual
autorizado**. No borrar objetos remotos sin verificar antes la copia local.

## Claves y recuperación

- Identidad age privada: solo en el PC local, en un volumen/montaje de
  recuperación; nunca en el productor, hosting, worker ni repositorio Git.
- Clave de firma del productor: solo en el productor; el worker tiene la
  pública.
- Clave de ACK: en el worker; su privada no debe salir del host.
- Archivo de confianza de recuperación (`restore.cnf`): contiene destino,
  identidad y opciones SQL; 0600.
- Custodia: copia offline de identidades y configuración de confianza, en medios
  separados; probar restauración antes de necesitarla.
- Pérdida de la identidad age = imposibilidad de descifrar los objetos
  almacenados. Pérdida de la clave de firma = no se pueden producir paquetes
  verificables nuevos (los históricos siguen verificándose con la clave
  pública).
- No hay escrow, HSM ni recuperación corporativa de claves implementados.

## Restauración del propio Backup Sentinel

Hoy **no está implementada**. Para un piloto, conservar fuera del equipo:

- Copia del repositorio Git (o archivo) y del entorno de dependencias.
- `compose.yaml`, configuración de política, certificados públicos y scripts.
- Claves públicas de firma/ACK y una copia offline de las identidades age.
- Documentación y el inventario de volúmenes.

Orden de recuperación propuesto: host operativo → Docker/WSL → proyecto →
dependencias → claves → volumen del repositorio → `verify-local` → recuperación
de datos. Sin ese orden y sin pruebas periódicas, un fallo del PC puede dejar
los respaldos inaccesibles.

## Verificación y alertas

- `sentinel-pull verify-local` debe ejecutarse periódicamente y tras cualquier
  apagado no limpio.
- Revisar `events.log` y el estado del journal; un objeto `rejected` requiere
  intervención.
- **No hay alertas implementadas.** Opciones futuras: tarea programada que
  revise el código de salida, el espacio libre y la antigüedad del último objeto
  verificado, y notifique por un canal local/LAN aprobado.
- **No hay dashboard.** Cualquier panel futuro debe escuchar solo en loopback o
  en una LAN autorizada, con autenticación; nunca exponerse a Internet.

## Protección contra ransomware

Medidas previstas, no implementadas por completo:

- Repositorio en disco separado y, cuando sea posible, desconectado tras la
  descarga; montaje de recuperación en solo lectura.
- Copia offline/inmutable adicional de los objetos y de las claves.
- El trabajador no tiene API de borrado y `cleanup` remoto está deshabilitado,
  pero puede escribir en el repositorio: no es WORM.
- EDR y cuentas sin privilegios en Windows; no ejecutar Docker como
  administrador salvo instalación.
- Probar la restauración desde la copia offline, no solo desde el repositorio
  activo.

## Lista de verificación previa a datos reales

- [ ] Incidente de apagados diagnosticado y cerrado.
- [ ] Fuente/SAI y temperaturas verificadas.
- [ ] Pruebas A–H completadas, incluidas Docker SQL y benchmark 1 GiB.
- [ ] Disco dedicado montado, con identidad de volumen y permisos correctos.
- [ ] Prueba de desconexión/reconexión del disco.
- [ ] Claves custodiadas offline y restauración ensayada.
- [ ] Autoarranque, alertas y copia del propio Backup Sentinel definidos.
- [ ] Auditoría de dependencias y revisión de seguridad completadas.
- [ ] Retención y procedimiento manual de archivo aprobados.

Ver [modo ligero](light-mode.md), [plan escalonado 2.1.1](../testing/phase-2.1.1-staged-test-plan.md)
y [modelo de amenazas local](../security/local-threat-model.md).
