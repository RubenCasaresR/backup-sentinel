<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Config;

final class CryptoConfig
{
    public function __construct(
        public readonly string $encryptionKeyId,
        public readonly string $encryptionPublicKeyFile,
        public readonly string $signingKeyId,
        public readonly string $signingPrivateKeyFile,
        public readonly string $signingPublicKeyFile,
    ) {
    }
}
