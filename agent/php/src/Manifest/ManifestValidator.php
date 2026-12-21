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

final class ManifestValidator
{
    public const SCHEMA_VERSION = 1;
    public const FORMAT = 'backup-sentinel-neubox-manifest/1';
    public const MAX_MANIFEST_BYTES = 65536;
    public const MAX_ARTIFACTS = 4;
    public const MAX_WARNINGS = 64;

    public const ARTIFACT_SPECS = [
        'files.zip.enc' => ['kind' => 'FILES', 'plaintext_format' => 'zip', 'source' => 'files.zip'],
        'database.sql.enc' => ['kind' => 'DATABASE', 'plaintext_format' => 'mariadb-dump-sql', 'source' => 'database.sql'],
    ];

    /** @return array<string, mixed> */
    public static function validate(
        array $manifest,
        AgentConfig $config,
        string $expectedJobId,
        string $expectedType,
        ?int $expectedSequence = null,
        ?int $now = null,
    ): array {
        if ($config->crypto === null) {
            throw new AgentError('crypto_not_configured', 'crypto configuration is required to verify a manifest', ExitCode::CONFIG);
        }
        self::exactKeys($manifest, [
            'schema_version', 'manifest_format', 'agent_version', 'backup_id', 'site_id',
            'source_id', 'agent_id', 'sequence_number', 'created_at_utc', 'completed_at_utc',
            'backup_type', 'status', 'artifacts', 'encryption', 'signature', 'restore',
            'warnings', 'errors', 'tools',
        ]);
        if ($manifest['schema_version'] !== self::SCHEMA_VERSION || $manifest['manifest_format'] !== self::FORMAT) {
            self::invalid('manifest version or format is invalid');
        }
        if (!is_string($manifest['agent_version'])
            || preg_match('/^[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?$/', $manifest['agent_version']) !== 1) {
            self::invalid('agent_version is invalid');
        }
        $backupId = $manifest['backup_id'];
        if (!is_string($backupId)
            || preg_match('/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/', $backupId) !== 1
            || $backupId !== $expectedJobId) {
            self::invalid('backup_id does not match the expected job');
        }
        foreach (['site_id', 'source_id', 'agent_id'] as $field) {
            if (!is_string($manifest[$field]) || preg_match('/^[A-Za-z0-9_][A-Za-z0-9_-]{0,62}$/', $manifest[$field]) !== 1) {
                self::invalid($field . ' is invalid');
            }
        }
        if ($manifest['site_id'] !== $config->siteId || $manifest['source_id'] !== $config->sourceId
            || $manifest['agent_id'] !== $config->agentId) {
            self::invalid('manifest identity does not match the configured agent');
        }
        $sequence = $manifest['sequence_number'];
        if (!is_int($sequence) || $sequence < 1 || $sequence > 9007199254740991) {
            self::invalid('sequence_number is invalid');
        }
        if ($expectedSequence !== null && $sequence !== $expectedSequence) {
            self::invalid('sequence_number does not match the expected value');
        }
        $created = $manifest['created_at_utc'];
        $completed = $manifest['completed_at_utc'];
        if (!is_string($created) || !Clock::isUtcTimestamp($created)
            || !is_string($completed) || !Clock::isUtcTimestamp($completed)) {
            self::invalid('manifest timestamps are invalid');
        }
        $createdTs = strtotime($created);
        $completedTs = strtotime($completed);
        $nowTs = $now ?? time();
        if ($createdTs === false || $completedTs === false || $completedTs < $createdTs) {
            self::invalid('completed_at_utc must not precede created_at_utc');
        }
        if ($createdTs > $nowTs + 120 || $completedTs > $nowTs + 120) {
            self::invalid('manifest timestamp is too far in the future');
        }
        $type = $manifest['backup_type'];
        if (!in_array($type, ['FILES', 'DATABASE', 'FULL'], true) || $type !== $expectedType) {
            self::invalid('backup_type does not match the expected job type');
        }
        if ($manifest['status'] !== 'complete') {
            self::invalid('manifest status must be complete');
        }

        $encryptionKeyId = $config->crypto->encryptionKeyId;
        $signingKeyId = $config->crypto->signingKeyId;
        $encryption = $manifest['encryption'];
        if (!is_array($encryption)) {
            self::invalid('encryption must be an object');
        }
        self::exactKeys($encryption, ['artifact_suite', 'encryption_key_id', 'key_envelope_suite']);
        if ($encryption['artifact_suite'] !== SecretStream::SUITE
            || $encryption['encryption_key_id'] !== $encryptionKeyId
            || $encryption['key_envelope_suite'] !== KeyEnvelope::SUITE) {
            self::invalid('encryption suite parameters do not match the protocol and configuration');
        }

        $artifacts = $manifest['artifacts'];
        if (!is_array($artifacts) || !array_is_list($artifacts) || count($artifacts) < 1 || count($artifacts) > self::MAX_ARTIFACTS) {
            self::invalid('artifacts must be a non-empty bounded list');
        }
        $requiredNames = match ($type) {
            'FILES' => ['files.zip.enc'],
            'DATABASE' => ['database.sql.enc'],
            default => ['files.zip.enc', 'database.sql.enc'],
        };
        $seenNames = [];
        foreach ($artifacts as $artifact) {
            if (!is_array($artifact)) {
                self::invalid('artifact entry must be an object');
            }
            self::exactKeys($artifact, [
                'name', 'kind', 'plaintext_format', 'ciphertext_size_bytes', 'ciphertext_sha256',
                'plaintext_size_bytes', 'encryption',
            ]);
            $name = $artifact['name'];
            if (!is_string($name) || !isset(self::ARTIFACT_SPECS[$name]) || isset($seenNames[$name])) {
                self::invalid('artifact name is not allowed or is duplicated');
            }
            $seenNames[$name] = true;
            $spec = self::ARTIFACT_SPECS[$name];
            if ($artifact['kind'] !== $spec['kind'] || $artifact['plaintext_format'] !== $spec['plaintext_format']) {
                self::invalid('artifact kind or plaintext_format is invalid');
            }
            $plaintextSize = $artifact['plaintext_size_bytes'];
            $ciphertextSize = $artifact['ciphertext_size_bytes'];
            if (!is_int($plaintextSize) || $plaintextSize < 0 || $plaintextSize > SecretStream::MAX_PLAINTEXT_BYTES
                || !is_int($ciphertextSize) || $ciphertextSize < 1
                || $ciphertextSize !== SecretStream::ciphertextSize($plaintextSize)) {
                self::invalid('artifact sizes do not match the protocol formula');
            }
            if (!is_string($artifact['ciphertext_sha256'])
                || preg_match('/^[0-9a-f]{64}$/', $artifact['ciphertext_sha256']) !== 1) {
                self::invalid('artifact ciphertext hash is invalid');
            }
            $artifactEncryption = $artifact['encryption'];
            if (!is_array($artifactEncryption)) {
                self::invalid('artifact encryption must be an object');
            }
            self::exactKeys($artifactEncryption, [
                'format', 'encryption_key_id', 'chunk_size_bytes', 'header_bytes',
                'aad_format', 'aad_sha256', 'key_envelope',
            ]);
            if ($artifactEncryption['format'] !== SecretStream::SUITE
                || $artifactEncryption['encryption_key_id'] !== $encryptionKeyId
                || $artifactEncryption['chunk_size_bytes'] !== SecretStream::CHUNK_SIZE_BYTES
                || $artifactEncryption['header_bytes'] !== SecretStream::HEADER_BYTES
                || $artifactEncryption['aad_format'] !== ArtifactAad::FORMAT) {
                self::invalid('artifact encryption parameters are invalid');
            }
            $expectedAadHash = ArtifactAad::hash(
                $backupId,
                $name,
                $encryptionKeyId,
                (string) $spec['plaintext_format'],
                $plaintextSize,
            );
            if (!is_string($artifactEncryption['aad_sha256'])
                || preg_match('/^[0-9a-f]{64}$/', $artifactEncryption['aad_sha256']) !== 1
                || !hash_equals($expectedAadHash, $artifactEncryption['aad_sha256'])) {
                self::invalid('artifact AAD hash does not match the manifest fields');
            }
            $envelope = $artifactEncryption['key_envelope'];
            if (!is_array($envelope)) {
                self::invalid('key_envelope must be an object');
            }
            self::exactKeys($envelope, ['format', 'recipient_key_id', 'sealed_key_base64']);
            if ($envelope['format'] !== KeyEnvelope::SUITE
                || $envelope['recipient_key_id'] !== $encryptionKeyId
                || !is_string($envelope['sealed_key_base64'])) {
                self::invalid('key envelope parameters are invalid');
            }
            KeyEnvelope::decodeBase64($envelope['sealed_key_base64']);
        }
        $requiredSorted = $requiredNames;
        $seenSorted = array_keys($seenNames);
        sort($requiredSorted, SORT_STRING);
        sort($seenSorted, SORT_STRING);
        if ($requiredSorted !== $seenSorted) {
            self::invalid('manifest artifacts do not match the backup type');
        }

        $signature = $manifest['signature'];
        if (!is_array($signature)) {
            self::invalid('signature must be an object');
        }
        self::exactKeys($signature, ['algorithm', 'key_id', 'signed_object', 'signature_domain']);
        if ($signature['algorithm'] !== Signer::ALGORITHM
            || $signature['key_id'] !== $signingKeyId
            || $signature['signed_object'] !== 'manifest.json'
            || $signature['signature_domain'] !== Signer::DOMAIN) {
            self::invalid('signature metadata does not match the protocol and configuration');
        }

        $restore = $manifest['restore'];
        if (!is_array($restore)) {
            self::invalid('restore must be an object');
        }
        self::exactKeys($restore, ['scope', 'requires_isolated_target', 'files_consistency', 'database_consistency']);
        if ($restore['scope'] !== 'site'
            || $restore['requires_isolated_target'] !== true
            || $restore['files_consistency'] !== 'live-filesystem-best-effort'
            || $restore['database_consistency'] !== 'single-transaction-innodb-when-supported') {
            self::invalid('restore metadata is invalid');
        }

        $warnings = $manifest['warnings'];
        if (!is_array($warnings) || !array_is_list($warnings) || count($warnings) > self::MAX_WARNINGS) {
            self::invalid('warnings must be a bounded list');
        }
        foreach ($warnings as $warning) {
            if (!is_string($warning) || $warning === '' || strlen($warning) > 512
                || preg_match('/[\x00-\x1F\x7F]/', $warning) === 1) {
                self::invalid('warning entry is invalid');
            }
        }
        if (!is_array($manifest['errors']) || !array_is_list($manifest['errors']) || $manifest['errors'] !== []) {
            self::invalid('errors must be empty for a complete manifest');
        }

        $tools = $manifest['tools'];
        if (!is_array($tools)) {
            self::invalid('tools must be an object');
        }
        self::exactKeys($tools, ['php', 'ziparchive', 'mariadb_dump']);
        if (!is_string($tools['php']) || preg_match('/^[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?$/', $tools['php']) !== 1
            || !in_array($tools['ziparchive'], ['available', 'unavailable', 'not_used'], true)
            || !in_array($tools['mariadb_dump'], ['configured', 'not_used', 'unavailable'], true)) {
            self::invalid('tools metadata is invalid');
        }
        return $manifest;
    }

    /** @param array<string, mixed> $data */
    private static function exactKeys(array $data, array $expected): void
    {
        $actual = array_keys($data);
        sort($actual, SORT_STRING);
        sort($expected, SORT_STRING);
        if ($actual !== $expected) {
            self::invalid('manifest object has unexpected or missing fields');
        }
    }

    private static function invalid(string $message): never
    {
        throw new AgentError('manifest_invalid', $message, ExitCode::ERROR);
    }
}
