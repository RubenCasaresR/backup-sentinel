<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Support;

final class PathGuard
{
    public static function isWindows(): bool
    {
        return DIRECTORY_SEPARATOR === '\\';
    }

    public static function normalizeAbsolute(string $path, string $errorCode = 'path_invalid'): string
    {
        if ($path === '' || !Utf8::validate($path) || preg_match('/[\x00-\x1F\x7F]/', $path) === 1) {
            throw new AgentError($errorCode, 'invalid path characters', ExitCode::CONFIG);
        }
        if (self::isWindows()) {
            if (preg_match('/^[A-Za-z]:[\\\\\\/]/', $path) !== 1) {
                throw new AgentError($errorCode, 'path must be absolute', ExitCode::CONFIG);
            }
            $drive = strtoupper($path[0]);
            $rest = str_replace('\\', '/', substr($path, 2));
            if ($rest === '/' || $rest === '') {
                return $drive . ':/';
            }
            if (str_contains($rest, ':')) {
                throw new AgentError($errorCode, 'invalid path characters', ExitCode::CONFIG);
            }
            $rest = rtrim($rest, '/');
            if ($rest === '' || str_contains($rest, '//')) {
                throw new AgentError($errorCode, 'non-canonical path separator', ExitCode::CONFIG);
            }
            $segments = explode('/', ltrim($rest, '/'));
            foreach ($segments as $segment) {
                if ($segment === '' || $segment === '.' || $segment === '..') {
                    throw new AgentError($errorCode, 'path traversal or empty component', ExitCode::CONFIG);
                }
            }
            return $drive . ':/' . implode('/', $segments);
        }
        if ($path[0] !== '/' || str_contains($path, '\\')) {
            throw new AgentError($errorCode, 'path must be absolute POSIX', ExitCode::CONFIG);
        }
        if (strlen($path) > 1) {
            $path = rtrim($path, '/');
        }
        if ($path === '/') {
            return '/';
        }
        if (str_contains($path, '//')) {
            throw new AgentError($errorCode, 'non-canonical path separator', ExitCode::CONFIG);
        }
        $segments = explode('/', substr($path, 1));
        foreach ($segments as $segment) {
            if ($segment === '' || $segment === '.' || $segment === '..') {
                throw new AgentError($errorCode, 'path traversal or empty component', ExitCode::CONFIG);
            }
        }
        return '/' . implode('/', $segments);
    }

    public static function assertNoSymlinkComponents(string $normalizedPath, string $errorCode = 'path_invalid'): void
    {
        $prefix = self::isWindows() ? substr($normalizedPath, 0, 2) . '/' : '/';
        $remainder = self::isWindows() ? substr($normalizedPath, 3) : substr($normalizedPath, 1);
        if ($remainder === '' || $remainder === false) {
            return;
        }
        foreach (explode('/', $remainder) as $segment) {
            $prefix = rtrim($prefix, '/') . '/' . $segment;
            if (@is_link($prefix)) {
                throw new AgentError($errorCode, 'symbolic link component rejected', ExitCode::CONFIG);
            }
        }
    }

    public static function assertExistingDirectory(string $path, string $errorCode = 'path_invalid'): string
    {
        $normalized = self::normalizeAbsolute($path, $errorCode);
        if (is_link($normalized)) {
            throw new AgentError($errorCode, 'symbolic link rejected', ExitCode::CONFIG);
        }
        if (!is_dir($normalized)) {
            throw new AgentError($errorCode, 'directory does not exist', ExitCode::CONFIG);
        }
        $real = realpath($normalized);
        if (!is_string($real)) {
            throw new AgentError($errorCode, 'unable to resolve directory', ExitCode::CONFIG);
        }
        $realNormalized = self::normalizeAbsolute($real, $errorCode);
        if (self::compare($normalized, $realNormalized) !== 0) {
            throw new AgentError($errorCode, 'directory is not canonical or traverses a link', ExitCode::CONFIG);
        }
        self::assertNoSymlinkComponents($normalized, $errorCode);
        return $normalized;
    }

    public static function assertExistingFile(string $path, string $errorCode = 'path_invalid', bool $config = true): string
    {
        $normalized = self::normalizeAbsolute($path, $errorCode);
        if (is_link($normalized) || !is_file($normalized)) {
            throw new AgentError($errorCode, 'file missing or symbolic link rejected', ExitCode::CONFIG);
        }
        $real = realpath($normalized);
        if (!is_string($real)) {
            throw new AgentError($errorCode, 'unable to resolve file', ExitCode::CONFIG);
        }
        $realNormalized = self::normalizeAbsolute($real, $errorCode);
        if (self::compare($normalized, $realNormalized) !== 0) {
            throw new AgentError($errorCode, 'file is not canonical or traverses a link', ExitCode::CONFIG);
        }
        self::assertNoSymlinkComponents($normalized, $errorCode);
        return $normalized;
    }

    public static function assertNoSymlinkAncestors(string $path, string $errorCode = 'path_invalid'): void
    {
        $normalized = self::normalizeAbsolute($path, $errorCode);
        $root = self::isWindows() ? substr($normalized, 0, 2) . '/' : '/';
        $remainder = self::isWindows() ? substr($normalized, 3) : substr($normalized, 1);
        $prefix = $root;
        if ($remainder === '' || $remainder === false) {
            return;
        }
        foreach (explode('/', $remainder) as $segment) {
            $prefix = rtrim($prefix, '/') . '/' . $segment;
            if (!@file_exists($prefix) && !@is_link($prefix)) {
                return;
            }
            if (@is_link($prefix)) {
                throw new AgentError($errorCode, 'symbolic link ancestor rejected', ExitCode::CONFIG);
            }
        }
    }

    public static function isWithin(string $path, string $root): bool
    {
        $path = self::compareNormalize($path);
        $root = self::compareNormalize($root);
        if ($path === $root) {
            return true;
        }
        if ($root === '/' || $root === 'c:/' || preg_match('/^[a-z]:\\/$/', $root) === 1) {
            return str_starts_with($path, $root);
        }
        return str_starts_with($path, rtrim($root, '/') . '/');
    }

    public static function overlaps(string $left, string $right): bool
    {
        return self::isWithin($left, $right) || self::isWithin($right, $left);
    }

    public static function relativeSafePath(string $path, bool $allowDot = false, string $errorCode = 'path_invalid'): string
    {
        if ($path === '' || !Utf8::validate($path) || preg_match('/[\x00-\x1F\x7F]/', $path) === 1) {
            throw new AgentError($errorCode, 'invalid relative path', ExitCode::CONFIG);
        }
        if (str_contains($path, '\\') || str_starts_with($path, '/') || str_contains($path, '//')) {
            throw new AgentError($errorCode, 'relative path is not canonical', ExitCode::CONFIG);
        }
        if (strlen($path) > 1 && str_ends_with($path, '/')) {
            throw new AgentError($errorCode, 'trailing slash in relative path', ExitCode::CONFIG);
        }
        if ($allowDot && $path === '.') {
            return '.';
        }
        if (preg_match('/^[A-Za-z]:/', $path) === 1) {
            throw new AgentError($errorCode, 'drive-qualified path rejected', ExitCode::CONFIG);
        }
        $segments = explode('/', $path);
        foreach ($segments as $segment) {
            if ($segment === '' || $segment === '.' || $segment === '..') {
                throw new AgentError($errorCode, 'traversal component in relative path', ExitCode::CONFIG);
            }
        }
        return implode('/', $segments);
    }

    public static function pathHasWebComponent(string $path): bool
    {
        $segments = explode('/', strtolower(str_replace('\\', '/', $path)));
        foreach (['public_html', 'www', 'htdocs', 'httpdocs', 'webroot'] as $name) {
            if (in_array($name, $segments, true)) {
                return true;
            }
        }
        return false;
    }

    public static function join(string $root, string ...$segments): string
    {
        $result = rtrim($root, '/');
        foreach ($segments as $segment) {
            $result .= '/' . ltrim($segment, '/');
        }
        return $result;
    }

    public static function basename(string $path): string
    {
        $normalized = rtrim(str_replace('\\', '/', $path), '/');
        $position = strrpos($normalized, '/');
        return $position === false ? $normalized : substr($normalized, $position + 1);
    }

    private static function compare(string $left, string $right): int
    {
        return self::isWindows() ? strcasecmp($left, $right) : strcmp($left, $right);
    }

    private static function compareNormalize(string $path): string
    {
        $normalized = rtrim($path, '/');
        if ($normalized === '') {
            $normalized = '/';
        }
        if (self::isWindows()) {
            $normalized = strtolower($normalized);
            if (preg_match('/^[a-z]:$/', $normalized) === 1) {
                $normalized .= '/';
            }
        }
        return $normalized;
    }
}
