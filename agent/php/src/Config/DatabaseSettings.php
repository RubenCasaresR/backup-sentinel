<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Config;

final class DatabaseSettings
{
    /**
     * @param array<string, list<string>> $expectedObjects
     */
    public function __construct(
        public readonly bool $enabled,
        public readonly string $name,
        public readonly string $optionsFile,
        public readonly string $dumpBinary,
        public readonly string $optionsProfile,
        public readonly int $maxDumpBytes,
        public readonly array $expectedObjects,
        public readonly string $inventoryFile,
        public readonly bool $requireInnodb,
        public readonly ?DatabaseOptions $options,
    ) {
    }

    /** @return array<string, int> */
    public function expectedCounts(): array
    {
        $counts = [];
        foreach ($this->expectedObjects as $category => $objects) {
            $counts[$category] = count($objects);
        }
        return $counts;
    }
}
