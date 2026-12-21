<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Config;

use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\ExitCode;
use BackupSentinel\Agent\Support\Utf8;

final class DatabaseOptions
{
    private const ALLOWED_KEYS = ['host', 'user', 'password', 'port', 'socket'];

    /** @param array<string, string> $values */
    private function __construct(private array $values)
    {
    }

    public static function parse(string $content): self
    {
        if (strlen($content) > 65536 || !Utf8::validate($content)) {
            throw new AgentError('database_options_invalid', 'database options file is invalid', ExitCode::CONFIG);
        }
        $content = str_replace("\r\n", "\n", $content);
        $lines = explode("\n", $content);
        $seenSection = false;
        $values = [];
        foreach ($lines as $line) {
            if (preg_match('/[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]/', $line) === 1) {
                throw new AgentError('database_options_invalid', 'control character in database options', ExitCode::CONFIG);
            }
            $trimmed = trim($line);
            if ($trimmed === '' || str_starts_with($trimmed, '#') || str_starts_with($trimmed, ';')) {
                continue;
            }
            if ($trimmed === '[client]') {
                if ($seenSection) {
                    throw new AgentError('database_options_invalid', 'duplicate section in database options', ExitCode::CONFIG);
                }
                $seenSection = true;
                continue;
            }
            if (str_starts_with($trimmed, '[')) {
                throw new AgentError('database_options_invalid', 'unsupported section in database options', ExitCode::CONFIG);
            }
            if (!$seenSection || str_starts_with($line, ' ') || str_starts_with($line, "\t")) {
                throw new AgentError('database_options_invalid', 'option outside [client] section', ExitCode::CONFIG);
            }
            if (substr_count($line, '=') < 1) {
                throw new AgentError('database_options_invalid', 'invalid option line', ExitCode::CONFIG);
            }
            [$key, $value] = explode('=', $line, 2);
            if (preg_match('/^[a-z][a-z0-9_-]*$/', $key) !== 1 || !in_array($key, self::ALLOWED_KEYS, true)) {
                throw new AgentError('database_options_invalid', 'option directive not allowed', ExitCode::CONFIG);
            }
            if (array_key_exists($key, $values)) {
                throw new AgentError('database_options_invalid', 'duplicate option in database options', ExitCode::CONFIG);
            }
            if ($value === '' || $value !== trim($value) || preg_match('/^[A-Za-z0-9._:@+\/,=-]{1,256}$/', $value) !== 1) {
                throw new AgentError('database_options_invalid', 'option value is outside the strict profile', ExitCode::CONFIG);
            }
            if ($key === 'port') {
                $port = filter_var($value, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1, 'max_range' => 65535]]);
                if ($port === false) {
                    throw new AgentError('database_options_invalid', 'invalid database port', ExitCode::CONFIG);
                }
            }
            $values[$key] = $value;
        }
        if (!$seenSection || !isset($values['user'], $values['password'])) {
            throw new AgentError('database_options_invalid', 'database options require [client], user and password', ExitCode::CONFIG);
        }
        return new self($values);
    }

    public function connectReadOnly(string $database): \PDO
    {
        if (preg_match('/^[A-Za-z0-9_]{1,64}$/', $database) !== 1) {
            throw new AgentError('config_invalid', 'invalid database name', ExitCode::CONFIG);
        }
        if (!extension_loaded('pdo_mysql')) {
            throw new AgentError(
                'database_inventory_unavailable',
                'PDO MySQL is required to generate the pilot database inventory',
                ExitCode::PRECONDITION,
            );
        }
        if (isset($this->values['socket'])) {
            $dsn = 'mysql:unix_socket=' . $this->values['socket'] . ';dbname=' . $database . ';charset=utf8mb4';
        } else {
            $host = $this->values['host'] ?? 'localhost';
            $dsn = 'mysql:host=' . $host;
            if (isset($this->values['port'])) {
                $dsn .= ';port=' . $this->values['port'];
            }
            $dsn .= ';dbname=' . $database . ';charset=utf8mb4';
        }
        try {
            $pdo = new \PDO(
                $dsn,
                $this->values['user'],
                $this->values['password'],
                [
                    \PDO::ATTR_ERRMODE => \PDO::ERRMODE_EXCEPTION,
                    \PDO::ATTR_DEFAULT_FETCH_MODE => \PDO::FETCH_NUM,
                    \PDO::ATTR_EMULATE_PREPARES => false,
                    \PDO::ATTR_TIMEOUT => 10,
                ],
            );
            $pdo->query('SET SESSION TRANSACTION READ ONLY');
            return $pdo;
        } catch (\Throwable $error) {
            throw new AgentError(
                'database_inventory_connection_failed',
                'unable to connect with the configured read-only database account',
                ExitCode::PRECONDITION,
            );
        }
    }

    public function toPrivateContent(): string
    {
        $lines = ['[client]'];
        foreach (self::ALLOWED_KEYS as $key) {
            if (array_key_exists($key, $this->values)) {
                $lines[] = $key . '=' . $this->values[$key];
            }
        }
        return implode("\n", $lines) . "\n";
    }

    /** @return array{keys: list<string>} */
    public function summary(): array
    {
        $keys = [];
        foreach (self::ALLOWED_KEYS as $key) {
            if (array_key_exists($key, $this->values)) {
                $keys[] = $key;
            }
        }
        return ['keys' => $keys];
    }
}
