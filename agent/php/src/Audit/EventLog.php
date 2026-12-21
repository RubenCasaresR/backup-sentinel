<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Audit;

use BackupSentinel\Agent\Config\AgentConfig;
use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\Clock;
use BackupSentinel\Agent\Support\ExitCode;
use BackupSentinel\Agent\Support\FileUtil;
use BackupSentinel\Agent\Support\PathGuard;
use BackupSentinel\Agent\Support\Platform;

final class EventLog
{
    public function __construct(private readonly AgentConfig $config)
    {
    }

    /** @param array<string, mixed> $context */
    public function record(string $event, array $context = []): void
    {
        if (preg_match('/^[a-z][a-z0-9_.-]{1,63}$/', $event) !== 1) {
            throw new AgentError('audit_event_invalid', 'invalid audit event name', ExitCode::ERROR);
        }
        $logRoot = FileUtil::ensurePrivateDirectory($this->config->logRoot());
        $logFile = $this->config->auditLogFile;
        PathGuard::assertNoSymlinkAncestors($logFile, 'audit_log_failed');
        if (!PathGuard::isWithin($logFile, $logRoot)) {
            throw new AgentError('audit_log_failed', 'audit log path is outside the log root', ExitCode::ERROR);
        }
        if (file_exists($logFile) || is_link($logFile)) {
            $logFile = PathGuard::assertExistingFile($logFile, 'audit_log_failed');
            Platform::assertSecretFile($logFile, 'audit_log_insecure');
        }
        $entry = [
            'ts' => Clock::nowUtc(),
            'event' => $event,
            'context' => $this->sanitize($context),
        ];
        $encoded = json_encode($entry, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
        if (!is_string($encoded)) {
            throw new AgentError('audit_log_failed', 'unable to encode audit event', ExitCode::ERROR);
        }
        $line = $encoded . "\n";
        if (strlen($line) > 4096) {
            throw new AgentError('audit_log_failed', 'audit event is too large', ExitCode::ERROR);
        }
        $currentSize = is_file($logFile) ? (int) filesize($logFile) : 0;
        if ($currentSize > 0 && $currentSize + strlen($line) > $this->config->auditMaxBytes) {
            $this->rotate($logFile);
        }
        $previousUmask = umask(0077);
        try {
            $handle = @fopen($logFile, 'ab');
        } finally {
            umask($previousUmask);
        }
        if ($handle === false) {
            throw new AgentError('audit_log_failed', 'unable to open audit log', ExitCode::ERROR);
        }
        @chmod($logFile, 0600);
        if (Platform::isPosix()) {
            try {
                Platform::assertSecretFile($logFile, 'audit_log_insecure');
            } catch (\Throwable $error) {
                @fclose($handle);
                throw $error;
            }
        }
        $written = @fwrite($handle, $line);
        @fflush($handle);
        @fclose($handle);
        if ($written !== strlen($line)) {
            throw new AgentError('audit_log_failed', 'unable to write audit log', ExitCode::ERROR);
        }
        @chmod($logFile, 0600);
    }

    private function rotate(string $logFile): void
    {
        $rotated = $logFile . '.1';
        PathGuard::assertNoSymlinkAncestors($rotated, 'audit_log_failed');
        if (!PathGuard::isWithin($rotated, $this->config->logRoot())) {
            throw new AgentError('audit_log_failed', 'rotation path outside log root', ExitCode::ERROR);
        }
        if (is_link($rotated)) {
            throw new AgentError('audit_log_failed', 'rotation target is a symbolic link', ExitCode::ERROR);
        }
        if (file_exists($rotated)) {
            if (!@unlink($rotated)) {
                throw new AgentError('audit_log_failed', 'unable to replace rotated audit log', ExitCode::ERROR);
            }
        }
        if (!@rename($logFile, $rotated)) {
            throw new AgentError('audit_log_failed', 'unable to rotate audit log', ExitCode::ERROR);
        }
        @chmod($rotated, 0600);
    }

    private function sanitize(mixed $value, int $depth = 0): mixed
    {
        if ($depth > 4) {
            return '[truncated]';
        }
        if ($value === null || is_bool($value) || is_int($value)) {
            return $value;
        }
        if (is_string($value)) {
            if (strlen($value) > 200 || preg_match('/[\x00-\x1F\x7F]/', $value) === 1) {
                return '[sanitized]';
            }
            return $value;
        }
        if (is_array($value)) {
            $result = [];
            foreach ($value as $key => $item) {
                if (is_string($key) && preg_match('/^[a-z][a-z0-9_]{0,63}$/', $key) !== 1) {
                    continue;
                }
                $result[$key] = $this->sanitize($item, $depth + 1);
            }
            return $result;
        }
        return '[unsupported]';
    }
}
