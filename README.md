# Backup Sentinel

**Respaldo verificable, cifrado y recuperación ante desastres para sitios y bases de datos en hosting compartido (cPanel), con una consola local-first para operar la recuperación.**

> [!IMPORTANT]
> **Estado de madurez: preparación para publicación privada.** El flujo local de extremo a extremo y la restauración integral en laboratorio aislado están validados. **Producción: NO-GO.** Esta copia independiente tiene historial Git limpio y está preparada para publicarse en un repositorio privado; el remoto y el push quedan pendientes de autorización. Consulta la [auditoría de publicación](docs/operations/github-publish-readiness.md).

## Estado actual

| Área | Estado | Referencia |
|---|---|---|
| Preview local v0.7.0 (MOCK / LOCAL DEMO) | PASS local registrado | [v0.7.0 preview readiness](docs/releases/v0.7.0-preview-readiness.md) |
| Flujo de extremo a extremo en laboratorio cPanel-like | PASS (`LOCAL_LAB`) | [Fase 10.3.4](docs/releases/phase-10.3.4-report.md) |
| Restauración integral en laboratorio aislado | PASS en archivos, base de datos, criptografía y extremo a extremo | [Resultados del piloto anonimizados](docs/releases/pilot-results-anonymized.md) |
| Runtime PHP 8.2 en hosting real | Pendiente de validación en el entorno objetivo | [Matriz de compatibilidad](docs/architecture/neubox-compatibility.md) |
| Operación con datos reales / producción | **NO-GO** | [Limitaciones conocidas](#limitaciones-conocidas) |
| Publicación en GitHub | Copia independiente con historial limpio y commit inicial; sin remoto ni push | [Auditoría de publicación](docs/operations/github-publish-readiness.md) |

Los estados anteriores resumen evidencia registrada en las fases citadas. La preparación documental de publicación no reejecutó servicios ni pruebas pesadas porque el hold de recursos del laboratorio local permanece activo.

## Qué es Backup Sentinel

Backup Sentinel es un conjunto de componentes para **capturar, cifrar, firmar, transferir, verificar y restaurar** respaldos de un hosting compartido sin abrir puertos de administración en el servidor de origen.

- El **agente PHP** se ejecuta en el hosting (por ejemplo, mediante Cron), captura archivos y realiza el volcado de la base de datos, cifra el paquete y lo publica de forma atómica.
- Un **consumidor Python local** descarga el paquete por FTPS, verifica firma e integridad, lo incorpora a un repositorio local con journal durable y permite preparar una restauración aislada.
- Una **consola web local** (FastAPI + React) permite explorar políticas, trabajos, catálogo, cola, monitorización, aprobaciones y auditoría en modo simulado.
- La **recuperación** se realiza siempre hacia un destino vacío y aislado, verificando primero el paquete y sin sobrescribir datos existentes.

**No es** un servicio de backup en la nube, un sistema de alta disponibilidad ni un ejecutor de restauraciones destructivas en producción. Los adaptadores de ejecución real están deshabilitados por código en la preview local.

## Arquitectura

```mermaid
flowchart LR
  subgraph HOST["Hosting compartido (cPanel)"]
    SITE["Sitio web + MariaDB"]
    AGENT["Agente PHP 8.2 + wrappers Cron"]
    SITE --> AGENT
  end

  FTPS[("Zona FTPS de solo lectura")]

  AGENT -->|"Paquete cifrado + firma Ed25519"| FTPS

  subgraph LOCAL["Entorno local"]
    WORKER["Download worker Python"]
    REPO[("Repositorio local + journal SQLite")]
    RESTORE["Restauración aislada de archivos y SQL"]
    FTPS -->|"TLS"| WORKER --> REPO --> RESTORE
  end

  CONSOLE["Consola FastAPI + React (MOCK / LOCAL DEMO)"] -.->|"simulación, sin ejecución real"| REPO
```

Flujo resumido:

1. El agente captura archivos y metadatos del sitio, y coordina el volcado SQL mediante el cliente de base de datos del hosting.
2. El paquete se cifra y se sella; el manifiesto canónico se firma con Ed25519.
3. El paquete sellado se publica atómicamente en una zona FTPS de solo lectura para el productor.
4. El consumidor local verifica firma, manifiesto, tamaño y hashes antes de aceptar el paquete en el repositorio.
5. La restauración descifra y valida en un entorno aislado; los archivos y el SQL se restauran sin modificar el origen.
6. La limpieza de temporales y el estado final se verifican antes de cerrar el ejercicio.

Documentación relacionada: [arquitectura local-first](docs/architecture/local-first-architecture.md), [diseño del agente PHP](docs/architecture/neubox-php-agent-design.md), [protocolo criptográfico](docs/security/phase-10.3.3.2-crypto-protocol.md) y [publicación segura](docs/security/phase-10.3.3.3-secure-publication.md).

## Componentes

| Ruta | Responsabilidad |
|---|---|
| `agent/php/` | Agente PHP para cPanel: CLI, captura de archivos, volcado SQL, cifrado, sellado, firma y publicación segura. |
| `sentinel_neubox/` | Consumidor Python del protocolo del agente PHP: verificación, descifrado, repositorio, ACK y worker de descarga. |
| `sentinel_pull/`, `sentinel_remote/`, `receiver/`, `storage/`, `sentinel_core/` | Pila local-first de transferencia, descarga, publicación durable, receptor HTTPS y almacenamiento. |
| `agent/` | Base del agente y motores locales de respaldo/restauración de las primeras fases. |
| `backend/` | API FastAPI, autenticación, RBAC, CSRF, auditoría, aprobaciones, catálogo, cola, programación y monitorización simulada. |
| `frontend/` | Consola React + TypeScript + Vite con modos `MOCK` y `LOCAL DEMO`. |
| `infrastructure/`, `compose.yaml` | Definiciones de laboratorio aislado; no son despliegue de producción. |
| `scripts/` | Lanzador de preview, bootstrap del venv local, utilidades de laboratorio y validación. |
| `docs/` | Arquitectura, operación, seguridad, pruebas e informes de fase. |
| `tests/`, `backend/tests/`, `frontend/tests/` | Pruebas del flujo local, backend y consola. |

## Capacidades principales

- **Captura de archivos y bases de datos:** manifiesto canónico con hashes, tamaños, permisos, propietario y fechas; volcado SQL con opciones controladas y sin secretos en argumentos de proceso.
- **Cifrado y firma:** Secretstream XChaCha20-Poly1305 y Box Seal X25519 para el protocolo PHP; Ed25519 para firma desacoplada del manifiesto. La pila local-first conserva además soporte para `age` X25519 y verificación HMAC-SHA256.
- **Publicación atómica:** el paquete solo es visible cuando está completo y verificado; el consumidor confirma la recepción y la limpieza solo se autoriza explícitamente.
- **Repositorio local durable:** journal SQLite, deduplicación por paquete, cuarentena y estados explícitos ante fallos de verificación o transferencia.
- **Recuperación aislada:** restauración de archivos a un destino vacío y de SQL a una instancia temporal aislada, con verificación de estructura, filas y limpieza de temporales.
- **Consola de operación:** resumen, catálogo, cola, programación, monitorización, centro de seguridad, usuarios, roles, aprobaciones y auditoría.
- **Autenticación y gobierno:** Argon2id, sesiones opacas con hash SHA-256, RBAC deny-by-default, CSRF, cookies `HttpOnly`/`SameSite=Lax`, bloqueo de autoaprobación y `execution_allowed=false` en toda aprobación.
- **Modo simulado:** la consola permite explorar el producto sin ejecutar respaldos ni restauraciones reales; `MOCK` no es una frontera de seguridad.

## Seguridad y criptografía

- **Cifrado del paquete:** `sodium-secretstream-xchacha20poly1305/v1`; el sello de la clave de paquete usa `sodium-box-seal-x25519-xsalsa20-poly1305/v1`.
- **Firma:** Ed25519 desacoplada sobre un manifiesto canónico; el agente solo dispone de la clave pública X25519 del destinatario.
- **AAD:** JSON canónico con campos y ordenación fijos; cualquier cambio de metadatos invalida la verificación.
- **Fail-closed:** si Sodium no está disponible o la verificación falla, el proceso se detiene; no se degrada a cifrado débil.
- **Separación de claves:** claves privadas de recuperación fuera del agente, del publicador y del consumidor; directorios `0700`, archivos `0600`, sin secretos en el repositorio.
- **Superficie de red:** la consola local escucha solo en `127.0.0.1`; el hosting no requiere puertos entrantes.

La consola local usa controles de seguridad de desarrollo (Argon2id, CSRF, RBAC, bloqueo temporal y auditoría append-only). Para producción siguen siendo necesarios TLS en el borde, CSP, rate limiting distribuido, gestión externa de claves y endurecimiento del host. Más información en [modelo criptográfico](docs/security/cryptography-model.md), [gestión de claves](docs/security/key-management.md), [modelo de amenazas local](docs/security/local-threat-model.md) y [autenticación y RBAC](docs/security/authentication-rbac.md).

### Higiene del repositorio

- `.gitignore` excluye credenciales y entornos reales, claves y certificados privados, artefactos de respaldo, bases de datos locales, logs, dependencias, cachés y el directorio de laboratorio `.lab/`.
- No se versionan `.env` reales, claves privadas, paquetes cifrados ni evidencias del laboratorio.
- Los únicos SQL versionados son datos ficticios de laboratorio y ejemplos de configuración.
- El repositorio no contiene workflows de GitHub Actions; no hay ejecuciones automáticas ni secretos de CI configurados.

## Recuperación ante desastres

El procedimiento de recuperación sigue un principio de **cuatro ojos y destino vacío**:

1. Verificar la firma, el manifiesto y los hashes del paquete antes de descifrarlo.
2. Restaurar archivos en un directorio nuevo y aislado, comprobando cantidad, tamaños y SHA-256.
3. Importar el SQL en un esquema temporal dentro de una instancia aislada, nunca en la base original.
4. Verificar tablas, filas, claves foráneas y codificaciones; después eliminar temporales y confirmar que no quedan procesos ni sockets.

Los resultados del ejercicio integral de laboratorio están documentados en [Resultados del piloto anonimizados](docs/releases/pilot-results-anonymized.md). El procedimiento operativo, con sus límites y comprobaciones, está en el [runbook de recuperación ante desastres](docs/operations/disaster-recovery-runbook.md) y en la [guía de recuperación local de base de datos](docs/operations/local-database-recovery-lab.md).

**Importante:** Backup Sentinel no promete RPO/RTO concretos ni sustituye una estrategia de copias externas, retención y pruebas periódicas. El piloto validó un conjunto acotado de archivos y una base de datos pequeña; no es una certificación de producción.

## Instalación y uso local

### Requisitos

- Linux o WSL2 con Ubuntu 24.04 (recomendado).
- Python 3.12.
- Node.js `>=20.19 <27` y npm para la consola.
- PHP 8.2/8.3 con `sodium`, `openssl`, `pdo_mysql` y `zip` solo si se va a trabajar con el agente.
- Git, OpenSSL y clientes de base de datos según el laboratorio que se vaya a ejecutar.
- Docker + Compose son opcionales y exclusivos del laboratorio aislado; no son necesarios para la preview local ni para la consola.

El proyecto no requiere instalaciones globales de Python. Usa el entorno virtual privado `.lab/venv`.

### Preparar el entorno local

```bash
git clone https://github.com/RubenCasaresR/backup-sentinel.git backup-sentinel
cd backup-sentinel

python3 scripts/bootstrap_phase2.py
.lab/venv/bin/python scripts/bootstrap_local.py
.lab/venv/bin/pip install -r backend/requirements-dev.txt

cd frontend
npm ci
cd ..
```

### Preview local (MOCK / LOCAL DEMO)

El lanzador `scripts/preview.sh` prepara una base SQLite demostrativa, crea el administrador inicial de forma interactiva y arranca la consola en loopback.

```bash
scripts/preview.sh status
scripts/preview.sh prepare
scripts/preview.sh create-admin

# Arranque MOCK: interfaz con identidad ficticia y cambios en memoria.
scripts/preview.sh start mock

# Arranque LOCAL DEMO: FastAPI + SQLite demostrativa + Vite.
scripts/preview.sh start demo

scripts/preview.sh stop
scripts/preview.sh logs
```

- URLs locales: `http://127.0.0.1:5173/?mode=mock` y `http://127.0.0.1:5173/?mode=local`; la API local escucha en `http://127.0.0.1:8000`.
- Si existe `.lab/phase21/RESOURCE-HOLD`, el lanzador **bloquea cualquier arranque**. No elimines un hold sin autorización explícita; para una ejecución local autorizada se usa `BS_PREVIEW_AUTHORIZED=1 scripts/preview.sh start ...` solo durante esa ejecución.
- `status`, `prepare`, `create-admin`, `stop` y `logs` no inician servicios.

Guía ampliada: [desarrollo ligero del frontend](docs/operations/frontend-light-development.md) y [preparación de la preview v0.7.0](docs/releases/v0.7.0-preview-readiness.md).

### Pruebas y validación estática

```bash
# Backend
.lab/venv/bin/pytest backend/tests

# Frontend
cd frontend
npm run typecheck
npm run lint
npm test -- --run
npm run build
```

La evidencia local registrada antes de la preparación documental incluía 161 pruebas backend/raíz aprobadas, 8 omitidas por requerir Docker/MariaDB o benchmarks, y 36/36 pruebas frontend. Las pruebas que requieren Docker, MariaDB o cargas pesadas deben seguir tratándose como **BLOCKED** mientras no exista autorización y recursos disponibles; no deben convertirse en PASS por inferencia.

## Estructura del repositorio

```text
backup-sentinel/
├── agent/                  # Agente base y motores locales de respaldo/restauración
│   └── php/                # Agente PHP para cPanel
├── backend/                # API FastAPI, modelos, servicios y migraciones Alembic
├── frontend/               # Consola React + TypeScript + Vite
├── sentinel_neubox/        # Consumidor del protocolo del agente PHP
├── sentinel_pull/          # Repositorio, descarga y recuperación local-first
├── sentinel_remote/, receiver/, storage/, sentinel_core/
├── infrastructure/         # Laboratorio aislado y configuración de ejemplo
├── scripts/                # Preview, bootstrap y utilidades de laboratorio
├── tests/                  # Pruebas de integración y fases tempranas
├── docs/                   # Arquitectura, operación, seguridad y releases
└── compose.yaml            # Laboratorio con contenedores (no producción)
```

## Documentación

| Tema | Documento |
|---|---|
| Visión general y arquitectura | [Arquitectura local-first](docs/architecture/local-first-architecture.md) · [Diseño del sistema](docs/architecture/system-overview.md) |
| Agente PHP y compatibilidad | [Diseño del agente PHP](docs/architecture/neubox-php-agent-design.md) · [Checklist de compatibilidad](docs/operations/neubox-compatibility-checklist.md) |
| Operación del piloto | [Runbook cPanel del piloto](docs/operations/pilot-cpanel-runbook.md) |
| Resultados del piloto | [Resultados anonimizados](docs/releases/pilot-results-anonymized.md) |
| Recuperación | [Runbook de recuperación](docs/operations/disaster-recovery-runbook.md) · [Recuperación integral](docs/architecture/integral-disaster-recovery.md) |
| Seguridad | [Modelo criptográfico](docs/security/cryptography-model.md) · [Autenticación y RBAC](docs/security/authentication-rbac.md) · [Guía de administración segura](docs/operations/security-administration-guide.md) |
| Desarrollo local | [Guía de desarrollo ligero](docs/operations/light-development-guide.md) · [Preview v0.7.0](docs/releases/v0.7.0-preview-readiness.md) |
| Pruebas | [Plan de pruebas](docs/testing/test-plan.md) · [Matriz Fase 10.3.4](docs/testing/phase-10.3.4-test-matrix.md) |
| Publicación en GitHub | [Auditoría de preparación](docs/operations/github-publish-readiness.md) |

## Limitaciones conocidas

Backup Sentinel se encuentra en estado de **preview de desarrollo local** y no debe usarse todavía con datos reales de producción:

- Los adaptadores de ejecución `REAL` están deshabilitados por código; la consola solo simula operaciones.
- El runtime PHP 8.2 en un hosting compartido real está pendiente de validación; el flujo se validó en un laboratorio aislado reproducible.
- No hay ejecución automática de restauraciones destructivas, borrado remoto ni rotación automática de claves.
- No hay KMS/HSM, alta disponibilidad, multi-tenant, SSO/MFA, recuperación por correo ni inmutabilidad de auditoría a nivel de host.
- La base SQLite local, logs y evidencias no están cifrados en reposo.
- La protección CSRF local no exige cabecera `Origin`; en producción debe endurecerse junto con TLS, CSP y rate limiting.
- El piloto de restauración cubrió un conjunto pequeño de archivos y una base de datos de laboratorio; no valida volúmenes grandes, objetos SQL avanzados ni un plan de continuidad completo.

Consulta los riesgos detallados en [v0.7.0 preview readiness](docs/releases/v0.7.0-preview-readiness.md) y en los informes de fase en `docs/releases/`.

## Publicación y licencia

La preparación para el repositorio privado `RubenCasaresR/backup-sentinel` está documentada en [Auditoría de preparación de publicación](docs/operations/github-publish-readiness.md). Esta copia independiente contiene un único commit inicial sobre `main`, creado a partir del árbol saneado y con historial nuevo sin los commits del repositorio de desarrollo original. No se configuró remoto ni se ejecutó `git push`. Veredicto de preparación: **`GITHUB PUBLISH — GO`**; el push requiere configurar el remoto y contar con autorización explícita.

No se ha declarado una licencia en este repositorio. Hasta que se añada una, el código debe considerarse de uso privado y todos los derechos reservados.
