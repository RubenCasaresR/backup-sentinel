<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Support;

final class Utf8
{
    public static function validate(string $value): bool
    {
        $length = strlen($value);
        $index = 0;
        while ($index < $length) {
            $first = ord($value[$index]);
            if ($first <= 0x7F) {
                $index++;
                continue;
            }
            if ($first >= 0xC2 && $first <= 0xDF) {
                $needed = 1;
                $codePoint = $first & 0x1F;
                $minimum = 0x80;
            } elseif ($first >= 0xE0 && $first <= 0xEF) {
                $needed = 2;
                $codePoint = $first & 0x0F;
                $minimum = 0x800;
            } elseif ($first >= 0xF0 && $first <= 0xF4) {
                $needed = 3;
                $codePoint = $first & 0x07;
                $minimum = 0x10000;
            } else {
                return false;
            }
            if ($index + $needed >= $length) {
                return false;
            }
            for ($offset = 1; $offset <= $needed; $offset++) {
                $byte = ord($value[$index + $offset]);
                if (($byte & 0xC0) !== 0x80) {
                    return false;
                }
                $codePoint = ($codePoint << 6) | ($byte & 0x3F);
            }
            if ($codePoint < $minimum || $codePoint > 0x10FFFF || ($codePoint >= 0xD800 && $codePoint <= 0xDFFF)) {
                return false;
            }
            $index += $needed + 1;
        }
        return true;
    }

    /** @return list<int> */
    public static function codePoints(string $value): array
    {
        if (!self::validate($value)) {
            throw new AgentError('json_invalid_utf8', 'invalid UTF-8 string');
        }
        $result = [];
        $length = strlen($value);
        $index = 0;
        while ($index < $length) {
            $first = ord($value[$index]);
            if ($first <= 0x7F) {
                $result[] = $first;
                $index++;
                continue;
            }
            if ($first <= 0xDF) {
                $needed = 1;
                $codePoint = $first & 0x1F;
            } elseif ($first <= 0xEF) {
                $needed = 2;
                $codePoint = $first & 0x0F;
            } else {
                $needed = 3;
                $codePoint = $first & 0x07;
            }
            for ($offset = 1; $offset <= $needed; $offset++) {
                $codePoint = ($codePoint << 6) | (ord($value[$index + $offset]) & 0x3F);
            }
            $result[] = $codePoint;
            $index += $needed + 1;
        }
        return $result;
    }

    public static function fromCodePoint(int $codePoint): string
    {
        if ($codePoint < 0 || $codePoint > 0x10FFFF || ($codePoint >= 0xD800 && $codePoint <= 0xDFFF)) {
            throw new AgentError('json_invalid_unicode', 'invalid Unicode code point');
        }
        if ($codePoint <= 0x7F) {
            return chr($codePoint);
        }
        if ($codePoint <= 0x7FF) {
            return chr(0xC0 | ($codePoint >> 6)) . chr(0x80 | ($codePoint & 0x3F));
        }
        if ($codePoint <= 0xFFFF) {
            return chr(0xE0 | ($codePoint >> 12))
                . chr(0x80 | (($codePoint >> 6) & 0x3F))
                . chr(0x80 | ($codePoint & 0x3F));
        }
        return chr(0xF0 | ($codePoint >> 18))
            . chr(0x80 | (($codePoint >> 12) & 0x3F))
            . chr(0x80 | (($codePoint >> 6) & 0x3F))
            . chr(0x80 | ($codePoint & 0x3F));
    }
}
