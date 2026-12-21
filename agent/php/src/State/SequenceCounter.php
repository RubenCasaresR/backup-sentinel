<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\State;

use BackupSentinel\Agent\Config\AgentConfig;
use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\CanonicalJson;
use BackupSentinel\Agent\Support\ExitCode;
use BackupSentinel\Agent\Support\FileUtil;
use BackupSentinel\Agent\Support\JsonObject;
use BackupSentinel\Agent\Support\PathGuard;
use BackupSentinel\Agent\Support\Platform;
use BackupSentinel\Agent\Support\StrictJson;
use BackupSentinel\Agent\Support\Uuid;

final class SequenceCounter
{
    public const FILE_NAME = 'sequence.json';
    private const FIELDS = [
        'schema_version', 'site_id', 'source_id', 'agent_id', 'last_sequence', 'last_job_id',
    ];

    public static function reserve(AgentConfig $config, string $jobId, string $token): int
    {
        $store = new JobStore($config);
        $lock = $store->assertLockOwned($jobId, $token);
        $state = $store->readState($jobId);
        if (($state['state'] ?? null) !== JobStore::STATE_COMPLETE_PRIVATE
            || ($state['type'] ?? null) !== $lock['type']
            || ($state['job_id'] ?? null) !== $jobId) {
            throw new AgentError(
                'state_conflict',
                'sequence reservation requires the completed private capture under the active lock',
                ExitCode::CONFLICT,
            );
        }
        $stateRoot = FileUtil::assertPrivateDirectory($config->stateRoot(), 'sequence_state_invalid');
        $path = $stateRoot . '/' . self::FILE_NAME;
        PathGuard::assertNoSymlinkAncestors($path, 'sequence_state_invalid');
        $lastSequence = 0;
        $lastJobId = '';
        if (file_exists($path) || is_link($path)) {
            if (is_link($path) || !is_file($path)) {
                throw new AgentError('sequence_state_invalid', 'sequence state is not a regular file', ExitCode::PRECONDITION);
            }
            Platform::assertSecretFile($path, 'sequence_state_invalid');
            $raw = FileUtil::readLimited($path, 4096, 'sequence_state_invalid');
            $root = StrictJson::decode($raw, 4096, 8, 8192, 64, 64);
            if (!$root instanceof JsonObject) {
                throw new AgentError('sequence_state_invalid', 'sequence state must be a JSON object', ExitCode::PRECONDITION);
            }
            self::assertFields($root);
            if ($root->get('schema_version') !== 1
                || $root->get('site_id') !== $config->siteId
                || $root->get('source_id') !== $config->sourceId
                || $root->get('agent_id') !== $config->agentId) {
                throw new AgentError('sequence_state_invalid', 'sequence state identity mismatch', ExitCode::PRECONDITION);
            }
            $lastSequence = $root->get('last_sequence');
            $lastJobId = $root->get('last_job_id');
            if (!is_int($lastSequence) || $lastSequence < 0 || $lastSequence > CanonicalJson::MAX_SAFE_INTEGER
                || !is_string($lastJobId)) {
                throw new AgentError('sequence_state_invalid', 'sequence state values are invalid', ExitCode::PRECONDITION);
            }
            if ($lastSequence === 0 && $lastJobId !== '') {
                throw new AgentError('sequence_state_invalid', 'sequence state job marker is invalid', ExitCode::PRECONDITION);
            }
            if ($lastSequence > 0 && !Uuid::isValid($lastJobId)) {
                throw new AgentError('sequence_state_invalid', 'sequence state job identifier is invalid', ExitCode::PRECONDITION);
            }
        }
        if ($lastJobId === $jobId) {
            return $lastSequence;
        }
        if ($lastSequence >= CanonicalJson::MAX_SAFE_INTEGER) {
            throw new AgentError('sequence_exhausted', 'monotonic sequence space is exhausted', ExitCode::PRECONDITION);
        }
        $next = $lastSequence + 1;
        $updated = [
            'schema_version' => 1,
            'site_id' => $config->siteId,
            'source_id' => $config->sourceId,
            'agent_id' => $config->agentId,
            'last_sequence' => $next,
            'last_job_id' => $jobId,
        ];
        try {
            FileUtil::atomicWrite($path, CanonicalJson::encodeDataDocument($updated, 8), 0600);
        } catch (AgentError $error) {
            throw new AgentError('sequence_state_invalid', 'unable to persist the monotonic sequence state', ExitCode::ERROR);
        }
        return $next;
    }

    private static function assertFields(JsonObject $root): void
    {
        $actual = array_map('strval', array_keys($root->properties));
        $expected = self::FIELDS;
        sort($actual, SORT_STRING);
        sort($expected, SORT_STRING);
        if ($actual !== $expected) {
            throw new AgentError('sequence_state_invalid', 'sequence state fields are invalid', ExitCode::PRECONDITION);
        }
    }
}
