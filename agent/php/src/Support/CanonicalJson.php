<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Support;

final class CanonicalJson
{
    public const PROFILE = 'backup-sentinel-canonical-json/1';
    public const MAX_SAFE_INTEGER = 9007199254740991;

    public static function encode(mixed $value, int $maxDepth = 32): string
    {
        return self::encodeValue($value, 0, $maxDepth);
    }

    public static function encodeDocument(mixed $value, int $maxDepth = 32): string
    {
        return self::encode($value, $maxDepth) . "\n";
    }

    public static function decodeExact(string $bytes, int $maxBytes = 65536, int $maxDepth = 32): mixed
    {
        $value = StrictJson::decode($bytes, $maxBytes, $maxDepth);
        if (self::encodeDocument($value, $maxDepth) !== $bytes) {
            throw new AgentError('json_not_canonical', 'JSON bytes are not in canonical form');
        }
        return $value;
    }

    public static function encodeData(mixed $value, int $maxDepth = 32): string
    {
        return self::encode(self::normalize($value), $maxDepth);
    }

    public static function encodeDataDocument(mixed $value, int $maxDepth = 32): string
    {
        return self::encodeData($value, $maxDepth) . "\n";
    }

    public static function decodeDataExact(string $bytes, int $maxBytes = 65536, int $maxDepth = 32): mixed
    {
        $value = StrictJson::decode($bytes, $maxBytes, $maxDepth);
        if (self::encodeDocument($value, $maxDepth) !== $bytes) {
            throw new AgentError('json_not_canonical', 'JSON bytes are not in canonical form');
        }
        return self::toData($value);
    }

    public static function normalize(mixed $value): mixed
    {
        if ($value instanceof JsonObject) {
            $properties = [];
            foreach ($value->properties as $key => $item) {
                $properties[$key] = self::normalize($item);
            }
            return new JsonObject($properties);
        }
        if (is_array($value)) {
            if (array_is_list($value)) {
                return array_map(static fn (mixed $item): mixed => self::normalize($item), $value);
            }
            $properties = [];
            foreach ($value as $key => $item) {
                $properties[(string) $key] = self::normalize($item);
            }
            return new JsonObject($properties);
        }
        return $value;
    }

    public static function toData(mixed $value): mixed
    {
        if ($value instanceof JsonObject) {
            $result = [];
            foreach ($value->properties as $key => $item) {
                $result[(string) $key] = self::toData($item);
            }
            return $result;
        }
        if (is_array($value)) {
            return array_map(static fn (mixed $item): mixed => self::toData($item), $value);
        }
        return $value;
    }

    private static function encodeValue(mixed $value, int $depth, int $maxDepth): string
    {
        if ($depth > $maxDepth) {
            throw new AgentError('json_depth_exceeded', 'JSON nesting depth exceeded');
        }
        if ($value === null) {
            return 'null';
        }
        if (is_bool($value)) {
            return $value ? 'true' : 'false';
        }
        if (is_int($value)) {
            if ($value < -self::MAX_SAFE_INTEGER || $value > self::MAX_SAFE_INTEGER) {
                throw new AgentError('json_integer_out_of_range', 'integer exceeds the canonical range');
            }
            return (string) $value;
        }
        if (is_string($value)) {
            return self::encodeString($value);
        }
        if (is_array($value)) {
            if (!array_is_list($value)) {
                throw new AgentError('json_not_list', 'PHP arrays must be JSON lists');
            }
            $encoded = [];
            foreach ($value as $item) {
                $encoded[] = self::encodeValue($item, $depth + 1, $maxDepth);
            }
            return '[' . implode(',', $encoded) . ']';
        }
        if ($value instanceof JsonObject) {
            $properties = $value->properties;
            $keys = [];
            foreach ($properties as $key => $_) {
                $keys[] = (string) $key;
            }
            sort($keys, SORT_STRING);
            $encoded = [];
            foreach ($keys as $key) {
                $item = $properties[$key] ?? null;
                if (!array_key_exists($key, $properties) && array_key_exists((int) $key, $properties)) {
                    $item = $properties[(int) $key];
                }
                $encoded[] = self::encodeString($key) . ':' . self::encodeValue($item, $depth + 1, $maxDepth);
            }
            return '{' . implode(',', $encoded) . '}';
        }
        throw new AgentError('json_type_unsupported', 'unsupported value type for canonical JSON');
    }

    private static function encodeString(string $value): string
    {
        $result = '"';
        foreach (Utf8::codePoints($value) as $codePoint) {
            if ($codePoint === 0x22) {
                $result .= '\\"';
            } elseif ($codePoint === 0x5C) {
                $result .= '\\\\';
            } elseif ($codePoint === 0x08) {
                $result .= '\\b';
            } elseif ($codePoint === 0x09) {
                $result .= '\\t';
            } elseif ($codePoint === 0x0A) {
                $result .= '\\n';
            } elseif ($codePoint === 0x0C) {
                $result .= '\\f';
            } elseif ($codePoint === 0x0D) {
                $result .= '\\r';
            } elseif ($codePoint < 0x20 || $codePoint === 0x7F) {
                $result .= sprintf('\\u%04x', $codePoint);
            } elseif ($codePoint <= 0x7E) {
                $result .= chr($codePoint);
            } elseif ($codePoint <= 0xFFFF) {
                $result .= sprintf('\\u%04x', $codePoint);
            } else {
                $adjusted = $codePoint - 0x10000;
                $high = 0xD800 + ($adjusted >> 10);
                $low = 0xDC00 + ($adjusted & 0x3FF);
                $result .= sprintf('\\u%04x\\u%04x', $high, $low);
            }
        }
        return $result . '"';
    }
}
