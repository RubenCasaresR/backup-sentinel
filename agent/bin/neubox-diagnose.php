<?php
declare(strict_types=1);

if (PHP_SAPI !== 'cli') {
    http_response_code(404);
    exit(2);
}

const DIAGNOSTIC_SCHEMA = 'backup-sentinel-neubox-diagnostic/1';

function emit_report(array $report, int $code): void
{
    $json = json_encode($report, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES);
    if (!is_string($json)) {
        $json = '{"schema":"' . DIAGNOSTIC_SCHEMA . '","result":"blocked","blockers":["json_encoding_failed"],"network_used":false,"data_accessed":false}';
        $code = 3;
    }
    fwrite(STDOUT, $json . PHP_EOL);
    exit($code);
}

function ini_list(string $name): array
{
    $raw = ini_get($name);
    if (!is_string($raw) || trim($raw) === '') {
        return [];
    }
    $items = preg_split('/[\s,]+/', $raw);
    if (!is_array($items)) {
        return [];
    }
    $result = [];
    foreach ($items as $item) {
        $item = strtolower(trim($item));
        if ($item !== '') {
            $result[] = $item;
        }
    }
    return array_values(array_unique($result));
}

function ini_text(string $name): ?string
{
    $value = ini_get($name);
    return is_string($value) ? $value : null;
}

function path_is_web_visible(string $path): bool
{
    $normalized = str_replace('\\', '/', strtolower($path));
    $segments = explode('/', $normalized);
    foreach (['public_html', 'www', 'htdocs', 'httpdocs', 'webroot'] as $name) {
        if (in_array($name, $segments, true)) {
            return true;
        }
    }
    $documentRoot = $_SERVER['DOCUMENT_ROOT'] ?? '';
    if (is_string($documentRoot) && $documentRoot !== '') {
        $resolved = realpath($documentRoot);
        if (is_string($resolved)) {
            $root = rtrim(str_replace('\\', '/', $resolved), '/');
            $candidate = rtrim($normalized, '/');
            if ($candidate === $root || str_starts_with($candidate . '/', $root . '/')) {
                return true;
            }
        }
    }
    return false;
}

function check_workdir(string $requested, array &$blockers): array
{
    $result = [
        'tested' => false,
        'outside_web_root' => false,
        'created' => false,
        'mode_0700' => false,
        'write' => false,
        'read' => false,
        'hash_match' => false,
        'gzip_roundtrip' => false,
        'zip_roundtrip' => false,
        'cleanup' => false,
        'free_mib' => null,
        'total_mib' => null,
    ];
    $requested = rtrim($requested, "/\\");
    if ($requested === '' || preg_match('/[\x00-\x1F]/', $requested) === 1) {
        $blockers[] = 'workdir_invalid';
        return $result;
    }
    $resolved = @realpath($requested);
    if (!is_string($resolved) || !@is_dir($resolved)) {
        $blockers[] = 'workdir_missing';
        return $result;
    }
    $resolved = str_replace('\\', '/', $resolved);
    $result['tested'] = true;
    $result['outside_web_root'] = !path_is_web_visible($resolved);
    if (!$result['outside_web_root']) {
        $blockers[] = 'workdir_web_visible';
        return $result;
    }
    if (@is_link($requested)) {
        $blockers[] = 'workdir_symlink';
        return $result;
    }
    if (!@is_readable($resolved) || !@is_writable($resolved)) {
        $blockers[] = 'workdir_unwritable';
        return $result;
    }
    if (function_exists('posix_geteuid')) {
        $owner = @fileowner($resolved);
        if ($owner !== false && $owner !== posix_geteuid()) {
            $blockers[] = 'workdir_owner_mismatch';
            return $result;
        }
    }
    $free = @disk_free_space($resolved);
    $total = @disk_total_space($resolved);
    $result['free_mib'] = is_float($free) || is_int($free) ? round($free / 1048576, 3) : null;
    $result['total_mib'] = is_float($total) || is_int($total) ? round($total / 1048576, 3) : null;

    try {
        $run = $resolved . '/neubox-diagnose-' . bin2hex(random_bytes(8));
    } catch (Throwable $error) {
        $blockers[] = 'random_source_failed';
        return $result;
    }
    if (!@mkdir($run, 0700)) {
        $blockers[] = 'workdir_create_failed';
        return $result;
    }
    @chmod($run, 0700);
    $result['created'] = true;
    $result['mode_0700'] = ((@fileperms($run) & 0777) === 0700);
    if (!$result['mode_0700']) {
        $blockers[] = 'workdir_mode';
    }

    $file = $run . '/fixture.bin';
    $zipPath = $run . '/fixture.zip';
    $fixture = null;
    try {
        $fixture = random_bytes(96);
        $handle = @fopen($file, 'xb');
        if ($handle === false) {
            $blockers[] = 'fixture_create_failed';
            return $result;
        }
        $written = @fwrite($handle, $fixture);
        @fflush($handle);
        if (function_exists('fsync')) {
            @fsync($handle);
        }
        @fclose($handle);
        @chmod($file, 0600);
        if ($written !== strlen($fixture)) {
            $blockers[] = 'fixture_write_failed';
            return $result;
        }
        $read = @file_get_contents($file);
        $result['write'] = true;
        $result['read'] = is_string($read) && $read === $fixture;
        $result['hash_match'] = is_string($read)
            && hash('sha256', $fixture) === hash('sha256', $read)
            && hash_file('sha256', $file) === hash('sha256', $fixture);
        if (!$result['read'] || !$result['hash_match']) {
            $blockers[] = 'fixture_readback_mismatch';
        }
        if (function_exists('gzencode') && function_exists('gzdecode')) {
            $compressed = @gzencode($fixture, 6);
            $expanded = is_string($compressed) ? @gzdecode($compressed) : false;
            $result['gzip_roundtrip'] = is_string($expanded) && $expanded === $fixture;
        }
        if (!$result['gzip_roundtrip']) {
            $blockers[] = 'gzip_unavailable';
        }
        if (class_exists('ZipArchive')) {
            $zip = new ZipArchive();
            $opened = $zip->open($zipPath, ZipArchive::CREATE | ZipArchive::OVERWRITE);
            if ($opened === true) {
                $added = $zip->addFromString('fixture.bin', $fixture);
                $closed = $zip->close();
                if ($added && $closed) {
                    $reader = new ZipArchive();
                    if ($reader->open($zipPath) === true) {
                        $zipRead = $reader->getFromName('fixture.bin');
                        $result['zip_roundtrip'] = is_string($zipRead) && $zipRead === $fixture;
                        $reader->close();
                    }
                }
            }
        }
        if (!$result['zip_roundtrip']) {
            $blockers[] = 'zip_unavailable';
        }
    } catch (Throwable $error) {
        $blockers[] = 'fixture_operation_failed';
    } finally {
        foreach ([$file, $zipPath] as $path) {
            if (@is_file($path) || @is_link($path)) {
                @unlink($path);
            }
        }
        @rmdir($run);
        $result['cleanup'] = !@file_exists($run) && !@file_exists($file) && !@file_exists($zipPath);
        if (!$result['cleanup']) {
            $blockers[] = 'cleanup_failed';
        }
    }
    return $result;
}

$options = getopt('', ['work-dir:']);
if (!is_array($options) || !isset($options['work-dir']) || !is_string($options['work-dir'])) {
    fwrite(STDERR, "usage: php neubox-diagnose.php --work-dir=/absolute/private/directory\n");
    exit(2);
}

$blockers = [];
$workdir = check_workdir($options['work-dir'], $blockers);
$disabledFunctions = ini_list('disable_functions');
$processNames = ['exec', 'shell_exec', 'system', 'passthru', 'proc_open', 'popen', 'pcntl_exec'];
$processFunctions = [];
foreach ($processNames as $name) {
    $processFunctions[$name] = function_exists($name) && !in_array($name, $disabledFunctions, true);
}
$processExecution = in_array(true, $processFunctions, true);
$pdoDrivers = [];
if (class_exists('PDO') && method_exists('PDO', 'getAvailableDrivers')) {
    $pdoDrivers = PDO::getAvailableDrivers();
}
$cipherMethods = function_exists('openssl_get_cipher_methods') ? array_map('strtolower', openssl_get_cipher_methods()) : [];
$digestMethods = function_exists('openssl_get_md_methods') ? array_map('strtolower', openssl_get_md_methods()) : [];
$aead = false;
if (in_array('aes-256-gcm', $cipherMethods, true) && function_exists('openssl_encrypt') && function_exists('openssl_decrypt')) {
    try {
        $key = random_bytes(32);
        $iv = random_bytes(12);
        $tag = '';
        $ciphertext = @openssl_encrypt('fixture', 'aes-256-gcm', $key, OPENSSL_RAW_DATA, $iv, $tag, '', 16);
        $plaintext = is_string($ciphertext) ? @openssl_decrypt($ciphertext, 'aes-256-gcm', $key, OPENSSL_RAW_DATA, $iv, $tag) : false;
        $aead = is_string($plaintext) && $plaintext === 'fixture';
    } catch (Throwable $error) {
        $aead = false;
    }
}
if (!$aead) {
    $blockers[] = 'openssl_aead_unavailable';
}
if (!in_array('mysql', $pdoDrivers, true)) {
    $blockers[] = 'pdo_mysql_unavailable';
}
if (!extension_loaded('hash') || !in_array('sha256', hash_algos(), true)) {
    $blockers[] = 'sha256_unavailable';
}
if (!extension_loaded('openssl')) {
    $blockers[] = 'openssl_unavailable';
}
if (!extension_loaded('zlib')) {
    $blockers[] = 'zlib_unavailable';
}
if (!extension_loaded('zip') || !class_exists('ZipArchive')) {
    $blockers[] = 'zip_unavailable';
}
if (!extension_loaded('pdo') || !extension_loaded('pdo_mysql')) {
    $blockers[] = 'pdo_mysql_unavailable';
}

$criticalMissing = false;
foreach (['write', 'read', 'hash_match', 'gzip_roundtrip', 'zip_roundtrip'] as $key) {
    if (!$workdir[$key]) {
        $criticalMissing = true;
    }
}
if (!$aead || !in_array('mysql', $pdoDrivers, true) || !$workdir['outside_web_root'] || !$workdir['mode_0700'] || !$workdir['cleanup']) {
    $criticalMissing = true;
}
$blockers = array_values(array_unique($blockers));
$result = 'pass';
if ($blockers !== []) {
    $result = $criticalMissing ? 'blocked' : 'partial';
}

$report = [
    'schema' => DIAGNOSTIC_SCHEMA,
    'generated_at' => gmdate('Y-m-d\TH:i:s\Z'),
    'result' => $result,
    'compatibility_conclusion' => 'not_established',
    'php' => [
        'version' => PHP_VERSION,
        'version_id' => PHP_VERSION_ID,
        'sapi' => PHP_SAPI,
        'int_size' => PHP_INT_SIZE,
        'memory_limit' => ini_text('memory_limit'),
        'max_execution_time' => ini_text('max_execution_time'),
        'max_input_time' => ini_text('max_input_time'),
        'upload_max_filesize' => ini_text('upload_max_filesize'),
        'post_max_size' => ini_text('post_max_size'),
        'max_file_uploads' => ini_text('max_file_uploads'),
        'timezone' => date_default_timezone_get(),
        'disable_functions' => $disabledFunctions,
        'disable_classes' => ini_list('disable_classes'),
        'open_basedir_set' => (ini_text('open_basedir') ?? '') !== '',
        'allow_url_fopen' => filter_var(ini_get('allow_url_fopen'), FILTER_VALIDATE_BOOL),
        'phar_readonly' => filter_var(ini_get('phar.readonly'), FILTER_VALIDATE_BOOL),
    ],
    'extensions' => [
        'json' => extension_loaded('json'),
        'hash' => extension_loaded('hash'),
        'openssl' => extension_loaded('openssl'),
        'pdo' => extension_loaded('pdo'),
        'pdo_mysql' => extension_loaded('pdo_mysql'),
        'mysqli' => extension_loaded('mysqli'),
        'zip' => extension_loaded('zip'),
        'zlib' => extension_loaded('zlib'),
        'phar' => extension_loaded('phar'),
        'curl' => extension_loaded('curl'),
        'mbstring' => extension_loaded('mbstring'),
        'fileinfo' => extension_loaded('fileinfo'),
        'sodium' => extension_loaded('sodium'),
    ],
    'capabilities' => [
        'sha256' => extension_loaded('hash') && in_array('sha256', hash_algos(), true),
        'aes_256_gcm' => $aead,
        'openssl_sign' => function_exists('openssl_sign'),
        'openssl_verify' => function_exists('openssl_verify'),
        'openssl_sha256' => in_array('sha256', $digestMethods, true),
        'gzip' => $workdir['gzip_roundtrip'],
        'zip' => $workdir['zip_roundtrip'],
        'phar' => extension_loaded('phar'),
        'flock' => function_exists('flock'),
        'fsync' => function_exists('fsync'),
        'posix_fallocate' => function_exists('posix_fallocate'),
        'rename_noreplace' => false,
        'process_execution' => $processExecution,
    ],
    'process_functions' => $processFunctions,
    'database' => [
        'pdo_drivers' => $pdoDrivers,
        'pdo_mysql' => in_array('mysql', $pdoDrivers, true),
        'connection_tested' => false,
        'query_tested' => false,
    ],
    'workdir' => $workdir,
    'network_used' => false,
    'business_data_accessed' => false,
    'writes_performed' => $workdir['created'] ? 'fixture_only' : 'none',
    'paths_redacted' => true,
    'blockers' => $blockers,
    'notes' => [
        'no_database_connection',
        'no_process_execution_invoked',
        'no_network_used',
        'php_diagnostic_not_a_compatibility_conclusion',
    ],
];

emit_report($report, $result === 'pass' ? 0 : ($result === 'partial' ? 2 : 3));
