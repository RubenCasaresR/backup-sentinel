<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Config;

use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\ExitCode;
use BackupSentinel\Agent\Support\PathGuard;
use BackupSentinel\Agent\Support\Platform;

final class SecretFile
{
    public static function validate(string $path, string $privateRoot, string $errorCode = 'secret_file_insecure'): string
    {
        $normalized = PathGuard::assertExistingFile($path, $errorCode);
        if (!PathGuard::isWithin($normalized, $privateRoot) || $normalized === $privateRoot) {
            throw new AgentError($errorCode, 'secret file must reside inside the private root', ExitCode::CONFIG);
        }
        Platform::assertSecretFile($normalized, $errorCode);
        if (!is_readable($normalized)) {
            throw new AgentError($errorCode, 'secret file is not readable', ExitCode::CONFIG);
        }
        return $normalized;
    }

    public static function validateOptionalExisting(string $path, string $privateRoot, string $errorCode = 'secret_file_insecure'): string
    {
        $normalized = PathGuard::normalizeAbsolute($path, $errorCode);
        if (!PathGuard::isWithin($normalized, $privateRoot) || $normalized === $privateRoot) {
            throw new AgentError($errorCode, 'private file must reside inside the private root', ExitCode::CONFIG);
        }
        PathGuard::assertNoSymlinkAncestors($normalized, $errorCode);
        if (file_exists($normalized) || is_link($normalized)) {
            return self::validate($normalized, $privateRoot, $errorCode);
        }
        return $normalized;
    }
}
