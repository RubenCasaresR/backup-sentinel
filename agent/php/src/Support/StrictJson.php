<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Support;

final class StrictJson
{
    private string $bytes;
    private int $length;
    private int $offset = 0;
    private int $maxDepth;
    private int $maxStringBytes;
    private int $maxKeys;
    private int $maxItems;

    private function __construct(string $bytes, int $maxDepth, int $maxStringBytes, int $maxKeys, int $maxItems)
    {
        $this->bytes = $bytes;
        $this->length = strlen($bytes);
        $this->maxDepth = $maxDepth;
        $this->maxStringBytes = $maxStringBytes;
        $this->maxKeys = $maxKeys;
        $this->maxItems = $maxItems;
    }

    public static function decode(
        string $json,
        int $maxBytes = 65536,
        int $maxDepth = 32,
        int $maxStringBytes = 8192,
        int $maxKeys = 256,
        int $maxItems = 1024,
    ): mixed {
        if (strlen($json) > $maxBytes) {
            throw new AgentError('json_size_exceeded', 'JSON document exceeds the configured limit');
        }
        if (str_starts_with($json, "\xEF\xBB\xBF")) {
            throw new AgentError('json_invalid_bom', 'JSON must not contain a BOM');
        }
        if ($json === '') {
            throw new AgentError('json_invalid', 'empty JSON document');
        }
        $parser = new self($json, $maxDepth, $maxStringBytes, $maxKeys, $maxItems);
        $parser->skipWhitespace();
        $value = $parser->parseValue(0);
        $parser->skipWhitespace();
        if ($parser->offset !== $parser->length) {
            throw new AgentError('json_trailing_data', 'unexpected data after JSON value');
        }
        return $value;
    }

    private function parseValue(int $depth): mixed
    {
        $this->skipWhitespace();
        if ($this->offset >= $this->length) {
            throw new AgentError('json_invalid', 'unexpected end of JSON');
        }
        $char = $this->bytes[$this->offset];
        return match ($char) {
            '{' => $this->parseObject($depth + 1),
            '[' => $this->parseArray($depth + 1),
            '"' => $this->parseString(),
            't' => $this->parseLiteral('true', true),
            'f' => $this->parseLiteral('false', false),
            'n' => $this->parseLiteral('null', null),
            '-', '0', '1', '2', '3', '4', '5', '6', '7', '8', '9' => $this->parseInteger(),
            default => throw new AgentError('json_invalid', 'unexpected JSON token'),
        };
    }

    private function parseObject(int $depth): JsonObject
    {
        if ($depth > $this->maxDepth) {
            throw new AgentError('json_depth_exceeded', 'JSON nesting depth exceeded');
        }
        $this->offset++;
        $this->skipWhitespace();
        $properties = [];
        $seen = [];
        if ($this->offset < $this->length && $this->bytes[$this->offset] === '}') {
            $this->offset++;
            return new JsonObject([]);
        }
        while (true) {
            $this->skipWhitespace();
            if ($this->offset >= $this->length || $this->bytes[$this->offset] !== '"') {
                throw new AgentError('json_invalid', 'object key must be a string');
            }
            $key = $this->parseString();
            $seenKey = 'k:' . $key;
            if (array_key_exists($seenKey, $seen)) {
                throw new AgentError('json_duplicate_key', 'duplicate JSON object key');
            }
            $seen[$seenKey] = true;
            if (count($properties) >= $this->maxKeys) {
                throw new AgentError('json_object_limit', 'too many keys in JSON object');
            }
            $this->skipWhitespace();
            if ($this->offset >= $this->length || $this->bytes[$this->offset] !== ':') {
                throw new AgentError('json_invalid', 'expected colon after object key');
            }
            $this->offset++;
            $properties[$key] = $this->parseValue($depth);
            $this->skipWhitespace();
            if ($this->offset >= $this->length) {
                throw new AgentError('json_invalid', 'unterminated JSON object');
            }
            $char = $this->bytes[$this->offset];
            if ($char === ',') {
                $this->offset++;
                continue;
            }
            if ($char === '}') {
                $this->offset++;
                return new JsonObject($properties);
            }
            throw new AgentError('json_invalid', 'expected comma or closing brace');
        }
    }

    /** @return list<mixed> */
    private function parseArray(int $depth): array
    {
        if ($depth > $this->maxDepth) {
            throw new AgentError('json_depth_exceeded', 'JSON nesting depth exceeded');
        }
        $this->offset++;
        $this->skipWhitespace();
        $items = [];
        if ($this->offset < $this->length && $this->bytes[$this->offset] === ']') {
            $this->offset++;
            return [];
        }
        while (true) {
            if (count($items) >= $this->maxItems) {
                throw new AgentError('json_array_limit', 'too many items in JSON array');
            }
            $items[] = $this->parseValue($depth);
            $this->skipWhitespace();
            if ($this->offset >= $this->length) {
                throw new AgentError('json_invalid', 'unterminated JSON array');
            }
            $char = $this->bytes[$this->offset];
            if ($char === ',') {
                $this->offset++;
                continue;
            }
            if ($char === ']') {
                $this->offset++;
                return $items;
            }
            throw new AgentError('json_invalid', 'expected comma or closing bracket');
        }
    }

    private function parseString(): string
    {
        if ($this->bytes[$this->offset] !== '"') {
            throw new AgentError('json_invalid', 'expected string');
        }
        $this->offset++;
        $result = '';
        while ($this->offset < $this->length) {
            $char = $this->bytes[$this->offset];
            if ($char === '"') {
                $this->offset++;
                if (strlen($result) > $this->maxStringBytes) {
                    throw new AgentError('json_string_limit', 'JSON string exceeds the configured limit');
                }
                if (!Utf8::validate($result)) {
                    throw new AgentError('json_invalid_utf8', 'invalid UTF-8 in JSON string');
                }
                return $result;
            }
            if ($char === '\\') {
                $this->offset++;
                $result .= $this->parseEscape();
            } elseif (ord($char) < 0x20) {
                throw new AgentError('json_invalid', 'unescaped control character in JSON string');
            } else {
                $result .= $char;
                $this->offset++;
            }
            if (strlen($result) > $this->maxStringBytes) {
                throw new AgentError('json_string_limit', 'JSON string exceeds the configured limit');
            }
        }
        throw new AgentError('json_invalid', 'unterminated JSON string');
    }

    private function parseEscape(): string
    {
        if ($this->offset >= $this->length) {
            throw new AgentError('json_invalid', 'unterminated JSON escape');
        }
        $escape = $this->bytes[$this->offset++];
        return match ($escape) {
            '"' => '"',
            '\\' => '\\',
            '/' => '/',
            'b' => "\x08",
            'f' => "\x0C",
            'n' => "\n",
            'r' => "\r",
            't' => "\t",
            'u' => $this->parseUnicodeEscape(),
            default => throw new AgentError('json_invalid', 'invalid JSON escape'),
        };
    }

    private function parseUnicodeEscape(): string
    {
        $first = $this->readHex4();
        if ($first >= 0xDC00 && $first <= 0xDFFF) {
            throw new AgentError('json_invalid_unicode', 'unexpected low surrogate');
        }
        if ($first >= 0xD800 && $first <= 0xDBFF) {
            if ($this->offset + 2 > $this->length || $this->bytes[$this->offset] !== '\\' || $this->bytes[$this->offset + 1] !== 'u') {
                throw new AgentError('json_invalid_unicode', 'missing low surrogate');
            }
            $this->offset += 2;
            $second = $this->readHex4();
            if ($second < 0xDC00 || $second > 0xDFFF) {
                throw new AgentError('json_invalid_unicode', 'invalid low surrogate');
            }
            $codePoint = 0x10000 + (($first - 0xD800) << 10) + ($second - 0xDC00);
            return Utf8::fromCodePoint($codePoint);
        }
        return Utf8::fromCodePoint($first);
    }

    private function readHex4(): int
    {
        if ($this->offset + 4 > $this->length) {
            throw new AgentError('json_invalid_unicode', 'truncated Unicode escape');
        }
        $hex = substr($this->bytes, $this->offset, 4);
        if (preg_match('/^[0-9A-Fa-f]{4}$/', $hex) !== 1) {
            throw new AgentError('json_invalid_unicode', 'invalid Unicode escape');
        }
        $this->offset += 4;
        return (int) hexdec($hex);
    }

    private function parseLiteral(string $literal, mixed $value): mixed
    {
        $length = strlen($literal);
        if (substr($this->bytes, $this->offset, $length) !== $literal) {
            throw new AgentError('json_invalid', 'invalid JSON literal');
        }
        $this->offset += $length;
        return $value;
    }

    private function parseInteger(): int
    {
        $start = $this->offset;
        $negative = false;
        if ($this->bytes[$this->offset] === '-') {
            $negative = true;
            $this->offset++;
            if ($this->offset >= $this->length) {
                throw new AgentError('json_invalid', 'invalid JSON number');
            }
        }
        $first = $this->bytes[$this->offset];
        if ($first === '0') {
            $this->offset++;
            if ($this->offset < $this->length && $this->isDigit($this->bytes[$this->offset])) {
                throw new AgentError('json_invalid', 'leading zero in JSON number');
            }
        } elseif ($first >= '1' && $first <= '9') {
            $this->offset++;
            while ($this->offset < $this->length && $this->isDigit($this->bytes[$this->offset])) {
                $this->offset++;
            }
        } else {
            throw new AgentError('json_invalid', 'invalid JSON number');
        }
        if ($this->offset < $this->length) {
            $next = $this->bytes[$this->offset];
            if ($next === '.' || $next === 'e' || $next === 'E') {
                throw new AgentError('json_number_not_integer', 'floating point numbers are not allowed');
            }
        }
        $digits = ltrim(substr($this->bytes, $start, $this->offset - $start), '-');
        if (strlen($digits) > 16) {
            throw new AgentError('json_integer_out_of_range', 'integer exceeds the canonical range');
        }
        $value = (int) $digits;
        if ($negative) {
            $value = -$value;
        }
        if ($value < -9007199254740991 || $value > 9007199254740991) {
            throw new AgentError('json_integer_out_of_range', 'integer exceeds the canonical range');
        }
        return $value;
    }

    private function isDigit(string $char): bool
    {
        return $char >= '0' && $char <= '9';
    }

    private function skipWhitespace(): void
    {
        while ($this->offset < $this->length) {
            $char = $this->bytes[$this->offset];
            if ($char === ' ' || $char === "\t" || $char === "\r" || $char === "\n") {
                $this->offset++;
                continue;
            }
            break;
        }
    }
}
