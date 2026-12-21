<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Support;

final class StorageBudget
{
    public const MIN_MARGIN_BYTES = 16777216;
    public const PUBLICATION_BUFFER_BYTES = 1048576;

    public static function requiredBytes(\BackupSentinel\Agent\Config\AgentConfig $config, string $type): int
    {
        $required = self::MIN_MARGIN_BYTES;
        if ($type === 'FILES' || $type === 'FULL') {
            $required += $config->limits['max_total_bytes'] + $config->limits['max_uncompressed_bytes'];
        }
        if ($type === 'DATABASE' || $type === 'FULL') {
            $required += $config->database->maxDumpBytes;
        }
        return $required > PHP_INT_MAX ? PHP_INT_MAX : $required;
    }

    public static function assertAvailable(\BackupSentinel\Agent\Config\AgentConfig $config, string $type): void
    {
        $free = @disk_free_space($config->privateRoot);
        self::assertFreeBytes($free, self::requiredBytes($config, $type));
    }

    /** @param array<string, int> $plaintextSizes */
    public static function requiredSealingBytes(\BackupSentinel\Agent\Config\AgentConfig $config, string $type, array $plaintextSizes = []): int
    {
        $required = 65536 + 64 + 1048576;
        if ($type === 'FILES' || $type === 'FULL') {
            $plaintext = $plaintextSizes['FILES'] ?? $config->limits['max_uncompressed_bytes'];
            $required += \BackupSentinel\Agent\Crypto\SecretStream::ciphertextSize($plaintext);
        }
        if ($type === 'DATABASE' || $type === 'FULL') {
            $plaintext = $plaintextSizes['DATABASE'] ?? $config->database->maxDumpBytes;
            $required += \BackupSentinel\Agent\Crypto\SecretStream::ciphertextSize($plaintext);
        }
        return $required > PHP_INT_MAX ? PHP_INT_MAX : $required;
    }

    /** @param array<string, int> $plaintextSizes */
    public static function assertSealingAvailable(\BackupSentinel\Agent\Config\AgentConfig $config, string $type, array $plaintextSizes = []): void
    {
        $free = @disk_free_space($config->privateRoot);
        self::assertFreeBytes($free, self::requiredSealingBytes($config, $type, $plaintextSizes));
    }

    public static function requiredPublicationBytes(int $packageBytes): int
    {
        if ($packageBytes < 0) {
            throw new AgentError('package_verification_failed', 'package size is invalid', ExitCode::ERROR);
        }
        if ($packageBytes > PHP_INT_MAX - self::PUBLICATION_BUFFER_BYTES) {
            return PHP_INT_MAX;
        }
        return $packageBytes + self::PUBLICATION_BUFFER_BYTES;
    }

    public static function assertPublicationAvailable(
        \BackupSentinel\Agent\Config\AgentConfig $config,
        int $packageBytes,
        int|float|false|null $free = null,
    ): void {
        if ($free === null) {
            $free = @disk_free_space($config->transferRoot);
        }
        self::assertFreeBytes($free, self::requiredPublicationBytes($packageBytes));
    }

    public static function assertFreeBytes(int|float|false $free, int $required): void
    {
        if (!is_int($free) && !is_float($free)) {
            throw new AgentError(
                'insufficient_space',
                'free space for the private workspace could not be verified',
                ExitCode::PRECONDITION,
            );
        }
        if ($free < $required) {
            throw new AgentError(
                'insufficient_space',
                'free space is below the conservative private capture budget',
                ExitCode::PRECONDITION,
            );
        }
    }
}
