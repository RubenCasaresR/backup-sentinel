<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Support;

final class JsonObject
{
    /** @param array<string, mixed> $properties */
    public function __construct(public array $properties = [])
    {
    }

    public function has(string $key): bool
    {
        return array_key_exists($key, $this->properties);
    }

    public function get(string $key): mixed
    {
        return array_key_exists($key, $this->properties) ? $this->properties[$key] : null;
    }

    /** @return array<string, mixed> */
    public function toArray(): array
    {
        $result = [];
        foreach ($this->properties as $key => $value) {
            $result[(string) $key] = self::valueToArray($value);
        }
        return $result;
    }

    private static function valueToArray(mixed $value): mixed
    {
        if ($value instanceof self) {
            return $value->toArray();
        }
        if (is_array($value)) {
            $result = [];
            foreach ($value as $key => $item) {
                $result[$key] = self::valueToArray($item);
            }
            return $result;
        }
        return $value;
    }
}
