<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Crypto;

use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\ExitCode;

final class Signer
{
    public const ALGORITHM = 'Ed25519';
    public const DOMAIN = 'backup-sentinel-neubox-manifest/1';
    public const SIGNATURE_BYTES = 64;

    public static function sign(string $manifestBytes, string $secretKey): string
    {
        if (!extension_loaded('sodium')) {
            throw new AgentError('crypto_unavailable', 'PHP sodium extension is required', ExitCode::PRECONDITION);
        }
        if (strlen($secretKey) !== SODIUM_CRYPTO_SIGN_SECRETKEYBYTES) {
            throw new AgentError('sealing_failed', 'signing secret key has an invalid length', ExitCode::ERROR);
        }
        $signature = sodium_crypto_sign_detached(self::domainMessage($manifestBytes), $secretKey);
        if (!is_string($signature) || strlen($signature) !== self::SIGNATURE_BYTES) {
            throw new AgentError('sealing_failed', 'unable to sign the manifest', ExitCode::ERROR);
        }
        return $signature;
    }

    public static function verify(string $manifestBytes, string $signature, string $publicKey): void
    {
        if (!extension_loaded('sodium')) {
            throw new AgentError('crypto_unavailable', 'PHP sodium extension is required', ExitCode::PRECONDITION);
        }
        if (strlen($signature) !== self::SIGNATURE_BYTES
            || strlen($publicKey) !== SODIUM_CRYPTO_SIGN_PUBLICKEYBYTES
            || !sodium_crypto_sign_verify_detached($signature, self::domainMessage($manifestBytes), $publicKey)) {
            throw new AgentError('signature_invalid', 'manifest signature is invalid', ExitCode::ERROR);
        }
    }

    public static function domainMessage(string $manifestBytes): string
    {
        return self::DOMAIN . "\n" . $manifestBytes;
    }
}
