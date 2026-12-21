# Informe de pruebas Fase 2

Generado UTC: 2026-12-04T16:48:46.305994+00:00.

**Veredicto: NO-GO. Producción no autorizada.**

## Regresión original

Intento bruto: **0 PASS, 19 FAIL, 20 BLOCKED**. Los comandos Docker no llegaron a ejecutarse. El gate completo permanece BLOCKED; no se reutilizan los 39 PASS históricos. Suite original y snapshot verificados por hash.

## Pruebas nuevas ejecutadas

Obligatorias 01–38: **{'PASS': 33, 'FAIL': 0, 'BLOCKED': 5}**. Adicionales: **{'PASS': 10, 'FAIL': 0, 'BLOCKED': 0}**. Total: **{'PASS': 43, 'FAIL': 0, 'BLOCKED': 5}**. Los skips de pytest se traducen a BLOCKED, no PASS.

| ID | Caso | Estado | Segundos |
|---|---|---|---:|
| 1 | test_01_missing_dependency | PASS | 0.657 |
| 2 | test_02_incompatible_profile | PASS | 0.059 |
| 3 | test_03_encrypt | PASS | 0.139 |
| 4 | test_04_decrypt | PASS | 0.147 |
| 5 | test_05_wrong_key | PASS | 0.128 |
| 6 | test_06_altered_ciphertext_aead | PASS | 0.251 |
| 7 | test_07_altered_authenticated_manifest | PASS | 0.149 |
| 8 | test_08_rotation | PASS | 0.928 |
| 9 | test_09_historical_key | PASS | 0.373 |
| 10 | test_10_recovery_private_keys_not_on_agent | BLOCKED | 0.049 |
| 11 | test_11_valid_authentication | PASS | 0.148 |
| 12 | test_12_invalid_authentication | PASS | 0.035 |
| 13 | test_13_revoked_credential | PASS | 0.141 |
| 14 | test_14_replay | PASS | 0.229 |
| 15 | test_15_cross_agent | PASS | 0.205 |
| 16 | test_16_invalid_tls | PASS | 0.033 |
| 17 | test_17_complete_transfer | PASS | 0.680 |
| 18 | test_18_interrupted_transfer | PASS | 1.102 |
| 19 | test_19_resume_transfer | PASS | 0.780 |
| 20 | test_20_duplicate_block | PASS | 0.467 |
| 21 | test_21_altered_block | PASS | 0.366 |
| 22 | test_22_missing_block | PASS | 0.231 |
| 23 | test_23_concurrent_requests | PASS | 0.814 |
| 24 | test_24_overwrite | PASS | 0.653 |
| 25 | test_25_manipulated_paths | PASS | 0.114 |
| 26 | test_26_size_limit | PASS | 0.137 |
| 27 | test_27_quota_limit | PASS | 0.127 |
| 28 | test_28_storage_permissions | PASS | 0.108 |
| 29 | test_29_receiver_crash | PASS | 1.203 |
| 30 | test_30_restart_persistent_state | PASS | 1.524 |
| 31 | test_31_lost_final_response | PASS | 0.852 |
| 32 | test_32_history_retained | PASS | 1.250 |
| 33 | test_33_partial_not_published | PASS | 0.254 |
| 34 | test_34_no_secrets_in_logs | PASS | 0.592 |
| 35 | test_35_remote_encrypted_sql_restore | BLOCKED | 0.032 |
| 36 | test_36_remote_restore_without_source | BLOCKED | 0.034 |
| 37 | test_37_progressive_performance | BLOCKED | 0.000 |
| 38 | test_38_full_pipeline | BLOCKED | 0.034 |
| 39 | test_39_audit_durable_no_replace | PASS | 0.029 |
| 40 | test_40_audit_definer_lexical_state | PASS | 0.000 |
| 41 | test_41_low_spool_budget | PASS | 0.077 |
| 42 | test_42_http_credential_rotation | PASS | 0.840 |
| 43 | test_43_sender_process_restart | PASS | 0.887 |
| 44 | test_44_crash_after_publication_before_journal_commit | PASS | 0.275 |
| 45 | test_45_local_sender_lock_preserves_state | PASS | 0.092 |
| 46 | test_46_fsync_failure_prevents_publication | PASS | 0.003 |
| 47 | test_47_normalizer_pipeline_failure | PASS | 0.089 |
| 48 | test_48_no_plaintext_degradation | PASS | 0.408 |

## Bloqueos específicos

- Caso 10: Sender key directories checked; actual Docker mount isolation BLOCKED: daemon unavailable
- Caso 35: MariaDB/Docker recovery integration BLOCKED: Docker daemon unavailable
- Caso 36: MariaDB/Docker recovery integration BLOCKED: Docker daemon unavailable
- Caso 37: Full Docker/MariaDB benchmark BLOCKED; file-only metrics are in .lab/phase2/performance.json
- Caso 38: MariaDB/Docker recovery integration BLOCKED: Docker daemon unavailable

## Alcance de la evidencia

Los casos de criptografía/transporte usan age, OpenSSL, cURL, TLS y SQLite reales. Los fixtures de paquetes de esa suite son sintéticos y no se presentan como SQL exportado. Los casos 35/36/38 exigen MariaDB real; el 10 exige mounts Docker, y el 37 benchmark completo con SQL. No hubo TestClient, curl -k ni resultados simulados etiquetados PASS.

Se ejecutaron conexiones TLS reales, clave incorrecta, ciphertext con firma exterior recalculada pero AEAD inválido, firma manipulada, replay, acceso cruzado, revocación/rotación, interrupción/reanudación, SIGKILL/reinicio y ACK perdido al cerrar TLS sin leer. Se probó reconciliación después de rename durable antes del commit, no-replace concurrente y error de fsync/pipeline.

## Análisis estático y dependencias

| Comprobación | Código real |
|---|---:|
| Python AST all project source | 0 |
| bash -n agent/bin/backup-sentinel | 0 |
| bash -n agent/bin/sentinel-remote | 0 |
| bash -n agent/bin/neubox-preflight | 0 |
| ShellCheck | 0 |
| Ruff correctness | 0 |
| Bandit unfiltered | 1 |
| Python package advisory audit | 0 |
| pip check | 0 |
| Git secret exclusions | 0 |
| Passive transfer-only profile | 0 |
| Compose configuration validation | 0 |

Bandit conserva **16 avisos**, sin supresiones: 0 HIGH, 3 MEDIUM, 13 LOW. Código 1 significa findings; no se declara escaneo limpio.

Triage: subprocess/exec usa binarios declarados y listas argv, no shell interpolado; se exige PATH de operador confiable. Las tres alertas SQL están en consultas de inventario con literales codificados a hex e identificadores con backticks escapados, sin entrada HTTP. El funcionamiento SQL con privilegio nuevo aún necesita Docker.

pip-audit final: **0 entradas de advisories conocidos**. Se corrigieron los avisos de cryptography 49.0.0 y pip 24.0 actualizando a 50.0.2/26.3; el primer resultado se preserva privadamente y se resume en JSON. Esta auditoría no cubre CVEs de todo el sistema operativo.

## Versiones Python finales

| Paquete | Versión |
|---|---|
| fastapi | 0.165.1 |
| uvicorn | 0.55.0 |
| starlette | 1.10.0 |
| cryptography | 50.0.2 |
| pytest | 9.2.0 |
| pip | 26.3 |
| ruff | 0.17.6 |
| bandit | 1.9.4 |
| pip-audit | 2.10.1 |

## Evidencias y reproducción

Ver [plan](phase-2-test-plan.md), [regresión](phase-1-regression-review.md), [rendimiento](performance-report.md), [JSON completo](phase-2-evidence.json) y [README](../../README.md). Los binarios, fuentes ficticias, claves y ciphertext permanecen en .lab, excluidos de Git. Los hashes del núcleo ejecutado y los cambios respecto a la línea base se publican sin material secreto.

No se conectó al hosting, no se cambió Docker/Git global, no se usó sudo, no se creó commit/push y no se borraron recursos ajenos. El servicio HTTPS de pruebas se detuvo al finalizar.

## Estado de Git

```text
## No commits yet on main
?? .dockerignore
?? .env.example
?? .gitattributes
?? .gitignore
?? README.md
?? agent/
?? compose.yaml
?? docs/
?? infrastructure/
?? receiver/
?? requirements-phase2.lock
?? requirements-phase2.txt
?? scripts/
?? sentinel_core/
?? sentinel_remote/
?? storage/
?? tests/
```
