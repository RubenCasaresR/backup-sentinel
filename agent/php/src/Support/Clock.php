<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Support;

final class Clock
{
    public static function nowUtc(): string
    {
        return gmdate('Y-m-d\TH:i:s\Z');
    }

    public static function isUtcTimestamp(string $value): bool
    {
        if (preg_match('/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/', $value) !== 1) {
            return false;
        }
        $timestamp = strtotime($value);
        return $timestamp !== false && gmdate('Y-m-d\TH:i:s\Z', $timestamp) === $value;
    }
}
