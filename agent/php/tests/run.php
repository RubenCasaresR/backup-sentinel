<?php
declare(strict_types=1);

$root = dirname(__DIR__);
spl_autoload_register(static function (string $class) use ($root): void {
    $prefix = 'BackupSentinel\\Agent\\';
    if (!str_starts_with($class, $prefix)) {
        return;
    }
    $path = $root . '/src/' . str_replace('\\', '/', substr($class, strlen($prefix))) . '.php';
    if (is_file($path)) {
        require $path;
    }
});

use BackupSentinel\Agent\Config\AgentConfig;
use BackupSentinel\Agent\Config\DatabaseOptions;
use BackupSentinel\Agent\Config\DatabaseSettings;
use BackupSentinel\Agent\Crypto\ArtifactAad;
use BackupSentinel\Agent\Crypto\KeyEnvelope;
use BackupSentinel\Agent\Crypto\SecretStream;
use BackupSentinel\Agent\Crypto\Signer;
use BackupSentinel\Agent\Database\DumpResult;
use BackupSentinel\Agent\Database\InventoryCoverage;
use BackupSentinel\Agent\Files\SourcePlanner;
use BackupSentinel\Agent\Files\ZipCapture;
use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\CanonicalJson;
use BackupSentinel\Agent\Support\FileUtil;
use BackupSentinel\Agent\Support\JsonObject;
use BackupSentinel\Agent\Support\PathGuard;
use BackupSentinel\Agent\Support\Platform;
use BackupSentinel\Agent\Support\StorageBudget;
use BackupSentinel\Agent\Support\StrictJson;

$tests = [];
$failures = 0;

function test(string $name, callable $fn): void
{
    global $tests;
    $tests[] = [$name, $fn];
}

function check(bool $condition, string $message = 'assertion failed'): void
{
    if (!$condition) {
        throw new RuntimeException($message);
    }
}

function same(mixed $expected, mixed $actual, string $message = ''): void
{
    if ($expected !== $actual) {
        throw new RuntimeException(
            ($message !== '' ? $message . ': ' : '') . 'expected ' . var_export($expected, true) . ', got ' . var_export($actual, true)
        );
    }
}

function expectError(callable $fn, string $code): void
{
    try {
        $fn();
    } catch (AgentError $error) {
        same($code, $error->errorCode, 'error code');
        return;
    }
    throw new RuntimeException('expected AgentError ' . $code);
}

function removeTree(string $path): void
{
    if (is_link($path) || is_file($path)) {
        @unlink($path);
        return;
    }
    if (!is_dir($path)) {
        return;
    }
    foreach (array_diff(scandir($path) ?: [], ['.', '..']) as $entry) {
        removeTree($path . '/' . $entry);
    }
    @rmdir($path);
}

function unitConfig(string $root, array $policy, array $limitsOverride = []): AgentConfig
{
    $private = PathGuard::normalizeAbsolute($root . '/private', 'path_invalid');
    $web = PathGuard::normalizeAbsolute($root . '/web', 'path_invalid');
    $transfer = PathGuard::normalizeAbsolute($root . '/transfer', 'path_invalid');
    $source = PathGuard::normalizeAbsolute($root . '/source', 'path_invalid');
    $limits = array_merge([
        'max_files' => 100,
        'max_file_bytes' => 1048576,
        'max_total_bytes' => 4194304,
        'max_zip_members' => 100,
        'max_uncompressed_bytes' => 8388608,
        'max_manifest_bytes' => 1048576,
        'max_depth' => 16,
        'max_duration_seconds' => 60,
        'max_memory_bytes' => 134217728,
        'chunk_size_bytes' => 1048576,
    ], $limitsOverride);
    return new AgentConfig(
        configPath: $private . '/agent.json',
        schemaVersion: 1,
        configProfile: 'backup-sentinel-neubox-config/1',
        agentVersion: '0.1.0',
        runtimeProfile: 'fixture',
        siteId: 'site_fixture',
        sourceId: 'source_fixture',
        agentId: 'agent_fixture',
        privateRoot: $private,
        webRoots: [$web],
        transferRoot: $transfer,
        sourceRoot: $source,
        allowedDirectories: ['site'],
        exclusions: [],
        limits: $limits,
        policy: $policy,
        database: new DatabaseSettings(
            enabled: false,
            name: 'fixture_db',
            optionsFile: '',
            dumpBinary: '',
            optionsProfile: 'mariadb-dump-basic-v1',
            maxDumpBytes: 4096,
            expectedObjects: [],
            inventoryFile: '',
            requireInnodb: false,
            options: null,
        ),
        auditLogFile: $private . '/logs/audit.log',
        auditMaxBytes: 1048576,
    );
}

function unitFixture(string $policyMode = 'fail'): array
{
    $base = PathGuard::normalizeAbsolute(sys_get_temp_dir() . '/bs1032_unit_' . bin2hex(random_bytes(6)), 'path_invalid');
    foreach (['', '/private', '/private/logs', '/private/work', '/private/staging', '/web', '/transfer', '/source', '/source/site', '/source/site/empty'] as $suffix) {
        @mkdir($base . $suffix, 0700, true);
    }
    file_put_contents($base . '/source/site/a.txt', "alpha\n");
    file_put_contents($base . '/source/site/b.txt', "beta\n");
    $config = unitConfig($base, ['symlink_policy' => 'reject', 'on_unreadable' => 'fail', 'on_changed' => $policyMode]);
    $jobId = '11111111-1111-4111-8111-111111111111';
    $work = $base . '/private/work/' . $jobId;
    $staging = $base . '/private/staging/' . $jobId;
    mkdir($work, 0700, true);
    mkdir($staging, 0700, true);
    return [$base, $config, $jobId, $work, $staging];
}

test('canonical data encoding and exact round trip', static function (): void {
    same('[]', CanonicalJson::encodeData([]));
    same('{}', CanonicalJson::encodeData(new JsonObject([])));
    same('{"a":{"y":null,"z":true},"b":1}', CanonicalJson::encodeData(['b' => 1, 'a' => ['z' => true, 'y' => null]]));
    same('"\\u00f1"', CanonicalJson::encodeData('ñ'));
    same('"\\ud83d\\ude00"', CanonicalJson::encodeData('😀'));
    same('"a/b"', CanonicalJson::encodeData('a/b'));
    same('"\\u007f"', CanonicalJson::encodeData("\x7F"));
    same('"\\u0001"', CanonicalJson::encodeData("\x01"));
    same('"\\b\\t\\n\\f\\r"', CanonicalJson::encodeData("\x08\x09\x0A\x0C\x0D"));
    same('"' . '\\"' . '\\\\' . '"', CanonicalJson::encodeData("\"\\"));
    $document = CanonicalJson::encodeDataDocument(['b' => 1, 'a' => 2]);
    same("{\"a\":2,\"b\":1}\n", $document);
    same(['a' => 2, 'b' => 1], CanonicalJson::decodeDataExact($document));
    expectError(static fn (): mixed => CanonicalJson::decodeDataExact("{\"b\":1,\"a\":2}\n"), 'json_not_canonical');
    expectError(static fn (): mixed => CanonicalJson::decodeDataExact("{\"a\":2,\"b\":1}"), 'json_not_canonical');
    expectError(static fn (): string => CanonicalJson::encodeData(['bad' => 9007199254740992]), 'json_integer_out_of_range');
});

test('strict json duplicate key and limits', static function (): void {
    expectError(static fn (): mixed => StrictJson::decode('{"a":1,"a":2}'), 'json_duplicate_key');
    expectError(static fn (): mixed => StrictJson::decode('{"a":1} trailing'), 'json_trailing_data');
    expectError(static fn (): mixed => StrictJson::decode("\xEF\xBB\xBF{}"), 'json_invalid_bom');
    expectError(static fn (): mixed => StrictJson::decode('{"a":"\\ud800"}'), 'json_invalid_unicode');
});

test('platform mode checks', static function (): void {
    Platform::assertFileMode(0600, 0600, 'secret_file_insecure');
    Platform::assertFileMode(0700, 0700, 'private_dir_insecure');
    expectError(static fn (): mixed => Platform::assertFileMode(0644, 0600, 'secret_file_insecure'), 'secret_file_insecure');
    expectError(static fn (): mixed => Platform::assertFileMode(0755, 0700, 'private_dir_insecure'), 'private_dir_insecure');
});

test('database options strict profile', static function (): void {
    $parsed = DatabaseOptions::parse("[client]\nuser=u\npassword=p-123\nhost=localhost\nport=3306\n");
    same(
        "[client]\nhost=localhost\nuser=u\npassword=p-123\nport=3306\n",
        $parsed->toPrivateContent(),
    );
    expectError(static fn (): mixed => DatabaseOptions::parse("[client]\nuser=u\npassword=p\nexec=/bin/sh\n"), 'database_options_invalid');
    expectError(static fn (): mixed => DatabaseOptions::parse("[client]\nuser=u\npassword=p\nuser=u2\n"), 'database_options_invalid');
    expectError(static fn (): mixed => DatabaseOptions::parse("[client]\nuser=u\npassword=p\nport=70000\n"), 'database_options_invalid');
    expectError(static fn (): mixed => DatabaseOptions::parse("[client]\nuser=u\npassword=p\npassword=p\n"), 'database_options_invalid');
});

test('dump marker strict final line', static function (): void {
    $base = PathGuard::normalizeAbsolute(sys_get_temp_dir() . '/bs1032_marker_' . bin2hex(random_bytes(6)), 'path_invalid');
    mkdir($base, 0700, true);
    try {
        $valid = $base . '/valid.sql';
        file_put_contents($valid, "SELECT 1;\n-- Dump completed on 2026-12-17 12:00:00\n");
        DumpResult::assertFinalMarker($valid);
        $missingNewline = $base . '/nonewline.sql';
        file_put_contents($missingNewline, "-- Dump completed on 2026-12-17 12:00:00");
        expectError(static fn (): mixed => DumpResult::assertFinalMarker($missingNewline), 'dump_marker_invalid');
        $trailing = $base . '/trailing.sql';
        file_put_contents($trailing, "-- Dump completed on 2026-12-17 12:00:00\nSELECT 1;\n");
        expectError(static fn (): mixed => DumpResult::assertFinalMarker($trailing), 'dump_marker_invalid');
        $badDate = $base . '/baddate.sql';
        file_put_contents($badDate, "-- Dump completed on 2026-12-17 12:00\n");
        expectError(static fn (): mixed => DumpResult::assertFinalMarker($badDate), 'dump_marker_invalid');
    } finally {
        removeTree($base);
    }
});

test('files capture deterministic and empty tree', static function (): void {
    [$base, $config, $jobId, $work, $staging] = unitFixture('fail');
    try {
        $planner = new SourcePlanner($config);
        $plan = $planner->plan();
        same(2, $plan['totals']['files']);
        $summary = (new ZipCapture($config))->capture($jobId, $work, $staging, $plan);
        same(2, $summary['files_count']);
        check($summary['consistent'] === true, 'consistent');
        $zip = new ZipArchive();
        same(true, $zip->open($staging . '/files.zip', ZipArchive::CHECKCONS));
        $names = [];
        for ($i = 0; $i < $zip->numFiles; $i++) {
            $names[] = $zip->statIndex($i)['name'];
        }
        $zip->close();
        sort($names, SORT_STRING);
        same(['site/a.txt', 'site/b.txt'], $names);
    } finally {
        removeTree($base);
    }

    $emptyBase = PathGuard::normalizeAbsolute(sys_get_temp_dir() . '/bs1032_empty_' . bin2hex(random_bytes(6)), 'path_invalid');
    foreach (['', '/private', '/private/logs', '/private/work', '/private/staging', '/web', '/transfer', '/source', '/source/site'] as $suffix) {
        mkdir($emptyBase . $suffix, 0700, true);
    }
    try {
        $emptyConfig = unitConfig($emptyBase, ['symlink_policy' => 'reject', 'on_unreadable' => 'fail', 'on_changed' => 'fail']);
        $emptyJob = '22222222-2222-4222-8222-222222222222';
        mkdir($emptyBase . '/private/work/' . $emptyJob, 0700, true);
        mkdir($emptyBase . '/private/staging/' . $emptyJob, 0700, true);
        $plan = (new SourcePlanner($emptyConfig))->plan();
        same(0, $plan['totals']['files']);
        $summary = (new ZipCapture($emptyConfig))->capture(
            $emptyJob,
            $emptyBase . '/private/work/' . $emptyJob,
            $emptyBase . '/private/staging/' . $emptyJob,
            $plan,
        );
        same(0, $summary['files_count']);
        check($summary['consistent'] === true, 'empty consistent');
    } finally {
        removeTree($emptyBase);
    }
});

test('files changed between plan and capture fail or warn', static function (): void {
    [$base, $config, $jobId, $work, $staging] = unitFixture('fail');
    try {
        $plan = (new SourcePlanner($config))->plan();
        file_put_contents($base . '/source/site/a.txt', "alpha-changed-longer\n");
        expectError(static fn (): mixed => (new ZipCapture($config))->capture($jobId, $work, $staging, $plan), 'source_changed');
        check(!is_file($staging . '/files.zip'), 'no partial staging zip');
    } finally {
        removeTree($base);
    }

    [$base, $config, $jobId, $work, $staging] = unitFixture('warn');
    try {
        $plan = (new SourcePlanner($config))->plan();
        file_put_contents($base . '/source/site/a.txt', "alpha-changed-longer\n");
        $summary = (new ZipCapture($config))->capture($jobId, $work, $staging, $plan);
        check($summary['consistent'] === false, 'warning must clear consistent');
        $index = CanonicalJson::decodeDataExact((string) file_get_contents($staging . '/files-index.json'));
        same(1, count($index['warnings']));
        same('site/a.txt', $index['warnings'][0]['path']);
        same('changed_during_capture', $index['warnings'][0]['reason']);
    } finally {
        removeTree($base);
    }
});

test('file limits fail before capture', static function (): void {
    [$base, $config, $jobId, $work, $staging] = unitFixture('fail');
    try {
        $plan = (new SourcePlanner($config))->plan();
        $strict = unitConfig($base, ['symlink_policy' => 'reject', 'on_unreadable' => 'fail', 'on_changed' => 'fail'], ['max_file_bytes' => 2, 'max_total_bytes' => 100]);
        expectError(static fn (): mixed => (new SourcePlanner($strict))->plan(), 'file_size_limit_exceeded');
        $strictTotal = unitConfig($base, ['symlink_policy' => 'reject', 'on_unreadable' => 'fail', 'on_changed' => 'fail'], ['max_total_bytes' => 10, 'max_file_bytes' => 6]);
        expectError(static fn (): mixed => (new SourcePlanner($strictTotal))->plan(), 'total_size_limit_exceeded');
        $strictFiles = unitConfig($base, ['symlink_policy' => 'reject', 'on_unreadable' => 'fail', 'on_changed' => 'fail'], ['max_files' => 1, 'max_total_bytes' => 100]);
        expectError(static fn (): mixed => (new SourcePlanner($strictFiles))->plan(), 'file_count_limit_exceeded');
        check(count($plan['files']) === 2, 'baseline plan');
        check(!is_file($staging . '/files.zip'), 'no zip created');
    } finally {
        removeTree($base);
    }
});

test('storage budget is conservative and fail closed', static function (): void {
    StorageBudget::assertFreeBytes(1000, 1000);
    expectError(static fn (): mixed => StorageBudget::assertFreeBytes(999, 1000), 'insufficient_space');
    expectError(static fn (): mixed => StorageBudget::assertFreeBytes(false, 1), 'insufficient_space');
    $base = PathGuard::normalizeAbsolute(sys_get_temp_dir() . '/bs1032_budget_' . bin2hex(random_bytes(6)), 'path_invalid');
    foreach (['', '/private', '/private/logs', '/web', '/transfer', '/source', '/source/site'] as $suffix) {
        mkdir($base . $suffix, 0700, true);
    }
    try {
        $config = unitConfig($base, ['symlink_policy' => 'reject', 'on_unreadable' => 'fail', 'on_changed' => 'fail']);
        same(StorageBudget::MIN_MARGIN_BYTES + 4194304 + 8388608, StorageBudget::requiredBytes($config, 'FILES'));
        same(StorageBudget::MIN_MARGIN_BYTES + 4096, StorageBudget::requiredBytes($config, 'DATABASE'));
        same(StorageBudget::MIN_MARGIN_BYTES + 4194304 + 8388608 + 4096, StorageBudget::requiredBytes($config, 'FULL'));
        StorageBudget::assertAvailable($config, 'FILES');
        $sealingOverhead = 65536 + 64 + 1048576;
        same(
            $sealingOverhead + SecretStream::ciphertextSize(8388608),
            StorageBudget::requiredSealingBytes($config, 'FILES'),
        );
        same(
            $sealingOverhead + SecretStream::ciphertextSize(4096),
            StorageBudget::requiredSealingBytes($config, 'DATABASE'),
        );
        same(
            $sealingOverhead + SecretStream::ciphertextSize(4194304) + SecretStream::ciphertextSize(4096),
            StorageBudget::requiredSealingBytes($config, 'FULL', ['FILES' => 4194304, 'DATABASE' => 4096]),
        );
        same(
            $sealingOverhead + SecretStream::ciphertextSize(8388608) + SecretStream::ciphertextSize(4096),
            StorageBudget::requiredSealingBytes($config, 'FULL'),
        );
    } finally {
        removeTree($base);
    }
});

test('publication storage budget reserves buffer and fails closed', static function (): void {
    same(1234 + StorageBudget::PUBLICATION_BUFFER_BYTES, StorageBudget::requiredPublicationBytes(1234));
    same(StorageBudget::PUBLICATION_BUFFER_BYTES, StorageBudget::requiredPublicationBytes(0));
    same(PHP_INT_MAX, StorageBudget::requiredPublicationBytes(PHP_INT_MAX));
    expectError(
        static fn (): mixed => StorageBudget::requiredPublicationBytes(-1),
        'package_verification_failed',
    );
    $base = PathGuard::normalizeAbsolute(sys_get_temp_dir() . '/bs1032_pubbudget_' . bin2hex(random_bytes(6)), 'path_invalid');
    foreach (['', '/private', '/private/logs', '/web', '/transfer', '/source', '/source/site'] as $suffix) {
        mkdir($base . $suffix, 0700, true);
    }
    try {
        $config = unitConfig($base, ['symlink_policy' => 'reject', 'on_unreadable' => 'fail', 'on_changed' => 'fail']);
        $required = StorageBudget::requiredPublicationBytes(4096);
        StorageBudget::assertPublicationAvailable($config, 4096, $required);
        StorageBudget::assertPublicationAvailable($config, 4096, (float) $required);
        expectError(
            static fn (): mixed => StorageBudget::assertPublicationAvailable($config, 4096, $required - 1),
            'insufficient_space',
        );
        expectError(
            static fn (): mixed => StorageBudget::assertPublicationAvailable($config, 4096, false),
            'insufficient_space',
        );
    } finally {
        removeTree($base);
    }
});

test('production database capture is fail closed without fixture inventory', static function (): void {
    $base = PathGuard::normalizeAbsolute(sys_get_temp_dir() . '/bs1032_prod_' . bin2hex(random_bytes(6)), 'path_invalid');
    mkdir($base, 0700, true);
    try {
        $private = $base . '/private';
        $source = $base . '/source';
        $transfer = $base . '/transfer';
        $web = $base . '/web';
        foreach ([$private, $source, $transfer, $web] as $dir) {
            mkdir($dir, 0700, true);
        }
        $config = new AgentConfig(
            configPath: $private . '/agent.json',
            schemaVersion: 1,
            configProfile: 'backup-sentinel-neubox-config/1',
            agentVersion: '0.1.0',
            runtimeProfile: 'production',
            siteId: 'site_fixture',
            sourceId: 'source_fixture',
            agentId: 'agent_fixture',
            privateRoot: $private,
            webRoots: [$web],
            transferRoot: $transfer,
            sourceRoot: $source,
            allowedDirectories: ['site'],
            exclusions: [],
            limits: [
                'max_files' => 100, 'max_file_bytes' => 1048576, 'max_total_bytes' => 4194304,
                'max_zip_members' => 100, 'max_uncompressed_bytes' => 8388608, 'max_manifest_bytes' => 1048576,
                'max_depth' => 16, 'max_duration_seconds' => 60, 'max_memory_bytes' => 134217728,
                'chunk_size_bytes' => 1048576,
            ],
            policy: ['symlink_policy' => 'reject', 'on_unreadable' => 'fail', 'on_changed' => 'fail'],
            database: new DatabaseSettings(
                enabled: true,
                name: 'fixture_db',
                optionsFile: $private . '/database.cnf',
                dumpBinary: '/usr/bin/mariadb-dump',
                optionsProfile: 'mariadb-dump-full-v1',
                maxDumpBytes: 4096,
                expectedObjects: [
                    'tables' => ['users', 'orders'], 'views' => ['v_users'], 'triggers' => [],
                    'routines' => ['routine_one'], 'events' => [], 'sequences' => [],
                ],
                inventoryFile: '',
                requireInnodb: true,
                options: DatabaseOptions::parse("[client]\nuser=u\npassword=p-123456\n"),
            ),
            auditLogFile: $private . '/logs/audit.log',
            auditMaxBytes: 1048576,
        );
        expectError(static fn (): mixed => InventoryCoverage::verify($config), 'database_inventory_unverified');
    } finally {
        removeTree($base);
    }
});

test('hardlinked source files are rejected by planner and capture race', static function (): void {
    [$base, $config, $jobId, $work, $staging] = unitFixture('fail');
    try {
        $planner = new SourcePlanner($config);
        $plan = $planner->plan();
        same(2, $plan['totals']['files']);
        $hardlink = $base . '/source/site/hard.txt';
        check(link($base . '/source/site/a.txt', $hardlink), 'hardlink created');
        expectError(static fn (): mixed => $planner->plan(), 'hardlink_rejected');
        expectError(static fn (): mixed => (new ZipCapture($config))->capture($jobId, $work, $staging, $plan), 'hardlink_rejected');
        check(!is_file($staging . '/files.zip'), 'no staging archive after hardlink rejection');
        check(!is_link($staging . '/files.zip'), 'no staging symlink after hardlink rejection');
        unlink($hardlink);
        $secondPlan = $planner->plan();
        $summary = (new ZipCapture($config))->capture($jobId, $work, $staging, $secondPlan);
        same(2, $summary['files_count']);
        same($summary['files_zip_size'], (int) filesize($staging . '/files.zip'));
    } finally {
        removeTree($base);
    }
});

test('crypto protocol primitives round trip, domain separation, and framing boundaries', static function (): void {
    $key = random_bytes(32);
    $aad = ArtifactAad::build(
        '11111111-1111-4111-8111-111111111111',
        'files.zip.enc',
        'recovery-v1',
        'zip',
        225,
    );
    same(
        '50c255b887a5279d3b7e6cb36fc0c53db8dbb4f5ec57c4aef78cc5bae8cbf4b3',
        hash('sha256', $aad),
        'canonical AAD vector',
    );
    foreach ([0, 1, 1048575, 1048576, 1048577] as $size) {
        $plaintext = $size === 0 ? '' : random_bytes($size);
        $wire = SecretStream::encryptString($plaintext, $key, $aad);
        same(SecretStream::ciphertextSize($size), strlen($wire), 'framing size ' . $size);
        same($plaintext, SecretStream::decryptString($wire, $key, $aad), 'roundtrip ' . $size);
    }
    $wire = SecretStream::encryptString('payload', $key, $aad);
    $tampered = $wire;
    $last = strlen($tampered) - 1;
    $tampered[$last] = chr(ord($tampered[$last]) ^ 0x01);
    expectError(static fn (): mixed => SecretStream::decryptString($tampered, $key, $aad), 'crypto_authentication_failed');
    expectError(static fn (): mixed => SecretStream::decryptString(substr($wire, 0, -1), $key, $aad), 'crypto_protocol_error');
    expectError(static fn (): mixed => SecretStream::decryptString($wire . "\x00", $key, $aad), 'crypto_protocol_error');
    expectError(static fn (): mixed => SecretStream::decryptString($wire, $key, $aad . 'x'), 'crypto_authentication_failed');
    expectError(static fn (): mixed => SecretStream::decryptString($wire, random_bytes(32), $aad), 'crypto_authentication_failed');
    $badPrefix = substr($wire, 0, 24) . "\x00\x00\x00\x00" . substr($wire, 28);
    expectError(static fn (): mixed => SecretStream::decryptString($badPrefix, $key, $aad), 'crypto_protocol_error');
    expectError(static fn (): mixed => SecretStream::encryptString('x', 'short', $aad), 'crypto_protocol_error');
    expectError(static fn (): mixed => SecretStream::ciphertextSize(SecretStream::MAX_PLAINTEXT_BYTES + 1), 'crypto_protocol_error');

    $base = PathGuard::normalizeAbsolute(sys_get_temp_dir() . '/bs1032_stream_' . bin2hex(random_bytes(6)), 'path_invalid');
    mkdir($base, 0700, true);
    try {
        $source = $base . '/plain.bin';
        $cipher = $base . '/cipher.bin';
        $output = $base . '/plain.out';
        $plaintext = random_bytes(1048580);
        FileUtil::atomicWrite($source, $plaintext, 0600);
        $encrypted = SecretStream::encryptFile($source, $cipher, $key, $aad);
        same(strlen($plaintext), $encrypted['plaintext_size']);
        same(SecretStream::ciphertextSize(strlen($plaintext)), $encrypted['ciphertext_size']);
        SecretStream::validateCiphertextStructureFile($cipher, strlen($plaintext));
        $decrypted = SecretStream::decryptFile($cipher, $output, $key, $aad);
        same($encrypted['ciphertext_sha256'], $decrypted['ciphertext_sha256']);
        same($plaintext, file_get_contents($output));
        $tamperedFile = $base . '/tampered.bin';
        $bytes = file_get_contents($cipher);
        $bytes[27] = chr(ord($bytes[27]) ^ 0x01);
        FileUtil::atomicWrite($tamperedFile, $bytes, 0600);
        expectError(static fn (): mixed => SecretStream::validateCiphertextStructureFile($tamperedFile, strlen($plaintext)), 'crypto_protocol_error');
    } finally {
        removeTree($base);
    }
});

test('key envelopes and manifest signatures reject wrong keys and tampering', static function (): void {
    $pair = sodium_crypto_box_keypair();
    $public = sodium_crypto_box_publickey($pair);
    $secret = sodium_crypto_box_secretkey($pair);
    $contentKey = random_bytes(32);
    $sealed = KeyEnvelope::sealRaw($contentKey, $public);
    same(80, strlen($sealed));
    same($contentKey, KeyEnvelope::openRaw($sealed, $public, $secret));
    $other = sodium_crypto_box_keypair();
    expectError(
        static fn (): mixed => KeyEnvelope::openRaw($sealed, sodium_crypto_box_publickey($other), sodium_crypto_box_secretkey($other)),
        'crypto_authentication_failed',
    );
    $encoded = base64_encode($sealed);
    same($sealed, KeyEnvelope::decodeBase64($encoded));
    same(108, strlen(KeyEnvelope::sealBase64($contentKey, $public)));
    expectError(static fn (): mixed => KeyEnvelope::decodeBase64($encoded . "\n"), 'key_envelope_invalid');
    expectError(static fn (): mixed => KeyEnvelope::decodeBase64(base64_encode(random_bytes(79))), 'key_envelope_invalid');

    $signing = sodium_crypto_sign_keypair();
    $publicSign = sodium_crypto_sign_publickey($signing);
    $secretSign = sodium_crypto_sign_secretkey($signing);
    $manifest = CanonicalJson::encodeDataDocument(['schema_version' => 1, 'value' => 'ñ']) . "\n";
    $signature = Signer::sign($manifest, $secretSign);
    same(64, strlen($signature));
    Signer::verify($manifest, $signature, $publicSign);
    $tamperedSignature = $signature;
    $tamperedSignature[0] = chr(ord($tamperedSignature[0]) ^ 0x01);
    expectError(static fn (): mixed => Signer::verify($manifest, $tamperedSignature, $publicSign), 'signature_invalid');
    expectError(static fn (): mixed => Signer::verify($manifest . ' ', $signature, $publicSign), 'signature_invalid');
    same(Signer::DOMAIN . "\n" . $manifest, Signer::domainMessage($manifest));
});

test('atomic write is exclusive, private, and leaves no partial temp', static function (): void {
    $base = PathGuard::normalizeAbsolute(sys_get_temp_dir() . '/bs1032_atomic_' . bin2hex(random_bytes(6)), 'path_invalid');
    mkdir($base, 0700, true);
    try {
        $path = $base . '/secret.json';
        $previousUmask = umask(0000);
        try {
            FileUtil::atomicWrite($path, '{"a":1}', 0600, true);
        } finally {
            umask($previousUmask);
        }
        clearstatcache(true, $path);
        same(0600, fileperms($path) & 0777, 'private mode');
        same('{"a":1}', file_get_contents($path));
        expectError(static fn (): mixed => FileUtil::atomicWrite($path, '{"a":2}', 0600, true), 'file_already_exists');
        same('{"a":1}', file_get_contents($path), 'existing target preserved');
        expectError(static fn (): mixed => FileUtil::atomicWrite($base . '/missing/file', 'x', 0600), 'state_write_failed');
        same([], glob($base . '/*.tmp.*') ?: [], 'no partial temp files');
    } finally {
        removeTree($base);
    }
});

foreach ($tests as [$name, $fn]) {
    try {
        $fn();
        fwrite(STDOUT, "ok - {$name}\n");
    } catch (Throwable $error) {
        $failures++;
        $code = $error instanceof AgentError ? ' [' . $error->errorCode . ']' : '';
        fwrite(STDERR, "not ok - {$name}:{$code} {$error->getMessage()}\n");
    }
}
fwrite(STDOUT, sprintf("%d tests, %d failures\n", count($tests), $failures));
exit($failures === 0 ? 0 : 1);
