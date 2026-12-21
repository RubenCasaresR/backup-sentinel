# Manual cPanel — diagnóstico NEUBOX Fase 10.2

- Fecha: 2026-12-15
- Objetivo: ejecutar una sola vez el diagnóstico PHP en un directorio privado,
  recoger evidencia sanitizada y retirar los artefactos.
- Ámbito: **diagnóstico pasivo**. No crea respaldos, no consulta bases de datos,
  no usa red, no ejecuta procesos y no restaura nada.
- Requisito: autorización escrita del propietario de la cuenta y una ventana de
  mantenimiento acordada. Sin autorización, deténgase.

## 1. Antes de empezar

Confirme:

- [ ] Autorización explícita para subir y ejecutar el diagnóstico.
- [ ] Acceso a cPanel y a **Cron Jobs**.
- [ ] Posibilidad de crear un directorio fuera de `public_html`.
- [ ] Ruta absoluta del binario PHP 8.2 que muestra cPanel. No suponga que `php`
      del `PATH` es la versión correcta.
- [ ] Que no se usarán credenciales, bases de datos, archivos reales ni datos de
      clientes.
- [ ] Que el único archivo que se sube es `agent/bin/neubox-diagnose.php`.

No use la terminal de cPanel: no está disponible. No cree un endpoint PHP
accesible por web. No desactive `open_basedir`, `disable_functions`, TLS ni
ninguna protección para “hacer pasar” el diagnóstico.

## 2. Crear el directorio privado

En **File Manager**:

1. Vaya al directorio home de la cuenta (`/home/USUARIO`).
2. Cree `private` si no existe.
3. Dentro, cree `backup-sentinel-diagnostic`.
4. Dentro, cree `work`.
5. Ajuste permisos:
   - `private`: `0700`
   - `backup-sentinel-diagnostic`: `0700`
   - `work`: `0700`

Rutas resultantes:

```text
/home/USUARIO/private/backup-sentinel-diagnostic/neubox-diagnose.php
/home/USUARIO/private/backup-sentinel-diagnostic/work/
```

Ninguna de estas rutas debe estar dentro de `public_html`, `www`, `htdocs`,
`httpdocs` o `webroot`. El script rechaza un workdir visible por web.

## 3. Subir el script

1. Suba `agent/bin/neubox-diagnose.php` a
   `/home/USUARIO/private/backup-sentinel-diagnostic/`.
2. Fije el archivo en `0600`.
3. Compruebe que el propietario es el usuario de la cuenta.
4. No lo mueva a `public_html` ni lo abra desde el navegador.

El script empieza con una comprobación de `PHP_SAPI === 'cli'`; una petición web
no ejecuta el diagnóstico.

## 4. Programar una única ejecución por Cron

En **Cron Jobs**:

1. Pulse **Add New Cron Job**.
2. Seleccione una ejecución única para el minuto siguiente. Si la interfaz solo
   permite recurrencia, use **Once Per Minute** y elimine el trabajo inmediatamente
   después de la ejecución.
3. En **Command**, sustituya `PHP_BIN` por la ruta absoluta de PHP 8.2 indicada
   por cPanel y `USUARIO` por el usuario real:

```sh
PHP_BIN /home/USUARIO/private/backup-sentinel-diagnostic/neubox-diagnose.php --work-dir=/home/USUARIO/private/backup-sentinel-diagnostic/work > /home/USUARIO/private/backup-sentinel-diagnostic/diagnostic.json 2> /home/USUARIO/private/backup-sentinel-diagnostic/diagnostic.err; printf '%s\n' "$?" > /home/USUARIO/private/backup-sentinel-diagnostic/exit-code.txt
```

Notas:

- `PHP_BIN` es un marcador. No invente la ruta: use la que muestre cPanel.
- No use `php` a ciegas si el `PATH` de Cron apunta a otra versión.
- No añada contraseñas, tokens, CA ni datos de clientes al comando.
- No use `curl`, `wget` ni una URL: el script solo escribe el JSON en stdout.
- No programe una tarea recurrente permanente.

## 5. Recoger la evidencia

Espere a que pase el minuto programado. En **File Manager**, revise:

```text
diagnostic.json
diagnostic.err
exit-code.txt
```

Descargue los tres archivos. No descargue archivos del sitio ni de la base de
datos.

Interpretación:

| Exit code | Significado |
|---|---|
| `0` | Todas las comprobaciones obligatorias pasaron |
| `2` | Invocación inválida; faltó `--work-dir` o no es CLI |
| `3` | Hay uno o más bloqueos; revise `blockers` en el JSON |

El JSON contiene el schema `backup-sentinel-neubox-diagnostic/1`, el resultado y
las comprobaciones. No contiene rutas completas, nombre de usuario, hostname ni
credenciales. Aun así, inspeccione `diagnostic.err` antes de compartirlo: los
errores de PHP pueden incluir rutas.

Bloqueos esperables, que no deben “resolverse” debilitando el hosting:

- `workdir_missing`, `workdir_unwritable`, `workdir_mode`;
- `workdir_web_visible`, `workdir_symlink`;
- `gzip_unavailable`, `zip_unavailable`;
- `cleanup_failed`;
- errores de extensiones o de permisos.

Si el diagnóstico falla por `open_basedir`, elija otro directorio privado
permitido. No desactive la restricción. Si falla porque no hay Cron o porque el
binario PHP no se puede invocar, deténgase y registre el bloqueo.

## 6. Retirar los artefactos

Inmediatamente después de descargar y verificar la evidencia:

1. Elimine el trabajo de Cron.
2. Elimine `diagnostic.json`, `diagnostic.err` y `exit-code.txt`.
3. Elimine `neubox-diagnose.php`.
4. Elimine `work` y `backup-sentinel-diagnostic` si quedaron vacíos.
5. No deje el script ni salidas en el hosting.

Conserve únicamente la copia sanitizada en el repositorio local, si el
propietario lo autoriza.

## 7. Qué no hacer

- No ejecutar `neubox_ftps_check.py` en el hosting: requiere Python local y una
  autorización separada.
- No usar la API de cPanel/UAPI para saltarse la falta de terminal.
- No crear un formulario, endpoint o archivo PHP accesible por web.
- No usar respaldos reales como fixture.
- No probar escrituras o borrados FTPS sin autorización expresa.
- No declarar compatibilidad si solo se obtuvo un `blocked` parcial.

## 8. Evidencia a devolver

Entregue únicamente:

- `diagnostic.json` sanitizado;
- `diagnostic.err` revisado y sanitizado;
- `exit-code.txt`;
- fecha y hora de ejecución;
- confirmación de que el Cron y los archivos remotos fueron eliminados.

No entregue contraseñas, rutas de otros usuarios, archivos del sitio ni dumps de
base de datos.
