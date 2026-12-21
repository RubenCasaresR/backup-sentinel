<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Files;

use BackupSentinel\Agent\Config\AgentConfig;
use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\CanonicalJson;
use BackupSentinel\Agent\Support\Clock;
use BackupSentinel\Agent\Support\ExitCode;
use BackupSentinel\Agent\Support\FileUtil;
use BackupSentinel\Agent\Support\PathGuard;
use BackupSentinel\Agent\Support\Platform;

final class ZipCapture
{
    public function __construct(private readonly AgentConfig $config)
    {
    }

    /**
     * @param array{schema_version: int, files: list<array<string, mixed>>, totals: array{files: int, bytes: int}} $plan
     * @return array<string, mixed>
     */
    public function capture(string $jobId, string $workDir, string $stagingDir, array $plan): array
    {
        if (!class_exists(\ZipArchive::class)) {
            throw new AgentError('zip_unavailable', 'ZipArchive extension is required', ExitCode::PRECONDITION);
        }
        if (!extension_loaded('hash')) {
            throw new AgentError('hash_unavailable', 'hash extension is required', ExitCode::PRECONDITION);
        }
        if ($plan['totals']['bytes'] > $this->config->limits['max_uncompressed_bytes']) {
            throw new AgentError('total_size_limit_exceeded', 'source tree exceeds max_uncompressed_bytes', ExitCode::PRECONDITION);
        }
        if ($plan['totals']['files'] > $this->config->limits['max_zip_members']) {
            throw new AgentError('member_limit_exceeded', 'source tree exceeds max_zip_members', ExitCode::PRECONDITION);
        }
        $workDir = FileUtil::assertPrivateDirectory($workDir);
        $stagingDir = FileUtil::assertPrivateDirectory($stagingDir);
        $nonce = bin2hex(random_bytes(8));
        $tempZip = $workDir . '/files.zip.part.' . $nonce;
        $copyDir = $workDir . '/copies.' . $nonce;
        if (!@mkdir($copyDir, 0700)) {
            throw new AgentError('zip_write_failed', 'unable to create private staging directory', ExitCode::ERROR);
        }
        @chmod($copyDir, 0700);
        $zip = new \ZipArchive();
        $records = [];
        $warnings = [];
        $actualTotal = 0;
        try {
            FileUtil::assertPrivateDirectory($copyDir);
            $opened = $zip->open($tempZip, \ZipArchive::CREATE | \ZipArchive::OVERWRITE);
            if ($opened !== true) {
                throw new AgentError('zip_write_failed', 'unable to create zip archive', ExitCode::ERROR);
            }
            foreach ($plan['files'] as $planned) {
                $relative = (string) $planned['path'];
                $absolute = $this->config->sourceRoot . '/' . $relative;
                $preChanged = $this->assertSourceUnchanged($absolute, $planned, 'before_read');
                $copyPath = $copyDir . '/entry.' . count($records) . '.bin';
                [$size, $sha256, $changed] = $this->copyRegularFile($absolute, $copyPath, $planned);
                if ($preChanged || $changed) {
                    $warnings[] = ['path' => $relative, 'reason' => 'changed_during_capture'];
                    if ($this->config->policy['on_changed'] === 'fail') {
                        throw new AgentError('source_changed', 'source file changed during capture', ExitCode::PRECONDITION);
                    }
                }
                if ($size > $this->config->limits['max_file_bytes']) {
                    throw new AgentError('file_size_limit_exceeded', 'source file exceeds max_file_bytes during capture', ExitCode::PRECONDITION);
                }
                $actualTotal += $size;
                if ($actualTotal > $this->config->limits['max_uncompressed_bytes']) {
                    throw new AgentError('total_size_limit_exceeded', 'captured bytes exceed max_uncompressed_bytes', ExitCode::PRECONDITION);
                }
                if (count($records) + 1 > $this->config->limits['max_zip_members']) {
                    throw new AgentError('member_limit_exceeded', 'captured members exceed max_zip_members', ExitCode::PRECONDITION);
                }
                if (!$zip->addFile($copyPath, $relative)) {
                    throw new AgentError('zip_write_failed', 'unable to add file to zip archive', ExitCode::ERROR);
                }
                $records[] = [
                    'path' => $relative,
                    'size' => $size,
                    'sha256' => $sha256,
                    'mtime' => (int) $planned['mtime'],
                ];
            }
            if (!$zip->close()) {
                throw new AgentError('zip_write_failed', 'unable to finalize zip archive', ExitCode::ERROR);
            }
            $zip = null;
            if (!is_file($tempZip) || is_link($tempZip)) {
                if ($records !== []) {
                    throw new AgentError('zip_write_failed', 'zip archive file was not created', ExitCode::ERROR);
                }
                FileUtil::atomicWrite($tempZip, "\x50\x4b\x05\x06" . str_repeat("\x00", 18), 0600);
            }
            $this->validateZip($tempZip, $records);
            try {
                FileUtil::removeOwnedTree($copyDir, $workDir);
            } catch (\Throwable) {
                // Temporary copy cleanup is retried by cleanup; archive remains private.
            }
            $zipPath = $stagingDir . '/files.zip';
            FileUtil::moveFile($tempZip, $zipPath, 0600);
            $zipSize = (int) filesize($zipPath);
            $zipHash = FileUtil::hashFile($zipPath);

            $index = [
                'schema_version' => 1,
                'index_profile' => 'backup-sentinel-private-files-index/1',
                'job_id' => $jobId,
                'source_id' => $this->config->sourceId,
                'captured_at' => Clock::nowUtc(),
                'consistent' => count($warnings) === 0,
                'warnings' => $warnings,
                'files' => $records,
                'totals' => ['files' => count($records), 'bytes' => $actualTotal],
            ];
            $indexBytes = CanonicalJson::encodeDataDocument($index, 24);
            if (strlen($indexBytes) > $this->config->limits['max_manifest_bytes']) {
                throw new AgentError('manifest_size_limit_exceeded', 'files index exceeds max_manifest_bytes', ExitCode::ERROR);
            }
            $indexPath = $stagingDir . '/files-index.json';
            FileUtil::atomicWrite($indexPath, $indexBytes, 0600, true);
            return [
                'files_zip' => 'files.zip',
                'files_zip_size' => $zipSize,
                'files_zip_sha256' => $zipHash,
                'files_index' => 'files-index.json',
                'files_index_size' => strlen($indexBytes),
                'files_index_sha256' => hash('sha256', $indexBytes),
                'files_count' => count($records),
                'files_bytes' => $actualTotal,
                'consistent' => count($warnings) === 0,
            ];
        } catch (\Throwable $error) {
            if ($zip instanceof \ZipArchive) {
                @$zip->close();
            }
            if (is_file($tempZip) && !is_link($tempZip)) {
                @unlink($tempZip);
            }
            if (is_dir($copyDir) && !is_link($copyDir)) {
                try {
                    FileUtil::removeOwnedTree($copyDir, $workDir);
                } catch (\Throwable) {
                }
            }
            throw $error;
        }
    }

    /** @param array<string, mixed> $planned */
    private function assertSourceUnchanged(string $absolute, array $planned, string $phase): bool
    {
        if (is_link($absolute)) {
            throw new AgentError('symlink_rejected', 'symbolic link rejected during capture', ExitCode::PRECONDITION);
        }
        if (!is_file($absolute)) {
            throw new AgentError('source_unreadable', 'source file disappeared during capture', ExitCode::PRECONDITION);
        }
        PathGuard::assertNoSymlinkAncestors($absolute, 'symlink_rejected');
        clearstatcache(true, $absolute);
        $stat = @lstat($absolute);
        if (!is_array($stat)) {
            throw new AgentError('source_unreadable', 'unable to inspect source file during capture', ExitCode::PRECONDITION);
        }
        if ((int) ($stat['nlink'] ?? 1) > 1) {
            throw new AgentError('hardlink_rejected', 'hard-linked source file rejected during capture', ExitCode::PRECONDITION);
        }
        $changed = (int) $stat['size'] !== (int) $planned['size']
            || (int) $stat['mtime'] !== (int) $planned['mtime']
            || (int) $stat['ctime'] !== (int) $planned['ctime']
            || (int) ($stat['ino'] ?? 0) !== (int) ($planned['ino'] ?? 0);
        if ($changed && $this->config->policy['on_changed'] === 'fail') {
            throw new AgentError('source_changed', 'source file changed during capture (' . $phase . ')', ExitCode::PRECONDITION);
        }
        return $changed;
    }

    /**
     * @param array<string, mixed> $planned
     * @return array{0: int, 1: string, 2: bool}
     */
    private function copyRegularFile(string $absolute, string $destination, array $planned): array
    {
        $source = @fopen($absolute, 'rb');
        if ($source === false) {
            throw new AgentError('source_unreadable', 'unable to open source file', ExitCode::PRECONDITION);
        }
        if (file_exists($destination) || is_link($destination)) {
            @fclose($source);
            throw new AgentError('zip_write_failed', 'temporary copy already exists', ExitCode::ERROR);
        }
        $previousUmask = umask(0077);
        try {
            $target = @fopen($destination, 'xb');
        } finally {
            umask($previousUmask);
        }
        if ($target === false) {
            @fclose($source);
            throw new AgentError('zip_write_failed', 'unable to create private temporary copy', ExitCode::ERROR);
        }
        @chmod($destination, 0600);
        $hash = hash_init('sha256');
        $approx = 0;
        $changed = false;
        try {
            while (!feof($source)) {
                $chunk = @fread($source, 65536);
                if ($chunk === false) {
                    throw new AgentError('source_unreadable', 'error reading source file', ExitCode::PRECONDITION);
                }
                if ($chunk === '') {
                    continue;
                }
                $approx += strlen($chunk);
                if ($approx > $this->config->limits['max_file_bytes']) {
                    throw new AgentError('file_size_limit_exceeded', 'source file grew beyond max_file_bytes', ExitCode::PRECONDITION);
                }
                hash_update($hash, $chunk);
                $offset = 0;
                $length = strlen($chunk);
                while ($offset < $length) {
                    $written = @fwrite($target, substr($chunk, $offset));
                    if ($written === false || $written === 0) {
                        throw new AgentError('zip_write_failed', 'unable to write private temporary copy', ExitCode::ERROR);
                    }
                    $offset += $written;
                }
            }
            @fflush($target);
            @fclose($target);
            $target = null;
        } catch (\Throwable $error) {
            if (is_resource($target)) {
                @fclose($target);
            }
            @fclose($source);
            if (is_file($destination) && !is_link($destination)) {
                @unlink($destination);
            }
            throw $error;
        }
        @fclose($source);
        clearstatcache(true, $absolute);
        $after = @lstat($absolute);
        if (is_array($after) && (int) ($after['nlink'] ?? 1) > 1) {
            throw new AgentError('hardlink_rejected', 'source file became hard-linked during capture', ExitCode::PRECONDITION);
        }
        if (!is_array($after) || (int) $after['size'] !== $approx
            || (int) $after['size'] !== (int) $planned['size']
            || (int) $after['mtime'] !== (int) $planned['mtime']
            || (int) $after['ctime'] !== (int) $planned['ctime']
            || (int) ($after['ino'] ?? 0) !== (int) ($planned['ino'] ?? 0)) {
            $changed = true;
        }
        return [$approx, hash_final($hash), $changed];
    }

    /** @param list<array<string, mixed>> $records */
    private function validateZip(string $zipPath, array $records): void
    {
        $zipPath = PathGuard::assertExistingFile($zipPath, 'zip_validation_failed');
        $zip = new \ZipArchive();
        $opened = $zip->open($zipPath, \ZipArchive::CHECKCONS);
        if ($opened !== true) {
            throw new AgentError('zip_validation_failed', 'zip archive failed structural validation', ExitCode::ERROR);
        }
        try {
            if ($zip->numFiles !== count($records)) {
                throw new AgentError('zip_validation_failed', 'zip member count mismatch', ExitCode::ERROR);
            }
            $expected = [];
            foreach ($records as $record) {
                $expected[(string) $record['path']] = (int) $record['size'];
            }
            for ($index = 0; $index < $zip->numFiles; $index++) {
                $stat = $zip->statIndex($index);
                if (!is_array($stat) || !isset($stat['name'], $stat['size'])) {
                    throw new AgentError('zip_validation_failed', 'zip member metadata unavailable', ExitCode::ERROR);
                }
                $name = (string) $stat['name'];
                if (!array_key_exists($name, $expected) || (int) $stat['size'] !== $expected[$name]) {
                    throw new AgentError('zip_validation_failed', 'zip member does not match capture plan', ExitCode::ERROR);
                }
                unset($expected[$name]);
            }
            if ($expected !== []) {
                throw new AgentError('zip_validation_failed', 'zip is missing planned members', ExitCode::ERROR);
            }
        } finally {
            $zip->close();
        }
    }
}
