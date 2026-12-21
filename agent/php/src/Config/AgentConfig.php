<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Config;

final class AgentConfig
{
    /**
     * @param list<string> $webRoots
     * @param list<string> $allowedDirectories
     * @param list<string> $exclusions
     * @param array<string, int> $limits
     * @param array{symlink_policy: string, on_unreadable: string, on_changed: string} $policy
     */
    public function __construct(
        public readonly string $configPath,
        public readonly int $schemaVersion,
        public readonly string $configProfile,
        public readonly string $agentVersion,
        public readonly string $runtimeProfile,
        public readonly string $siteId,
        public readonly string $sourceId,
        public readonly string $agentId,
        public readonly string $privateRoot,
        public readonly array $webRoots,
        public readonly string $transferRoot,
        public readonly string $sourceRoot,
        public readonly array $allowedDirectories,
        public readonly array $exclusions,
        public readonly array $limits,
        public readonly array $policy,
        public readonly DatabaseSettings $database,
        public readonly string $auditLogFile,
        public readonly int $auditMaxBytes,
        public readonly ?CryptoConfig $crypto = null,
        public readonly ?string $publicationBackend = null,
    ) {
    }

    public function stateRoot(): string
    {
        return $this->privateRoot . '/state';
    }

    public function workRoot(): string
    {
        return $this->privateRoot . '/work';
    }

    public function stagingRoot(): string
    {
        return $this->privateRoot . '/staging';
    }

    public function logRoot(): string
    {
        return $this->privateRoot . '/logs';
    }

    /** @return array<string, mixed> */
    public function summary(): array
    {
        return [
            'schema_version' => $this->schemaVersion,
            'config_profile' => $this->configProfile,
            'agent_version' => $this->agentVersion,
            'runtime_profile' => $this->runtimeProfile,
            'publication_backend' => $this->publicationBackend,
            'site_id' => $this->siteId,
            'source_id' => $this->sourceId,
            'agent_id' => $this->agentId,
            'allowed_directories_count' => count($this->allowedDirectories),
            'exclusions_count' => count($this->exclusions),
            'web_roots_count' => count($this->webRoots),
            'limits' => $this->limits,
            'policy' => $this->policy,
            'database' => [
                'enabled' => $this->database->enabled,
                'name' => $this->database->name,
                'options_profile' => $this->database->optionsProfile,
                'expected_objects' => $this->database->expectedCounts(),
                'require_innodb' => $this->database->requireInnodb,
            ],
            'crypto' => $this->crypto === null ? null : [
                'encryption_key_id' => $this->crypto->encryptionKeyId,
                'signing_key_id' => $this->crypto->signingKeyId,
            ],
        ];
    }
}
