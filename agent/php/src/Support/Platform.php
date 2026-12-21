<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Support;

final class Platform
{
    public const OWNER_VERIFICATION_SOURCE_POSIX = 'posix_geteuid';
    public const OWNER_VERIFICATION_SOURCE_PROC = 'proc_self_status';
    public const OWNER_VERIFICATION_SOURCE_UNAVAILABLE = 'unavailable';
    private const PROC_SELF_STATUS = '/proc/self/status';
    private const MAX_PROC_STATUS_BYTES = 65536;
    private const MAX_UID = '4294967295';

    public static function isPosix(): bool
    {
        return DIRECTORY_SEPARATOR === '/';
    }

    public static function testMode(): bool
    {
        return getenv('BACKUP_SENTINEL_TEST_MODE') === '1';
    }

    public static function assertFileMode(int $mode, int $required, string $errorCode): void
    {
        if (($mode & 0777) !== $required) {
            throw new AgentError($errorCode, 'file permissions are not the required private mode', ExitCode::CONFIG);
        }
    }

    public static function assertPrivateDirectory(string $path, string $errorCode = 'private_dir_insecure'): void
    {
        self::assertPosixOwnership($path, 0700, $errorCode, 'private directory');
    }

    public static function assertSecretFile(string $path, string $errorCode = 'secret_file_insecure'): void
    {
        self::assertPosixOwnership($path, 0600, $errorCode, 'secret file');
    }

    public static function effectiveUid(): int
    {
        if (function_exists('posix_geteuid')) {
            $uid = @posix_geteuid();
            if (is_int($uid) && $uid >= 0) {
                return $uid;
            }
            throw self::uidError('POSIX effective UID is unavailable');
        }
        if (PHP_OS_FAMILY !== 'Linux') {
            throw self::uidError('effective UID cannot be resolved on this platform');
        }
        return self::effectiveUidFromProcStatus(self::readProcSelfStatus());
    }

    /** @return array{available: bool, source: string, posix_geteuid_available: bool, proc_self_status_available: bool, fileowner_available: bool} */
    public static function ownerVerificationStatus(): array
    {
        $posixAvailable = function_exists('posix_geteuid');
        $procAvailable = PHP_OS_FAMILY === 'Linux'
            && function_exists('is_link')
            && function_exists('is_readable')
            && !@is_link(self::PROC_SELF_STATUS)
            && @is_readable(self::PROC_SELF_STATUS);
        $fileownerAvailable = function_exists('fileowner');
        if (!$fileownerAvailable) {
            return [
                'available' => false,
                'source' => self::OWNER_VERIFICATION_SOURCE_UNAVAILABLE,
                'posix_geteuid_available' => $posixAvailable,
                'proc_self_status_available' => $procAvailable,
                'fileowner_available' => false,
            ];
        }
        try {
            self::effectiveUid();
        } catch (AgentError) {
            return [
                'available' => false,
                'source' => self::OWNER_VERIFICATION_SOURCE_UNAVAILABLE,
                'posix_geteuid_available' => $posixAvailable,
                'proc_self_status_available' => $procAvailable,
                'fileowner_available' => true,
            ];
        }
        return [
            'available' => true,
            'source' => $posixAvailable ? self::OWNER_VERIFICATION_SOURCE_POSIX : self::OWNER_VERIFICATION_SOURCE_PROC,
            'posix_geteuid_available' => $posixAvailable,
            'proc_self_status_available' => $procAvailable,
            'fileowner_available' => true,
        ];
    }

    public static function effectiveUidFromProcStatus(string $status): int
    {
        $uids = self::parseProcStatusUid($status);
        if ($uids['effective'] !== $uids['filesystem']) {
            throw self::uidError('effective and filesystem UIDs are inconsistent');
        }
        return $uids['effective'];
    }

    private static function assertPosixOwnership(string $path, int $requiredMode, string $errorCode, string $kind): void
    {
        if (!self::isPosix()) {
            if (!self::testMode()) {
                throw new AgentError(
                    'platform_permissions_unverified',
                    'POSIX ' . $kind . ' permissions cannot be verified on this platform',
                    ExitCode::CONFIG,
                );
            }
            return;
        }
        if (!function_exists('is_link') || !function_exists('fileperms') || !function_exists('fileowner')) {
            throw self::uidError('filesystem ownership verification is unavailable');
        }
        if (is_link($path)) {
            throw new AgentError($errorCode, $kind . ' must not be a symbolic link', ExitCode::CONFIG);
        }
        $mode = @fileperms($path);
        if (!is_int($mode)) {
            throw new AgentError($errorCode, 'unable to inspect ' . $kind . ' permissions', ExitCode::CONFIG);
        }
        self::assertFileMode($mode, $requiredMode, $errorCode);
        $uid = self::effectiveUid();
        $owner = @fileowner($path);
        if (!is_int($owner) || $owner !== $uid) {
            throw new AgentError($errorCode, $kind . ' owner mismatch', ExitCode::CONFIG);
        }
    }

    private static function readProcSelfStatus(): string
    {
        $path = self::PROC_SELF_STATUS;
        if (!function_exists('is_link')
            || !function_exists('is_readable')
            || !function_exists('fopen')
            || !function_exists('stream_get_contents')
            || !function_exists('fclose')) {
            throw self::uidError('Linux process identity is unavailable');
        }
        if (@is_link($path) || !@is_readable($path)) {
            throw self::uidError('Linux process identity is not readable');
        }
        $handle = @fopen($path, 'rb');
        if ($handle === false) {
            throw self::uidError('Linux process identity is not accessible');
        }
        try {
            $content = @stream_get_contents($handle, self::MAX_PROC_STATUS_BYTES + 1);
        } finally {
            @fclose($handle);
        }
        if (!is_string($content) || $content === '' || strlen($content) > self::MAX_PROC_STATUS_BYTES) {
            throw self::uidError('Linux process identity is malformed');
        }
        return $content;
    }

    /** @return array{real: int, effective: int, saved: int, filesystem: int} */
    private static function parseProcStatusUid(string $status): array
    {
        $uidLine = null;
        $uidLines = 0;
        foreach (preg_split('/\r?\n/', $status) ?: [] as $line) {
            if (str_starts_with($line, 'Uid:')) {
                $uidLines++;
                $uidLine = $line;
            }
        }
        if ($uidLines !== 1 || $uidLine === null
            || preg_match('/^Uid:[ \t]+([0-9]+)[ \t]+([0-9]+)[ \t]+([0-9]+)[ \t]+([0-9]+)[ \t]*$/', $uidLine, $matches) !== 1) {
            throw self::uidError('Linux process identity has an invalid Uid field');
        }
        return [
            'real' => self::parseUid($matches[1]),
            'effective' => self::parseUid($matches[2]),
            'saved' => self::parseUid($matches[3]),
            'filesystem' => self::parseUid($matches[4]),
        ];
    }

    private static function parseUid(string $value): int
    {
        $normalized = ltrim($value, '0');
        if ($normalized === '') {
            $normalized = '0';
        }
        if (strlen($normalized) > 10
            || (strlen($normalized) === 10 && strcmp($normalized, self::MAX_UID) > 0)) {
            throw self::uidError('Linux process identity contains an out-of-range UID');
        }
        $uid = (int) $normalized;
        if ((string) $uid !== $normalized) {
            throw self::uidError('Linux process identity contains an invalid UID');
        }
        return $uid;
    }

    private static function uidError(string $message): AgentError
    {
        return new AgentError('platform_permissions_unverified', $message, ExitCode::CONFIG);
    }
}
