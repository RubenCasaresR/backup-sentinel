<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\State;

use BackupSentinel\Agent\Config\AgentConfig;
use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\CanonicalJson;
use BackupSentinel\Agent\Support\Clock;
use BackupSentinel\Agent\Support\ExitCode;
use BackupSentinel\Agent\Support\FileUtil;
use BackupSentinel\Agent\Support\JsonObject;
use BackupSentinel\Agent\Support\PathGuard;
use BackupSentinel\Agent\Support\Platform;
use BackupSentinel\Agent\Support\Uuid;

final class JobStore
{
    public const STATE_PREPARED = 'prepared';
    public const STATE_FILES_CAPTURED = 'files_captured';
    public const STATE_DUMP_PENDING = 'dump_pending';
    public const STATE_COMPLETE_PRIVATE = 'capture_complete_private';
    public const STATE_SEALED_PRIVATE = 'sealed_private';
    public const STATE_PUBLISHED = 'published';
    public const STATE_FAILED = 'failed';

    public function __construct(private readonly AgentConfig $config)
    {
    }

    public function initialize(): void
    {
        foreach (['state', 'work', 'staging', 'logs', 'state/jobs'] as $relative) {
            FileUtil::ensurePrivateDirectory($this->config->privateRoot . '/' . $relative);
        }
    }

    /** @return array{job_id: string, token: string, created_at: string, type: string} */
    public function acquireLock(string $type): array
    {
        return $this->createLock(Uuid::v4(), $type);
    }

    /**
     * Acquire an exclusive lock for an existing resumable job without creating a new job.
     *
     * @return array{job_id: string, token: string, created_at: string, type: string}
     */
    public function acquireExistingLock(string $jobId): array
    {
        $this->assertJobId($jobId);
        $state = $this->readState($jobId);
        $type = $state['type'] ?? null;
        if (!is_string($type) || !in_array($type, ['DATABASE', 'FILES', 'FULL'], true)) {
            throw new AgentError('state_conflict', 'existing job type cannot be locked for publication recovery', ExitCode::CONFLICT);
        }
        if (!in_array($state['state'] ?? null, [self::STATE_SEALED_PRIVATE, self::STATE_PUBLISHED], true)) {
            throw new AgentError('state_conflict', 'existing job is not a resumable publication state', ExitCode::CONFLICT);
        }
        return $this->createLock($jobId, $type);
    }

    /** @return array{job_id: string, token: string, created_at: string, type: string} */
    private function createLock(string $jobId, string $type): array
    {
        if (!in_array($type, ['DATABASE', 'FILES', 'FULL'], true)) {
            throw new AgentError('state_conflict', 'job type cannot hold an execution lock', ExitCode::CONFLICT);
        }
        $this->initialize();
        $lockDir = $this->lockDir();
        if (file_exists($lockDir) || is_link($lockDir)) {
            throw new AgentError('lock_busy', 'another job holds the execution lock', ExitCode::LOCK_BUSY);
        }
        if (!@mkdir($lockDir, 0700)) {
            if (file_exists($lockDir) || is_link($lockDir)) {
                throw new AgentError('lock_busy', 'another job holds the execution lock', ExitCode::LOCK_BUSY);
            }
            throw new AgentError('lock_create_failed', 'unable to create execution lock', ExitCode::ERROR);
        }
        @chmod($lockDir, 0700);
        $token = bin2hex(random_bytes(32));
        $createdAt = Clock::nowUtc();
        try {
            FileUtil::assertPrivateDirectory($lockDir);
            FileUtil::atomicWrite($lockDir . '/job_id', $jobId, 0600, true);
            FileUtil::atomicWrite($lockDir . '/token', $token, 0600, true);
            FileUtil::atomicWrite($lockDir . '/created_at', $createdAt, 0600, true);
            FileUtil::atomicWrite($lockDir . '/type', $type, 0600, true);
        } catch (\Throwable $error) {
            $this->removeOwnedFiles($lockDir, ['job_id', 'token', 'created_at', 'type']);
            @rmdir($lockDir);
            throw $error;
        }
        return ['job_id' => $jobId, 'token' => $token, 'created_at' => $createdAt, 'type' => $type];
    }

    /** @return array{job_id: string, token: string, created_at: string, type: string} */
    public function readLock(): array
    {
        $lockDir = $this->lockDir();
        if (is_link($lockDir) || !is_dir($lockDir)) {
            throw new AgentError('lock_missing', 'execution lock is not present', ExitCode::PRECONDITION);
        }
        FileUtil::assertPrivateDirectory($lockDir);
        $jobId = trim(FileUtil::readLimited($lockDir . '/job_id', 64, 'lock_invalid'));
        $token = trim(FileUtil::readLimited($lockDir . '/token', 128, 'lock_invalid'));
        $createdAt = trim(FileUtil::readLimited($lockDir . '/created_at', 64, 'lock_invalid'));
        $type = trim(FileUtil::readLimited($lockDir . '/type', 32, 'lock_invalid'));
        if (!Uuid::isValid($jobId) || preg_match('/^[0-9a-f]{64}$/', $token) !== 1 || !Clock::isUtcTimestamp($createdAt)) {
            throw new AgentError('lock_invalid', 'execution lock content is invalid', ExitCode::PRECONDITION);
        }
        if (!in_array($type, ['DATABASE', 'FILES', 'FULL'], true)) {
            throw new AgentError('lock_invalid', 'execution lock type is invalid', ExitCode::PRECONDITION);
        }
        return ['job_id' => $jobId, 'token' => $token, 'created_at' => $createdAt, 'type' => $type];
    }

    /** @return array{job_id: string, token: string, created_at: string, type: string} */
    public function assertLockOwned(string $jobId, string $token): array
    {
        if (!Uuid::isValid($jobId) || preg_match('/^[0-9a-f]{64}$/', $token) !== 1) {
            throw new AgentError('lock_not_owned', 'lock ownership proof is invalid', ExitCode::LOCK_BUSY);
        }
        $lock = $this->readLock();
        if (!hash_equals($lock['job_id'], $jobId) || !hash_equals($lock['token'], $token)) {
            throw new AgentError('lock_not_owned', 'lock ownership proof does not match', ExitCode::LOCK_BUSY);
        }
        return $lock;
    }

    public function releaseLock(string $jobId, string $token): void
    {
        $this->assertLockOwned($jobId, $token);
        $lockDir = $this->lockDir();
        $this->removeOwnedFiles($lockDir, ['job_id', 'token', 'created_at', 'type']);
        $entries = @scandir($lockDir);
        if (!is_array($entries) || count(array_diff($entries, ['.', '..'])) !== 0) {
            throw new AgentError('cleanup_failed', 'lock directory contains unexpected entries', ExitCode::ERROR);
        }
        if (!@rmdir($lockDir)) {
            throw new AgentError('cleanup_failed', 'unable to release execution lock', ExitCode::ERROR);
        }
    }

    public function createJobDirectories(string $jobId): void
    {
        $this->assertJobId($jobId);
        $created = [];
        try {
            foreach ([$this->jobDir($jobId), $this->workDir($jobId), $this->stagingDir($jobId)] as $directory) {
                if (file_exists($directory) || is_link($directory)) {
                    throw new AgentError('job_exists', 'job directories already exist', ExitCode::CONFLICT);
                }
                if (!@mkdir($directory, 0700)) {
                    throw new AgentError('state_write_failed', 'unable to create job directory', ExitCode::ERROR);
                }
                $created[] = $directory;
                @chmod($directory, 0700);
                FileUtil::assertPrivateDirectory($directory);
            }
        } catch (\Throwable $error) {
            foreach (array_reverse($created) as $directory) {
                @rmdir($directory);
            }
            throw $error;
        }
    }

    /** @param array<string, mixed> $state */
    public function writeState(string $jobId, array $state): void
    {
        $this->assertJobId($jobId);
        $encoded = CanonicalJson::encodeDataDocument($state, 24);
        if (strlen($encoded) > 2097152) {
            throw new AgentError('state_write_failed', 'job state exceeds the private limit', ExitCode::ERROR);
        }
        FileUtil::atomicWrite($this->statePath($jobId), $encoded, 0600);
    }

    /** @return array<string, mixed> */
    public function readState(string $jobId): array
    {
        $this->assertJobId($jobId);
        $raw = FileUtil::readLimited($this->statePath($jobId), 2097152, 'state_invalid');
        $data = CanonicalJson::decodeDataExact($raw, 2097152, 24);
        if (!is_array($data) || !isset($data['job_id'], $data['state']) || $data['job_id'] !== $jobId) {
            throw new AgentError('state_invalid', 'job state is invalid', ExitCode::ERROR);
        }
        return $data;
    }

    /**
     * @param list<string> $expected
     * @param array<string, mixed> $updates
     * @return array<string, mixed>
     */
    public function transition(string $jobId, array $expected, string $newState, array $updates = []): array
    {
        $state = $this->readState($jobId);
        if (!in_array($state['state'], $expected, true)) {
            throw new AgentError('state_conflict', 'job state transition is not allowed', ExitCode::CONFLICT);
        }
        $state = array_merge($state, $updates);
        $state['state'] = $newState;
        $state['updated_at'] = Clock::nowUtc();
        $this->writeState($jobId, $state);
        return $state;
    }

    public function assertJobId(string $jobId): void
    {
        if (!Uuid::isValid($jobId)) {
            throw new AgentError('job_invalid', 'job identifier is invalid', ExitCode::USAGE);
        }
    }

    public function lockDir(): string
    {
        return $this->config->stateRoot() . '/run.lock';
    }

    public function jobDir(string $jobId): string
    {
        $this->assertJobId($jobId);
        return $this->config->stateRoot() . '/jobs/' . $jobId;
    }

    public function statePath(string $jobId): string
    {
        return $this->jobDir($jobId) . '/state.json';
    }

    public function workDir(string $jobId): string
    {
        $this->assertJobId($jobId);
        return $this->config->workRoot() . '/' . $jobId;
    }

    public function stagingDir(string $jobId): string
    {
        $this->assertJobId($jobId);
        return $this->config->stagingRoot() . '/' . $jobId;
    }

    /** @param list<string> $names */
    private function removeOwnedFiles(string $directory, array $names): void
    {
        $directory = PathGuard::assertExistingDirectory($directory, 'cleanup_failed');
        foreach ($names as $name) {
            $path = $directory . '/' . $name;
            if (is_link($path)) {
                throw new AgentError('cleanup_refused_symlink', 'cleanup refuses symbolic links', ExitCode::ERROR);
            }
            if (file_exists($path)) {
                if (!is_file($path) || !@unlink($path)) {
                    throw new AgentError('cleanup_failed', 'unable to remove owned lock file', ExitCode::ERROR);
                }
            }
        }
    }
}
