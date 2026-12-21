<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Capability;

use BackupSentinel\Agent\Config\AgentConfig;
use BackupSentinel\Agent\Support\Clock;
use BackupSentinel\Agent\Support\PathGuard;
use BackupSentinel\Agent\Support\Platform;

final class CapabilityProbe
{
    private const EXTENSIONS = ['json', 'zip', 'openssl', 'pdo', 'pdo_mysql', 'hash', 'zlib', 'sodium', 'posix'];
    private const FUNCTIONS = [
        'json_encode', 'hash_file', 'random_bytes', 'fsync',
        'proc_open', 'exec', 'shell_exec', 'system', 'passthru', 'flock', 'posix_geteuid',
    ];
    private const SODIUM_PRIMITIVES = [
        'sodium_crypto_secretstream_xchacha20poly1305_init_push',
        'sodium_crypto_secretstream_xchacha20poly1305_push',
        'sodium_crypto_secretstream_xchacha20poly1305_init_pull',
        'sodium_crypto_secretstream_xchacha20poly1305_pull',
        'sodium_crypto_box_seal',
        'sodium_crypto_box_seal_open',
        'sodium_crypto_sign_detached',
        'sodium_crypto_sign_verify_detached',
    ];

    /** @return array<string, mixed> */
    public static function run(?AgentConfig $config = null): array
    {
        $disabled = self::disabledFunctions();
        $extensions = [];
        foreach (self::EXTENSIONS as $extension) {
            $extensions[$extension] = extension_loaded($extension) ? 'available' : 'missing';
        }
        $functions = [];
        foreach (self::FUNCTIONS as $function) {
            if (in_array($function, $disabled, true)) {
                $functions[$function] = 'unsupported';
            } elseif (function_exists($function)) {
                $functions[$function] = 'available';
            } else {
                $functions[$function] = 'missing';
            }
        }

        $phpVersion = PHP_VERSION;
        $versionOk = version_compare($phpVersion, '8.2.0', '>=');
        $sapiOk = PHP_SAPI === 'cli';
        $coreExtensions = ['json', 'zip', 'openssl', 'hash', 'zlib'];
        $coreAvailable = true;
        foreach ($coreExtensions as $extension) {
            if ($extensions[$extension] !== 'available') {
                $coreAvailable = false;
            }
        }

        $database = ['enabled' => false, 'dump_binary_status' => 'not_configured'];
        $databaseConfigured = true;
        if ($config !== null && $config->database->enabled) {
            $binary = $config->database->dumpBinary;
            $binaryStatus = is_file($binary) && !is_link($binary) ? 'present_regular' : 'missing_or_link';
            if ($binaryStatus === 'present_regular' && DIRECTORY_SEPARATOR === '/' && !is_executable($binary)) {
                $binaryStatus = 'present_not_executable';
            }
            $database = [
                'enabled' => true,
                'dump_binary_status' => $binaryStatus,
                'options_profile' => $config->database->optionsProfile,
                'expected_objects' => $config->database->expectedCounts(),
            ];
            $databaseConfigured = $binaryStatus === 'present_regular';
        } elseif ($config !== null) {
            $database = ['enabled' => false, 'dump_binary_status' => 'not_configured'];
            $databaseConfigured = false;
        }

        $readyFiles = $config !== null && $versionOk && $sapiOk && $coreAvailable;
        $readyDatabase = $readyFiles && $databaseConfigured;
        $sodiumAvailable = $extensions['sodium'] === 'available';
        $sodiumLibraryVersion = null;
        if ($sodiumAvailable && defined('SODIUM_LIBRARY_VERSION')) {
            $version = constant('SODIUM_LIBRARY_VERSION');
            if (is_string($version) && $version !== '') {
                $sodiumLibraryVersion = $version;
            }
        }
        $sodiumPrimitives = [];
        foreach (self::SODIUM_PRIMITIVES as $primitive) {
            if (in_array($primitive, $disabled, true)) {
                $sodiumPrimitives[$primitive] = 'unsupported';
            } elseif ($sodiumAvailable && function_exists($primitive)) {
                $sodiumPrimitives[$primitive] = 'available';
            } else {
                $sodiumPrimitives[$primitive] = 'missing';
            }
        }
        $openBasedir = ini_get('open_basedir');
        $ownerVerification = Platform::ownerVerificationStatus();
        $storage = null;
        if ($config !== null) {
            $free = @disk_free_space($config->privateRoot);
            $storage = [
                'free_bytes' => (is_int($free) || is_float($free)) ? (int) $free : null,
                'probe' => (is_int($free) || is_float($free)) ? 'available' : 'unavailable',
            ];
        }

        return [
            'probe_profile' => 'backup-sentinel-capability-probe/1',
            'generated_at' => Clock::nowUtc(),
            'scope' => 'local_runtime_only',
            'neubox_compatibility_claimed' => false,
            'php' => [
                'version' => $phpVersion,
                'version_ok_8_2' => $versionOk,
                'sapi' => PHP_SAPI,
                'cli_sapi' => $sapiOk,
                'int_size' => PHP_INT_SIZE,
                'os_family' => PHP_OS_FAMILY,
                'test_mode' => getenv('BACKUP_SENTINEL_TEST_MODE') === '1',
            ],
            'extensions' => $extensions,
            'functions' => $functions,
            'ini' => [
                'disable_functions_present' => count($disabled) > 0,
                'open_basedir_present' => is_string($openBasedir) && $openBasedir !== '',
            ],
            'permissions' => [
                'posix_filesystem' => DIRECTORY_SEPARATOR === '/',
                'posix_extension_available' => $extensions['posix'] === 'available',
                'posix_geteuid_available' => $functions['posix_geteuid'] === 'available',
                'proc_self_status_available' => $ownerVerification['proc_self_status_available'],
                'fileowner_available' => $ownerVerification['fileowner_available'],
                'owner_verification_available' => $ownerVerification['available'],
                'owner_verification_source' => $ownerVerification['source'],
                'posix_verifiable' => $ownerVerification['available'],
            ],
            'crypto' => [
                'sodium_available' => $sodiumAvailable,
                'sodium_library_version' => $sodiumLibraryVersion,
                'primitives' => $sodiumPrimitives,
                'publication_crypto_ready' => false,
                'note' => 'Sodium primitives are probed only; publication cryptography is not implemented in 10.3.2.2',
            ],
            'database' => $database,
            'storage' => $storage,
            'configuration' => $config === null ? null : $config->summary(),
            'config_loaded' => $config !== null,
            'ready_for_private_files_capture' => $readyFiles,
            'ready_for_private_database_capture' => $readyDatabase,
        ];
    }

    /** @return list<string> */
    private static function disabledFunctions(): array
    {
        $raw = ini_get('disable_functions');
        if (!is_string($raw) || trim($raw) === '') {
            return [];
        }
        $parts = array_map('trim', explode(',', $raw));
        return array_values(array_filter($parts, static fn (string $item): bool => $item !== ''));
    }
}
