<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Crypto;

use BackupSentinel\Agent\Config\AgentConfig;
use BackupSentinel\Agent\Manifest\ManifestBuilder;
use BackupSentinel\Agent\Manifest\ManifestValidator;
use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\CanonicalJson;
use BackupSentinel\Agent\Support\ExitCode;
use BackupSentinel\Agent\Support\FileUtil;
use BackupSentinel\Agent\Support\Platform;

final class PackageSealer
{
    public function __construct(private readonly AgentConfig $config)
    {
    }

    /** @param array<string, mixed> $state */
    public function seal(string $jobId, array $state, int $sequence, ?int $now = null): array
    {
        if ($this->config->crypto === null) {
            throw new AgentError('crypto_not_configured', 'crypto configuration is required to seal a package', ExitCode::CONFIG);
        }
        CryptoKeys::assertAvailable();
        CryptoKeys::assertValid($this->config->crypto, $this->config->privateRoot);
        if ($sequence < 1 || $sequence > 9007199254740991) {
            throw new AgentError('usage_invalid', 'sequence number is outside the allowed range', ExitCode::USAGE);
        }
        if (($state['job_id'] ?? null) !== $jobId) {
            throw new AgentError('state_conflict', 'sealing state does not match the job', ExitCode::CONFLICT);
        }
        if (($state['state'] ?? null) !== 'capture_complete_private') {
            throw new AgentError('state_conflict', 'job is not ready to be sealed', ExitCode::CONFLICT);
        }
        $type = $state['type'] ?? null;
        if (!is_string($type) || !in_array($type, ['FILES', 'DATABASE', 'FULL'], true)) {
            throw new AgentError('state_conflict', 'job type cannot be sealed', ExitCode::CONFLICT);
        }
        $stagingDir = $this->config->stagingRoot() . '/' . $jobId;
        try {
            $stagingDir = FileUtil::assertPrivateDirectory($stagingDir);
        } catch (AgentError $error) {
            throw new AgentError('sealing_failed', 'private staging directory is missing or insecure', ExitCode::ERROR);
        }
        $sealedPath = $stagingDir . '/sealed';
        if (file_exists($sealedPath) || is_link($sealedPath)) {
            throw new AgentError('sealed_package_exists', 'sealed package already exists for this job', ExitCode::CONFLICT);
        }
        $sources = $this->sourcesForType($type, $state);
        $tempDir = $stagingDir . '/.sealing.' . bin2hex(random_bytes(8));
        $created = false;
        try {
            if (file_exists($tempDir) || is_link($tempDir)) {
                throw new AgentError('sealing_failed', 'temporary sealing directory already exists', ExitCode::ERROR);
            }
            if (!@mkdir($tempDir, 0700)) {
                throw new AgentError('sealing_failed', 'unable to create temporary sealing directory', ExitCode::ERROR);
            }
            @chmod($tempDir, 0700);
            $created = true;
            FileUtil::assertPrivateDirectory($tempDir);
            $crypto = $this->config->crypto;
            $encryptionPublicKey = CryptoKeys::encryptionPublicKey($crypto, $this->config->privateRoot);
            [$signingPublicKey, $signingSecretKey] = CryptoKeys::signingKeyPair($crypto, $this->config->privateRoot);
            unset($signingPublicKey);
            $artifacts = [];
            foreach ($sources as $sourceSpec) {
                $sourcePath = $stagingDir . '/' . $sourceSpec['source'];
                try {
                    $sourcePath = FileUtil::assertRegularFileNoSymlink($sourcePath, 'sealing_failed');
                    Platform::assertSecretFile($sourcePath, 'sealing_failed');
                } catch (AgentError $error) {
                    throw new AgentError('sealing_failed', 'plaintext artifact is missing or insecure', ExitCode::ERROR);
                }
                clearstatcache(true, $sourcePath);
                $plaintextSize = @filesize($sourcePath);
                if (!is_int($plaintextSize) || $plaintextSize < 0 || $plaintextSize !== $sourceSpec['expected_size']) {
                    throw new AgentError('sealing_failed', 'plaintext artifact size does not match the capture state', ExitCode::ERROR);
                }
                $artifactName = $sourceSpec['name'];
                $aad = ArtifactAad::build(
                    $jobId,
                    $artifactName,
                    $crypto->encryptionKeyId,
                    $sourceSpec['plaintext_format'],
                    $plaintextSize,
                );
                $contentKey = random_bytes(SecretStream::KEY_BYTES);
                $destination = $tempDir . '/' . $artifactName;
                $encrypted = SecretStream::encryptFile($sourcePath, $destination, $contentKey, $aad);
                if ($encrypted['plaintext_size'] !== $plaintextSize
                    || $encrypted['ciphertext_size'] !== SecretStream::ciphertextSize($plaintextSize)) {
                    throw new AgentError('sealing_failed', 'encrypted artifact failed post-encryption verification', ExitCode::ERROR);
                }
                $sealedKey = KeyEnvelope::sealBase64($contentKey, $encryptionPublicKey);
                unset($contentKey);
                try {
                    Platform::assertSecretFile($destination, 'sealing_failed');
                } catch (AgentError $error) {
                    throw new AgentError('sealing_failed', 'encrypted artifact permissions are insecure', ExitCode::ERROR);
                }
                $artifacts[] = [
                    'name' => $artifactName,
                    'kind' => $sourceSpec['kind'],
                    'plaintext_format' => $sourceSpec['plaintext_format'],
                    'ciphertext_size_bytes' => $encrypted['ciphertext_size'],
                    'ciphertext_sha256' => $encrypted['ciphertext_sha256'],
                    'plaintext_size_bytes' => $encrypted['plaintext_size'],
                    'encryption' => [
                        'format' => SecretStream::SUITE,
                        'encryption_key_id' => $crypto->encryptionKeyId,
                        'chunk_size_bytes' => SecretStream::CHUNK_SIZE_BYTES,
                        'header_bytes' => SecretStream::HEADER_BYTES,
                        'aad_format' => ArtifactAad::FORMAT,
                        'aad_sha256' => hash('sha256', $aad),
                        'key_envelope' => [
                            'format' => KeyEnvelope::SUITE,
                            'recipient_key_id' => $crypto->encryptionKeyId,
                            'sealed_key_base64' => $sealedKey,
                        ],
                    ],
                ];
            }
            $warnings = [];
            if (is_array($state['files'] ?? null) && ($state['files']['consistent'] ?? null) === false) {
                $warnings[] = 'files_capture_not_consistent';
            }
            if ($this->config->runtimeProfile === 'pilot' && ($type === 'DATABASE' || $type === 'FULL')) {
                $warnings[] = 'database_capture_scope_tables_views_only';
            }
            $manifest = ManifestBuilder::build($this->config, $state, $sequence, $artifacts, $warnings, $now);
            $manifestBytes = CanonicalJson::encodeDataDocument($manifest, 24);
            if (strlen($manifestBytes) > ManifestValidator::MAX_MANIFEST_BYTES) {
                throw new AgentError('sealing_failed', 'manifest exceeds the 64 KiB protocol limit', ExitCode::ERROR);
            }
            $signature = Signer::sign($manifestBytes, $signingSecretKey);
            unset($signingSecretKey);
            FileUtil::atomicWrite($tempDir . '/manifest.json', $manifestBytes, 0600, true);
            FileUtil::atomicWrite($tempDir . '/manifest.sig', $signature, 0600, true);
            try {
                Platform::assertSecretFile($tempDir . '/manifest.json', 'sealing_failed');
                Platform::assertSecretFile($tempDir . '/manifest.sig', 'sealing_failed');
            } catch (AgentError $error) {
                throw new AgentError('sealing_failed', 'manifest file permissions are insecure', ExitCode::ERROR);
            }
            $verified = (new PackageVerifier())->verify($this->config, $tempDir, $jobId, $type, $sequence, $now);
            if (($verified['manifest_sha256'] ?? null) !== hash('sha256', $manifestBytes)
                || ($verified['signature_sha256'] ?? null) !== hash('sha256', $signature)) {
                throw new AgentError('sealing_failed', 'sealed package verification summary is inconsistent', ExitCode::ERROR);
            }
            if (file_exists($sealedPath) || is_link($sealedPath)) {
                throw new AgentError('sealed_package_exists', 'sealed package already exists for this job', ExitCode::CONFLICT);
            }
            if (!@rename($tempDir, $sealedPath)) {
                if (file_exists($sealedPath) || is_link($sealedPath)) {
                    throw new AgentError('sealed_package_exists', 'sealed package already exists for this job', ExitCode::CONFLICT);
                }
                throw new AgentError('sealing_failed', 'unable to promote the sealed package atomically', ExitCode::ERROR);
            }
            $created = false;
            @chmod($sealedPath, 0700);
            FileUtil::assertPrivateDirectory($sealedPath);
            $sealedAt = gmdate('Y-m-d\TH:i:s\Z', $now ?? time());
            return [
                'package_dir' => 'sealed',
                'backup_id' => $jobId,
                'sequence_number' => $sequence,
                'signing_key_id' => $verified['signing_key_id'],
                'encryption_key_id' => $verified['encryption_key_id'],
                'manifest_file' => 'manifest.json',
                'manifest_size' => strlen($manifestBytes),
                'manifest_sha256' => hash('sha256', $manifestBytes),
                'signature_file' => 'manifest.sig',
                'signature_size' => strlen($signature),
                'signature_sha256' => hash('sha256', $signature),
                'artifacts' => $verified['artifacts'],
                'encrypted' => true,
                'signed' => true,
                'publishable' => false,
                'sealed_at' => $sealedAt,
            ];
        } catch (\Throwable $error) {
            if ($created && is_dir($tempDir) && !is_link($tempDir)) {
                try {
                    FileUtil::removeOwnedTree($tempDir, $stagingDir);
                } catch (\Throwable) {
                }
            }
            throw $error;
        }
    }

    /**
     * @param array<string, mixed> $state
     * @return list<array{name: string, kind: string, plaintext_format: string, source: string, expected_size: int}>
     */
    private function sourcesForType(string $type, array $state): array
    {
        $sources = [];
        if ($type === 'FILES' || $type === 'FULL') {
            $expected = $state['files']['files_zip_size'] ?? null;
            if (!is_int($expected) || $expected < 0) {
                throw new AgentError('sealing_failed', 'capture state has no valid files artifact size', ExitCode::ERROR);
            }
            $sources[] = [
                'name' => 'files.zip.enc',
                'kind' => 'FILES',
                'plaintext_format' => 'zip',
                'source' => 'files.zip',
                'expected_size' => $expected,
            ];
        }
        if ($type === 'DATABASE' || $type === 'FULL') {
            $expected = $state['database']['sql_size'] ?? null;
            if (!is_int($expected) || $expected < 0) {
                throw new AgentError('sealing_failed', 'capture state has no valid database artifact size', ExitCode::ERROR);
            }
            $sources[] = [
                'name' => 'database.sql.enc',
                'kind' => 'DATABASE',
                'plaintext_format' => 'mariadb-dump-sql',
                'source' => 'database.sql',
                'expected_size' => $expected,
            ];
        }
        return $sources;
    }
}
