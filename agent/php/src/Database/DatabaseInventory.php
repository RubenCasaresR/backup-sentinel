<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Database;

use BackupSentinel\Agent\Config\AgentConfig;
use BackupSentinel\Agent\State\JobStore;
use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\CanonicalJson;
use BackupSentinel\Agent\Support\Clock;
use BackupSentinel\Agent\Support\ExitCode;
use BackupSentinel\Agent\Support\FileUtil;
use BackupSentinel\Agent\Support\PathGuard;
use BackupSentinel\Agent\Support\Platform;

final class DatabaseInventory
{
    /** @return array<string, mixed> */
    public static function capture(AgentConfig $config): array
    {
        self::assertCaptureConfig($config);
        $store = new JobStore($config);
        $lockDir = $store->lockDir();
        clearstatcache(true, $lockDir);
        if (@lstat($lockDir) !== false) {
            throw new AgentError('lock_busy', 'another job holds the execution lock', ExitCode::LOCK_BUSY);
        }

        $pdo = $config->database->options->connectReadOnly($config->database->name);
        try {
            $statement = $pdo->prepare(
                'SELECT TABLE_NAME, TABLE_TYPE, ENGINE FROM information_schema.TABLES '
                . 'WHERE TABLE_SCHEMA = ? ORDER BY TABLE_NAME',
            );
            $statement->execute([$config->database->name]);
            $rows = $statement->fetchAll(\PDO::FETCH_NUM);
        } catch (\Throwable $error) {
            throw new AgentError(
                'database_inventory_query_failed',
                'unable to inspect database metadata with the configured account',
                ExitCode::PRECONDITION,
            );
        }
        unset($pdo);

        $inventory = self::inventoryFromRows($config, $rows, Clock::nowUtc());
        self::write($config, CanonicalJson::encodeDataDocument($inventory, 24));

        $objects = $inventory['objects'];
        $matchesExpected = true;
        foreach (InventoryCoverage::CATEGORIES as $category) {
            $expected = $config->database->expectedObjects[$category] ?? [];
            sort($expected, SORT_STRING);
            if ($objects[$category] !== $expected) {
                $matchesExpected = false;
            }
        }
        $counts = [];
        foreach (InventoryCoverage::CATEGORIES as $category) {
            $counts[$category] = count($objects[$category]);
        }
        $nonTransactional = $inventory['non_transactional_tables'];
        return [
            'inventory_profile' => InventoryCoverage::PILOT_PROFILE,
            'capture_scope' => InventoryCoverage::PILOT_CAPTURE_SCOPE,
            'objects_count' => $counts,
            'non_transactional_tables' => count($nonTransactional),
            'innodb_requirement_met' => !$config->database->requireInnodb || $nonTransactional === [],
            'expected_objects_match' => $matchesExpected,
            'inventory_file' => PathGuard::basename($config->database->inventoryFile),
            'captured_at' => $inventory['captured_at'],
        ];
    }

    /**
     * Build the canonical pilot inventory payload from information_schema rows.
     * Rows must contain [TABLE_NAME, TABLE_TYPE, ENGINE] in that order.
     *
     * @param iterable<mixed> $rows
     * @return array<string, mixed>
     */
    public static function inventoryFromRows(AgentConfig $config, iterable $rows, ?string $capturedAt = null): array
    {
        self::assertCaptureConfig($config);
        $objects = [
            'tables' => [],
            'views' => [],
            'triggers' => [],
            'routines' => [],
            'events' => [],
            'sequences' => [],
        ];
        $nonTransactional = [];
        $seen = [];
        foreach ($rows as $row) {
            if (!is_array($row) || count($row) !== 3 || !is_string($row[0] ?? null) || !is_string($row[1] ?? null)) {
                throw new AgentError(
                    'database_inventory_invalid',
                    'unexpected metadata row while inspecting the database',
                    ExitCode::PRECONDITION,
                );
            }
            $name = $row[0];
            $type = $row[1];
            $engine = $row[2] ?? null;
            if (preg_match('/^[A-Za-z0-9_]{1,64}$/', $name) !== 1) {
                throw new AgentError(
                    'database_inventory_unsupported_object',
                    'database object name is outside the supported identifier profile',
                    ExitCode::PRECONDITION,
                );
            }
            if (isset($seen[$name])) {
                throw new AgentError(
                    'database_inventory_invalid',
                    'database metadata returned a duplicate object name',
                    ExitCode::PRECONDITION,
                );
            }
            $seen[$name] = true;
            if ($type === 'BASE TABLE') {
                $objects['tables'][] = $name;
                if (!is_string($engine) || strcasecmp($engine, 'InnoDB') !== 0) {
                    $nonTransactional[] = $name;
                }
            } elseif ($type === 'VIEW') {
                $objects['views'][] = $name;
            } else {
                throw new AgentError(
                    'database_inventory_unsupported_object',
                    'pilot database inventory observed unsupported object types',
                    ExitCode::PRECONDITION,
                );
            }
        }
        foreach ($objects as $category => $names) {
            sort($names, SORT_STRING);
            $objects[$category] = $names;
        }
        sort($nonTransactional, SORT_STRING);
        return [
            'schema_version' => 1,
            'inventory_profile' => InventoryCoverage::PILOT_PROFILE,
            'database' => $config->database->name,
            'capture_scope' => InventoryCoverage::PILOT_CAPTURE_SCOPE,
            'object_visibility' => InventoryCoverage::PILOT_VISIBILITY,
            'objects' => $objects,
            'non_transactional_tables' => $nonTransactional,
            'captured_at' => $capturedAt ?? Clock::nowUtc(),
        ];
    }

    private static function assertCaptureConfig(AgentConfig $config): void
    {
        if ($config->runtimeProfile !== 'pilot') {
            throw new AgentError(
                'database_inventory_profile_invalid',
                'database inventory generation is restricted to the pilot runtime profile',
                ExitCode::CONFIG,
            );
        }
        if (!$config->database->enabled || $config->database->options === null || $config->database->inventoryFile === '') {
            throw new AgentError('database_disabled', 'pilot database capture is not configured', ExitCode::CONFIG);
        }
        if ($config->database->optionsProfile !== 'mariadb-dump-basic-v1') {
            throw new AgentError(
                'database_inventory_profile_invalid',
                'pilot database inventory requires the basic tables/views dump profile',
                ExitCode::CONFIG,
            );
        }
    }

    private static function write(AgentConfig $config, string $content): void
    {
        $path = $config->database->inventoryFile;
        $parent = dirname($path);
        try {
            Platform::assertPrivateDirectory(PathGuard::assertExistingDirectory($parent, 'inventory_file_insecure'), 'inventory_file_insecure');
            PathGuard::assertNoSymlinkAncestors($path, 'inventory_file_insecure');
            if (file_exists($path) || is_link($path)) {
                $path = PathGuard::assertExistingFile($path, 'inventory_file_insecure');
                Platform::assertSecretFile($path, 'inventory_file_insecure');
            }
            FileUtil::atomicWrite($path, $content, 0600);
        } catch (AgentError $error) {
            if ($error->errorCode === 'inventory_file_insecure') {
                throw $error;
            }
            throw new AgentError(
                'inventory_write_failed',
                'unable to write the private database inventory',
                ExitCode::ERROR,
            );
        }
    }
}
