<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Support;

final class FileUtil
{
    public static function ensurePrivateDirectory(string $path, string $errorCode = 'private_dir_insecure'): string
    {
        $normalized = PathGuard::normalizeAbsolute($path, 'path_invalid');
        PathGuard::assertNoSymlinkAncestors($normalized, 'path_invalid');
        if (file_exists($normalized) || is_link($normalized)) {
            $directory = PathGuard::assertExistingDirectory($normalized, 'path_invalid');
            Platform::assertPrivateDirectory($directory, $errorCode);
            return $directory;
        }
        $parent = dirname($normalized);
        if (!is_dir($parent) || is_link($parent)) {
            throw new AgentError('private_dir_missing_parent', 'private directory parent is missing', ExitCode::CONFIG);
        }
        if (!@mkdir($normalized, 0700)) {
            if (file_exists($normalized) || is_link($normalized)) {
                $directory = PathGuard::assertExistingDirectory($normalized, 'path_invalid');
                Platform::assertPrivateDirectory($directory, $errorCode);
                return $directory;
            }
            throw new AgentError($errorCode, 'unable to create private directory', ExitCode::CONFIG);
        }
        @chmod($normalized, 0700);
        $directory = PathGuard::assertExistingDirectory($normalized, 'path_invalid');
        Platform::assertPrivateDirectory($directory, $errorCode);
        return $directory;
    }

    public static function assertPrivateDirectory(string $path, string $errorCode = 'private_dir_insecure'): string
    {
        $directory = PathGuard::assertExistingDirectory($path, 'path_invalid');
        Platform::assertPrivateDirectory($directory, $errorCode);
        return $directory;
    }

    public static function atomicWrite(string $path, string $content, int $mode = 0600, bool $exclusive = false): void
    {
        $normalized = PathGuard::normalizeAbsolute($path, 'path_invalid');
        $parent = dirname($normalized);
        if (!is_dir($parent) || is_link($parent)) {
            throw new AgentError('state_write_failed', 'parent directory is not available');
        }
        if ($exclusive && (file_exists($normalized) || is_link($normalized))) {
            throw new AgentError('file_already_exists', 'target file already exists');
        }
        $temporary = $normalized . '.tmp.' . bin2hex(random_bytes(8));
        $previousUmask = umask(0077);
        try {
            $handle = @fopen($temporary, 'xb');
        } finally {
            umask($previousUmask);
        }
        if ($handle === false) {
            throw new AgentError('state_write_failed', 'unable to create temporary file');
        }
        @chmod($temporary, $mode);
        $length = strlen($content);
        $written = 0;
        try {
            while ($written < $length) {
                $chunk = @fwrite($handle, substr($content, $written));
                if ($chunk === false || $chunk === 0) {
                    throw new AgentError('state_write_failed', 'unable to write temporary file');
                }
                $written += $chunk;
            }
            @fflush($handle);
            if (function_exists('fsync')) {
                @fsync($handle);
            }
        } catch (\Throwable $error) {
            @fclose($handle);
            @unlink($temporary);
            throw $error;
        }
        @fclose($handle);
        @chmod($temporary, $mode);
        if ($exclusive && (file_exists($normalized) || is_link($normalized))) {
            @unlink($temporary);
            throw new AgentError('file_already_exists', 'target file already exists');
        }
        if (!@rename($temporary, $normalized)) {
            @unlink($temporary);
            throw new AgentError('state_write_failed', 'unable to commit file');
        }
        @chmod($normalized, $mode);
    }

    public static function readLimited(string $path, int $maxBytes, string $errorCode = 'file_read_failed'): string
    {
        $normalized = PathGuard::normalizeAbsolute($path, $errorCode);
        if (is_link($normalized) || !is_file($normalized)) {
            throw new AgentError($errorCode, 'unable to read regular file');
        }
        $size = @filesize($normalized);
        if (is_int($size) && $size > $maxBytes) {
            throw new AgentError('file_size_limit_exceeded', 'file exceeds the configured size limit');
        }
        $handle = @fopen($normalized, 'rb');
        if ($handle === false) {
            throw new AgentError($errorCode, 'unable to open file');
        }
        $content = @stream_get_contents($handle, $maxBytes + 1);
        @fclose($handle);
        if (!is_string($content)) {
            throw new AgentError($errorCode, 'unable to read file');
        }
        if (strlen($content) > $maxBytes) {
            throw new AgentError('file_size_limit_exceeded', 'file exceeds the configured size limit');
        }
        return $content;
    }

    public static function hashFile(string $path, string $errorCode = 'file_read_failed'): string
    {
        $normalized = PathGuard::normalizeAbsolute($path, $errorCode);
        if (is_link($normalized) || !is_file($normalized)) {
            throw new AgentError($errorCode, 'unable to hash regular file');
        }
        $hash = @hash_file('sha256', $normalized);
        if (!is_string($hash)) {
            throw new AgentError($errorCode, 'unable to hash file');
        }
        return $hash;
    }

    public static function assertRegularFileNoSymlink(string $path, string $errorCode): string
    {
        $normalized = PathGuard::normalizeAbsolute($path, $errorCode);
        if (is_link($normalized)) {
            throw new AgentError('symlink_rejected', 'symbolic link rejected', ExitCode::CONFIG);
        }
        if (!is_file($normalized)) {
            throw new AgentError($errorCode, 'regular file does not exist');
        }
        if (!is_string(realpath($normalized))) {
            throw new AgentError($errorCode, 'unable to resolve regular file');
        }
        PathGuard::assertNoSymlinkAncestors($normalized, $errorCode);
        return $normalized;
    }

    public static function moveFile(string $source, string $destination, int $mode = 0600): void
    {
        $source = PathGuard::normalizeAbsolute($source, 'file_move_failed');
        $destination = PathGuard::normalizeAbsolute($destination, 'file_move_failed');
        if (is_link($source) || !is_file($source)) {
            throw new AgentError('file_move_failed', 'source regular file is missing');
        }
        if (file_exists($destination) || is_link($destination)) {
            throw new AgentError('file_already_exists', 'destination already exists');
        }
        if (!@rename($source, $destination)) {
            throw new AgentError('file_move_failed', 'unable to move private file');
        }
        @chmod($destination, $mode);
    }

    public static function removeOwnedTree(string $target, string $allowedParent): void
    {
        $target = PathGuard::normalizeAbsolute($target, 'cleanup_failed');
        $allowedParent = PathGuard::assertExistingDirectory($allowedParent, 'cleanup_failed');
        if (!PathGuard::isWithin($target, $allowedParent) || $target === $allowedParent) {
            throw new AgentError('cleanup_failed', 'cleanup target is outside the owned directory');
        }
        self::removeTreeInternal($target);
    }

    private static function removeTreeInternal(string $path): void
    {
        if (!file_exists($path) && !is_link($path)) {
            return;
        }
        if (is_link($path)) {
            throw new AgentError('cleanup_refused_symlink', 'cleanup refuses symbolic links');
        }
        if (is_dir($path)) {
            $entries = @scandir($path);
            if (!is_array($entries)) {
                throw new AgentError('cleanup_failed', 'unable to inspect cleanup directory');
            }
            foreach ($entries as $entry) {
                if ($entry === '.' || $entry === '..') {
                    continue;
                }
                self::removeTreeInternal($path . '/' . $entry);
            }
            if (!@rmdir($path)) {
                throw new AgentError('cleanup_failed', 'unable to remove cleanup directory');
            }
            return;
        }
        if (!@unlink($path)) {
            throw new AgentError('cleanup_failed', 'unable to remove cleanup file');
        }
    }
}
