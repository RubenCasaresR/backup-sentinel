<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Config;

use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\ExitCode;
use BackupSentinel\Agent\Support\FileUtil;
use BackupSentinel\Agent\Support\JsonObject;
use BackupSentinel\Agent\Support\PathGuard;
use BackupSentinel\Agent\Support\Platform;
use BackupSentinel\Agent\Support\StrictJson;

final class ConfigLoader
{
    public const CONFIG_PROFILE = 'backup-sentinel-neubox-config/1';
    private const TOP_FIELDS = [
        'schema_version', 'config_profile', 'agent_version', 'runtime_profile',
        'site_id', 'source_id', 'agent_id', 'private_root', 'web_roots',
        'transfer_root', 'source_root', 'allowed_directories', 'exclusions',
        'limits', 'policy', 'database', 'audit',
    ];
    private const OPTIONAL_TOP_FIELDS = ['crypto', 'publication'];
    private const LIMIT_FIELDS = [
        'max_files', 'max_file_bytes', 'max_total_bytes', 'max_zip_members',
        'max_uncompressed_bytes', 'max_manifest_bytes', 'max_depth',
        'max_duration_seconds', 'max_memory_bytes', 'chunk_size_bytes',
    ];
    private const OBJECT_CATEGORIES = ['tables', 'views', 'triggers', 'routines', 'events', 'sequences'];

    public static function load(string $configPath): AgentConfig
    {
        $configPath = PathGuard::assertExistingFile($configPath, 'path_invalid');
        Platform::assertSecretFile($configPath, 'config_file_insecure');
        $raw = FileUtil::readLimited($configPath, 65536, 'config_invalid');
        $root = StrictJson::decode($raw, 65536, 24, 8192, 256, 256);
        if (!$root instanceof JsonObject) {
            throw new AgentError('config_invalid', 'configuration root must be an object', ExitCode::CONFIG);
        }
        self::exactKeysWithOptional($root, self::TOP_FIELDS, self::OPTIONAL_TOP_FIELDS, 'configuration');
        $schemaVersion = self::intField($root, 'schema_version', 0, 1000, 'config_invalid');
        if ($schemaVersion !== 1) {
            throw new AgentError('config_invalid', 'unsupported configuration schema_version', ExitCode::CONFIG);
        }
        $configProfile = self::stringField($root, 'config_profile', 'config_invalid', 128);
        if ($configProfile !== self::CONFIG_PROFILE) {
            throw new AgentError('config_invalid', 'unsupported config_profile', ExitCode::CONFIG);
        }
        $agentVersion = self::stringField($root, 'agent_version', 'config_invalid', 32);
        if (preg_match('/^[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?$/', $agentVersion) !== 1) {
            throw new AgentError('config_invalid', 'invalid agent_version', ExitCode::CONFIG);
        }
        $runtimeProfile = self::stringField($root, 'runtime_profile', 'config_invalid', 32);
        if (!in_array($runtimeProfile, ['production', 'fixture', 'pilot'], true)) {
            throw new AgentError('config_invalid', 'runtime_profile must be production, fixture or pilot', ExitCode::CONFIG);
        }
        if ($runtimeProfile === 'fixture' && !Platform::testMode()) {
            throw new AgentError('fixture_mode_not_allowed', 'fixture runtime_profile requires explicit test mode', ExitCode::CONFIG);
        }
        $siteId = self::identifier($root, 'site_id');
        $sourceId = self::identifier($root, 'source_id');
        $agentId = self::identifier($root, 'agent_id');

        $privateRoot = PathGuard::assertExistingDirectory(
            self::stringField($root, 'private_root', 'config_invalid', 4096),
            'path_invalid',
        );
        Platform::assertPrivateDirectory($privateRoot, 'private_dir_insecure');
        if (PathGuard::pathHasWebComponent($privateRoot)) {
            throw new AgentError('path_web_visible', 'private_root is inside a web-visible path', ExitCode::CONFIG);
        }
        self::assertContains($configPath, $privateRoot, 'config file must reside inside private_root', 'path_invalid');

        $webRoots = self::stringList($root, 'web_roots', 1, 32, 4096, 'path_invalid');
        $validatedWebRoots = [];
        foreach ($webRoots as $webRoot) {
            $resolved = PathGuard::assertExistingDirectory($webRoot, 'path_invalid');
            foreach ($validatedWebRoots as $existing) {
                if (PathGuard::isWithin($resolved, $existing) || PathGuard::isWithin($existing, $resolved)) {
                    throw new AgentError('path_invalid', 'web_roots overlap or duplicate', ExitCode::CONFIG);
                }
            }
            $validatedWebRoots[] = $resolved;
        }
        if (PathGuard::pathHasWebComponent($configPath)) {
            throw new AgentError('path_web_visible', 'config file is web-visible', ExitCode::CONFIG);
        }
        self::assertNotWebVisible($privateRoot, $validatedWebRoots, 'private_root');

        $sourceRoot = PathGuard::assertExistingDirectory(
            self::stringField($root, 'source_root', 'config_invalid', 4096),
            'path_invalid',
        );
        if (!is_readable($sourceRoot)) {
            throw new AgentError('path_invalid', 'source_root is not readable', ExitCode::CONFIG);
        }
        if (PathGuard::overlaps($privateRoot, $sourceRoot)) {
            throw new AgentError('path_invalid', 'private_root and source_root must not overlap', ExitCode::CONFIG);
        }

        $transferRoot = PathGuard::assertExistingDirectory(
            self::stringField($root, 'transfer_root', 'config_invalid', 4096),
            'path_invalid',
        );
        if (PathGuard::pathHasWebComponent($transferRoot)) {
            throw new AgentError('path_web_visible', 'transfer_root is web-visible', ExitCode::CONFIG);
        }
        self::assertNotWebVisible($transferRoot, $validatedWebRoots, 'transfer_root');
        if (PathGuard::overlaps($transferRoot, $sourceRoot) || PathGuard::overlaps($transferRoot, $privateRoot)) {
            throw new AgentError('path_invalid', 'transfer_root must not overlap private_root or source_root', ExitCode::CONFIG);
        }
        if (PathGuard::isWithin($configPath, $transferRoot) || PathGuard::isWithin($transferRoot, $configPath)) {
            throw new AgentError('path_invalid', 'transfer_root must not contain configuration', ExitCode::CONFIG);
        }
        foreach ($validatedWebRoots as $webRoot) {
            if (PathGuard::overlaps($privateRoot, $webRoot) || PathGuard::overlaps($transferRoot, $webRoot)) {
                throw new AgentError('path_invalid', 'web_roots must not overlap private_root or transfer_root', ExitCode::CONFIG);
            }
        }

        $allowedDirectories = self::relativePathList($root, 'allowed_directories', 1, 64, true, 'path_invalid');
        $seenAllowed = [];
        $resolvedAllowed = [];
        foreach ($allowedDirectories as $relative) {
            if (isset($seenAllowed[$relative])) {
                throw new AgentError('path_invalid', 'duplicate allowed directory', ExitCode::CONFIG);
            }
            $seenAllowed[$relative] = true;
            $candidate = $relative === '.' ? $sourceRoot : $sourceRoot . '/' . $relative;
            $resolved = PathGuard::assertExistingDirectory($candidate, 'path_invalid');
            if (!PathGuard::isWithin($resolved, $sourceRoot)) {
                throw new AgentError('path_invalid', 'allowed directory escapes source_root', ExitCode::CONFIG);
            }
            foreach ($resolvedAllowed as $existing) {
                if (PathGuard::overlaps($resolved, $existing)) {
                    throw new AgentError('path_invalid', 'allowed directories overlap', ExitCode::CONFIG);
                }
            }
            $resolvedAllowed[] = $resolved;
        }
        $exclusions = self::relativePathList($root, 'exclusions', 0, 128, false, 'path_invalid');
        foreach ($exclusions as $excluded) {
            if (preg_match('/[*?\[\]]/', $excluded) === 1) {
                throw new AgentError('path_invalid', 'glob metacharacters are not allowed in exclusions', ExitCode::CONFIG);
            }
        }
        if (count(array_unique($exclusions)) !== count($exclusions)) {
            throw new AgentError('path_invalid', 'duplicate exclusion', ExitCode::CONFIG);
        }

        $limits = self::parseLimits($root);
        $policy = self::parsePolicy($root);
        $database = self::parseDatabase($root, $runtimeProfile, $privateRoot, $transferRoot, $sourceRoot, $validatedWebRoots);

        $audit = self::objectField($root, 'audit', 'config_invalid');
        self::exactKeys($audit, ['log_file', 'max_bytes'], 'audit');
        $auditLog = PathGuard::normalizeAbsolute(self::stringField($audit, 'log_file', 'config_invalid', 4096), 'path_invalid');
        $logRoot = $privateRoot . '/logs';
        if (!PathGuard::isWithin($auditLog, $logRoot) || $auditLog === $logRoot) {
            throw new AgentError('path_invalid', 'audit log must reside under private_root/logs', ExitCode::CONFIG);
        }
        if (PathGuard::pathHasWebComponent($auditLog)) {
            throw new AgentError('path_web_visible', 'audit log is web-visible', ExitCode::CONFIG);
        }
        PathGuard::assertNoSymlinkAncestors($auditLog, 'path_invalid');
        if (file_exists($auditLog) || is_link($auditLog)) {
            PathGuard::assertExistingFile($auditLog, 'path_invalid');
            Platform::assertSecretFile($auditLog, 'secret_file_insecure');
        }
        $auditMaxBytes = self::intField($audit, 'max_bytes', 4096, 10485760, 'config_invalid');
        $crypto = self::parseCrypto($root, $privateRoot);
        $publicationBackend = self::parsePublication($root, $runtimeProfile);

        return new AgentConfig(
            configPath: $configPath,
            schemaVersion: $schemaVersion,
            configProfile: $configProfile,
            agentVersion: $agentVersion,
            runtimeProfile: $runtimeProfile,
            siteId: $siteId,
            sourceId: $sourceId,
            agentId: $agentId,
            privateRoot: $privateRoot,
            webRoots: $validatedWebRoots,
            transferRoot: $transferRoot,
            sourceRoot: $sourceRoot,
            allowedDirectories: $allowedDirectories,
            exclusions: $exclusions,
            limits: $limits,
            policy: $policy,
            database: $database,
            auditLogFile: $auditLog,
            auditMaxBytes: $auditMaxBytes,
            crypto: $crypto,
            publicationBackend: $publicationBackend,
        );
    }

    private static function parsePublication(JsonObject $root, string $runtimeProfile): ?string
    {
        if (!$root->has('publication') || $root->get('publication') === null) {
            if ($runtimeProfile === 'pilot') {
                throw new AgentError(
                    'config_invalid',
                    'pilot profile requires publication.backend cpanel_private_directory_v1',
                    ExitCode::CONFIG,
                );
            }
            return null;
        }
        if ($runtimeProfile === 'production') {
            throw new AgentError('config_invalid', 'production profile does not accept publication', ExitCode::CONFIG);
        }
        $publication = self::objectField($root, 'publication', 'config_invalid');
        self::exactKeys($publication, ['backend'], 'publication');
        $backend = self::stringField($publication, 'backend', 'config_invalid', 64);
        if ($runtimeProfile === 'fixture') {
            if ($backend !== 'shared_directory_lab') {
                throw new AgentError('config_invalid', 'fixture publication backend is invalid', ExitCode::CONFIG);
            }
            return $backend;
        }
        if ($runtimeProfile === 'pilot') {
            if ($backend !== 'cpanel_private_directory_v1') {
                throw new AgentError('config_invalid', 'pilot publication backend is invalid', ExitCode::CONFIG);
            }
            return $backend;
        }
        throw new AgentError('config_invalid', 'publication backend is not supported for this profile', ExitCode::CONFIG);
    }

    private static function parseCrypto(JsonObject $root, string $privateRoot): ?CryptoConfig
    {
        if (!$root->has('crypto') || $root->get('crypto') === null) {
            return null;
        }
        $crypto = self::objectField($root, 'crypto', 'config_invalid');
        self::exactKeys($crypto, [
            'encryption_key_id', 'encryption_public_key_file', 'signing_key_id',
            'signing_private_key_file', 'signing_public_key_file',
        ], 'crypto');
        $encryptionKeyId = self::identifier($crypto, 'encryption_key_id');
        $signingKeyId = self::identifier($crypto, 'signing_key_id');
        if ($encryptionKeyId === $signingKeyId) {
            throw new AgentError('config_invalid', 'encryption and signing key identifiers must differ', ExitCode::CONFIG);
        }
        $encryptionPublic = SecretFile::validate(
            self::stringField($crypto, 'encryption_public_key_file', 'config_invalid', 4096),
            $privateRoot,
            'secret_file_insecure',
        );
        $signingPrivate = SecretFile::validate(
            self::stringField($crypto, 'signing_private_key_file', 'config_invalid', 4096),
            $privateRoot,
            'secret_file_insecure',
        );
        $signingPublic = SecretFile::validate(
            self::stringField($crypto, 'signing_public_key_file', 'config_invalid', 4096),
            $privateRoot,
            'secret_file_insecure',
        );
        $config = new CryptoConfig(
            encryptionKeyId: $encryptionKeyId,
            encryptionPublicKeyFile: $encryptionPublic,
            signingKeyId: $signingKeyId,
            signingPrivateKeyFile: $signingPrivate,
            signingPublicKeyFile: $signingPublic,
        );
        \BackupSentinel\Agent\Crypto\CryptoKeys::assertValid($config, $privateRoot);
        return $config;
    }

    /** @return array<string, int> */
    private static function parseLimits(JsonObject $root): array
    {
        $limits = self::objectField($root, 'limits', 'config_invalid');
        self::exactKeys($limits, self::LIMIT_FIELDS, 'limits');
        $result = [
            'max_files' => self::intField($limits, 'max_files', 1, 1000000, 'config_invalid'),
            'max_file_bytes' => self::intField($limits, 'max_file_bytes', 1, 8589934592, 'config_invalid'),
            'max_total_bytes' => self::intField($limits, 'max_total_bytes', 1, 8589934592, 'config_invalid'),
            'max_zip_members' => self::intField($limits, 'max_zip_members', 1, 1000000, 'config_invalid'),
            'max_uncompressed_bytes' => self::intField($limits, 'max_uncompressed_bytes', 1, 8589934592, 'config_invalid'),
            'max_manifest_bytes' => self::intField($limits, 'max_manifest_bytes', 1024, 1048576, 'config_invalid'),
            'max_depth' => self::intField($limits, 'max_depth', 1, 128, 'config_invalid'),
            'max_duration_seconds' => self::intField($limits, 'max_duration_seconds', 1, 3600, 'config_invalid'),
            'max_memory_bytes' => self::intField($limits, 'max_memory_bytes', 16777216, 536870912, 'config_invalid'),
            'chunk_size_bytes' => self::intField($limits, 'chunk_size_bytes', 65536, 8388608, 'config_invalid'),
        ];
        if ($result['max_file_bytes'] > $result['max_total_bytes']) {
            throw new AgentError('config_invalid', 'max_file_bytes cannot exceed max_total_bytes', ExitCode::CONFIG);
        }
        if ($result['max_zip_members'] > $result['max_files']) {
            throw new AgentError('config_invalid', 'max_zip_members cannot exceed max_files', ExitCode::CONFIG);
        }
        if ($result['max_uncompressed_bytes'] < $result['max_total_bytes']) {
            throw new AgentError('config_invalid', 'max_uncompressed_bytes cannot be lower than max_total_bytes', ExitCode::CONFIG);
        }
        if ($result['chunk_size_bytes'] !== 1048576) {
            throw new AgentError('config_invalid', 'chunk_size_bytes is pinned to 1048576 for protocol v1', ExitCode::CONFIG);
        }
        return $result;
    }

    /** @return array{symlink_policy: string, on_unreadable: string, on_changed: string} */
    private static function parsePolicy(JsonObject $root): array
    {
        $policy = self::objectField($root, 'policy', 'config_invalid');
        self::exactKeys($policy, ['symlink_policy', 'on_unreadable', 'on_changed'], 'policy');
        $symlink = self::stringField($policy, 'symlink_policy', 'config_invalid', 32);
        $unreadable = self::stringField($policy, 'on_unreadable', 'config_invalid', 32);
        $changed = self::stringField($policy, 'on_changed', 'config_invalid', 32);
        if ($symlink !== 'reject' || $unreadable !== 'fail' || !in_array($changed, ['warn', 'fail'], true)) {
            throw new AgentError('config_invalid', 'unsupported policy value', ExitCode::CONFIG);
        }
        return ['symlink_policy' => $symlink, 'on_unreadable' => $unreadable, 'on_changed' => $changed];
    }

    /** @param list<string> $webRoots */
    private static function parseDatabase(
        JsonObject $root,
        string $runtimeProfile,
        string $privateRoot,
        string $transferRoot,
        string $sourceRoot,
        array $webRoots,
    ): DatabaseSettings {
        $database = self::objectField($root, 'database', 'config_invalid');
        self::exactKeys($database, [
            'enabled', 'name', 'options_file', 'dump_binary', 'options_profile',
            'max_dump_bytes', 'expected_objects', 'inventory_file', 'require_innodb',
        ], 'database');
        $enabled = self::boolField($database, 'enabled');
        $name = self::stringField($database, 'name', 'config_invalid', 64);
        if (preg_match('/^[A-Za-z0-9_]{1,64}$/', $name) !== 1) {
            throw new AgentError('config_invalid', 'invalid database name', ExitCode::CONFIG);
        }
        $optionsProfile = self::stringField($database, 'options_profile', 'config_invalid', 64);
        if (!in_array($optionsProfile, ['mariadb-dump-basic-v1', 'mariadb-dump-full-v1'], true)) {
            throw new AgentError('config_invalid', 'unsupported database options_profile', ExitCode::CONFIG);
        }
        $maxDumpBytes = self::intField($database, 'max_dump_bytes', 1, 8589934592, 'config_invalid');
        $requireInnodb = self::boolField($database, 'require_innodb');
        $expectedObjects = self::parseExpectedObjects($database);
        $optionsFileRaw = self::stringField($database, 'options_file', 'config_invalid', 4096);
        $dumpBinaryRaw = self::stringField($database, 'dump_binary', 'config_invalid', 4096);
        $inventoryFileRaw = self::stringField($database, 'inventory_file', 'config_invalid', 4096);

        if (!$enabled) {
            return new DatabaseSettings(
                enabled: false,
                name: $name,
                optionsFile: '',
                dumpBinary: '',
                optionsProfile: $optionsProfile,
                maxDumpBytes: $maxDumpBytes,
                expectedObjects: $expectedObjects,
                inventoryFile: '',
                requireInnodb: $requireInnodb,
                options: null,
            );
        }

        if ($runtimeProfile === 'pilot') {
            if ($optionsProfile !== 'mariadb-dump-basic-v1') {
                throw new AgentError(
                    'config_invalid',
                    'pilot profile requires mariadb-dump-basic-v1 without routine objects',
                    ExitCode::CONFIG,
                );
            }
            foreach (['triggers', 'routines', 'events', 'sequences'] as $category) {
                if (($expectedObjects[$category] ?? []) !== []) {
                    throw new AgentError(
                        'config_invalid',
                        'pilot profile supports tables and views only; expected_objects.' . $category . ' must be empty',
                        ExitCode::CONFIG,
                    );
                }
            }
        }

        $optionsFile = SecretFile::validate($optionsFileRaw, $privateRoot, 'secret_file_insecure');
        $options = DatabaseOptions::parse(FileUtil::readLimited($optionsFile, 65536, 'database_options_invalid'));

        $dumpBinary = PathGuard::normalizeAbsolute($dumpBinaryRaw, 'path_invalid');
        if ($runtimeProfile === 'production' || ($runtimeProfile === 'pilot' && !Platform::testMode())) {
            $allowed = ['/usr/bin/mariadb-dump', '/usr/local/bin/mariadb-dump'];
            if (!in_array($dumpBinary, $allowed, true)) {
                throw new AgentError('config_invalid', 'dump_binary is outside the approved runtime paths', ExitCode::CONFIG);
            }
        }
        PathGuard::assertExistingFile($dumpBinary, 'path_invalid');
        if (PathGuard::isWithin($dumpBinary, $sourceRoot) || PathGuard::isWithin($dumpBinary, $transferRoot)
            || PathGuard::isWithin($dumpBinary, $privateRoot)) {
            throw new AgentError('path_invalid', 'dump_binary must be outside private/source/transfer roots', ExitCode::CONFIG);
        }
        self::assertNotWebVisible($dumpBinary, $webRoots, 'dump_binary');
        if (Platform::isPosix() && !is_executable($dumpBinary)) {
            throw new AgentError('config_invalid', 'dump_binary is not executable', ExitCode::CONFIG);
        }

        if ($runtimeProfile === 'fixture') {
            if ($inventoryFileRaw === '') {
                throw new AgentError('config_invalid', 'fixture profile requires a private inventory_file', ExitCode::CONFIG);
            }
            $inventoryFile = SecretFile::validate($inventoryFileRaw, $privateRoot, 'inventory_file_insecure');
        } elseif ($runtimeProfile === 'pilot') {
            if ($inventoryFileRaw === '') {
                throw new AgentError('config_invalid', 'pilot profile requires a private inventory_file', ExitCode::CONFIG);
            }
            $inventoryFile = SecretFile::validateOptionalExisting($inventoryFileRaw, $privateRoot, 'inventory_file_insecure');
            try {
                FileUtil::assertPrivateDirectory(dirname($inventoryFile), 'inventory_file_insecure');
            } catch (AgentError $error) {
                throw new AgentError(
                    'inventory_file_insecure',
                    'inventory file parent directory is missing or insecure',
                    ExitCode::CONFIG,
                );
            }
        } else {
            if ($inventoryFileRaw !== '') {
                throw new AgentError('config_invalid', 'production profile does not accept inventory_file', ExitCode::CONFIG);
            }
            $inventoryFile = '';
        }

        return new DatabaseSettings(
            enabled: true,
            name: $name,
            optionsFile: $optionsFile,
            dumpBinary: $dumpBinary,
            optionsProfile: $optionsProfile,
            maxDumpBytes: $maxDumpBytes,
            expectedObjects: $expectedObjects,
            inventoryFile: $inventoryFile,
            requireInnodb: $requireInnodb,
            options: $options,
        );
    }

    /** @return array<string, list<string>> */
    private static function parseExpectedObjects(JsonObject $database): array
    {
        $objects = self::objectField($database, 'expected_objects', 'config_invalid');
        self::exactKeys($objects, self::OBJECT_CATEGORIES, 'database.expected_objects');
        $result = [];
        $total = 0;
        foreach (self::OBJECT_CATEGORIES as $category) {
            $rawList = $objects->get($category);
            if (!is_array($rawList) || !array_is_list($rawList) || count($rawList) > 1024) {
                throw new AgentError('config_invalid', 'expected_objects category must be a bounded list', ExitCode::CONFIG);
            }
            $names = [];
            foreach ($rawList as $item) {
                if (!is_string($item) || preg_match('/^[A-Za-z0-9_]{1,64}$/', $item) !== 1) {
                    throw new AgentError('config_invalid', 'invalid expected database object name', ExitCode::CONFIG);
                }
                if (isset($names[$item])) {
                    throw new AgentError('config_invalid', 'duplicate expected database object', ExitCode::CONFIG);
                }
                $names[$item] = true;
                $total++;
            }
            $result[$category] = array_keys($names);
        }
        if ($total > 4096) {
            throw new AgentError('config_invalid', 'too many expected database objects', ExitCode::CONFIG);
        }
        return $result;
    }

    private static function exactKeys(JsonObject $object, array $expected, string $label): void
    {
        self::exactKeysWithOptional($object, $expected, [], $label);
    }

    private static function exactKeysWithOptional(JsonObject $object, array $required, array $optional, string $label): void
    {
        $actual = array_map('strval', array_keys($object->properties));
        $allowed = array_values(array_unique(array_merge($required, $optional)));
        $actualSorted = $actual;
        $allowedSorted = $allowed;
        sort($actualSorted, SORT_STRING);
        sort($allowedSorted, SORT_STRING);
        if (count($actualSorted) !== count(array_unique($actualSorted))
            || $actualSorted !== $allowedSorted
            && array_diff($actualSorted, $allowedSorted) !== []
        ) {
            throw new AgentError('config_invalid', 'unexpected fields in ' . $label, ExitCode::CONFIG);
        }
        if (array_diff($required, $actual) !== []) {
            throw new AgentError('config_invalid', 'missing fields in ' . $label, ExitCode::CONFIG);
        }
    }

    private static function objectField(JsonObject $object, string $key, string $errorCode): JsonObject
    {
        if (!$object->has($key) || !$object->get($key) instanceof JsonObject) {
            throw new AgentError($errorCode, 'field must be an object: ' . $key, ExitCode::CONFIG);
        }
        /** @var JsonObject $value */
        $value = $object->get($key);
        return $value;
    }

    private static function stringField(JsonObject $object, string $key, string $errorCode, int $maxBytes): string
    {
        if (!$object->has($key) || !is_string($object->get($key))) {
            throw new AgentError($errorCode, 'field must be a string: ' . $key, ExitCode::CONFIG);
        }
        $value = $object->get($key);
        if (strlen($value) > $maxBytes || preg_match('/[\x00-\x1F\x7F]/', $value) === 1) {
            throw new AgentError($errorCode, 'string field invalid: ' . $key, ExitCode::CONFIG);
        }
        return $value;
    }

    private static function intField(JsonObject $object, string $key, int $min, int $max, string $errorCode): int
    {
        if (!$object->has($key) || !is_int($object->get($key))) {
            throw new AgentError($errorCode, 'field must be an integer: ' . $key, ExitCode::CONFIG);
        }
        $value = $object->get($key);
        if ($value < $min || $value > $max) {
            throw new AgentError($errorCode, 'integer field out of range: ' . $key, ExitCode::CONFIG);
        }
        return $value;
    }

    private static function boolField(JsonObject $object, string $key): bool
    {
        if (!$object->has($key) || !is_bool($object->get($key))) {
            throw new AgentError('config_invalid', 'field must be a boolean: ' . $key, ExitCode::CONFIG);
        }
        return (bool) $object->get($key);
    }

    private static function identifier(JsonObject $root, string $key): string
    {
        $value = self::stringField($root, $key, 'config_invalid', 64);
        if (preg_match('/^[A-Za-z0-9_][A-Za-z0-9_-]{0,62}$/', $value) !== 1) {
            throw new AgentError('config_invalid', 'invalid identifier: ' . $key, ExitCode::CONFIG);
        }
        return $value;
    }

    /** @return list<string> */
    private static function stringList(JsonObject $root, string $key, int $min, int $max, int $maxStringBytes, string $errorCode): array
    {
        $raw = $root->get($key);
        if (!is_array($raw) || !array_is_list($raw) || count($raw) < $min || count($raw) > $max) {
            throw new AgentError($errorCode, 'field must be a bounded string list: ' . $key, ExitCode::CONFIG);
        }
        $result = [];
        foreach ($raw as $item) {
            if (!is_string($item) || strlen($item) > $maxStringBytes || preg_match('/[\x00-\x1F\x7F]/', $item) === 1) {
                throw new AgentError($errorCode, 'invalid item in list: ' . $key, ExitCode::CONFIG);
            }
            $result[] = $item;
        }
        return $result;
    }

    /** @return list<string> */
    private static function relativePathList(JsonObject $root, string $key, int $min, int $max, bool $allowDot, string $errorCode): array
    {
        $raw = $root->get($key);
        if (!is_array($raw) || !array_is_list($raw) || count($raw) < $min || count($raw) > $max) {
            throw new AgentError($errorCode, 'field must be a bounded relative-path list: ' . $key, ExitCode::CONFIG);
        }
        $result = [];
        foreach ($raw as $item) {
            if (!is_string($item)) {
                throw new AgentError($errorCode, 'relative path must be a string', ExitCode::CONFIG);
            }
            $result[] = PathGuard::relativeSafePath($item, $allowDot, $errorCode);
        }
        return $result;
    }

    private static function assertContains(string $path, string $root, string $message, string $errorCode): void
    {
        if (!PathGuard::isWithin($path, $root) || $path === $root) {
            throw new AgentError($errorCode, $message, ExitCode::CONFIG);
        }
    }

    /** @param list<string> $webRoots */
    private static function assertNotWebVisible(string $path, array $webRoots, string $label): void
    {
        if (PathGuard::pathHasWebComponent($path)) {
            throw new AgentError('path_web_visible', $label . ' is inside a web-visible path', ExitCode::CONFIG);
        }
        foreach ($webRoots as $webRoot) {
            if (PathGuard::isWithin($path, $webRoot)) {
                throw new AgentError('path_web_visible', $label . ' is inside a configured web root', ExitCode::CONFIG);
            }
        }
    }
}
