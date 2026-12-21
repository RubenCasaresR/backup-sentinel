<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Crypto;

use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\ExitCode;

final class KeyEnvelope
{
    public const SUITE = 'sodium-box-seal-x25519-xsalsa20poly1305/v1';
    public const MESSAGE_BYTES = 32;
    public const SEAL_OVERHEAD_BYTES = 48;
    public const SEALED_BYTES = 80;

    public static function sealRaw(string $contentKey, string $recipientPublicKey): string
    {
        if (!extension_loaded('sodium')) {
            throw new AgentError('crypto_unavailable', 'PHP sodium extension is required', ExitCode::PRECONDITION);
        }
        if (strlen($contentKey) !== self::MESSAGE_BYTES || strlen($recipientPublicKey) !== 32) {
            throw new AgentError('key_envelope_invalid', 'key envelope inputs have an invalid length', ExitCode::ERROR);
        }
        $sealed = sodium_crypto_box_seal($contentKey, $recipientPublicKey);
        if (!is_string($sealed) || strlen($sealed) !== self::SEALED_BYTES) {
            throw new AgentError('key_envelope_invalid', 'unable to seal the content key', ExitCode::ERROR);
        }
        return $sealed;
    }

    public static function sealBase64(string $contentKey, string $recipientPublicKey): string
    {
        return base64_encode(self::sealRaw($contentKey, $recipientPublicKey));
    }

    public static function decodeBase64(string $encoded): string
    {
        if ($encoded === '' || strlen($encoded) > 256 || preg_match('/^[A-Za-z0-9+\/]+={0,2}$/', $encoded) !== 1) {
            throw new AgentError('key_envelope_invalid', 'sealed key is not canonical base64', ExitCode::ERROR);
        }
        $decoded = base64_decode($encoded, true);
        if (!is_string($decoded) || base64_encode($decoded) !== $encoded || strlen($decoded) !== self::SEALED_BYTES) {
            throw new AgentError('key_envelope_invalid', 'sealed key has an invalid encoding or length', ExitCode::ERROR);
        }
        return $decoded;
    }

    public static function openRaw(string $sealed, string $recipientPublicKey, string $recipientSecretKey): string
    {
        if (!extension_loaded('sodium')) {
            throw new AgentError('crypto_unavailable', 'PHP sodium extension is required', ExitCode::PRECONDITION);
        }
        if (strlen($sealed) !== self::SEALED_BYTES || strlen($recipientPublicKey) !== 32 || strlen($recipientSecretKey) !== 32) {
            throw new AgentError('key_envelope_invalid', 'key envelope inputs have an invalid length', ExitCode::ERROR);
        }
        $keypair = sodium_crypto_box_keypair_from_secretkey_and_publickey($recipientSecretKey, $recipientPublicKey);
        $opened = sodium_crypto_box_seal_open($sealed, $keypair);
        if (!is_string($opened) || strlen($opened) !== self::MESSAGE_BYTES) {
            throw new AgentError('crypto_authentication_failed', 'key envelope authentication failed', ExitCode::ERROR);
        }
        return $opened;
    }
}
