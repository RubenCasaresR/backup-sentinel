# Operación en modo ligero — incidente de estabilidad

## Contexto

El usuario reportó apagados completos del equipo durante las pruebas de Backup
Sentinel. El equipo necesita esperar o desconectar la corriente para volver a
encender, y quedan encendidas algunas luces de la placa. La causa no está
confirmada; ver [registro del incidente](../testing/phase-2.1-resource-incident.md).

Mientras `.lab/phase21/RESOURCE-HOLD` exista:

- No se ejecutan benchmarks ni `scripts/benchmark_job.py`.
- No se reinicia el laboratorio completo ni se lanzan cargas en segundo plano.
- No se cambian límites de WSL, BIOS, voltajes ni configuraciones globales como
  supuesto remedio.
- Se conservan fuentes, históricos cifrados, repositorio local y evidencias.
- Se permite trabajo estático: revisar y editar código, ejecutar comprobaciones
  de sintaxis, actualizar documentación y validar Compose sin arrancar servicios.

## Niveles de arranque

El laboratorio ya no levanta todo por defecto. Los servicios pesados están detrás
de perfiles explícitos de Compose.

### Nivel 0 — sin contenedores (predeterminado durante la pausa)

```bash
bash -n agent/bin/backup-sentinel agent/bin/sentinel-publish agent/bin/sentinel-remote
.lab/venv/bin/python -c "import ast,pathlib; [ast.parse(p.read_text()) for p in pathlib.Path('.').rglob('*.py') if '.lab' not in p.parts]"
docker compose -p backup-sentinel-lab config --quiet
docker compose -p backup-sentinel-lab ps -a
pgrep -af '[b]enchmark_job|[p]erformance_docker' || true
```

`config` valida el modelo de Compose sin contactar al daemon. `ps -a` solo
consulta estado. No iniciar nada mientras el incidente siga abierto.

### Nivel 1 — núcleo Fase 1

```bash
docker compose -p backup-sentinel-lab up -d --wait
docker compose -p backup-sentinel-lab ps -a
```

Levanta únicamente `seed` (termina), `source-db`, `restore-db` y `agent`.
Son dos MariaDB y un agente Bash/Python; es el nivel mínimo para reproducir la
regresión de Fase 1.

Detener conservando datos:

```bash
docker compose -p backup-sentinel-lab stop
```

### Nivel 2 — pila local-first (Fase 2.1)

```bash
docker compose -p backup-sentinel-lab --profile local up -d --wait
docker compose -p backup-sentinel-lab --profile local ps -a
```

Añade `agent-b`, `publisher-a`, `publisher-b`, `ftps`, `download-worker` y
`local-recovery`. Los publicadores y agentes están en reposo (`sleep infinity`);
el trabajador descarga un objeto por ciclo cada 30 segundos. No ejecutar este
nivel junto con benchmarks.

Suite local:

```bash
.lab/venv/bin/python -m pytest tests/test_phase21.py \
  --basetemp=.lab/pytest-phase21-ligero -q -ra
```

Casos Docker SQL aún pendientes (uno por ejecución, con el nivel 2 activo):

```bash
.lab/venv/bin/python tests/docker_phase21.py --case 25
.lab/venv/bin/python tests/docker_phase21.py --case 26
.lab/venv/bin/python tests/docker_phase21.py --case 30
```

### Nivel 3 — receptor HTTPS de Fase 2 (opcional)

```bash
docker compose -p backup-sentinel-lab --profile https-lab up -d --wait
```

Añade `receiver` y `remote-recovery`. Se conserva por compatibilidad histórica;
la arquitectura vigente es la de Nivel 2.

## Disciplina de recursos

- Un nivel a la vez; esperar `--wait` y comprobar `ps -a` antes de continuar.
- Detener el nivel al terminar cada bloque de pruebas; no dejarlo corriendo.
- No ejecutar suites en paralelo ni repetir benchmarks durante la pausa.
- Empezar por casos pequeños y aislados; el benchmark completo queda para el
  final y solo con autorización explícita.
- Registrar hora, comando y resultado de cada bloque en el informe de pruebas.

## Condiciones de parada inmediata

- Apagado inesperado, reinicio sin apagado limpio (Kernel-Power 41), pantalla
  azul o necesidad de desconectar la corriente.
- Ruido anómalo de ventiladores, olor a recalentado o calor excesivo.
- Cualquier evento WHEA nuevo o error de hardware reportado por Windows.

Ante cualquiera de estas condiciones: detener contenedores con `stop`, no borrar
volúmenes, conservar logs y evidencias, y no reintentar hasta nueva revisión.

## Criterios para retirar el bloqueo

1. Revisión técnica de alimentación y refrigeración; idealmente prueba con una
   fuente compatible conocida en buen estado.
2. Autorización explícita del usuario.
3. Reanudación gradual: Nivel 1, observar; Nivel 2 con casos pequeños; repetir
   regresiones; benchmark al final con espacio libre real verificado.
4. Retirar `.lab/phase21/RESOURCE-HOLD` solo en ese momento y dejar constancia
   en el registro del incidente.
