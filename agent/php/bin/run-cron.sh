#!/bin/sh
set -eu
umask 077
LC_ALL=C
export LC_ALL

die() {
    code=$1
    status=$2
    printf 'backup-sentinel: %s\n' "$code" >&2
    exit "$status"
}

usage() {
    die usage_invalid 2
}

config=''
private_root=''
type=''
php_opt=''
publish_opt=''
for arg in "$@"; do
    case "$arg" in
        --config=*) [ -z "$config" ] || usage; config=${arg#--config=} ;;
        --private-root=*) [ -z "$private_root" ] || usage; private_root=${arg#--private-root=} ;;
        --type=*) [ -z "$type" ] || usage; type=${arg#--type=} ;;
        --php=*) [ -z "$php_opt" ] || usage; php_opt=${arg#--php=} ;;
        --publish=*) [ -z "$publish_opt" ] || usage; publish_opt=${arg#--publish=} ;;
        *) usage ;;
    esac
done
case "$publish_opt" in
    ''|0) publish=0 ;;
    1) publish=1 ;;
    *) usage ;;
esac
[ -n "$config" ] || usage
[ -n "$private_root" ] || usage
[ -n "$type" ] || usage
case "$type" in
    DATABASE|FULL) ;;
    *) usage ;;
esac
case "$config" in /*) ;; *) usage ;; esac
case "$private_root" in /*) ;; /) usage ;; *) ;; esac
case "$private_root" in *'/../'*|*'/..'|*/./*|*/.|*//*) usage ;; esac

[ ! -L "$private_root" ] && [ -d "$private_root" ] || die path_invalid 3
[ "$(stat -c %u "$private_root" 2>/dev/null || true)" = "$(id -u)" ] || die private_dir_insecure 3
[ "$(stat -c %a "$private_root" 2>/dev/null || true)" = "700" ] || die private_dir_insecure 3
[ ! -L "$config" ] && [ -f "$config" ] || die path_invalid 3
case "$config" in "$private_root"/*) ;; *) die path_invalid 3 ;; esac
[ "$(stat -c %u "$config" 2>/dev/null || true)" = "$(id -u)" ] || die config_file_insecure 3
[ "$(stat -c %a "$config" 2>/dev/null || true)" = "600" ] || die config_file_insecure 3

test_mode=0
if [ "${BACKUP_SENTINEL_TEST_MODE:-}" = "1" ]; then
    test_mode=1
fi

php_bin=''
if [ -n "$php_opt" ]; then
    case "$php_opt" in *.exe|*.EXE) die php_windows_binary_not_allowed 3 ;; esac
    if [ "$test_mode" -eq 1 ]; then
        test_root=${BACKUP_SENTINEL_TEST_ROOT:-}
        case "$test_root" in /*) ;; *) die test_root_required 3 ;; esac
        case "$php_opt" in "$test_root"/*) ;; *) die php_outside_test_root 3 ;; esac
        php_bin=$php_opt
    else
        case "$php_opt" in
            /usr/bin/php|/usr/local/bin/php) php_bin=$php_opt ;;
            *) die php_override_not_allowed 3 ;;
        esac
    fi
elif [ -f /usr/local/bin/php ] && [ -x /usr/local/bin/php ]; then
    php_bin=/usr/local/bin/php
else
    php_bin=/usr/bin/php
fi
case "$php_bin" in
    /usr/bin/php|/usr/local/bin/php)
        [ -f "$php_bin" ] && [ -x "$php_bin" ] || die php_unavailable 3
        ;;
    *)
        [ ! -L "$php_bin" ] && [ -f "$php_bin" ] && [ -x "$php_bin" ] || die php_unavailable 3
        ;;
esac

script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
agent_php="$script_dir/backup-sentinel-agent.php"
[ ! -L "$agent_php" ] && [ -f "$agent_php" ] || die agent_unavailable 3

run_php_quiet() {
    "$php_bin" "$agent_php" "$@" >/dev/null 2>/dev/null
}

prepare_rc=0
if run_php_quiet prepare "--config=$config" "--type=$type"; then
    prepare_rc=0
else
    prepare_rc=$?
fi
if [ "$prepare_rc" -ne 0 ]; then
    case "$prepare_rc" in
        3) die prepare_config_invalid 3 ;;
        4) die lock_busy 4 ;;
        5) die prepare_precondition_failed 5 ;;
        *) die prepare_failed 1 ;;
    esac
fi

lock_dir="$private_root/state/run.lock"
[ ! -L "$lock_dir" ] && [ -d "$lock_dir" ] || die lock_missing 4
[ "$(stat -c %u "$lock_dir" 2>/dev/null || true)" = "$(id -u)" ] || die lock_insecure 4
[ "$(stat -c %a "$lock_dir" 2>/dev/null || true)" = "700" ] || die lock_insecure 4
for lock_file in job_id token created_at type; do
    [ ! -L "$lock_dir/$lock_file" ] && [ -f "$lock_dir/$lock_file" ] || die lock_invalid 4
    [ "$(stat -c %u "$lock_dir/$lock_file" 2>/dev/null || true)" = "$(id -u)" ] || die lock_insecure 4
    [ "$(stat -c %a "$lock_dir/$lock_file" 2>/dev/null || true)" = "600" ] || die lock_insecure 4
done
job_id=$(cat "$lock_dir/job_id")
token=$(cat "$lock_dir/token")
lock_type=$(cat "$lock_dir/type")
created_at=$(cat "$lock_dir/created_at")
case "$job_id" in
    *[!0-9a-f-]*|'') die lock_invalid 4 ;;
esac
[ "${#job_id}" -eq 36 ] || die lock_invalid 4
case "$token" in
    *[!0-9a-f]*|'') die lock_invalid 4 ;;
esac
[ "${#token}" -eq 64 ] || die lock_invalid 4
case "$created_at" in
    *[!0-9TZ:-]*|'') die lock_invalid 4 ;;
esac
[ "$lock_type" = "$type" ] || die lock_type_mismatch 4

work_dir="$private_root/work/$job_id"
staging_dir="$private_root/staging/$job_id"
[ ! -L "$work_dir" ] && [ -d "$work_dir" ] || die work_dir_invalid 4
[ "$(stat -c %u "$work_dir" 2>/dev/null || true)" = "$(id -u)" ] || die work_dir_insecure 4
[ "$(stat -c %a "$work_dir" 2>/dev/null || true)" = "700" ] || die work_dir_insecure 4
[ ! -L "$staging_dir" ] && [ -d "$staging_dir" ] || die staging_dir_invalid 4
[ "$(stat -c %u "$staging_dir" 2>/dev/null || true)" = "$(id -u)" ] || die staging_dir_insecure 4
[ "$(stat -c %a "$staging_dir" 2>/dev/null || true)" = "700" ] || die staging_dir_insecure 4

plan_file="$work_dir/dump-plan.env"
options_file="$work_dir/database.cnf"
sql_file="$work_dir/dump.sql.part"
exit_file="$work_dir/dump.exit"
job_file="$work_dir/dump.job"
stderr_file="$work_dir/dump.stderr"
for file in "$plan_file" "$options_file"; do
    [ ! -L "$file" ] && [ -f "$file" ] || die dump_plan_invalid 4
    [ "$(stat -c %u "$file" 2>/dev/null || true)" = "$(id -u)" ] || die dump_plan_insecure 4
    [ "$(stat -c %a "$file" 2>/dev/null || true)" = "600" ] || die dump_plan_insecure 4
done
for file in "$sql_file" "$exit_file" "$job_file" "$stderr_file"; do
    [ ! -e "$file" ] && [ ! -L "$file" ] || die dump_work_not_clean 4
done

schema_version=''
plan_job_id=''
plan_type=''
database=''
options_profile=''
dump_binary=''
max_dump_bytes=''
max_duration_seconds=''
plan_sql=''
plan_exit=''
plan_job=''
plan_stderr=''
seen_keys=''
while IFS= read -r line || [ -n "$line" ]; do
    [ -n "$line" ] || die dump_plan_invalid 4
    key=${line%%=*}
    value=${line#*=}
    case " $seen_keys " in *" $key "*) die dump_plan_invalid 4 ;; esac
    seen_keys="$seen_keys $key"
    case "$key" in
        SCHEMA_VERSION) schema_version=$value ;;
        JOB_ID) plan_job_id=$value ;;
        TYPE) plan_type=$value ;;
        DATABASE) database=$value ;;
        OPTIONS_PROFILE) options_profile=$value ;;
        DUMP_BINARY) dump_binary=$value ;;
        MAX_DUMP_BYTES) max_dump_bytes=$value ;;
        MAX_DURATION_SECONDS) max_duration_seconds=$value ;;
        DUMP_SQL_FILE) plan_sql=$value ;;
        DUMP_EXIT_FILE) plan_exit=$value ;;
        DUMP_JOB_FILE) plan_job=$value ;;
        DUMP_STDERR_FILE) plan_stderr=$value ;;
        *) die dump_plan_invalid 4 ;;
    esac
done < "$plan_file"
[ "$schema_version" = "1" ] || die dump_plan_invalid 4
[ "$plan_job_id" = "$job_id" ] || die dump_plan_invalid 4
[ "$plan_type" = "$type" ] || die dump_plan_invalid 4
case "$database" in ''|*[!A-Za-z0-9_]*) die dump_plan_invalid 4 ;; esac
[ "${#database}" -le 64 ] || die dump_plan_invalid 4
case "$options_profile" in
    mariadb-dump-basic-v1) profile='basic' ;;
    mariadb-dump-full-v1) profile='full' ;;
    *) die dump_plan_invalid 4 ;;
esac
case "$max_dump_bytes" in ''|*[!0-9]*) die dump_plan_invalid 4 ;; esac
case "$max_duration_seconds" in ''|*[!0-9]*) die dump_plan_invalid 4 ;; esac
[ "$max_dump_bytes" -gt 0 ] || die dump_plan_invalid 4
[ "$max_duration_seconds" -gt 0 ] || die dump_plan_invalid 4
[ "$plan_sql" = "dump.sql.part" ] || die dump_plan_invalid 4
[ "$plan_exit" = "dump.exit" ] || die dump_plan_invalid 4
[ "$plan_job" = "dump.job" ] || die dump_plan_invalid 4
[ "$plan_stderr" = "dump.stderr" ] || die dump_plan_invalid 4
case "$dump_binary" in /*) ;; *) die dump_binary_invalid 3 ;; esac
[ ! -L "$dump_binary" ] && [ -f "$dump_binary" ] && [ -x "$dump_binary" ] || die dump_binary_invalid 3
if [ "$test_mode" -eq 1 ]; then
    test_root=${BACKUP_SENTINEL_TEST_ROOT:-}
    case "$dump_binary" in "$test_root"/*) ;; *) die dump_binary_outside_test_root 3 ;; esac
else
    case "$dump_binary" in
        /usr/bin/mariadb-dump|/usr/local/bin/mariadb-dump) ;;
        *) die dump_binary_not_approved 3 ;;
    esac
fi

blocks=$(( (max_dump_bytes + 511) / 512 ))
[ "$blocks" -gt 0 ] || blocks=1
dump_rc=0
if (
    ulimit -f "$blocks" || exit 125
    ulimit -t "$max_duration_seconds" || exit 125
    if [ "$profile" = "basic" ]; then
        exec "$dump_binary" "--defaults-file=$options_file" --single-transaction --quick --skip-lock-tables --hex-blob --skip-triggers --databases "$database"
    else
        exec "$dump_binary" "--defaults-file=$options_file" --single-transaction --quick --skip-lock-tables --hex-blob --triggers --routines --events --databases "$database"
    fi
) >"$sql_file" 2>"$stderr_file"; then
    dump_rc=0
else
    dump_rc=$?
fi
printf '%s\n' "$dump_rc" >"$exit_file"
printf '%s\n' "$job_id" >"$job_file"
chmod 600 "$sql_file" "$stderr_file" "$exit_file" "$job_file" 2>/dev/null || true

finish_failed() {
    reason=$1
    fail_rc=0
    if run_php_quiet fail "--config=$config" "--job=$job_id" "--token=$token" "--reason=$reason"; then
        fail_rc=0
    else
        fail_rc=$?
    fi
    if [ "$fail_rc" -eq 0 ] || [ "$fail_rc" -eq 7 ]; then
        run_php_quiet cleanup "--config=$config" "--job=$job_id" "--token=$token" >/dev/null 2>/dev/null || true
    fi
    die "$reason" 1
}

[ "$dump_rc" -eq 0 ] || finish_failed dump_exit_nonzero
[ "$(cat "$exit_file")" = "0" ] || finish_failed dump_exit_nonzero
[ "$(cat "$job_file")" = "$job_id" ] || finish_failed dump_validation_failed
[ ! -L "$sql_file" ] && [ -f "$sql_file" ] || finish_failed dump_validation_failed
sql_size=$(wc -c < "$sql_file" | tr -d ' ')
case "$sql_size" in ''|*[!0-9]*) finish_failed dump_validation_failed ;; esac
[ "$sql_size" -gt 0 ] || finish_failed dump_validation_failed
[ "$sql_size" -le "$max_dump_bytes" ] || finish_failed dump_size_limit_exceeded
last_byte=$(tail -c 1 "$sql_file" | od -An -tx1 | tr -d ' \n')
[ "$last_byte" = "0a" ] || finish_failed dump_validation_failed
last_line=$(tail -n 1 "$sql_file")
case "$last_line" in
    '-- Dump completed on '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]\ [0-9][0-9]:[0-9][0-9]:[0-9][0-9]) ;;
    *) finish_failed dump_validation_failed ;;
esac

finalize_rc=0
if run_php_quiet finalize "--config=$config" "--job=$job_id" "--token=$token"; then
    finalize_rc=0
else
    finalize_rc=$?
fi
if [ "$finalize_rc" -ne 0 ]; then
    finish_failed finalize_failed
fi

if [ "$publish" -eq 1 ]; then
    seal_rc=0
    if run_php_quiet seal-auto "--config=$config" "--job=$job_id" "--token=$token"; then
        seal_rc=0
    else
        seal_rc=$?
    fi
    if [ "$seal_rc" -ne 0 ]; then
        run_php_quiet cleanup "--config=$config" "--job=$job_id" "--token=$token" >/dev/null 2>/dev/null || true
        die seal_failed 1
    fi
    publish_rc=0
    if run_php_quiet publish "--config=$config" "--job=$job_id" "--token=$token"; then
        publish_rc=0
    else
        publish_rc=$?
    fi
    if [ "$publish_rc" -ne 0 ]; then
        run_php_quiet cleanup "--config=$config" "--job=$job_id" "--token=$token" >/dev/null 2>/dev/null || true
        die publish_failed 1
    fi
fi

if ! run_php_quiet cleanup "--config=$config" "--job=$job_id" "--token=$token"; then
    die cleanup_failed 1
fi
exit 0
