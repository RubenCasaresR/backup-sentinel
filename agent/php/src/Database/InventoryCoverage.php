<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Database;

use BackupSentinel\Agent\Config\AgentConfig;
use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\Clock;
use BackupSentinel\Agent\Support\ExitCode;
use BackupSentinel\Agent\Support\FileUtil;
use BackupSentinel\Agent\Support\JsonObject;
use BackupSentinel\Agent\Support\StrictJson;

final class InventoryCoverage
{
    public const FIXTURE_PROFILE = 'backup-sentinel-fixture-db-inventory/1';
    public const PILOT_PROFILE = 'backup-sentinel-pilot-db-inventory/1';
    public const PILOT_CAPTURE_SCOPE = 'tables_views_only';
    public const CATEGORIES = ['tables', 'views', 'triggers', 'routines', 'events', 'sequences'];
    private const FIXTURE_FIELDS = [
        'schema_version', 'inventory_profile', 'database', 'visibility_complete',
        'objects', 'non_transactional_tables',
    ];
    private const PILOT_FIELDS = [
        'schema_version', 'inventory_profile', 'database', 'capture_scope',
        'object_visibility', 'objects', 'non_transactional_tables', 'captured_at',
    ];
    public const PILOT_VISIBILITY = [
        'tables' => 'complete',
        'views' => 'complete',
        'triggers' => 'not_in_scope',
        'routines' => 'not_in_scope',
        'events' => 'not_in_scope',
        'sequences' => 'not_in_scope',
    ];

    /** @return array<string, mixed> */
    public static function verify(AgentConfig $config): array
    {
        if (!$config->database->enabled) {
            throw new AgentError('database_disabled', 'database capture is disabled in configuration', ExitCode::CONFIG);
        }
        $inventoryFile = $config->database->inventoryFile;
        if ($inventoryFile === '' || !in_array($config->runtimeProfile, ['fixture', 'pilot'], true)) {
            throw new AgentError(
                'database_inventory_unverified',
                'database object coverage cannot be verified without a verified inventory',
                ExitCode::PRECONDITION,
            );
        }
        if ($config->runtimeProfile === 'pilot') {
            return self::verifyPilot($config, $inventoryFile);
        }
        return self::verifyFixture($config, $inventoryFile);
    }

    /** @return array{visibility_complete: bool, expected_counts: array<string, int>, non_transactional_tables: int} */
    private static function verifyFixture(AgentConfig $config, string $inventoryFile): array
    {
        $root = self::loadRoot($inventoryFile, self::FIXTURE_FIELDS);
        if ($root->get('schema_version') !== 1
            || $root->get('inventory_profile') !== self::FIXTURE_PROFILE
            || $root->get('database') !== $config->database->name) {
            throw new AgentError('database_inventory_invalid', 'inventory header mismatch', ExitCode::PRECONDITION);
        }
        if ($root->get('visibility_complete') !== true) {
            throw new AgentError(
                'database_inventory_incomplete',
                'inventory visibility is incomplete; absence of objects is not proof',
                ExitCode::PRECONDITION,
            );
        }
        $objects = self::objectCategories($root, 'database_inventory_invalid');
        $expectedCounts = [];
        foreach (self::CATEGORIES as $category) {
            $observed = self::categoryNames($objects, $category);
            self::assertExpectedMatch($config, $category, $observed);
            $expectedCounts[$category] = count($observed);
        }
        $nonTransactional = self::nameList($root->get('non_transactional_tables'), 'invalid non-transactional table name');
        if ($config->database->requireInnodb && count($nonTransactional) > 0) {
            throw new AgentError(
                'database_non_transactional_unsupported',
                'non-transactional tables prevent a consistent InnoDB capture claim',
                ExitCode::PRECONDITION,
            );
        }
        return [
            'visibility_complete' => true,
            'expected_counts' => $expectedCounts,
            'non_transactional_tables' => count($nonTransactional),
        ];
    }

    /** @return array<string, mixed> */
    private static function verifyPilot(AgentConfig $config, string $inventoryFile): array
    {
        $root = self::loadRoot($inventoryFile, self::PILOT_FIELDS);
        if ($root->get('schema_version') !== 1
            || $root->get('inventory_profile') !== self::PILOT_PROFILE
            || $root->get('database') !== $config->database->name
            || $root->get('capture_scope') !== self::PILOT_CAPTURE_SCOPE) {
            throw new AgentError('database_inventory_invalid', 'pilot inventory header mismatch', ExitCode::PRECONDITION);
        }
        $capturedAt = $root->get('captured_at');
        if (!is_string($capturedAt) || !Clock::isUtcTimestamp($capturedAt)) {
            throw new AgentError('database_inventory_invalid', 'pilot inventory timestamp is invalid', ExitCode::PRECONDITION);
        }
        $visibility = $root->get('object_visibility');
        if (!$visibility instanceof JsonObject) {
            throw new AgentError('database_inventory_invalid', 'inventory object_visibility must be an object', ExitCode::PRECONDITION);
        }
        self::assertCategoryKeys($visibility, 'database_inventory_invalid');
        foreach (self::PILOT_VISIBILITY as $category => $expectedVisibility) {
            if ($visibility->get($category) !== $expectedVisibility) {
                throw new AgentError(
                    'database_inventory_invalid',
                    'inventory visibility scope is invalid for ' . $category,
                    ExitCode::PRECONDITION,
                );
            }
        }
        $objects = self::objectCategories($root, 'database_inventory_invalid');
        $expectedCounts = [];
        $tables = [];
        foreach (self::CATEGORIES as $category) {
            $observed = self::categoryNames($objects, $category);
            if (self::PILOT_VISIBILITY[$category] === 'not_in_scope' && $observed !== []) {
                throw new AgentError(
                    'database_inventory_scope_violation',
                    'pilot inventory contains objects outside the tables/views scope for ' . $category,
                    ExitCode::PRECONDITION,
                );
            }
            self::assertExpectedMatch($config, $category, $observed);
            $expectedCounts[$category] = count($observed);
            if ($category === 'tables') {
                $tables = array_fill_keys($observed, true);
            }
        }
        $nonTransactional = self::nameList($root->get('non_transactional_tables'), 'invalid non-transactional table name');
        $seen = [];
        foreach ($nonTransactional as $table) {
            if (isset($seen[$table])) {
                throw new AgentError('database_inventory_invalid', 'duplicate non-transactional table name', ExitCode::PRECONDITION);
            }
            $seen[$table] = true;
            if (!isset($tables[$table])) {
                throw new AgentError(
                    'database_inventory_invalid',
                    'non-transactional table is not present in the inventory tables',
                    ExitCode::PRECONDITION,
                );
            }
        }
        if ($config->database->requireInnodb && count($nonTransactional) > 0) {
            throw new AgentError(
                'database_non_transactional_unsupported',
                'non-transactional tables prevent a consistent InnoDB capture claim',
                ExitCode::PRECONDITION,
            );
        }
        return [
            'capture_scope' => self::PILOT_CAPTURE_SCOPE,
            'scope_complete' => true,
            'visibility_by_category' => self::PILOT_VISIBILITY,
            'expected_counts' => $expectedCounts,
            'non_transactional_tables' => count($nonTransactional),
        ];
    }

    /** @param list<string> $expectedFields */
    private static function loadRoot(string $inventoryFile, array $expectedFields): JsonObject
    {
        if (!file_exists($inventoryFile) && !is_link($inventoryFile)) {
            throw new AgentError(
                'database_inventory_unverified',
                'database inventory has not been generated',
                ExitCode::PRECONDITION,
            );
        }
        $raw = FileUtil::readLimited($inventoryFile, 1048576, 'database_inventory_invalid');
        $root = StrictJson::decode($raw, 1048576, 16, 8192, 256, 4096);
        if (!$root instanceof JsonObject) {
            throw new AgentError('database_inventory_invalid', 'inventory must be a JSON object', ExitCode::PRECONDITION);
        }
        self::assertFields($root, $expectedFields);
        return $root;
    }

    /** @param list<string> $expectedFields */
    private static function assertFields(JsonObject $root, array $expectedFields): void
    {
        $actual = array_map('strval', array_keys($root->properties));
        $expected = $expectedFields;
        sort($actual, SORT_STRING);
        sort($expected, SORT_STRING);
        if ($actual !== $expected) {
            throw new AgentError('database_inventory_invalid', 'inventory fields invalid', ExitCode::PRECONDITION);
        }
    }

    private static function assertCategoryKeys(JsonObject $object, string $errorCode): void
    {
        $keys = array_map('strval', array_keys($object->properties));
        sort($keys, SORT_STRING);
        $sortedCategories = self::CATEGORIES;
        sort($sortedCategories, SORT_STRING);
        if ($keys !== $sortedCategories) {
            throw new AgentError($errorCode, 'inventory categories invalid', ExitCode::PRECONDITION);
        }
    }

    private static function objectCategories(JsonObject $root, string $errorCode): JsonObject
    {
        $objects = $root->get('objects');
        if (!$objects instanceof JsonObject) {
            throw new AgentError($errorCode, 'inventory objects must be an object', ExitCode::PRECONDITION);
        }
        self::assertCategoryKeys($objects, $errorCode);
        return $objects;
    }

    /** @return list<string> */
    private static function categoryNames(JsonObject $objects, string $category): array
    {
        $raw = $objects->get($category);
        if (!is_array($raw) || !array_is_list($raw)) {
            throw new AgentError('database_inventory_invalid', 'inventory category list invalid', ExitCode::PRECONDITION);
        }
        $observed = [];
        foreach ($raw as $name) {
            if (!is_string($name) || preg_match('/^[A-Za-z0-9_]{1,64}$/', $name) !== 1) {
                throw new AgentError('database_inventory_invalid', 'inventory object name invalid', ExitCode::PRECONDITION);
            }
            if (isset($observed[$name])) {
                throw new AgentError('database_inventory_invalid', 'inventory contains duplicate object', ExitCode::PRECONDITION);
            }
            $observed[$name] = true;
        }
        $names = array_keys($observed);
        sort($names, SORT_STRING);
        return $names;
    }

    /** @param list<string> $observed */
    private static function assertExpectedMatch(AgentConfig $config, string $category, array $observed): void
    {
        $expected = $config->database->expectedObjects[$category] ?? [];
        sort($expected, SORT_STRING);
        if ($observed !== $expected) {
            throw new AgentError(
                'database_inventory_mismatch',
                'observed inventory does not match configured expected objects for ' . $category,
                ExitCode::PRECONDITION,
            );
        }
    }

    /** @return list<string> */
    private static function nameList(mixed $value, string $message): array
    {
        if (!is_array($value) || !array_is_list($value)) {
            throw new AgentError('database_inventory_invalid', 'non_transactional_tables must be a list', ExitCode::PRECONDITION);
        }
        $names = [];
        foreach ($value as $name) {
            if (!is_string($name) || preg_match('/^[A-Za-z0-9_]{1,64}$/', $name) !== 1) {
                throw new AgentError('database_inventory_invalid', $message, ExitCode::PRECONDITION);
            }
            $names[] = $name;
        }
        return $names;
    }
}
