<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Database;

use BackupSentinel\Agent\Config\AgentConfig;
use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\Clock;
use BackupSentinel\Agent\Support\ExitCode;
use BackupSentinel\Agent\Support\FileUtil;
use BackupSentinel\Agent\Support\PathGuard;

final class DumpResult
{
    /**
     * @param array<string, mixed> $state
     * @return array<string, mixed>
     */
    public static function finalize(AgentConfig $config, string $jobId, string $workDir, string $stagingDir, array $state): array
    {
        $workDir = FileUtil::assertPrivateDirectory($workDir);
        $stagingDir = FileUtil::assertPrivateDirectory($stagingDir);
        $plan = DumpPlan::readPlan($workDir);
        if ($plan['JOB_ID'] !== $jobId || $plan['TYPE'] !== ($state['type'] ?? '')) {
            throw new AgentError('dump_result_invalid', 'dump plan does not match the active job', ExitCode::PRECONDITION);
        }
        if ($plan['DATABASE'] !== $config->database->name
            || $plan['OPTIONS_PROFILE'] !== $config->database->optionsProfile
            || $plan['DUMP_BINARY'] !== $config->database->dumpBinary
            || $plan['MAX_DUMP_BYTES'] !== (string) $config->database->maxDumpBytes
            || $plan['MAX_DURATION_SECONDS'] !== (string) $config->limits['max_duration_seconds']) {
            throw new AgentError('dump_result_invalid', 'dump plan does not match configuration', ExitCode::PRECONDITION);
        }
        $coverage = InventoryCoverage::verify($config);

        $exitRaw = trim(FileUtil::readLimited($workDir . '/' . DumpPlan::EXIT_FILE, 16, 'dump_result_invalid'));
        if ($exitRaw !== '0') {
            throw new AgentError('dump_exit_nonzero', 'database dump did not exit successfully', ExitCode::PRECONDITION);
        }
        $jobRaw = trim(FileUtil::readLimited($workDir . '/' . DumpPlan::JOB_FILE, 64, 'dump_result_invalid'));
        if ($jobRaw !== $jobId) {
            throw new AgentError('dump_result_invalid', 'dump job marker does not match the active job', ExitCode::PRECONDITION);
        }
        $stderrPath = $workDir . '/' . DumpPlan::STDERR_FILE;
        if (!is_file($stderrPath) || is_link($stderrPath)) {
            throw new AgentError('dump_result_invalid', 'dump stderr file is missing', ExitCode::PRECONDITION);
        }
        $stderrSize = (int) filesize($stderrPath);
        if ($stderrSize > 1048576) {
            throw new AgentError('dump_stderr_limit_exceeded', 'dump stderr exceeds the private bound', ExitCode::PRECONDITION);
        }
        $sqlPart = $workDir . '/' . DumpPlan::SQL_PART_FILE;
        $sqlPart = PathGuard::assertExistingFile($sqlPart, 'dump_result_invalid');
        $size = (int) filesize($sqlPart);
        if ($size <= 0 || $size > $config->database->maxDumpBytes) {
            throw new AgentError('dump_size_invalid', 'dump size is outside the configured bounds', ExitCode::PRECONDITION);
        }
        self::assertFinalMarker($sqlPart);
        $sha256 = FileUtil::hashFile($sqlPart);
        $sqlTarget = $stagingDir . '/database.sql';
        FileUtil::moveFile($sqlPart, $sqlTarget, 0600);
        $moveCheck = (int) filesize($sqlTarget);
        if ($moveCheck !== $size || FileUtil::hashFile($sqlTarget) !== $sha256) {
            throw new AgentError('dump_result_invalid', 'dump changed while finalizing', ExitCode::PRECONDITION);
        }
        return [
            'sql_file' => 'database.sql',
            'sql_size' => $size,
            'sql_sha256' => $sha256,
            'database_name' => $config->database->name,
            'options_profile' => $config->database->optionsProfile,
            'marker_valid' => true,
            'coverage' => $coverage,
            'captured_at' => Clock::nowUtc(),
        ];
    }

    public static function assertFinalMarker(string $path): void
    {
        $handle = @fopen($path, 'rb');
        if ($handle === false) {
            throw new AgentError('dump_result_invalid', 'unable to inspect dump marker', ExitCode::PRECONDITION);
        }
        $size = (int) filesize($path);
        $tailLength = min(4096, $size);
        $tail = '';
        if ($tailLength > 0) {
            if (@fseek($handle, -$tailLength, SEEK_END) !== 0) {
                @fclose($handle);
                throw new AgentError('dump_result_invalid', 'unable to seek dump file', ExitCode::PRECONDITION);
            }
            $tail = @fread($handle, $tailLength);
        }
        @fclose($handle);
        if (!is_string($tail) || !str_ends_with($tail, "\n")) {
            throw new AgentError('dump_marker_invalid', 'dump has no terminating newline marker', ExitCode::PRECONDITION);
        }
        $lines = explode("\n", rtrim($tail, "\n"));
        $last = end($lines);
        if (!is_string($last) || preg_match('/^-- Dump completed on \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/', $last) !== 1) {
            throw new AgentError('dump_marker_invalid', 'dump completion marker is missing or invalid', ExitCode::PRECONDITION);
        }
    }
}
