<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Manifest;

use BackupSentinel\Agent\Config\AgentConfig;
use BackupSentinel\Agent\Crypto\ArtifactAad;
use BackupSentinel\Agent\Crypto\KeyEnvelope;
use BackupSentinel\Agent\Crypto\SecretStream;
use BackupSentinel\Agent\Crypto\Signer;
use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\Clock;
use BackupSentinel\Agent\Support\ExitCode;

final class ManifestBuilder
{
    /**
     * @param array<string, mixed> $state
     * @param list<array<string, mixed>> $artifacts
     * @param list<string> $warnings
     * @return array<string, mixed>
     */
    public static function build(
        AgentConfig $config,
        array $state,
        int $sequence,
        array $artifacts,
        array $warnings = [],
        ?int $now = null,
    ): array {
        if ($config->crypto === null) {
            throw new AgentError('crypto_not_configured', 'crypto configuration is required to build a manifest', ExitCode::CONFIG);
        }
        if ($sequence < 1 || $sequence > 9007199254740991) {
            throw new AgentError('usage_invalid', 'sequence number is outside the allowed range', ExitCode::USAGE);
        }
        $jobId = $state['job_id'] ?? null;
        $type = $state['type'] ?? null;
        $createdAt = $state['created_at'] ?? null;
        if (!is_string($jobId) || !is_string($type) || !in_array($type, ['FILES', 'DATABASE', 'FULL'], true)
            || !is_string($createdAt) || !Clock::isUtcTimestamp($createdAt)) {
            throw new AgentError('manifest_invalid', 'job state cannot produce a manifest', ExitCode::ERROR);
        }
        $nowTs = $now ?? time();
        $completedAt = gmdate('Y-m-d\TH:i:s\Z', $nowTs);
        if (strtotime($completedAt) < strtotime($createdAt)) {
            throw new AgentError('manifest_invalid', 'capture timestamp is later than the sealing clock', ExitCode::ERROR);
        }
        foreach ($warnings as $warning) {
            if (!is_string($warning) || $warning === '' || strlen($warning) > 512
                || preg_match('/[\x00-\x1F\x7F]/', $warning) === 1) {
                throw new AgentError('manifest_invalid', 'warning entry is invalid', ExitCode::ERROR);
            }
        }
        $hasDatabase = $type === 'DATABASE' || $type === 'FULL';
        return [
            'schema_version' => ManifestValidator::SCHEMA_VERSION,
            'manifest_format' => ManifestValidator::FORMAT,
            'agent_version' => $config->agentVersion,
            'backup_id' => $jobId,
            'site_id' => $config->siteId,
            'source_id' => $config->sourceId,
            'agent_id' => $config->agentId,
            'sequence_number' => $sequence,
            'created_at_utc' => $createdAt,
            'completed_at_utc' => $completedAt,
            'backup_type' => $type,
            'status' => 'complete',
            'artifacts' => $artifacts,
            'encryption' => [
                'artifact_suite' => SecretStream::SUITE,
                'encryption_key_id' => $config->crypto->encryptionKeyId,
                'key_envelope_suite' => KeyEnvelope::SUITE,
            ],
            'signature' => [
                'algorithm' => Signer::ALGORITHM,
                'key_id' => $config->crypto->signingKeyId,
                'signed_object' => 'manifest.json',
                'signature_domain' => Signer::DOMAIN,
            ],
            'restore' => [
                'scope' => 'site',
                'requires_isolated_target' => true,
                'files_consistency' => 'live-filesystem-best-effort',
                'database_consistency' => 'single-transaction-innodb-when-supported',
            ],
            'warnings' => array_values($warnings),
            'errors' => [],
            'tools' => [
                'php' => PHP_VERSION,
                'ziparchive' => extension_loaded('zip') ? 'available' : 'unavailable',
                'mariadb_dump' => $hasDatabase ? 'configured' : 'not_used',
            ],
        ];
    }
}
