<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Crypto;

use BackupSentinel\Agent\Config\AgentConfig;
use BackupSentinel\Agent\Manifest\ManifestValidator;
use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\CanonicalJson;
use BackupSentinel\Agent\Support\ExitCode;
use BackupSentinel\Agent\Support\FileUtil;
use BackupSentinel\Agent\Support\PathGuard;
use BackupSentinel\Agent\Support\Platform;

final class PackageVerifier
{
    /** @return array<string, mixed> */
    public function verify(
        AgentConfig $config,
        string $packageDir,
        string $expectedJobId,
        string $expectedType,
        ?int $expectedSequence = null,
        ?int $now = null,
    ): array {
        if ($config->crypto === null) {
            throw new AgentError('crypto_not_configured', 'crypto configuration is required to verify a sealed package', ExitCode::CONFIG);
        }
        CryptoKeys::assertAvailable();
        try {
            $packageDir = FileUtil::assertPrivateDirectory($packageDir, 'package_verification_failed');
        } catch (AgentError $error) {
            throw self::failure('sealed package directory is missing or insecure');
        }
        $entries = $this->secureEntries($packageDir);
        if (!in_array('manifest.json', $entries, true) || !in_array('manifest.sig', $entries, true)) {
            throw self::failure('sealed package is missing manifest or signature');
        }
        $manifestPath = $packageDir . '/manifest.json';
        $signaturePath = $packageDir . '/manifest.sig';
        $manifestBytes = $this->readFile($manifestPath, ManifestValidator::MAX_MANIFEST_BYTES, 'manifest_invalid');
        $signatureBytes = $this->readFile($signaturePath, Signer::SIGNATURE_BYTES, 'signature_invalid');
        if (strlen($signatureBytes) !== Signer::SIGNATURE_BYTES) {
            throw new AgentError('signature_invalid', 'manifest signature has an invalid length', ExitCode::ERROR);
        }
        try {
            $signingPublicKey = CryptoKeys::signingPublicKey($config->crypto, $config->privateRoot);
        } catch (AgentError $error) {
            throw self::failure('signing public key is not available for verification');
        }
        Signer::verify($manifestBytes, $signatureBytes, $signingPublicKey);
        try {
            $manifest = CanonicalJson::decodeDataExact($manifestBytes, ManifestValidator::MAX_MANIFEST_BYTES, 24);
        } catch (AgentError $error) {
            throw new AgentError('manifest_invalid', 'manifest is not canonical JSON', ExitCode::ERROR);
        }
        if (!is_array($manifest)) {
            throw new AgentError('manifest_invalid', 'manifest root must be an object', ExitCode::ERROR);
        }
        ManifestValidator::validate($manifest, $config, $expectedJobId, $expectedType, $expectedSequence, $now);

        $expectedEntries = ['manifest.json', 'manifest.sig'];
        foreach ($manifest['artifacts'] as $artifact) {
            $expectedEntries[] = (string) $artifact['name'];
        }
        sort($expectedEntries, SORT_STRING);
        $actualEntries = $entries;
        sort($actualEntries, SORT_STRING);
        if ($expectedEntries !== $actualEntries) {
            throw self::failure('sealed package entries do not match the signed manifest');
        }

        $artifactSummaries = [];
        foreach ($manifest['artifacts'] as $artifact) {
            $name = (string) $artifact['name'];
            $path = $packageDir . '/' . $name;
            try {
                PathGuard::assertExistingFile($path, 'package_verification_failed', false);
                Platform::assertSecretFile($path, 'package_verification_failed');
                clearstatcache(true, $path);
                $size = @filesize($path);
                if (!is_int($size) || $size !== $artifact['ciphertext_size_bytes']) {
                    throw self::failure('ciphertext size does not match the signed manifest');
                }
                if (!hash_equals((string) $artifact['ciphertext_sha256'], FileUtil::hashFile($path, 'package_verification_failed'))) {
                    throw self::failure('ciphertext hash does not match the signed manifest');
                }
                SecretStream::validateCiphertextStructureFile($path, (int) $artifact['plaintext_size_bytes']);
            } catch (AgentError $error) {
                if ($error->errorCode === 'package_verification_failed') {
                    throw $error;
                }
                throw self::failure('artifact failed sealed package verification');
            }
            $artifactSummaries[] = [
                'name' => $name,
                'kind' => $artifact['kind'],
                'plaintext_format' => $artifact['plaintext_format'],
                'ciphertext_size_bytes' => $artifact['ciphertext_size_bytes'],
                'ciphertext_sha256' => $artifact['ciphertext_sha256'],
                'plaintext_size_bytes' => $artifact['plaintext_size_bytes'],
                'encryption_key_id' => $artifact['encryption']['encryption_key_id'],
            ];
        }

        return [
            'verified' => true,
            'package_dir' => PathGuard::basename($packageDir),
            'backup_id' => $manifest['backup_id'],
            'job_id' => $expectedJobId,
            'job_type' => $expectedType,
            'sequence_number' => $manifest['sequence_number'],
            'signing_key_id' => $manifest['signature']['key_id'],
            'encryption_key_id' => $manifest['encryption']['encryption_key_id'],
            'manifest_file' => 'manifest.json',
            'manifest_size' => strlen($manifestBytes),
            'manifest_sha256' => hash('sha256', $manifestBytes),
            'signature_file' => 'manifest.sig',
            'signature_size' => strlen($signatureBytes),
            'signature_sha256' => hash('sha256', $signatureBytes),
            'artifacts' => $artifactSummaries,
            'encrypted' => true,
            'signed' => true,
            'publishable' => false,
            'decryption_verified' => false,
            'decryption_note' => 'ciphertext decryption requires the offline X25519 recovery private key',
        ];
    }

    /** @return list<string> */
    private function secureEntries(string $packageDir): array
    {
        $raw = @scandir($packageDir);
        if (!is_array($raw)) {
            throw self::failure('unable to list sealed package directory');
        }
        $entries = [];
        foreach ($raw as $entry) {
            if ($entry === '.' || $entry === '..') {
                continue;
            }
            if (preg_match('/[\x00-\x1F\x7F\/\\\\]/', $entry) === 1 || strlen($entry) > 128) {
                throw self::failure('sealed package contains an invalid entry name');
            }
            $path = $packageDir . '/' . $entry;
            if (is_link($path) || !is_file($path)) {
                throw self::failure('sealed package entries must be regular files without symbolic links');
            }
            try {
                Platform::assertSecretFile($path, 'package_verification_failed');
            } catch (AgentError $error) {
                throw self::failure('sealed package file permissions are insecure');
            }
            $entries[] = $entry;
        }
        return $entries;
    }

    private function readFile(string $path, int $maxBytes, string $code): string
    {
        try {
            PathGuard::assertExistingFile($path, $code, false);
            Platform::assertSecretFile($path, $code);
            clearstatcache(true, $path);
            $size = @filesize($path);
            if (!is_int($size) || $size > $maxBytes) {
                throw new AgentError($code, 'sealed package file exceeds its size limit', ExitCode::ERROR);
            }
            return FileUtil::readLimited($path, $maxBytes, $code);
        } catch (AgentError $error) {
            if ($error->errorCode === $code) {
                throw $error;
            }
            throw new AgentError($code, 'sealed package file is missing or insecure', ExitCode::ERROR);
        }
    }

    private static function failure(string $message): AgentError
    {
        return new AgentError('package_verification_failed', $message, ExitCode::ERROR);
    }
}
