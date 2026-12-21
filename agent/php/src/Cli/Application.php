<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Cli;

use BackupSentinel\Agent\Audit\EventLog;
use BackupSentinel\Agent\Capability\CapabilityProbe;
use BackupSentinel\Agent\Config\AgentConfig;
use BackupSentinel\Agent\Config\ConfigLoader;
use BackupSentinel\Agent\Crypto\PackageSealer;
use BackupSentinel\Agent\Database\DatabaseInventory;
use BackupSentinel\Agent\Database\DumpPlan;
use BackupSentinel\Agent\Database\DumpResult;
use BackupSentinel\Agent\Files\SourcePlanner;
use BackupSentinel\Agent\Files\ZipCapture;
use BackupSentinel\Agent\Metadata\CaptureVerifier;
use BackupSentinel\Agent\Metadata\PrivateMetadata;
use BackupSentinel\Agent\Publish\SecurePublisher;
use BackupSentinel\Agent\State\JobStore;
use BackupSentinel\Agent\State\SequenceCounter;
use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\Clock;
use BackupSentinel\Agent\Support\ExitCode;
use BackupSentinel\Agent\Support\FileUtil;
use BackupSentinel\Agent\Support\StorageBudget;

final class Application
{
    private const OPTIONS = [
        'probe' => ['required' => [], 'optional' => ['config']],
        'db-inventory' => ['required' => ['config'], 'optional' => []],
        'prepare' => ['required' => ['config', 'type'], 'optional' => []],
        'run' => ['required' => ['config', 'type'], 'optional' => []],
        'finalize' => ['required' => ['config', 'job', 'token'], 'optional' => []],
        'seal' => ['required' => ['config', 'job', 'token', 'sequence'], 'optional' => []],
        'seal-auto' => ['required' => ['config', 'job', 'token'], 'optional' => []],
        'publish' => ['required' => ['config', 'job', 'token'], 'optional' => []],
        'resume-publish' => ['required' => ['config', 'job'], 'optional' => []],
        'fail' => ['required' => ['config', 'job', 'token'], 'optional' => ['reason']],
        'cleanup' => ['required' => ['config', 'job', 'token'], 'optional' => []],
        'verify' => ['required' => ['config', 'job'], 'optional' => []],
    ];

    /**
     * @param list<string> $args
     * @return array{exit: int, stdout: string, stderr: string}
     */
    public function execute(array $args): array
    {
        $log = null;
        $command = $args[0] ?? '';
        try {
            if (!is_string($command) || !array_key_exists($command, self::OPTIONS)) {
                throw new AgentError('usage_invalid', 'unknown or missing command', ExitCode::USAGE);
            }
            $options = $this->parseOptions($command, array_slice($args, 1), self::OPTIONS[$command]);
            if ($command === 'probe') {
                $config = isset($options['config']) ? ConfigLoader::load($options['config']) : null;
                return $this->success(CapabilityProbe::run($config));
            }
            $config = ConfigLoader::load($options['config']);
            $log = new EventLog($config);
            $payload = match ($command) {
                'db-inventory' => $this->handleDbInventory($config, $log),
                'prepare' => $this->handlePrepare($config, $options, $log, false),
                'run' => $this->handlePrepare($config, $options, $log, true),
                'finalize' => $this->handleFinalize($config, $options, $log),
                'seal' => $this->handleSeal($config, $options, $log),
                'seal-auto' => $this->handleSealAuto($config, $options, $log),
                'publish' => $this->handlePublish($config, $options, $log),
                'resume-publish' => $this->handleResumePublish($config, $options, $log),
                'fail' => $this->handleFail($config, $options, $log),
                'cleanup' => $this->handleCleanup($config, $options, $log),
                'verify' => $this->handleVerify($config, $options, $log),
                default => throw new AgentError('usage_invalid', 'unknown command', ExitCode::USAGE),
            };
            return $this->success($payload);
        } catch (AgentError $error) {
            if ($log instanceof EventLog) {
                try {
                    $log->record('command.failed', [
                        'command' => $command,
                        'error_code' => $error->errorCode,
                        'exit_code' => $error->exitCode,
                    ]);
                } catch (\Throwable) {
                }
            }
            return $this->failure($error);
        } catch (\Throwable) {
            if ($log instanceof EventLog) {
                try {
                    $log->record('command.failed', [
                        'command' => $command,
                        'error_code' => 'internal_error',
                        'exit_code' => ExitCode::ERROR,
                    ]);
                } catch (\Throwable) {
                }
            }
            return $this->failure(new AgentError('internal_error', 'unexpected internal failure', ExitCode::ERROR));
        }
    }

    /**
     * @return array<string, mixed>
     */
    private function handleDbInventory(AgentConfig $config, EventLog $log): array
    {
        $summary = DatabaseInventory::capture($config);
        $log->record('database.inventory_generated', [
            'inventory_profile' => $summary['inventory_profile'],
            'capture_scope' => $summary['capture_scope'],
            'objects_total' => array_sum($summary['objects_count']),
            'non_transactional_tables' => $summary['non_transactional_tables'],
            'expected_objects_match' => $summary['expected_objects_match'],
        ]);
        return array_merge(['ok' => true, 'command' => 'db-inventory'], $summary);
    }

    /**
     * @param array<string, string> $options
     * @return array<string, mixed>
     */
    private function handlePrepare(AgentConfig $config, array $options, EventLog $log, bool $oneShot): array
    {
        $type = $options['type'];
        if (!in_array($type, ['DATABASE', 'FILES', 'FULL'], true)) {
            throw new AgentError('usage_invalid', 'type must be DATABASE, FILES or FULL', ExitCode::USAGE);
        }
        if ($oneShot && $type !== 'FILES') {
            throw new AgentError(
                'wrapper_required',
                'database capture requires the POSIX wrapper for the external dump step',
                ExitCode::PRECONDITION,
            );
        }
        DumpPlan::precheck($config, $type);
        StorageBudget::assertAvailable($config, $type);
        $store = new JobStore($config);
        $lock = $store->acquireLock($type);
        $jobId = $lock['job_id'];
        $token = $lock['token'];
        $dirsCreated = false;
        try {
            $store->createJobDirectories($jobId);
            $dirsCreated = true;
            $now = Clock::nowUtc();
            $state = [
                'schema_version' => 1,
                'job_id' => $jobId,
                'type' => $type,
                'state' => JobStore::STATE_PREPARED,
                'created_at' => $now,
                'updated_at' => $now,
                'files' => null,
                'database' => null,
                'database_plan' => null,
                'metadata' => null,
            ];
            $store->writeState($jobId, $state);
            $log->record('job.prepared', ['job_id' => $jobId, 'type' => $type]);
            $workDir = $store->workDir($jobId);
            $stagingDir = $store->stagingDir($jobId);
            $current = JobStore::STATE_PREPARED;
            $filesSummary = null;
            $planSummary = null;

            if ($type === 'FILES' || $type === 'FULL') {
                $plan = (new SourcePlanner($config))->plan();
                $filesSummary = (new ZipCapture($config))->capture($jobId, $workDir, $stagingDir, $plan);
                $state = $store->transition($jobId, [$current], JobStore::STATE_FILES_CAPTURED, ['files' => $filesSummary]);
                $current = JobStore::STATE_FILES_CAPTURED;
                $log->record('files.captured', [
                    'job_id' => $jobId,
                    'files' => $filesSummary['files_count'],
                    'bytes' => $filesSummary['files_bytes'],
                    'consistent' => $filesSummary['consistent'],
                ]);
            }

            if ($type === 'DATABASE' || $type === 'FULL') {
                $planSummary = DumpPlan::write($config, $jobId, $workDir, $type);
                $state = $store->transition($jobId, [$current], JobStore::STATE_DUMP_PENDING, ['database_plan' => $planSummary]);
                $current = JobStore::STATE_DUMP_PENDING;
                $log->record('database.dump_planned', [
                    'job_id' => $jobId,
                    'database' => $planSummary['database_name'],
                    'options_profile' => $planSummary['options_profile'],
                ]);
            } else {
                $metadata = PrivateMetadata::write($config, $stagingDir, $jobId, $type, $state, $filesSummary, null);
                $state = $store->transition($jobId, [$current], JobStore::STATE_COMPLETE_PRIVATE, ['metadata' => $metadata]);
                $current = JobStore::STATE_COMPLETE_PRIVATE;
                $log->record('job.capture_complete_private', [
                    'job_id' => $jobId,
                    'type' => $type,
                    'publishable' => false,
                ]);
            }

            $payload = [
                'ok' => true,
                'command' => $oneShot ? 'run' : 'prepare',
                'job_id' => $jobId,
                'token' => $token,
                'type' => $type,
                'state' => $current,
                'runtime_profile' => $config->runtimeProfile,
                'files' => $state['files'],
                'database_plan' => $state['database_plan'],
                'metadata' => $state['metadata'],
            ];

            if ($oneShot) {
                $verify = (new CaptureVerifier($config))->verify($stagingDir, $jobId, $type, $state);
                $this->cleanupDirectories($store, $config, $jobId, $state, true);
                $store->releaseLock($jobId, $token);
                $log->record('job.cleanup', ['job_id' => $jobId, 'preserved' => true]);
                $payload['verify'] = $verify;
                $payload['cleaned'] = true;
            }
            return $payload;
        } catch (\Throwable $error) {
            $this->abortPrepare($store, $config, $jobId, $token, $dirsCreated, $log, $error);
            throw $error;
        }
    }

    /**
     * @param array<string, string> $options
     * @return array<string, mixed>
     */
    private function handleFinalize(AgentConfig $config, array $options, EventLog $log): array
    {
        $store = new JobStore($config);
        $jobId = $options['job'];
        $token = $options['token'];
        $lock = $store->assertLockOwned($jobId, $token);
        if (!in_array($lock['type'], ['DATABASE', 'FULL'], true)) {
            throw new AgentError('state_conflict', 'job type does not expect a database dump', ExitCode::CONFLICT);
        }
        $state = $store->readState($jobId);
        if (($state['state'] ?? null) !== JobStore::STATE_DUMP_PENDING || ($state['type'] ?? null) !== $lock['type']) {
            throw new AgentError('state_conflict', 'job is not waiting for database finalization', ExitCode::CONFLICT);
        }
        $workDir = $store->workDir($jobId);
        $stagingDir = $store->stagingDir($jobId);
        $result = DumpResult::finalize($config, $jobId, $workDir, $stagingDir, $state);
        try {
            $metadata = PrivateMetadata::write($config, $stagingDir, $jobId, $lock['type'], $state, $state['files'] ?? null, $result);
            $newState = $store->transition($jobId, [JobStore::STATE_DUMP_PENDING], JobStore::STATE_COMPLETE_PRIVATE, [
                'database' => $result,
                'metadata' => $metadata,
            ]);
        } catch (\Throwable $error) {
            try {
                $sqlTarget = $stagingDir . '/database.sql';
                $sqlPart = $workDir . '/dump.sql.part';
                if (is_file($sqlTarget) && !is_link($sqlTarget) && !file_exists($sqlPart) && !is_link($sqlPart)) {
                    FileUtil::moveFile($sqlTarget, $sqlPart, 0600);
                }
                $metadataPath = $stagingDir . '/' . PrivateMetadata::FILE_NAME;
                if (is_file($metadataPath) && !is_link($metadataPath)) {
                    @unlink($metadataPath);
                }
            } catch (\Throwable) {
            }
            throw $error;
        }
        $log->record('job.capture_complete_private', [
            'job_id' => $jobId,
            'type' => $lock['type'],
            'publishable' => false,
        ]);
        return [
            'ok' => true,
            'command' => 'finalize',
            'job_id' => $jobId,
            'type' => $lock['type'],
            'state' => $newState['state'],
            'files' => $newState['files'],
            'database' => $newState['database'],
            'metadata' => $newState['metadata'],
        ];
    }

    /**
     * @param array<string, string> $options
     * @return array<string, mixed>
     */
    private function handleSeal(AgentConfig $config, array $options, EventLog $log): array
    {
        $sequenceRaw = $options['sequence'];
        if (preg_match('/^[1-9][0-9]{0,15}$/', $sequenceRaw) !== 1) {
            throw new AgentError('usage_invalid', 'sequence must be a positive decimal integer', ExitCode::USAGE);
        }
        $sequence = (int) $sequenceRaw;
        if ($sequence < 1 || $sequence > 9007199254740991) {
            throw new AgentError('usage_invalid', 'sequence is outside the canonical integer range', ExitCode::USAGE);
        }
        if ($config->crypto === null) {
            throw new AgentError('crypto_not_configured', 'crypto configuration is required to seal a package', ExitCode::CONFIG);
        }
        return $this->sealOwnedJob($config, $options['job'], $options['token'], $sequence, $log, 'seal');
    }

    /**
     * @param array<string, string> $options
     * @return array<string, mixed>
     */
    private function handleSealAuto(AgentConfig $config, array $options, EventLog $log): array
    {
        if ($config->crypto === null) {
            throw new AgentError('crypto_not_configured', 'crypto configuration is required to seal a package', ExitCode::CONFIG);
        }
        $jobId = $options['job'];
        $token = $options['token'];
        $sequence = SequenceCounter::reserve($config, $jobId, $token);
        return $this->sealOwnedJob($config, $jobId, $token, $sequence, $log, 'seal-auto');
    }

    /** @return array<string, mixed> */
    private function sealOwnedJob(
        AgentConfig $config,
        string $jobId,
        string $token,
        int $sequence,
        EventLog $log,
        string $command,
    ): array {
        $store = new JobStore($config);
        $lock = $store->assertLockOwned($jobId, $token);
        $state = $store->readState($jobId);
        if (($state['state'] ?? null) !== JobStore::STATE_COMPLETE_PRIVATE
            || ($state['type'] ?? null) !== $lock['type']) {
            throw new AgentError('state_conflict', 'job is not a completed private capture matching the lock', ExitCode::CONFLICT);
        }
        $type = $lock['type'];
        $stagingDir = $store->stagingDir($jobId);
        (new CaptureVerifier($config))->verify($stagingDir, $jobId, $type, $state);
        $plaintextSizes = [];
        if ($type === 'FILES' || $type === 'FULL') {
            if (is_int($state['files']['files_zip_size'] ?? null)) {
                $plaintextSizes['FILES'] = $state['files']['files_zip_size'];
            }
        }
        if ($type === 'DATABASE' || $type === 'FULL') {
            if (is_int($state['database']['sql_size'] ?? null)) {
                $plaintextSizes['DATABASE'] = $state['database']['sql_size'];
            }
        }
        StorageBudget::assertSealingAvailable($config, $type, $plaintextSizes);
        $sealed = (new PackageSealer($config))->seal($jobId, $state, $sequence);
        $newState = $store->transition(
            $jobId,
            [JobStore::STATE_COMPLETE_PRIVATE],
            JobStore::STATE_SEALED_PRIVATE,
            ['sealed' => $sealed],
        );
        $log->record('job.sealed', [
            'job_id' => $jobId,
            'type' => $type,
            'sequence_number' => $sequence,
            'artifacts' => count($sealed['artifacts']),
            'manifest_sha256' => $sealed['manifest_sha256'],
            'encrypted' => true,
            'signed' => true,
            'publishable' => false,
        ]);
        return [
            'ok' => true,
            'command' => $command,
            'job_id' => $jobId,
            'type' => $type,
            'state' => $newState['state'],
            'sequence_number' => $sequence,
            'sealed' => $sealed,
            'metadata' => $newState['metadata'],
            'files' => $newState['files'],
            'database' => $newState['database'],
            'publishable' => false,
            'encrypted' => true,
            'signed' => true,
        ];
    }

    /**
     * @param array<string, string> $options
     * @return array<string, mixed>
     */
    private function handlePublish(AgentConfig $config, array $options, EventLog $log): array
    {
        $store = new JobStore($config);
        $jobId = $options['job'];
        $token = $options['token'];
        $lock = $store->assertLockOwned($jobId, $token);
        return $this->publishUnderLock($config, $store, $jobId, $lock['type'], $log, 'publish', false);
    }

    /**
     * Resume publication of an existing sealed package after cleanup released the original lock.
     *
     * @param array<string, string> $options
     * @return array<string, mixed>
     */
    private function handleResumePublish(AgentConfig $config, array $options, EventLog $log): array
    {
        $store = new JobStore($config);
        $jobId = $options['job'];
        $lock = $store->acquireExistingLock($jobId);
        try {
            return $this->publishUnderLock($config, $store, $jobId, $lock['type'], $log, 'resume-publish', true);
        } finally {
            $store->releaseLock($jobId, $lock['token']);
        }
    }

    /** @return array<string, mixed> */
    private function publishUnderLock(
        AgentConfig $config,
        JobStore $store,
        string $jobId,
        string $lockType,
        EventLog $log,
        string $command,
        bool $resumed,
    ): array {
        $state = $store->readState($jobId);
        if (($state['type'] ?? null) !== $lockType) {
            throw new AgentError('state_conflict', 'job state does not match lock type', ExitCode::CONFLICT);
        }
        $publisher = new SecurePublisher($config);
        if (($state['state'] ?? null) === JobStore::STATE_PUBLISHED) {
            $publication = $publisher->verifyPublished($jobId, $state);
            $this->recordPublished($log, $jobId, $lockType, true, $publication, $resumed);
            return $this->publishedPayload($jobId, $state, true, $publication, $command);
        }
        if (($state['state'] ?? null) !== JobStore::STATE_SEALED_PRIVATE) {
            throw new AgentError('state_conflict', 'job is not a sealed private package ready for publication', ExitCode::CONFLICT);
        }
        $result = $publisher->publish($jobId, $state);
        try {
            $newState = $store->transition(
                $jobId,
                [JobStore::STATE_SEALED_PRIVATE],
                JobStore::STATE_PUBLISHED,
                ['publication' => $result['publication']],
            );
        } catch (AgentError $error) {
            if ($error->errorCode !== 'state_conflict') {
                throw $error;
            }
            $current = $store->readState($jobId);
            if (($current['state'] ?? null) !== JobStore::STATE_PUBLISHED) {
                throw $error;
            }
            if (($current['type'] ?? null) !== $lockType) {
                throw $error;
            }
            $publication = $publisher->verifyPublished($jobId, $current);
            $already = (bool) $result['already_published'];
            $this->recordPublished($log, $jobId, $lockType, $already, $publication, $resumed);
            return $this->publishedPayload($jobId, $current, $already, $publication, $command);
        }
        $already = (bool) $result['already_published'];
        $this->recordPublished($log, $jobId, $lockType, $already, $newState['publication'], $resumed);
        return $this->publishedPayload($jobId, $newState, $already, $newState['publication'], $command);
    }

    /** @param array<string, mixed> $publication */
    private function recordPublished(
        EventLog $log,
        string $jobId,
        string $type,
        bool $alreadyPublished,
        array $publication,
        bool $resumed,
    ): void {
        $context = [
            'job_id' => $jobId,
            'type' => $type,
            'already_published' => $alreadyPublished,
            'sequence_number' => $publication['sequence_number'],
            'artifacts' => count($publication['artifacts']),
            'manifest_sha256' => $publication['manifest_sha256'],
            'backend' => $publication['backend'],
        ];
        if ($resumed) {
            $context['resumed'] = true;
        }
        $log->record('job.published', $context);
    }

    /**
     * @param array<string, mixed> $state
     * @param array<string, mixed>|null $publication
     * @return array<string, mixed>
     */
    private function publishedPayload(
        string $jobId,
        array $state,
        bool $alreadyPublished,
        ?array $publication = null,
        string $command = 'publish',
    ): array {
        return [
            'ok' => true,
            'command' => $command,
            'job_id' => $jobId,
            'type' => $state['type'],
            'state' => JobStore::STATE_PUBLISHED,
            'already_published' => $alreadyPublished,
            'publication' => $publication ?? ($state['publication'] ?? null),
            'sealed' => $state['sealed'] ?? null,
            'metadata' => $state['metadata'] ?? null,
            'files' => $state['files'] ?? null,
            'database' => $state['database'] ?? null,
            'publishable' => false,
            'encrypted' => true,
            'signed' => true,
        ];
    }

    /**
     * @param array<string, string> $options
     * @return array<string, mixed>
     */
    private function handleFail(AgentConfig $config, array $options, EventLog $log): array
    {
        $store = new JobStore($config);
        $jobId = $options['job'];
        $token = $options['token'];
        $reason = $options['reason'] ?? 'database_dump_failed';
        if (preg_match('/^[a-z][a-z0-9_]{1,63}$/', $reason) !== 1) {
            throw new AgentError('usage_invalid', 'fail reason must be a lowercase code', ExitCode::USAGE);
        }
        $lock = $store->assertLockOwned($jobId, $token);
        $state = $store->readState($jobId);
        if (($state['type'] ?? null) !== $lock['type']) {
            throw new AgentError('state_conflict', 'job state does not match lock type', ExitCode::CONFLICT);
        }
        if (($state['state'] ?? null) === JobStore::STATE_FAILED) {
            return [
                'ok' => true,
                'command' => 'fail',
                'job_id' => $jobId,
                'state' => JobStore::STATE_FAILED,
                'error' => $state['error'] ?? null,
                'idempotent' => true,
            ];
        }
        $allowed = [JobStore::STATE_PREPARED, JobStore::STATE_FILES_CAPTURED, JobStore::STATE_DUMP_PENDING];
        if (!in_array($state['state'] ?? null, $allowed, true)) {
            throw new AgentError('state_conflict', 'completed private capture cannot be marked failed', ExitCode::CONFLICT);
        }
        $error = ['code' => $reason, 'message' => 'database dump step failed before finalization'];
        $newState = $store->transition($jobId, $allowed, JobStore::STATE_FAILED, ['error' => $error]);
        $log->record('job.failed', ['job_id' => $jobId, 'reason' => $reason]);
        return [
            'ok' => true,
            'command' => 'fail',
            'job_id' => $jobId,
            'state' => $newState['state'],
            'error' => $error,
        ];
    }

    /**
     * @param array<string, string> $options
     * @return array<string, mixed>
     */
    private function handleCleanup(AgentConfig $config, array $options, EventLog $log): array
    {
        $store = new JobStore($config);
        $jobId = $options['job'];
        $token = $options['token'];
        $store->assertLockOwned($jobId, $token);
        $state = $store->readState($jobId);
        $preservable = [JobStore::STATE_COMPLETE_PRIVATE, JobStore::STATE_SEALED_PRIVATE, JobStore::STATE_PUBLISHED];
        if (!in_array($state['state'] ?? null, array_merge($preservable, [JobStore::STATE_FAILED]), true)) {
            throw new AgentError('state_conflict', 'only completed private, published or failed jobs can be cleaned up', ExitCode::CONFLICT);
        }
        $verifySummary = null;
        if (in_array($state['state'], $preservable, true)) {
            $verifySummary = (new CaptureVerifier($config))->verify($store->stagingDir($jobId), $jobId, $state['type'], $state);
            if ($state['state'] === JobStore::STATE_PUBLISHED) {
                $verifySummary['publication'] = (new SecurePublisher($config))->verifyPublished($jobId, $state);
            }
        }
        $preserved = in_array($state['state'], $preservable, true);
        $this->cleanupDirectories($store, $config, $jobId, $state, $preserved);
        $state['cleanup'] = ['cleaned_at' => Clock::nowUtc(), 'artifacts_preserved' => $preserved];
        $state['updated_at'] = Clock::nowUtc();
        $store->writeState($jobId, $state);
        $store->releaseLock($jobId, $token);
        $log->record('job.cleanup', ['job_id' => $jobId, 'preserved' => $preserved]);
        return [
            'ok' => true,
            'command' => 'cleanup',
            'job_id' => $jobId,
            'state' => $state['state'],
            'artifacts_preserved' => $preserved,
            'verify' => $verifySummary,
            'lock_released' => true,
        ];
    }

    /**
     * @param array<string, string> $options
     * @return array<string, mixed>
     */
    private function handleVerify(AgentConfig $config, array $options, EventLog $log): array
    {
        $store = new JobStore($config);
        $jobId = $options['job'];
        $store->assertJobId($jobId);
        $state = $store->readState($jobId);
        if (!in_array($state['state'] ?? null, [
            JobStore::STATE_COMPLETE_PRIVATE,
            JobStore::STATE_SEALED_PRIVATE,
            JobStore::STATE_PUBLISHED,
        ], true)) {
            throw new AgentError('state_conflict', 'job is not a completed private capture', ExitCode::CONFLICT);
        }
        $summary = (new CaptureVerifier($config))->verify($store->stagingDir($jobId), $jobId, $state['type'], $state);
        if ($state['state'] === JobStore::STATE_PUBLISHED) {
            $summary['publication'] = (new SecurePublisher($config))->verifyPublished($jobId, $state);
        }
        $log->record('job.verify', ['job_id' => $jobId, 'verified' => true]);
        return [
            'ok' => true,
            'command' => 'verify',
            'job_id' => $jobId,
            'state' => $state['state'],
            'verification' => $summary,
        ];
    }

    private function cleanupDirectories(JobStore $store, AgentConfig $config, string $jobId, array $state, bool $preserveStaging): void
    {
        $workRoot = FileUtil::assertPrivateDirectory($config->workRoot());
        $workDir = $store->workDir($jobId);
        if (file_exists($workDir) || is_link($workDir)) {
            FileUtil::removeOwnedTree($workDir, $workRoot);
        }
        if (!$preserveStaging) {
            $stagingRoot = FileUtil::assertPrivateDirectory($config->stagingRoot());
            $stagingDir = $store->stagingDir($jobId);
            if (file_exists($stagingDir) || is_link($stagingDir)) {
                FileUtil::removeOwnedTree($stagingDir, $stagingRoot);
            }
        }
        unset($state);
    }

    private function abortPrepare(
        JobStore $store,
        AgentConfig $config,
        string $jobId,
        string $token,
        bool $dirsCreated,
        EventLog $log,
        \Throwable $error,
    ): void {
        try {
            $state = null;
            if ($dirsCreated) {
                try {
                    $state = $store->readState($jobId);
                } catch (\Throwable) {
                    $state = null;
                }
                if (is_array($state) && ($state['state'] ?? null) !== JobStore::STATE_COMPLETE_PRIVATE) {
                    $code = $error instanceof AgentError ? $error->errorCode : 'internal_error';
                    $state['state'] = JobStore::STATE_FAILED;
                    $state['error'] = ['code' => $code, 'message' => 'prepare failed before private capture completed'];
                    $state['updated_at'] = Clock::nowUtc();
                    try {
                        $store->writeState($jobId, $state);
                        $log->record('job.failed', ['job_id' => $jobId, 'reason' => $code]);
                    } catch (\Throwable) {
                    }
                    $preserve = false;
                } else {
                    $preserve = true;
                }
                try {
                    $this->cleanupDirectories($store, $config, $jobId, $state ?? [], $preserve);
                } catch (\Throwable) {
                }
            }
            try {
                $store->releaseLock($jobId, $token);
            } catch (\Throwable) {
            }
        } catch (\Throwable) {
            // The original error is reported; an unreleased lock requires manual recovery.
        }
    }

    /**
     * @param list<string> $tokens
     * @param array{required: list<string>, optional: list<string>} $spec
     * @return array<string, string>
     */
    private function parseOptions(string $command, array $tokens, array $spec): array
    {
        $allowed = array_merge($spec['required'], $spec['optional']);
        $options = [];
        foreach ($tokens as $token) {
            if (!is_string($token) || !str_starts_with($token, '--')) {
                throw new AgentError('usage_invalid', 'positional arguments are not accepted', ExitCode::USAGE);
            }
            $trimmed = substr($token, 2);
            $position = strpos($trimmed, '=');
            if ($position === false || $position === 0) {
                throw new AgentError('usage_invalid', 'options must use --key=value', ExitCode::USAGE);
            }
            $key = substr($trimmed, 0, $position);
            $value = substr($trimmed, $position + 1);
            if (preg_match('/^[a-z][a-z0-9_]{0,31}$/', $key) !== 1 || !in_array($key, $allowed, true)) {
                throw new AgentError('usage_invalid', 'unknown option for ' . $command, ExitCode::USAGE);
            }
            if (array_key_exists($key, $options)) {
                throw new AgentError('usage_invalid', 'duplicate option: --' . $key, ExitCode::USAGE);
            }
            if ($value === '' || strlen($value) > 4096 || preg_match('/[\x00-\x1F\x7F]/', $value) === 1) {
                throw new AgentError('usage_invalid', 'invalid option value: --' . $key, ExitCode::USAGE);
            }
            $options[$key] = $value;
        }
        foreach ($spec['required'] as $required) {
            if (!array_key_exists($required, $options)) {
                throw new AgentError('usage_invalid', 'missing required option: --' . $required, ExitCode::USAGE);
            }
        }
        return $options;
    }

    /** @param array<string, mixed> $payload */
    private function success(array $payload): array
    {
        return ['exit' => ExitCode::OK, 'stdout' => $this->encode($payload), 'stderr' => ''];
    }

    private function failure(AgentError $error): array
    {
        return [
            'exit' => $error->exitCode,
            'stdout' => '',
            'stderr' => $this->encode(['error' => ['code' => $error->errorCode, 'message' => $error->getMessage()]]),
        ];
    }

    /** @param array<string, mixed> $payload */
    private function encode(array $payload): string
    {
        $encoded = json_encode($payload, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
        if (!is_string($encoded)) {
            return "{\"error\":{\"code\":\"internal_error\",\"message\":\"unable to encode response\"}}\n";
        }
        return $encoded . "\n";
    }
}
