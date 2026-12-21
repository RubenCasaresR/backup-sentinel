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
        require_once $path;
    }
});

use BackupSentinel\Agent\Config\AgentConfig;
use BackupSentinel\Agent\Config\DatabaseOptions;
use BackupSentinel\Agent\Config\DatabaseSettings;
use BackupSentinel\Agent\Database\DatabaseInventory;
use BackupSentinel\Agent\Database\InventoryCoverage;
use BackupSentinel\Agent\State\JobStore;
use BackupSentinel\Agent\State\SequenceCounter;
use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\CanonicalJson;
use BackupSentinel\Agent\Support\Clock;
use BackupSentinel\Agent\Support\FileUtil;
use BackupSentinel\Agent\Support\PathGuard;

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

/** @return array{0: AgentConfig, 1: string} */
function pilotConfig(string $base): array
{
    $private = $base . '/private';
    $source = $base . '/source';
    $transfer = $base . '/transfer';
    $web = $base . '/web';
    foreach ([$private, $source, $transfer, $web] as $directory) {
        mkdir($directory, 0700, true);
        chmod($directory, 0700);
    }
    $options = DatabaseOptions::parse("[client]\nuser=u\npassword=fixture-pass\nhost=localhost\n");
    $expected = [
        'tables' => ['orders', 'users'],
        'views' => ['v_users'],
        'triggers' => [],
        'routines' => [],
        'events' => [],
        'sequences' => [],
    ];
    $config = new AgentConfig(
        configPath: $private . '/agent.json',
        schemaVersion: 1,
        configProfile: 'backup-sentinel-neubox-config/1',
        agentVersion: '0.1.0',
        runtimeProfile: 'pilot',
        siteId: 'site_pilot',
        sourceId: 'source_pilot',
        agentId: 'agent_pilot',
        privateRoot: $private,
        webRoots: [$web],
        transferRoot: $transfer,
        sourceRoot: $source,
        allowedDirectories: ['.'],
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
            name: 'pilot_db',
            optionsFile: $private . '/database.cnf',
            dumpBinary: '/usr/bin/mariadb-dump',
            optionsProfile: 'mariadb-dump-basic-v1',
            maxDumpBytes: 4096,
            expectedObjects: $expected,
            inventoryFile: $private . '/database-inventory.json',
            requireInnodb: true,
            options: $options,
        ),
        auditLogFile: $private . '/logs/audit.log',
        auditMaxBytes: 1048576,
        publicationBackend: 'cpanel_private_directory_v1',
    );
    return [$config, $expected];
}

$failures = 0;
$run = static function (string $name, callable $fn) use (&$failures): void {
    try {
        $fn();
        fwrite(STDOUT, "ok - {$name}\n");
    } catch (Throwable $error) {
        $failures++;
        fwrite(STDERR, "not ok - {$name}: " . $error->getMessage() . "\n");
    }
};

$run('pilot database inventory is tables/views only and verifies canonically', static function (): void {
    $base = PathGuard::normalizeAbsolute(sys_get_temp_dir() . '/bs_pilot_units_' . bin2hex(random_bytes(6)), 'path_invalid');
    mkdir($base, 0700, true);
    try {
        [$config] = pilotConfig($base);
        $inventory = DatabaseInventory::inventoryFromRows(
            $config,
            [
                ['users', 'BASE TABLE', 'InnoDB'],
                ['v_users', 'VIEW', null],
                ['orders', 'BASE TABLE', 'InnoDB'],
            ],
            '2026-12-18T12:00:00Z',
        );
        same(['orders', 'users'], $inventory['objects']['tables']);
        same(['v_users'], $inventory['objects']['views']);
        same('tables_views_only', $inventory['capture_scope']);
        same('not_in_scope', $inventory['object_visibility']['triggers']);
        same([], $inventory['objects']['triggers']);
        check(!array_key_exists('visibility_complete', $inventory), 'pilot inventory must not claim full visibility');
        FileUtil::atomicWrite($config->database->inventoryFile, CanonicalJson::encodeDataDocument($inventory, 24), 0600);
        $coverage = InventoryCoverage::verify($config);
        same('tables_views_only', $coverage['capture_scope']);
        same(true, $coverage['scope_complete']);
        same(2, $coverage['expected_counts']['tables']);
        same(1, $coverage['expected_counts']['views']);

        $tampered = $inventory;
        $tampered['objects']['triggers'] = ['audit_trigger'];
        FileUtil::atomicWrite($config->database->inventoryFile, CanonicalJson::encodeDataDocument($tampered, 24), 0600);
        expectError(static fn (): mixed => InventoryCoverage::verify($config), 'database_inventory_scope_violation');

        $tampered = $inventory;
        $tampered['object_visibility']['tables'] = 'not_in_scope';
        FileUtil::atomicWrite($config->database->inventoryFile, CanonicalJson::encodeDataDocument($tampered, 24), 0600);
        expectError(static fn (): mixed => InventoryCoverage::verify($config), 'database_inventory_invalid');
    } finally {
        removeTree($base);
    }
});

$run('pilot database inventory rejects unsupported objects and enforces innodb', static function (): void {
    $base = PathGuard::normalizeAbsolute(sys_get_temp_dir() . '/bs_pilot_units_' . bin2hex(random_bytes(6)), 'path_invalid');
    mkdir($base, 0700, true);
    try {
        [$config] = pilotConfig($base);
        expectError(
            static fn (): array => DatabaseInventory::inventoryFromRows($config, [['seq_one', 'SEQUENCE', null]]),
            'database_inventory_unsupported_object',
        );
        expectError(
            static fn (): array => DatabaseInventory::inventoryFromRows($config, [['orders', 'BASE TABLE', 'InnoDB'], ['orders', 'VIEW', null]]),
            'database_inventory_invalid',
        );
        expectError(
            static fn (): array => DatabaseInventory::inventoryFromRows($config, [['bad-name', 'BASE TABLE', 'InnoDB']]),
            'database_inventory_unsupported_object',
        );
        $inventory = DatabaseInventory::inventoryFromRows(
            $config,
            [
                ['users', 'BASE TABLE', 'InnoDB'],
                ['orders', 'BASE TABLE', 'MyISAM'],
                ['v_users', 'VIEW', null],
            ],
            '2026-12-18T12:00:00Z',
        );
        same(['orders'], $inventory['non_transactional_tables']);
        FileUtil::atomicWrite($config->database->inventoryFile, CanonicalJson::encodeDataDocument($inventory, 24), 0600);
        expectError(static fn (): array => InventoryCoverage::verify($config), 'database_non_transactional_unsupported');

        $inventory['objects']['tables'] = ['orders'];
        FileUtil::atomicWrite($config->database->inventoryFile, CanonicalJson::encodeDataDocument($inventory, 24), 0600);
        expectError(static fn (): mixed => InventoryCoverage::verify($config), 'database_inventory_mismatch');
    } finally {
        removeTree($base);
    }
});

$run('monotonic sequence state is idempotent per job and fail closed', static function (): void {
    $base = PathGuard::normalizeAbsolute(sys_get_temp_dir() . '/bs_pilot_seq_' . bin2hex(random_bytes(6)), 'path_invalid');
    mkdir($base, 0700, true);
    try {
        [$config] = pilotConfig($base);
        $store = new JobStore($config);
        $firstLock = $store->acquireLock('FULL');
        $store->createJobDirectories($firstLock['job_id']);
        $now = Clock::nowUtc();
        $store->writeState($firstLock['job_id'], [
            'schema_version' => 1,
            'job_id' => $firstLock['job_id'],
            'type' => 'FULL',
            'state' => JobStore::STATE_COMPLETE_PRIVATE,
            'created_at' => $now,
            'updated_at' => $now,
            'files' => null,
            'database' => null,
            'database_plan' => null,
            'metadata' => null,
        ]);
        same(1, SequenceCounter::reserve($config, $firstLock['job_id'], $firstLock['token']));
        same(1, SequenceCounter::reserve($config, $firstLock['job_id'], $firstLock['token']));
        $sequencePath = $config->stateRoot() . '/' . SequenceCounter::FILE_NAME;
        same(0600, fileperms($sequencePath) & 0777);
        $store->releaseLock($firstLock['job_id'], $firstLock['token']);

        $secondLock = $store->acquireLock('FULL');
        $store->createJobDirectories($secondLock['job_id']);
        $store->writeState($secondLock['job_id'], [
            'schema_version' => 1,
            'job_id' => $secondLock['job_id'],
            'type' => 'FULL',
            'state' => JobStore::STATE_COMPLETE_PRIVATE,
            'created_at' => $now,
            'updated_at' => $now,
            'files' => null,
            'database' => null,
            'database_plan' => null,
            'metadata' => null,
        ]);
        same(2, SequenceCounter::reserve($config, $secondLock['job_id'], $secondLock['token']));
        FileUtil::atomicWrite(
            $sequencePath,
            CanonicalJson::encodeDataDocument([
                'schema_version' => 1,
                'site_id' => 'site_pilot',
                'source_id' => 'source_pilot',
                'agent_id' => 'different_agent',
                'last_sequence' => 2,
                'last_job_id' => $secondLock['job_id'],
            ], 8),
            0600,
        );
        expectError(
            static fn (): int => SequenceCounter::reserve($config, $secondLock['job_id'], $secondLock['token']),
            'sequence_state_invalid',
        );
        $store->releaseLock($secondLock['job_id'], $secondLock['token']);
    } finally {
        removeTree($base);
    }
});

fwrite(STDOUT, sprintf("%d pilot unit tests, %d failures\n", 3, $failures));
exit($failures === 0 ? 0 : 1);
