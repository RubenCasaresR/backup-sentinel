# Resultados del piloto anonimizados

**Ejercicio:** restauración integral de un respaldo cifrado en laboratorio aislado.
**Alcance de este documento:** resumen público y anonimizado de la evidencia registrada.
**Veredicto de producción:** **NO-GO**.

## 1. Resumen ejecutivo

Se completó un ejercicio integral de restauración a partir de un paquete sellado producido por un flujo piloto controlado. El ejercicio validó la cadena completa: verificación criptográfica del paquete, restauración de archivos, restauración de una base de datos pequeña en una instancia temporal aislada, verificación de resultados y limpieza controlada.

| Verificación | Resultado |
|---|---|
| Respaldo integral (`FULL BACKUP`) | **PASS** |
| Verificación criptográfica (`CRYPTOGRAPHIC VERIFICATION`) | **PASS** |
| Restauración de archivos (`FILE RESTORE`) | **PASS** |
| Restauración de base de datos (`DATABASE RESTORE`) | **PASS** |
| Recuperación de extremo a extremo (`END_TO_END RECOVERY`) | **PASS** |
| Preparación para producción (`PRODUCTION READINESS`) | **NO-GO** |

Estos resultados corresponden a un laboratorio aislado con datos ficticios. No constituyen una certificación de producción ni autorizan la ejecución del procedimiento sobre sistemas reales.

## 2. Alcance y anonimización

- El ejercicio se ejecutó en un entorno de prueba aislado, sin acceso a producción, sin NEUBOX, sin datos de clientes reales y sin integraciones externas de nube, correo o API.
- El origen se mantuvo en modo de solo lectura durante el procedimiento; el destino no sobrescribió rutas existentes ni conservó copias temporales al finalizar.
- Este documento omite deliberadamente identificadores del entorno, nombres comerciales, cuentas de hosting, hostnames, rutas personales, identificadores de trabajo, UID del sandbox, hashes de paquetes y rutas de evidencia.
- La evidencia cruda permanece en el entorno privado de laboratorio, fuera del repositorio Git y bajo el hold de recursos activo.
- Este documento resume el informe final existente; no reejecuta las pruebas ni sustituye la evidencia original.

## 3. Entorno de laboratorio

| Elemento | Característica validada |
|---|---|
| Origen del paquete | Sandbox aislado tipo hosting compartido, con runtime PHP 8.2 objetivo y datos ficticios. |
| Autenticación del sandbox | Cuenta de sistema no privilegiada y dedicada al ejercicio; UID omitido. |
| Destino de restauración | Entorno Linux local, sistema de archivos privado con permisos restrictivos, sin Docker ni servidor MariaDB preinstalado en el destino. |
| Herramientas del destino | Python 3.12, SQLite 2.46.0, OpenSSL 3.0.13 y utilidades estándar de línea de comandos. |
| Base de datos de restauración | MariaDB 10.11.14 efímera, iniciada solo por socket Unix dentro de un directorio temporal `0700`, sin puerto TCP. |
| Almacenamiento de evidencia | Directorio privado fuera del repositorio; los artefactos del piloto no se versionaron. |

## 4. Flujo ejecutado

1. **Verificación previa del paquete:** se comprobaron tamaño, SHA-256 del archivo final y firma del manifiesto antes de descifrar. Los hashes de los componentes coincidieron con el reporte de origen y no se pasaron credenciales en argumentos de proceso.
2. **Restauración de archivos:** se descifró y extrajo el conjunto de archivos hacia un directorio destino vacío con permisos restrictivos. Se verificaron cantidad, tamaños, hashes SHA-256, permisos y fechas, sin sobrescritura y sin enlaces simbólicos inesperados.
3. **Restauración de base de datos:** se inició una instancia MariaDB efímera aislada, con directorio de datos, socket, PID y logs dentro de un directorio temporal `0700` y sin listeners TCP. El volcado se importó en un esquema temporal propio.
4. **Verificación de la base de datos:** se comprobaron estructura, tablas, integridad referencial, codificaciones y contenido restaurado.
5. **Limpieza y comprobación final:** se eliminaron archivos temporales, sockets, logs y directorios de datos; se verificó que no quedaran procesos de base de datos ni listeners activos y que el destino no conservara copias de archivos, volcados ni paquetes.

Para el ejercicio se restauraron **2 archivos (66 bytes en total)** y una base de datos pequeña con **3 filas** distribuidas en tablas relacionadas. El tamaño reducido es deliberado: el objetivo era validar el procedimiento verificable y su limpieza, no rendimiento ni volumen.

## 5. Resultados detallados

### 5.1 Integridad y criptografía

- **PASS:** la firma Ed25519 del manifiesto se validó antes de confiar en el contenido.
- **PASS:** el SHA-256 del paquete y de sus componentes coincidió con los valores esperados.
- **PASS:** el descifrado se realizó únicamente en el destino aislado.
- **PASS:** un paquete o manifiesto inválido no habría superado la verificación previa; el flujo falla cerrado.

### 5.2 Restauración de archivos

- **PASS:** se restauraron exactamente los 2 archivos esperados, sin elementos adicionales.
- **PASS:** el contenido coincidió byte a byte y por SHA-256 con el origen verificado.
- **PASS:** los permisos y las fechas de modificación se preservaron dentro de lo permitido por el sistema de archivos destino.
- **PASS:** no se siguieron enlaces simbólicos ni se escribió fuera del directorio destino.
- **PASS:** no se sobrescribió ninguna ruta original.

### 5.3 Restauración de base de datos

- **PASS:** la instancia MariaDB 10.11.14 se inició de forma efímera y aislada, sin TCP y con socket en un directorio temporal privado.
- **PASS:** el esquema temporal se creó separado de cualquier base real; el origen no se modificó.
- **PASS:** se importó el volcado SQL y se verificaron DDL, claves foráneas, codificaciones y las 3 filas esperadas.
- **PASS:** al finalizar, la instancia se detuvo y se eliminó su directorio de datos temporal.

### 5.4 Limpieza y cierre

- **PASS:** no quedaron procesos `mariadbd` ni clientes SQL en ejecución.
- **PASS:** no quedaron listeners TCP ni sockets temporales.
- **PASS:** se eliminaron archivos de base de datos, logs, PID, socket y copias temporales de trabajo.
- **PASS:** el destino no conservó el paquete de respaldo, los archivos restaurados ni el volcado SQL tras la verificación y limpieza.
- **PASS:** no participaron servicios externos, almacenamiento en nube ni notificaciones por correo.

## 6. Hallazgos y riesgos conocidos

1. **Semántica de `auth_socket`:** en el laboratorio, la autenticación administrativa local por `auth_socket` se evalúa contra el usuario efectivo del sistema operativo, no contra el nombre lógico usado en SQL. Se mitigó usando una cuenta de sistema dedicada al sandbox y un contenedor de ejecución con limpieza en `trap`, pero no debe considerarse un aislamiento multiusuario. En producción se recomienda una cuenta de base de datos dedicada con credenciales robustas, TLS o socket restringido a una cuenta de sistema exclusiva.
2. **Temporizadores en entornos lentos:** el temporizador de expiración del socket de laboratorio superó un umbral de 10 segundos durante una comprobación. No afectó al resultado final, pero muestra que los tiempos de arranque y parada deben monitorearse en hosts lentos.
3. **Cobertura del volcado:** la restauración validada cubre el esquema y los datos capturados; no demuestra por sí sola la restauración de usuarios, privilegios, triggers, rutinas, eventos ni configuraciones específicas de motor. Deben inventariarse y probarse antes de producción.
4. **Ausencia de copia externa:** el ejercicio no incluyó copias en nube, almacenamiento externo ni segundo destino. Una estrategia de producción necesita copias fuera del hosting de origen, retención definida y pruebas periódicas de restauración.
5. **Diferencia con hosting real:** el entorno de origen fue un sandbox aislado. Quedan pendientes las pruebas en un hosting compartido real: UID y permisos, ACL, archivos especiales, límites de recursos, versión exacta de PHP/MariaDB, cuotas y política del proveedor.
6. **Sin garantías de continuidad:** no se validaron RPO/RTO, volúmenes grandes, concurrencia, recuperación completa de un sitio en producción, monitoreo con alertas ni respuesta ante incidentes.

## 7. Limitaciones de producción

El veredicto **NO-GO** para producción se mantiene porque el producto aún no dispone de:

- ejecución real de respaldos y restauraciones desde la consola;
- validación en un hosting compartido real con el runtime PHP 8.2 objetivo;
- gestión externa de claves/HSM y rotación automatizada;
- TLS en el borde, CSP y rate limiting para la consola;
- auditoría inmutable a nivel de host, cifrado en reposo de la base local y de las evidencias;
- alta disponibilidad, monitoreo con alertas, RPO/RTO acordados y política de retención aprobada;
- procedimiento de restauración destructiva controlado y autorizado.

Consultar el detalle de riesgos en [v0.7.0 preview readiness](v0.7.0-preview-readiness.md) y la documentación de seguridad enlazada desde el [README](../../README.md).

## 8. Evidencia y trazabilidad

- **Fuente primaria:** informe final de restauración integral del laboratorio local, almacenado fuera del repositorio y no versionado.
- **Estado de los artefactos:** paquetes, claves, configuraciones, evidencias y logs del piloto permanecen en el entorno privado de laboratorio, excluidos por `.gitignore`.
- **Trazabilidad:** el informe crudo conserva identificadores internos para auditoría privada; este documento es la versión apta para publicación.
- **Publicación:** esta copia independiente contiene únicamente el árbol saneado y un historial Git nuevo con un solo commit inicial; no incluye el historial anterior. La preparación de publicación queda **`GITHUB PUBLISH — GO`**; el remoto y el push no se han configurado ni ejecutado. Ver [auditoría de preparación de publicación](../operations/github-publish-readiness.md).
