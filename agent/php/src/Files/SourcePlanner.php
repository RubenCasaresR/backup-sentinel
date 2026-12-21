<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Files;

use BackupSentinel\Agent\Config\AgentConfig;
use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\Clock;
use BackupSentinel\Agent\Support\ExitCode;
use BackupSentinel\Agent\Support\PathGuard;
use BackupSentinel\Agent\Support\Utf8;

final class SourcePlanner
{
    public function __construct(private readonly AgentConfig $config)
    {
    }

    /** @return array{schema_version: int, files: list<array<string, mixed>>, totals: array{files: int, bytes: int}} */
    public function plan(): array
    {
        $files = [];
        $seen = [];
        $totalBytes = 0;
        foreach ($this->config->allowedDirectories as $relativeRoot) {
            $absoluteRoot = $relativeRoot === '.' ? $this->config->sourceRoot : $this->config->sourceRoot . '/' . $relativeRoot;
            $absoluteRoot = PathGuard::assertExistingDirectory($absoluteRoot, 'path_invalid');
            $prefix = $relativeRoot === '.' ? '' : $relativeRoot . '/';
            $this->scan($absoluteRoot, rtrim($prefix, '/'), 0, $files, $seen, $totalBytes);
        }
        usort($files, static fn (array $left, array $right): int => strcmp($left['path'], $right['path']));
        return [
            'schema_version' => 1,
            'files' => $files,
            'totals' => ['files' => count($files), 'bytes' => $totalBytes],
        ];
    }

    /**
     * @param list<array<string, mixed>> $files
     * @param array<string, true> $seen
     */
    private function scan(
        string $absoluteDirectory,
        string $relativeDirectory,
        int $depth,
        array &$files,
        array &$seen,
        int &$totalBytes,
    ): void {
        if ($depth > $this->config->limits['max_depth']) {
            throw new AgentError('depth_limit_exceeded', 'source directory depth exceeds the limit', ExitCode::PRECONDITION);
        }
        if (!is_readable($absoluteDirectory)) {
            throw new AgentError('source_unreadable', 'source directory is not readable', ExitCode::PRECONDITION);
        }
        $entries = @scandir($absoluteDirectory);
        if (!is_array($entries)) {
            throw new AgentError('source_unreadable', 'unable to read source directory', ExitCode::PRECONDITION);
        }
        sort($entries, SORT_STRING);
        foreach ($entries as $entry) {
            if ($entry === '.' || $entry === '..') {
                continue;
            }
            if (!Utf8::validate($entry) || preg_match('/[\\\\\x00-\x1F\x7F]/', $entry) === 1) {
                throw new AgentError('path_invalid', 'unsupported source entry name', ExitCode::PRECONDITION);
            }
            $relative = $relativeDirectory === '' ? $entry : $relativeDirectory . '/' . $entry;
            $absolute = $absoluteDirectory . '/' . $entry;
            if (is_link($absolute)) {
                throw new AgentError('symlink_rejected', 'symbolic link rejected in source tree', ExitCode::PRECONDITION);
            }
            if (is_dir($absolute)) {
                if ($this->isExcluded($relative)) {
                    continue;
                }
                if ($depth + 1 > $this->config->limits['max_depth']) {
                    throw new AgentError('depth_limit_exceeded', 'source directory depth exceeds the limit', ExitCode::PRECONDITION);
                }
                $this->scan($absolute, $relative, $depth + 1, $files, $seen, $totalBytes);
                continue;
            }
            if (!is_file($absolute)) {
                throw new AgentError('special_file_rejected', 'special file rejected in source tree', ExitCode::PRECONDITION);
            }
            if ($this->isExcluded($relative)) {
                continue;
            }
            if (isset($seen[$relative])) {
                continue;
            }
            $seen[$relative] = true;
            $this->addFile($absolute, $relative, $files, $totalBytes);
        }
    }

    /**
     * @param list<array<string, mixed>> $files
     */
    private function addFile(string $absolute, string $relative, array &$files, int &$totalBytes): void
    {
        if (!is_readable($absolute)) {
            throw new AgentError('source_unreadable', 'source file is not readable', ExitCode::PRECONDITION);
        }
        clearstatcache(true, $absolute);
        $stat = @lstat($absolute);
        if (!is_array($stat)) {
            throw new AgentError('source_unreadable', 'unable to inspect source file', ExitCode::PRECONDITION);
        }
        if ((int) ($stat['nlink'] ?? 1) > 1) {
            throw new AgentError('hardlink_rejected', 'hard-linked source file rejected', ExitCode::PRECONDITION);
        }
        $size = (int) $stat['size'];
        if ($size > $this->config->limits['max_file_bytes']) {
            throw new AgentError('file_size_limit_exceeded', 'source file exceeds max_file_bytes', ExitCode::PRECONDITION);
        }
        if (count($files) + 1 > $this->config->limits['max_files']) {
            throw new AgentError('file_count_limit_exceeded', 'source tree exceeds max_files', ExitCode::PRECONDITION);
        }
        if ($totalBytes + $size > $this->config->limits['max_total_bytes']) {
            throw new AgentError('total_size_limit_exceeded', 'source tree exceeds max_total_bytes', ExitCode::PRECONDITION);
        }
        $totalBytes += $size;
        $files[] = [
            'path' => $relative,
            'size' => $size,
            'mtime' => (int) $stat['mtime'],
            'ctime' => (int) $stat['ctime'],
            'ino' => (int) ($stat['ino'] ?? 0),
        ];
    }

    private function isExcluded(string $relative): bool
    {
        foreach ($this->config->exclusions as $exclusion) {
            if ($relative === $exclusion || str_starts_with($relative, $exclusion . '/')) {
                return true;
            }
        }
        return false;
    }
}
