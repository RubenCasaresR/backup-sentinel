<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Support;

final class ExitCode
{
    public const OK = 0;
    public const ERROR = 1;
    public const USAGE = 2;
    public const CONFIG = 3;
    public const LOCK_BUSY = 4;
    public const PRECONDITION = 5;
    public const NOT_FOUND = 6;
    public const CONFLICT = 7;
}
