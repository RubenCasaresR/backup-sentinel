# Incidente de estabilidad del equipo — trabajo pausado

El usuario informa que la computadora se apaga al reanudar el trabajo. La causa
no está confirmada: no se atribuye a Docker, memoria, temperatura o alimentación
sin evidencia adicional.

## Contención realizada

- Se detuvieron todos los contenedores del proyecto `backup-sentinel-lab` mediante
  `docker compose ... stop`; no se eliminaron contenedores, volúmenes ni datos.
- Se comprobó que no quedan procesos `scripts/benchmark_job.py` ni
  `scripts/performance_docker.py` ejecutándose.
- Se activó `.lab/phase21/RESOURCE-HOLD`. El supervisor rechaza nuevos benchmarks
  mientras exista ese marcador, tanto en modo start como supervise.
- No se reiniciará el laboratorio completo ni se lanzarán cargas en segundo
  plano hasta aclarar el incidente y recibir autorización explícita del usuario.

## Observaciones, no diagnóstico

La consulta ligera de Windows mostró aproximadamente 16 GB de RAM física y
3.35 GiB libres en ese momento. No representa el consumo máximo durante la
prueba ni prueba que la memoria haya causado el apagado. Hubo indisponibilidad
intermitente del daemon Docker; esto tampoco demuestra si se apagó Windows,
reinició Docker o se detuvo WSL.

Los checkpoints actuales contienen pruebas SQL de 10, 100 y 500 MiB aprobadas.
No se considera aprobada la prueba de 1 GiB ni se ejecutará de nuevo por ahora.
Se preservan las fuentes, los históricos cifrados, las líneas base y las
evidencias previas.

Siguiente paso: distinguir apagado/reinicio completo, pantalla azul o caída de
Docker/WSL. Después revisar evidencia del sistema de forma no destructiva y
acordar un presupuesto de recursos menor antes de reactivar pruebas.

## Aclaración y consulta ligera de Windows

El usuario confirmó un apagado completo, similar a un corte de corriente. Se
consultaron únicamente eventos del sistema y metadatos básicos, sin generar
carga de prueba ni cambiar configuraciones:

- Kernel-Power 41 en 2026-12-04 a las 12:35:37, 12:25:38 y 11:41:36, hora local
  de Windows. En esos eventos BugcheckCode=0, PowerButtonTimestamp=0,
  LongPowerButtonPressDetected=false y SleepInProgress=0.
- EventLog 6008 registra cierres inesperados; los registros consultados mencionan
  12:25:50 y 12:21:46 como horas de cierres anteriores.
- No aparecieron eventos WHEA en la ventana consultada de dos días. La ausencia
  de esos eventos no descarta un fallo de hardware.
- Windows identifica un equipo de escritorio, Gigabyte B550 AORUS ELITE AX V2.

Estos datos confirman un cierre no limpio, pero no identifican su causa. Un
BugcheckCode cero no demuestra por sí solo ausencia de un fallo crítico ni
diagnostica una fuente defectuosa. Alimentación, protecciones térmicas y otros
fallos de hardware/firmware deben investigarse sin repetir la carga que provoca
los apagados. La pausa continúa activa.

## Detalle confirmado por el usuario

- Los apagados comenzaron únicamente con las pruebas de Backup Sentinel.
- Al apagarse, permanecen encendidas algunas luces de la placa base.
- Para volver a encender hay que esperar o desconectar y reconectar la corriente.
- El equipo es un escritorio con Ryzen 5 5600G, gráficos integrados, 16 GB de
  RAM y placa Gigabyte B550 AORUS ELITE AX V2; se desconoce el modelo de fuente.

El patrón es compatible con una protección del sistema de alimentación
activándose bajo carga, con alimentación de espera (habitualmente 5VSB) aún
presente. No confirma que la fuente sea la causa. Se recomendó revisión técnica
de alimentación y refrigeración y una prueba con una fuente compatible conocida
en buen estado, sin abrir la fuente ni cambiar BIOS/voltajes.

## Cambios de contención posteriores

- `compose.yaml` ahora agrupa la pila local-first tras el perfil `local` y el
  receptor HTTPS tras `https-lab`. Un `docker compose up` sin perfil solo
  levanta el núcleo de Fase 1 (`seed`, `source-db`, `restore-db`, `agent`), lo
  que reduce el arranque accidental de servicios pesados.
- `tests/docker_phase21.py`, `tests/docker_phase2.py` y
  `scripts/performance_docker.py` declaran el perfil que necesitan al invocar
  Compose. Los benchmarks siguen bloqueados por el marcador.
- Se añadió [operación en modo ligero](../operations/light-mode.md) con niveles
  de arranque, disciplina de recursos, condiciones de parada inmediata y
  criterios para retirar el bloqueo.
- Se verificó estáticamente el modelo de Compose y la sintaxis de los 48
  archivos Python y de los scripts Bash; no se iniciaron contenedores.

Las evidencias previas, los históricos cifrados y el repositorio local se
conservan. El benchmark de 1 GiB y los casos Docker SQL 25/26/30 siguen sin
ejecutarse.
