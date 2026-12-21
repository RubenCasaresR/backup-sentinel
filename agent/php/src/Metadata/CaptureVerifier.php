<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Metadata;

use BackupSentinel\Agent\Config\AgentConfig;
use BackupSentinel\Agent\Crypto\PackageVerifier;
use BackupSentinel\Agent\Database\DumpResult;
use BackupSentinel\Agent\Database\InventoryCoverage;
use BackupSentinel\Agent\State\JobStore;
use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\CanonicalJson;
use BackupSentinel\Agent\Support\ExitCode;
use BackupSentinel\Agent\Support\FileUtil;
use BackupSentinel\Agent\Support\PathGuard;

final class CaptureVerifier
{
    public function __construct(
        private readonly AgentConfig $config,
        private readonly PrivateMetadata $metadata = new PrivateMetadata(),
    ) {
    }

    /** @return array<string, mixed> */
    public function verify(string $stagingDir, string $jobId, string $type, ?array $state = null): array
    {
        $stagingDir = FileUtil::assertPrivateDirectory($stagingDir);
        $metadata = PrivateMetadata::read($this->config, $stagingDir);
        if ($metadata['job_id'] !== $jobId || $metadata['job_type'] !== $type) {
            throw new AgentError('metadata_invalid', 'private metadata does not match the job', ExitCode::ERROR);
        }
        $captureState = 'capture_complete_private';
        $sealed = false;
        if ($state !== null) {
            $current = $state['state'] ?? null;
            if (!in_array($current, [
                JobStore::STATE_COMPLETE_PRIVATE,
                JobStore::STATE_SEALED_PRIVATE,
                JobStore::STATE_PUBLISHED,
            ], true)) {
                throw new AgentError('state_conflict', 'job is not in a verifiable private capture state', ExitCode::CONFLICT);
            }
            $captureState = (string) $current;
            $sealed = in_array($current, [JobStore::STATE_SEALED_PRIVATE, JobStore::STATE_PUBLISHED], true);
            $metadataPath = $stagingDir . '/' . PrivateMetadata::FILE_NAME;
            $stateMeta = $state['metadata'] ?? null;
            if (!is_array($stateMeta)
                || ($stateMeta['metadata_profile'] ?? null) !== PrivateMetadata::PROFILE
                || ($stateMeta['metadata_file'] ?? null) !== PrivateMetadata::FILE_NAME
                || ($stateMeta['metadata_size'] ?? null) !== (int) filesize($metadataPath)
                || ($stateMeta['metadata_sha256'] ?? null) !== FileUtil::hashFile($metadataPath, 'metadata_invalid')) {
                throw new AgentError('metadata_invalid', 'private metadata does not match the persisted job summary', ExitCode::ERROR);
            }
            if (($state['files'] ?? null) !== $metadata['files']
                || ($state['database'] ?? null) !== $metadata['database']) {
                throw new AgentError('metadata_invalid', 'private metadata payload does not match job state', ExitCode::ERROR);
            }
        }
        $summary = [
            'verified' => true,
            'job_id' => $jobId,
            'job_type' => $type,
            'capture_state' => $captureState,
            'publishable' => false,
            'encrypted' => $sealed,
            'signed' => $sealed,
            'files' => null,
            'database' => null,
            'sealed' => null,
        ];
        if ($metadata['files'] !== null) {
            $summary['files'] = $this->verifyFiles($stagingDir, $metadata['files'], $jobId);
        }
        if ($metadata['database'] !== null) {
            $summary['database'] = $this->verifyDatabase($stagingDir, $metadata['database'], $state);
        }
        if ($sealed && $state !== null) {
            $summary['sealed'] = $this->verifySealedPackage($this->config, $stagingDir, $jobId, $type, $state);
        }
        return $summary;
    }

    /**
     * @param array<string, mixed> $state
     * @return array<string, mixed>
     */
    private function verifySealedPackage(
        AgentConfig $config,
        string $stagingDir,
        string $jobId,
        string $type,
        array $state,
    ): array {
        $persisted = $state['sealed'] ?? null;
        if (!is_array($persisted) || ($persisted['package_dir'] ?? null) !== 'sealed'
            || !is_int($persisted['sequence_number'] ?? null)
            || ($persisted['publishable'] ?? null) !== false
            || ($persisted['encrypted'] ?? null) !== true
            || ($persisted['signed'] ?? null) !== true) {
            throw new AgentError('package_verification_failed', 'persisted sealed summary is invalid', ExitCode::ERROR);
        }
        $packageDir = $stagingDir . '/sealed';
        $package = (new PackageVerifier())->verify(
            $config,
            $packageDir,
            $jobId,
            $type,
            $persisted['sequence_number'],
        );
        foreach ([
            'backup_id', 'sequence_number', 'signing_key_id', 'encryption_key_id',
            'manifest_size', 'manifest_sha256', 'signature_size', 'signature_sha256',
            'artifacts', 'encrypted', 'signed', 'publishable',
        ] as $field) {
            if (!array_key_exists($field, $persisted) || !array_key_exists($field, $package)
                || CanonicalJson::encodeData($persisted[$field]) !== CanonicalJson::encodeData($package[$field])) {
                throw new AgentError('package_verification_failed', 'persisted sealed summary does not match the sealed package', ExitCode::ERROR);
            }
        }
        return $package;
    }

    /**
     * @param array<string, mixed> $files
     * @return array<string, mixed>
     */
    private function verifyFiles(string $stagingDir, array $files, string $jobId): array
    {
        $expectedKeys = [
            'files_zip', 'files_zip_size', 'files_zip_sha256', 'files_index',
            'files_index_size', 'files_index_sha256', 'files_count', 'files_bytes', 'consistent',
        ];
        $this->assertKeys($files, $expectedKeys);
        if ($files['files_zip'] !== 'files.zip' || $files['files_index'] !== 'files-index.json') {
            throw new AgentError('file_verification_failed', 'files metadata names are invalid', ExitCode::ERROR);
        }
        $zipPath = $stagingDir . '/files.zip';
        $indexPath = $stagingDir . '/files-index.json';
        $zipPath = PathGuard::assertExistingFile($zipPath, 'file_verification_failed');
        $indexPath = PathGuard::assertExistingFile($indexPath, 'file_verification_failed');
        if ((int) filesize($zipPath) !== $files['files_zip_size'] || FileUtil::hashFile($zipPath) !== $files['files_zip_sha256']) {
            throw new AgentError('file_verification_failed', 'files zip size or hash mismatch', ExitCode::ERROR);
        }
        $indexRaw = FileUtil::readLimited($indexPath, $this->config->limits['max_manifest_bytes'], 'file_verification_failed');
        if (strlen($indexRaw) !== $files['files_index_size'] || hash('sha256', $indexRaw) !== $files['files_index_sha256']) {
            throw new AgentError('file_verification_failed', 'files index size or hash mismatch', ExitCode::ERROR);
        }
        $index = CanonicalJson::decodeDataExact($indexRaw, $this->config->limits['max_manifest_bytes'], 24);
        if (!is_array($index)) {
            throw new AgentError('file_verification_failed', 'files index is not an object', ExitCode::ERROR);
        }
        $this->assertKeys($index, [
            'schema_version', 'index_profile', 'job_id', 'source_id', 'captured_at',
            'consistent', 'warnings', 'files', 'totals',
        ]);
        if ($index['schema_version'] !== 1 || $index['index_profile'] !== 'backup-sentinel-private-files-index/1'
            || $index['job_id'] !== $jobId || $index['source_id'] !== $this->config->sourceId
            || !is_array($index['files']) || !is_array($index['totals'])) {
            throw new AgentError('file_verification_failed', 'files index header is invalid', ExitCode::ERROR);
        }
        if (count($index['files']) !== $files['files_count'] || ($index['totals']['files'] ?? null) !== $files['files_count']
            || ($index['totals']['bytes'] ?? null) !== $files['files_bytes']
            || ($index['consistent'] ?? null) !== $files['consistent']) {
            throw new AgentError('file_verification_failed', 'files index totals do not match metadata', ExitCode::ERROR);
        }
        if (!extension_loaded('zip')) {
            throw new AgentError('zip_unavailable', 'ZipArchive extension is required for verification', ExitCode::ERROR);
        }
        $zip = new \ZipArchive();
        $opened = $zip->open($zipPath, \ZipArchive::CHECKCONS);
        if ($opened !== true) {
            throw new AgentError('file_verification_failed', 'files zip failed structural validation', ExitCode::ERROR);
        }
        try {
            if ($zip->numFiles !== count($index['files'])) {
                throw new AgentError('file_verification_failed', 'files zip member count mismatch', ExitCode::ERROR);
            }
            $expected = [];
            $total = 0;
            foreach ($index['files'] as $entry) {
                if (!is_array($entry)) {
                    throw new AgentError('file_verification_failed', 'files index entry is invalid', ExitCode::ERROR);
                }
                $this->assertKeys($entry, ['path', 'size', 'sha256', 'mtime']);
                $name = PathGuard::relativeSafePath((string) $entry['path'], false, 'file_verification_failed');
                if (!is_int($entry['size']) || !is_string($entry['sha256']) || preg_match('/^[0-9a-f]{64}$/', $entry['sha256']) !== 1) {
                    throw new AgentError('file_verification_failed', 'files index entry values are invalid', ExitCode::ERROR);
                }
                if (isset($expected[$name])) {
                    throw new AgentError('file_verification_failed', 'duplicate member in files index', ExitCode::ERROR);
                }
                $expected[$name] = $entry;
                $total += $entry['size'];
            }
            if ($total !== $files['files_bytes']) {
                throw new AgentError('file_verification_failed', 'files index byte total mismatch', ExitCode::ERROR);
            }
            $observed = [];
            for ($i = 0; $i < $zip->numFiles; $i++) {
                $stat = $zip->statIndex($i);
                if (!is_array($stat) || !isset($stat['name'], $stat['size'])) {
                    throw new AgentError('file_verification_failed', 'zip member metadata unavailable', ExitCode::ERROR);
                }
                $name = (string) $stat['name'];
                if (!isset($expected[$name]) || isset($observed[$name])) {
                    throw new AgentError('file_verification_failed', 'zip contains an unexpected or duplicate member', ExitCode::ERROR);
                }
                $entry = $expected[$name];
                if ((int) $stat['size'] !== $entry['size']) {
                    throw new AgentError('file_verification_failed', 'zip member size mismatch', ExitCode::ERROR);
                }
                $stream = $zip->getStream($name);
                if (!is_resource($stream)) {
                    throw new AgentError('file_verification_failed', 'unable to read zip member', ExitCode::ERROR);
                }
                $context = hash_init('sha256');
                $read = 0;
                while (!feof($stream)) {
                    $chunk = fread($stream, 65536);
                    if ($chunk === false) {
                        fclose($stream);
                        throw new AgentError('file_verification_failed', 'unable to read zip member stream', ExitCode::ERROR);
                    }
                    $read += strlen($chunk);
                    hash_update($context, $chunk);
                }
                fclose($stream);
                if ($read !== $entry['size'] || hash_final($context) !== $entry['sha256']) {
                    throw new AgentError('file_verification_failed', 'zip member content hash mismatch', ExitCode::ERROR);
                }
                $observed[$name] = true;
            }
            if (count($observed) !== count($expected)) {
                throw new AgentError('file_verification_failed', 'files zip is missing members', ExitCode::ERROR);
            }
        } finally {
            $zip->close();
        }
        return [
            'files_count' => $files['files_count'],
            'files_bytes' => $files['files_bytes'],
            'consistent' => $files['consistent'],
        ];
    }

    /**
     * @param array<string, mixed> $database
     * @param array<string, mixed>|null $state
     * @return array<string, mixed>
     */
    private function verifyDatabase(string $stagingDir, array $database, ?array $state): array
    {
        $this->assertKeys($database, [
            'sql_file', 'sql_size', 'sql_sha256', 'database_name', 'options_profile',
            'marker_valid', 'coverage', 'captured_at',
        ]);
        if ($database['sql_file'] !== 'database.sql' || $database['database_name'] !== $this->config->database->name
            || $database['options_profile'] !== $this->config->database->optionsProfile
            || $database['marker_valid'] !== true) {
            throw new AgentError('database_verification_failed', 'database metadata is invalid', ExitCode::ERROR);
        }
        $sqlPath = $stagingDir . '/database.sql';
        $sqlPath = PathGuard::assertExistingFile($sqlPath, 'database_verification_failed');
        if ((int) filesize($sqlPath) !== $database['sql_size'] || FileUtil::hashFile($sqlPath) !== $database['sql_sha256']) {
            throw new AgentError('database_verification_failed', 'database sql size or hash mismatch', ExitCode::ERROR);
        }
        if (is_int($database['sql_size']) && $database['sql_size'] > $this->config->database->maxDumpBytes) {
            throw new AgentError('database_verification_failed', 'database sql exceeds max_dump_bytes', ExitCode::ERROR);
        }
        DumpResult::assertFinalMarker($sqlPath);
        if ($state !== null && isset($state['database']) && is_array($state['database'])) {
            $stateDb = $state['database'];
            if (($stateDb['sql_sha256'] ?? null) !== $database['sql_sha256']
                || ($stateDb['sql_size'] ?? null) !== $database['sql_size']) {
                throw new AgentError('database_verification_failed', 'database metadata does not match job state', ExitCode::ERROR);
            }
        }
        if ($this->config->runtimeProfile === 'fixture') {
            InventoryCoverage::verify($this->config);
        } elseif ($this->config->runtimeProfile === 'pilot') {
            $coverage = InventoryCoverage::verify($this->config);
            if (CanonicalJson::encodeData($coverage) !== CanonicalJson::encodeData($database['coverage'])) {
                throw new AgentError(
                    'database_verification_failed',
                    'pilot database coverage does not match the captured metadata',
                    ExitCode::ERROR,
                );
            }
        } else {
            throw new AgentError('database_inventory_unverified', 'database coverage cannot be verified in production mode', ExitCode::PRECONDITION);
        }
        return [
            'database_name' => $database['database_name'],
            'options_profile' => $database['options_profile'],
            'sql_size' => $database['sql_size'],
            'marker_valid' => true,
            'coverage' => $database['coverage'],
        ];
    }

    /** @param array<string, mixed> $data */
    private function assertKeys(array $data, array $expected): void
    {
        $actual = array_keys($data);
        sort($actual, SORT_STRING);
        sort($expected, SORT_STRING);
        if ($actual !== $expected) {
            throw new AgentError('verification_failed', 'data shape does not match the expected schema', ExitCode::ERROR);
        }
    }
}
