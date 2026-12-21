<?php
declare(strict_types=1);

require dirname(__DIR__) . '/src/bootstrap.php';

use BackupSentinel\Agent\Config\ConfigLoader;
use BackupSentinel\Agent\Publish\SecurePublisher;
use BackupSentinel\Agent\State\JobStore;
use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\ExitCode;
use BackupSentinel\Agent\Support\PathGuard;

function failUsage(string $message): never
{
    fwrite(STDERR, json_encode(['error' => ['code' => 'usage_invalid', 'message' => $message]]) . "\n");
    exit(2);
}

/** @param list<string> $args @param list<string> $allowed @return array<string, string> */
function parseOptions(array $args, array $allowed): array
{
    $options = [];
    foreach ($args as $arg) {
        if (!str_starts_with($arg, '--')) {
            failUsage('options must use --key=value');
        }
        $position = strpos(substr($arg, 2), '=');
        if ($position === false) {
            failUsage('options must use --key=value');
        }
        $position += 2;
        $key = substr($arg, 2, $position - 2);
        $value = substr($arg, $position + 1);
        if (!in_array($key, $allowed, true) || array_key_exists($key, $options) || $value === '') {
            failUsage('invalid or duplicate option --' . $key);
        }
        $options[$key] = $value;
    }
    return $options;
}

function writeMarker(string $path): void
{
    $path = PathGuard::normalizeAbsolute($path, 'path_invalid');
    if (file_exists($path) || is_link($path)) {
        return;
    }
    if (@file_put_contents($path, "ready\n") === false) {
        throw new AgentError('internal_error', 'unable to write test marker', ExitCode::ERROR);
    }
    @chmod($path, 0600);
}

function emit(array $payload): never
{
    fwrite(STDOUT, json_encode($payload, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE) . "\n");
    exit(0);
}

try {
    $command = $argv[1] ?? '';
    $args = array_slice($argv, 2);
    if ($command === 'publish') {
        $options = parseOptions($args, [
            'config', 'job', 'free', 'fail_after', 'pause_after', 'pause_before_promote_ms',
            'interrupt_before_promote', 'pause_ms', 'marker',
        ]);
        if (!isset($options['config'], $options['job'])) {
            failUsage('publish requires --config and --job');
        }
        $config = ConfigLoader::load($options['config']);
        $store = new JobStore($config);
        $jobId = $options['job'];
        $state = $store->readState($jobId);

        $probe = null;
        if (isset($options['free'])) {
            if ($options['free'] === 'unavailable') {
                $probe = static fn (string $root): false => false;
            } elseif (preg_match('/^[0-9]{1,18}$/', $options['free']) === 1) {
                $freeBytes = (int) $options['free'];
                $probe = static fn (string $root): int => $freeBytes;
            } else {
                failUsage('free must be unavailable or a non-negative integer');
            }
        }

        $pauseMs = 0;
        if (isset($options['pause_ms'])) {
            if (preg_match('/^[0-9]{1,6}$/', $options['pause_ms']) !== 1) {
                failUsage('pause_ms must be an integer');
            }
            $pauseMs = (int) $options['pause_ms'];
        }
        if (isset($options['pause_after']) || isset($options['pause_before_promote_ms'])) {
            if (!isset($options['marker'])) {
                failUsage('pause options require --marker');
            }
        }
        $failAfter = $options['fail_after'] ?? null;
        $pauseAfter = $options['pause_after'] ?? null;
        $afterCopy = null;
        if ($failAfter !== null || $pauseAfter !== null) {
            $afterCopy = static function (string $name, string $destination) use (
                $failAfter,
                $pauseAfter,
                $pauseMs,
                $options,
            ): void {
                if ($failAfter !== null && $name === $failAfter) {
                    throw new AgentError('simulated_write_failed', 'simulated write failure after copy', ExitCode::ERROR);
                }
                if ($pauseAfter !== null && $name === $pauseAfter) {
                    writeMarker($options['marker']);
                    if ($pauseMs > 0) {
                        usleep($pauseMs * 1000);
                    }
                }
            };
        }
        $beforePromote = null;
        $interruptBeforePromote = isset($options['interrupt_before_promote']);
        if ($interruptBeforePromote) {
            if ($options['interrupt_before_promote'] !== '1') {
                failUsage('interrupt_before_promote must be 1');
            }
            if (isset($options['pause_before_promote_ms'])) {
                failUsage('interrupt and pause before promote are mutually exclusive');
            }
            $beforePromote = static function (string $candidate, string $target): void {
                throw new AgentError('simulated_interruption', 'simulated interruption before finalization', ExitCode::ERROR);
            };
        } elseif (isset($options['pause_before_promote_ms'])) {
            if (preg_match('/^[0-9]{1,6}$/', $options['pause_before_promote_ms']) !== 1) {
                failUsage('pause_before_promote_ms must be an integer');
            }
            $beforePromoteMs = (int) $options['pause_before_promote_ms'];
            $beforePromote = static function (string $candidate, string $target) use ($beforePromoteMs, $options): void {
                writeMarker($options['marker']);
                if ($beforePromoteMs > 0) {
                    usleep($beforePromoteMs * 1000);
                }
            };
        }

        $result = (new SecurePublisher($config, $probe, $afterCopy, $beforePromote))->publish($jobId, $state);
        emit([
            'ok' => true,
            'already_published' => $result['already_published'],
            'publication' => $result['publication'],
        ]);
    }
    if ($command === 'verify-published') {
        $options = parseOptions($args, ['config', 'job']);
        if (!isset($options['config'], $options['job'])) {
            failUsage('verify-published requires --config and --job');
        }
        $config = ConfigLoader::load($options['config']);
        $jobId = $options['job'];
        $state = (new JobStore($config))->readState($jobId);
        $publication = (new SecurePublisher($config))->verifyPublished($jobId, $state);
        emit(['ok' => true, 'publication' => $publication]);
    }
    failUsage('unknown command');
} catch (AgentError $error) {
    fwrite(STDERR, json_encode([
        'error' => ['code' => $error->errorCode, 'message' => $error->getMessage()],
    ]) . "\n");
    exit(1);
} catch (Throwable $error) {
    fwrite(STDERR, json_encode([
        'error' => ['code' => 'internal_error', 'message' => 'internal helper failure'],
    ]) . "\n");
    exit(1);
}
