<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Metadata;

use BackupSentinel\Agent\Config\AgentConfig;
use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\CanonicalJson;
use BackupSentinel\Agent\Support\Clock;
use BackupSentinel\Agent\Support\ExitCode;
use BackupSentinel\Agent\Support\FileUtil;
use BackupSentinel\Agent\Support\PathGuard;

final class PrivateMetadata
{
    public const PROFILE = 'backup-sentinel-private-capture-metadata/1';
    public const FILE_NAME = 'private-metadata.json';

    /**
     * @param array<string, mixed> $state
     * @param array<string, mixed>|null $files
     * @param array<string, mixed>|null $database
     * @return array<string, mixed>
     */
    public static function write(
        AgentConfig $config,
        string $stagingDir,
        string $jobId,
        string $type,
        array $state,
        ?array $files,
        ?array $database,
    ): array {
        if ($files === null && $database === null) {
            throw new AgentError('metadata_invalid', 'private capture has no payload', ExitCode::ERROR);
        }
        $stagingDir = FileUtil::assertPrivateDirectory($stagingDir);
        $metadata = [
            'schema_version' => 1,
            'metadata_profile' => self::PROFILE,
            'job_id' => $jobId,
            'job_type' => $type,
            'capture_state' => 'capture_complete_private',
            'visibility' => 'private_only',
            'publishable' => false,
            'encrypted' => false,
            'signed' => false,
            'runtime_profile' => $config->runtimeProfile,
            'site_id' => $config->siteId,
            'source_id' => $config->sourceId,
            'agent_id' => $config->agentId,
            'created_at' => (string) $state['created_at'],
            'completed_at' => Clock::nowUtc(),
            'files' => $files,
            'database' => $database,
        ];
        $bytes = CanonicalJson::encodeDataDocument($metadata, 24);
        if (strlen($bytes) > $config->limits['max_manifest_bytes']) {
            throw new AgentError('manifest_size_limit_exceeded', 'private metadata exceeds max_manifest_bytes', ExitCode::ERROR);
        }
        $path = $stagingDir . '/' . self::FILE_NAME;
        FileUtil::atomicWrite($path, $bytes, 0600, true);
        if (FileUtil::hashFile($path) !== hash('sha256', $bytes)) {
            throw new AgentError('metadata_write_failed', 'private metadata failed write verification', ExitCode::ERROR);
        }
        return [
            'metadata_profile' => self::PROFILE,
            'metadata_file' => self::FILE_NAME,
            'metadata_size' => strlen($bytes),
            'metadata_sha256' => hash('sha256', $bytes),
            'publishable' => false,
            'encrypted' => false,
            'signed' => false,
        ];
    }

    /** @return array<string, mixed> */
    public static function read(AgentConfig $config, string $stagingDir): array
    {
        $path = $stagingDir . '/' . self::FILE_NAME;
        $path = PathGuard::assertExistingFile($path, 'metadata_invalid');
        $raw = FileUtil::readLimited($path, $config->limits['max_manifest_bytes'], 'metadata_invalid');
        $data = CanonicalJson::decodeDataExact($raw, $config->limits['max_manifest_bytes'], 24);
        if (!is_array($data)) {
            throw new AgentError('metadata_invalid', 'private metadata must be an object', ExitCode::ERROR);
        }
        $expected = [
            'schema_version', 'metadata_profile', 'job_id', 'job_type', 'capture_state',
            'visibility', 'publishable', 'encrypted', 'signed', 'runtime_profile',
            'site_id', 'source_id', 'agent_id', 'created_at', 'completed_at', 'files', 'database',
        ];
        self::assertExactKeys($data, $expected);
        if ($data['schema_version'] !== 1 || $data['metadata_profile'] !== self::PROFILE
            || $data['capture_state'] !== 'capture_complete_private'
            || $data['visibility'] !== 'private_only'
            || $data['publishable'] !== false || $data['encrypted'] !== false || $data['signed'] !== false) {
            throw new AgentError('metadata_invalid', 'private metadata safety fields are invalid', ExitCode::ERROR);
        }
        if ($data['runtime_profile'] !== $config->runtimeProfile
            || $data['site_id'] !== $config->siteId
            || $data['source_id'] !== $config->sourceId
            || $data['agent_id'] !== $config->agentId) {
            throw new AgentError('metadata_invalid', 'private metadata does not match configuration', ExitCode::ERROR);
        }
        if ($data['files'] === null && $data['database'] === null) {
            throw new AgentError('metadata_invalid', 'private metadata has no payload', ExitCode::ERROR);
        }
        return $data;
    }

    /** @param array<string, mixed> $data */
    private static function assertExactKeys(array $data, array $expected): void
    {
        $actual = array_keys($data);
        sort($actual, SORT_STRING);
        sort($expected, SORT_STRING);
        if ($actual !== $expected) {
            throw new AgentError('metadata_invalid', 'private metadata fields are invalid', ExitCode::ERROR);
        }
    }
}
