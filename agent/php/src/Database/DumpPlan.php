<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Database;

use BackupSentinel\Agent\Config\AgentConfig;
use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\ExitCode;
use BackupSentinel\Agent\Support\FileUtil;
use BackupSentinel\Agent\Support\PathGuard;

final class DumpPlan
{
    public const PLAN_FILE = 'dump-plan.env';
    public const OPTIONS_FILE = 'database.cnf';
    public const SQL_PART_FILE = 'dump.sql.part';
    public const EXIT_FILE = 'dump.exit';
    public const JOB_FILE = 'dump.job';
    public const STDERR_FILE = 'dump.stderr';

    public static function precheck(AgentConfig $config, string $type): void
    {
        if (!in_array($type, ['DATABASE', 'FILES', 'FULL'], true)) {
            throw new AgentError('usage_invalid', 'backup type is invalid', ExitCode::USAGE);
        }
        if ($type === 'DATABASE' || $type === 'FULL') {
            if (!$config->database->enabled) {
                throw new AgentError('database_disabled', 'database capture is disabled in configuration', ExitCode::CONFIG);
            }
            InventoryCoverage::verify($config);
        }
    }

    /** @return array<string, mixed> */
    public static function write(AgentConfig $config, string $jobId, string $workDir, string $type): array
    {
        self::precheck($config, $type);
        $database = $config->database;
        if (!$database->enabled || $database->options === null) {
            throw new AgentError('database_disabled', 'database capture is disabled in configuration', ExitCode::CONFIG);
        }
        $workDir = FileUtil::assertPrivateDirectory($workDir);
        $optionsFile = $workDir . '/' . self::OPTIONS_FILE;
        $planFile = $workDir . '/' . self::PLAN_FILE;
        FileUtil::atomicWrite($optionsFile, $database->options->toPrivateContent(), 0600, true);
        $values = [
            'SCHEMA_VERSION' => '1',
            'JOB_ID' => $jobId,
            'TYPE' => $type,
            'DATABASE' => $database->name,
            'OPTIONS_PROFILE' => $database->optionsProfile,
            'DUMP_BINARY' => $database->dumpBinary,
            'MAX_DUMP_BYTES' => (string) $database->maxDumpBytes,
            'MAX_DURATION_SECONDS' => (string) $config->limits['max_duration_seconds'],
            'DUMP_SQL_FILE' => self::SQL_PART_FILE,
            'DUMP_EXIT_FILE' => self::EXIT_FILE,
            'DUMP_JOB_FILE' => self::JOB_FILE,
            'DUMP_STDERR_FILE' => self::STDERR_FILE,
        ];
        $lines = [];
        foreach ($values as $key => $value) {
            if (preg_match('/[\r\n\x00]/', $value) === 1) {
                throw new AgentError('dump_plan_invalid', 'dump plan value contains a forbidden control character', ExitCode::ERROR);
            }
            $lines[] = $key . '=' . $value;
        }
        FileUtil::atomicWrite($planFile, implode("\n", $lines) . "\n", 0600, true);
        return [
            'database_name' => $database->name,
            'options_profile' => $database->optionsProfile,
            'dump_binary' => $database->dumpBinary,
            'max_dump_bytes' => $database->maxDumpBytes,
            'max_duration_seconds' => $config->limits['max_duration_seconds'],
            'expected_objects' => $database->expectedCounts(),
            'options_file' => PathGuard::basename($optionsFile),
            'plan_file' => PathGuard::basename($planFile),
        ];
    }

    /** @return array<string, string> */
    public static function readPlan(string $workDir): array
    {
        $path = $workDir . '/' . self::PLAN_FILE;
        $raw = FileUtil::readLimited($path, 8192, 'dump_plan_invalid');
        if ($raw === '' || !str_ends_with($raw, "\n")) {
            throw new AgentError('dump_plan_invalid', 'dump plan file is malformed', ExitCode::ERROR);
        }
        $values = [];
        foreach (explode("\n", rtrim($raw, "\n")) as $line) {
            $position = strpos($line, '=');
            if ($position === false || $position === 0) {
                throw new AgentError('dump_plan_invalid', 'dump plan line is malformed', ExitCode::ERROR);
            }
            $key = substr($line, 0, $position);
            $value = substr($line, $position + 1);
            if (preg_match('/^[A-Z][A-Z0-9_]{1,63}$/', $key) !== 1 || array_key_exists($key, $values)) {
                throw new AgentError('dump_plan_invalid', 'dump plan key is invalid', ExitCode::ERROR);
            }
            $values[$key] = $value;
        }
        $required = [
            'SCHEMA_VERSION', 'JOB_ID', 'TYPE', 'DATABASE', 'OPTIONS_PROFILE', 'DUMP_BINARY',
            'MAX_DUMP_BYTES', 'MAX_DURATION_SECONDS', 'DUMP_SQL_FILE', 'DUMP_EXIT_FILE',
            'DUMP_JOB_FILE', 'DUMP_STDERR_FILE',
        ];
        $actual = array_keys($values);
        sort($actual, SORT_STRING);
        sort($required, SORT_STRING);
        if ($actual !== $required || $values['SCHEMA_VERSION'] !== '1') {
            throw new AgentError('dump_plan_invalid', 'dump plan fields are invalid', ExitCode::ERROR);
        }
        if (!in_array($values['TYPE'], ['DATABASE', 'FULL'], true)
            || $values['DUMP_SQL_FILE'] !== self::SQL_PART_FILE
            || $values['DUMP_EXIT_FILE'] !== self::EXIT_FILE
            || $values['DUMP_JOB_FILE'] !== self::JOB_FILE
            || $values['DUMP_STDERR_FILE'] !== self::STDERR_FILE) {
            throw new AgentError('dump_plan_invalid', 'dump plan fixed values are invalid', ExitCode::ERROR);
        }
        return $values;
    }
}
