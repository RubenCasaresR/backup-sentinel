<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Crypto;

use BackupSentinel\Agent\Support\CanonicalJson;

final class ArtifactAad
{
    public const FORMAT = 'backup-sentinel-secretstream-aad/1';

    public static function build(
        string $backupId,
        string $artifactName,
        string $keyId,
        string $plaintextFormat,
        int $plaintextSize,
    ): string {
        return CanonicalJson::encodeDataDocument([
            'schema_version' => 1,
            'aad_format' => self::FORMAT,
            'backup_id' => $backupId,
            'artifact_name' => $artifactName,
            'key_id' => $keyId,
            'plaintext_format' => $plaintextFormat,
            'plaintext_size_bytes' => $plaintextSize,
        ], 16);
    }

    public static function hash(
        string $backupId,
        string $artifactName,
        string $keyId,
        string $plaintextFormat,
        int $plaintextSize,
    ): string {
        return hash('sha256', self::build($backupId, $artifactName, $keyId, $plaintextFormat, $plaintextSize));
    }
}
