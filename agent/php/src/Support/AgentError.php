<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Support;

use RuntimeException;

final class AgentError extends RuntimeException
{
    public function __construct(
        public readonly string $errorCode,
        string $message,
        public readonly int $exitCode = ExitCode::ERROR,
    ) {
        parent::__construct($message);
    }
}
