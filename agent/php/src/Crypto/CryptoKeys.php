<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Crypto;

use BackupSentinel\Agent\Config\CryptoConfig;
use BackupSentinel\Agent\Config\SecretFile;
use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\ExitCode;
use BackupSentinel\Agent\Support\FileUtil;

final class CryptoKeys
{
    public const KEY_BYTES = 32;

    public static function assertAvailable(): void
    {
        if (!extension_loaded('sodium')) {
            throw new AgentError('crypto_unavailable', 'PHP sodium extension is required', ExitCode::PRECONDITION);
        }
        foreach ([
            'sodium_crypto_secretstream_xchacha20poly1305_init_push',
            'sodium_crypto_secretstream_xchacha20poly1305_push',
            'sodium_crypto_secretstream_xchacha20poly1305_init_pull',
            'sodium_crypto_secretstream_xchacha20poly1305_pull',
            'sodium_crypto_secretstream_xchacha20poly1305_keygen',
            'sodium_crypto_box_seal',
            'sodium_crypto_box_seal_open',
            'sodium_crypto_sign_seed_keypair',
            'sodium_crypto_sign_detached',
            'sodium_crypto_sign_verify_detached',
        ] as $function) {
            if (!function_exists($function)) {
                throw new AgentError('crypto_unavailable', 'required sodium primitive is unavailable', ExitCode::PRECONDITION);
            }
        }
    }

    public static function assertValid(CryptoConfig $crypto, string $privateRoot): void
    {
        self::assertAvailable();
        self::encryptionPublicKey($crypto, $privateRoot);
        self::signingKeyPair($crypto, $privateRoot);
        self::signingPublicKey($crypto, $privateRoot);
    }

    public static function encryptionPublicKey(CryptoConfig $crypto, string $privateRoot): string
    {
        return self::readKey($crypto->encryptionPublicKeyFile, $privateRoot);
    }

    public static function signingPublicKey(CryptoConfig $crypto, string $privateRoot): string
    {
        return self::readKey($crypto->signingPublicKeyFile, $privateRoot);
    }

    /** @return array{0: string, 1: string} */
    public static function signingKeyPair(CryptoConfig $crypto, string $privateRoot): array
    {
        self::assertAvailable();
        $seed = self::readKey($crypto->signingPrivateKeyFile, $privateRoot);
        $public = self::readKey($crypto->signingPublicKeyFile, $privateRoot);
        $pair = sodium_crypto_sign_seed_keypair($seed);
        $derivedPublic = sodium_crypto_sign_publickey($pair);
        if (!hash_equals($derivedPublic, $public)) {
            throw new AgentError('key_file_invalid', 'signing public key does not match the private seed', ExitCode::CONFIG);
        }
        return [$derivedPublic, sodium_crypto_sign_secretkey($pair)];
    }

    private static function readKey(string $path, string $privateRoot): string
    {
        $normalized = SecretFile::validate($path, $privateRoot, 'secret_file_insecure');
        $size = @filesize($normalized);
        if (!is_int($size) || $size !== self::KEY_BYTES) {
            throw new AgentError('key_file_invalid', 'crypto key file must contain exactly 32 bytes', ExitCode::CONFIG);
        }
        $bytes = FileUtil::readLimited($normalized, self::KEY_BYTES, 'key_file_invalid');
        if (strlen($bytes) !== self::KEY_BYTES) {
            throw new AgentError('key_file_invalid', 'crypto key file must contain exactly 32 bytes', ExitCode::CONFIG);
        }
        return $bytes;
    }
}
