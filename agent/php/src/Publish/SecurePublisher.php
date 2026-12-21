<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Publish;

use BackupSentinel\Agent\Config\AgentConfig;
use BackupSentinel\Agent\Crypto\PackageVerifier;
use BackupSentinel\Agent\Crypto\Signer;
use BackupSentinel\Agent\Manifest\ManifestValidator;
use BackupSentinel\Agent\Metadata\CaptureVerifier;
use BackupSentinel\Agent\State\JobStore;
use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\CanonicalJson;
use BackupSentinel\Agent\Support\Clock;
use BackupSentinel\Agent\Support\ExitCode;
use BackupSentinel\Agent\Support\FileUtil;
use BackupSentinel\Agent\Support\PathGuard;
use BackupSentinel\Agent\Support\Platform;
use BackupSentinel\Agent\Support\StorageBudget;

final class SecurePublisher
{
    public const BACKEND = 'shared_directory_lab';
    public const PILOT_BACKEND = 'cpanel_private_directory_v1';
    private const CANDIDATE_PREFIX = '.publishing.';
    private const SUMMARY_FIELDS = [
        'backup_id', 'sequence_number', 'signing_key_id', 'encryption_key_id',
        'manifest_size', 'manifest_sha256', 'signature_size', 'signature_sha256',
        'artifacts', 'encrypted', 'signed', 'publishable',
    ];

    private readonly ?\Closure $freeSpaceProbe;
    private readonly ?\Closure $afterCopy;
    private readonly ?\Closure $beforePromote;

    public function __construct(
        private readonly AgentConfig $config,
        ?callable $freeSpaceProbe = null,
        ?callable $afterCopy = null,
        ?callable $beforePromote = null,
    ) {
        $this->freeSpaceProbe = $freeSpaceProbe === null ? null : \Closure::fromCallable($freeSpaceProbe);
        $this->afterCopy = $afterCopy === null ? null : \Closure::fromCallable($afterCopy);
        $this->beforePromote = $beforePromote === null ? null : \Closure::fromCallable($beforePromote);
    }

    /**
     * @param array<string, mixed> $state
     * @return array{already_published: bool, publication: array<string, mixed>}
     */
    public function publish(string $jobId, array $state): array
    {
        $this->assertEnvironment();
        $store = new JobStore($this->config);
        $store->assertJobId($jobId);
        if (($state['job_id'] ?? null) !== $jobId) {
            throw new AgentError('state_conflict', 'publication state does not match the job', ExitCode::CONFLICT);
        }
        if (($state['state'] ?? null) !== JobStore::STATE_SEALED_PRIVATE) {
            throw new AgentError('state_conflict', 'job is not a sealed private package ready for publication', ExitCode::CONFLICT);
        }
        $type = $state['type'] ?? null;
        if (!is_string($type) || !in_array($type, ['DATABASE', 'FILES', 'FULL'], true)) {
            throw new AgentError('state_conflict', 'job type cannot be published', ExitCode::CONFLICT);
        }

        $stagingDir = FileUtil::assertPrivateDirectory($this->config->stagingRoot() . '/' . $jobId);
        $capture = (new CaptureVerifier($this->config))->verify($stagingDir, $jobId, $type, $state);
        $sealed = $capture['sealed'] ?? null;
        if (!is_array($sealed)) {
            throw self::packageFailure('private capture has no verified sealed package summary');
        }
        $source = $stagingDir . '/sealed';
        $expected = $this->expectedEntries($sealed);
        $this->inspectPackage($source, $expected);
        $packageBytes = $this->packageBytes($expected);

        StorageBudget::assertPublicationAvailable($this->config, $packageBytes, $this->probeFreeSpace());
        $this->assertSameFilesystem($this->config->stagingRoot(), $this->config->transferRoot);

        $readyPath = $this->readyRoot();
        if ($this->pathExistsNoFollow($readyPath)) {
            $existingReady = $this->ensureReadyDirectory($readyPath);
            $existingTarget = $existingReady . '/' . $jobId;
            if ($this->pathExistsNoFollow($existingTarget)) {
                return $this->reconcileExistingTarget($existingTarget, $jobId, $type, $sealed);
            }
        }

        $candidate = $stagingDir . '/' . self::CANDIDATE_PREFIX . $jobId . '.' . bin2hex(random_bytes(8));
        $cleanupCandidate = false;
        try {
            if ($this->pathExistsNoFollow($candidate)) {
                throw new AgentError('publication_write_failed', 'temporary publication directory already exists', ExitCode::ERROR);
            }
            if (!@mkdir($candidate, 0700)) {
                throw new AgentError('publication_write_failed', 'unable to create temporary publication directory', ExitCode::ERROR);
            }
            $cleanupCandidate = true;
            @chmod($candidate, 0700);
            try {
                $candidate = FileUtil::assertPrivateDirectory($candidate, 'publication_write_failed');
            } catch (AgentError $error) {
                throw new AgentError('publication_write_failed', 'temporary publication directory is insecure', ExitCode::ERROR);
            }

            foreach ($expected as $name => $spec) {
                $destination = $candidate . '/' . $name;
                $this->copyEntry($source . '/' . $name, $destination, $spec['size'], $spec['sha256']);
                if ($this->afterCopy !== null) {
                    ($this->afterCopy)($name, $destination);
                }
            }
            $this->inspectPackage($candidate, $expected);
            $candidateSealed = (new PackageVerifier())->verify(
                $this->config,
                $candidate,
                $jobId,
                $type,
                (int) $sealed['sequence_number'],
            );
            if (!self::sameSealedSummary($candidateSealed, $sealed)) {
                throw self::publicationFailure('temporary publication package does not match the sealed summary');
            }

            $readyRoot = $this->ensureReadyDirectory($readyPath);
            $this->assertSameFilesystem($candidate, $readyRoot);
            $target = $readyRoot . '/' . $jobId;
            if ($this->pathExistsNoFollow($target)) {
                $result = $this->reconcileExistingTarget($target, $jobId, $type, $sealed);
                $this->removeCandidate($candidate, $stagingDir);
                $cleanupCandidate = false;
                return $result;
            }
            if ($this->beforePromote !== null) {
                ($this->beforePromote)($candidate, $target);
            }
            if ($this->pathExistsNoFollow($target)) {
                $result = $this->reconcileExistingTarget($target, $jobId, $type, $sealed);
                $this->removeCandidate($candidate, $stagingDir);
                $cleanupCandidate = false;
                return $result;
            }
            if (!@rename($candidate, $target)) {
                if ($this->pathExistsNoFollow($target)) {
                    $result = $this->reconcileExistingTarget($target, $jobId, $type, $sealed);
                    $this->removeCandidate($candidate, $stagingDir);
                    $cleanupCandidate = false;
                    return $result;
                }
                throw new AgentError('publication_write_failed', 'unable to promote verified package atomically', ExitCode::ERROR);
            }
            $cleanupCandidate = false;
            @chmod($target, 0700);
            try {
                $publishedDir = FileUtil::assertPrivateDirectory($target, 'publication_verification_failed');
            } catch (AgentError $error) {
                throw self::publicationFailure('published package directory is missing or insecure');
            }
            $publishedSealed = (new PackageVerifier())->verify(
                $this->config,
                $publishedDir,
                $jobId,
                $type,
                (int) $sealed['sequence_number'],
            );
            if (!self::sameSealedSummary($publishedSealed, $sealed)) {
                throw self::publicationFailure('published package does not match the sealed summary');
            }
            $this->inspectPackage($publishedDir, $expected);
            return [
                'already_published' => false,
                'publication' => $this->publicationSummary($sealed, $jobId, Clock::nowUtc()),
            ];
        } catch (\Throwable $error) {
            if ($cleanupCandidate && is_dir($candidate) && !is_link($candidate)) {
                try {
                    FileUtil::removeOwnedTree($candidate, $stagingDir);
                } catch (\Throwable) {
                }
            }
            throw $error;
        }
    }

    /**
     * @param array<string, mixed> $state
     * @return array<string, mixed>
     */
    public function verifyPublished(string $jobId, array $state): array
    {
        $this->assertEnvironment();
        $store = new JobStore($this->config);
        $store->assertJobId($jobId);
        if (($state['job_id'] ?? null) !== $jobId || ($state['state'] ?? null) !== JobStore::STATE_PUBLISHED) {
            throw new AgentError('state_conflict', 'job is not in the published state', ExitCode::CONFLICT);
        }
        $type = $state['type'] ?? null;
        if (!is_string($type) || !in_array($type, ['DATABASE', 'FILES', 'FULL'], true)) {
            throw new AgentError('state_conflict', 'published job type is invalid', ExitCode::CONFLICT);
        }
        $sealed = $state['sealed'] ?? null;
        $publication = $state['publication'] ?? null;
        if (!is_array($sealed) || !is_array($publication)) {
            throw self::publicationFailure('persisted publication summary is missing or invalid');
        }
        $publishedAt = $publication['published_at'] ?? null;
        if (!is_string($publishedAt) || !Clock::isUtcTimestamp($publishedAt)) {
            throw self::publicationFailure('persisted publication timestamp is invalid');
        }
        $expectedPublication = $this->publicationSummary($sealed, $jobId, $publishedAt);
        if (CanonicalJson::encodeData($publication) !== CanonicalJson::encodeData($expectedPublication)) {
            throw self::publicationFailure('persisted publication summary does not match the sealed summary');
        }

        try {
            $readyRoot = FileUtil::assertPrivateDirectory($this->readyRoot(), 'publication_verification_failed');
        } catch (AgentError $error) {
            throw self::publicationFailure('publication ready directory is missing or insecure');
        }
        $target = $readyRoot . '/' . $jobId;
        if (is_link($target) || !is_dir($target)) {
            throw self::publicationFailure('published package directory is missing or is a symbolic link');
        }
        try {
            $directory = FileUtil::assertPrivateDirectory($target, 'publication_verification_failed');
        } catch (AgentError $error) {
            throw self::publicationFailure('published package directory is insecure');
        }
        $this->verifyDirectory($directory, $jobId, $type, $sealed);
        $expectedPublication['verified'] = true;
        return $expectedPublication;
    }

    private function assertEnvironment(): void
    {
        if ($this->config->runtimeProfile === 'fixture') {
            if ($this->effectiveBackend() !== self::BACKEND) {
                throw new AgentError(
                    'publication_profile_not_allowed',
                    'publication backend does not match the fixture runtime profile',
                    ExitCode::CONFIG,
                );
            }
            $this->assertLabEnvironment();
            return;
        }
        if ($this->config->runtimeProfile === 'pilot') {
            if ($this->effectiveBackend() !== self::PILOT_BACKEND) {
                throw new AgentError(
                    'publication_profile_not_allowed',
                    'publication backend does not match the pilot runtime profile',
                    ExitCode::CONFIG,
                );
            }
            $this->assertPilotEnvironment();
            return;
        }
        throw new AgentError(
            'publication_test_only',
            'publication is restricted to fixture and pilot runtime profiles in this phase',
            ExitCode::PRECONDITION,
        );
    }

    private function effectiveBackend(): string
    {
        if ($this->config->publicationBackend !== null) {
            return $this->config->publicationBackend;
        }
        return $this->config->runtimeProfile === 'pilot' ? self::PILOT_BACKEND : self::BACKEND;
    }

    private function assertPilotEnvironment(): void
    {
        if (!Platform::isPosix()) {
            throw new AgentError(
                'publication_path_invalid',
                'pilot publication requires POSIX file permissions',
                ExitCode::CONFIG,
            );
        }
        try {
            $transferRoot = PathGuard::assertExistingDirectory($this->config->transferRoot, 'publication_path_invalid');
            PathGuard::assertNoSymlinkAncestors($transferRoot, 'publication_path_invalid');
            Platform::assertPrivateDirectory($transferRoot, 'publication_path_invalid');
        } catch (AgentError $error) {
            throw new AgentError(
                'publication_path_invalid',
                'pilot publication transfer root is missing, insecure or non-canonical',
                ExitCode::CONFIG,
            );
        }
        if (PathGuard::pathHasWebComponent($transferRoot)
            || PathGuard::overlaps($transferRoot, $this->config->privateRoot)
            || PathGuard::overlaps($transferRoot, $this->config->sourceRoot)) {
            throw new AgentError(
                'publication_path_invalid',
                'pilot publication transfer root conflicts with private, source or web paths',
                ExitCode::CONFIG,
            );
        }
        foreach ($this->config->webRoots as $webRoot) {
            if (PathGuard::overlaps($transferRoot, $webRoot)) {
                throw new AgentError(
                    'publication_path_invalid',
                    'pilot publication transfer root conflicts with a configured web root',
                    ExitCode::CONFIG,
                );
            }
        }
    }

    private function assertLabEnvironment(): void
    {
        if ($this->config->runtimeProfile !== 'fixture' || !Platform::testMode() || !Platform::isPosix()) {
            throw new AgentError(
                'publication_test_only',
                'publication is restricted to temporary local laboratory fixtures in this phase',
                ExitCode::PRECONDITION,
            );
        }
        $tempReal = realpath(sys_get_temp_dir());
        if (!is_string($tempReal)) {
            throw new AgentError('publication_test_only', 'temporary laboratory root cannot be resolved', ExitCode::PRECONDITION);
        }
        try {
            $tempRoot = PathGuard::normalizeAbsolute($tempReal, 'publication_path_invalid');
            $transferRoot = PathGuard::assertExistingDirectory($this->config->transferRoot, 'publication_path_invalid');
            PathGuard::assertNoSymlinkAncestors($transferRoot, 'publication_path_invalid');
            Platform::assertPrivateDirectory($transferRoot, 'publication_path_invalid');
        } catch (AgentError $error) {
            throw new AgentError(
                'publication_path_invalid',
                'publication transfer root is missing, insecure or non-canonical',
                ExitCode::CONFIG,
            );
        }
        $allowedRoots = [$tempRoot];
        if (is_dir('/dev/shm') && !is_link('/dev/shm')) {
            $allowedRoots[] = PathGuard::normalizeAbsolute('/dev/shm', 'publication_path_invalid');
        }
        $inAllowedRoot = false;
        foreach ($allowedRoots as $allowedRoot) {
            if (PathGuard::isWithin($transferRoot, $allowedRoot)) {
                $inAllowedRoot = true;
                break;
            }
        }
        if (!$inAllowedRoot) {
            throw new AgentError(
                'publication_test_only',
                'publication transfer root must reside under a temporary laboratory root',
                ExitCode::PRECONDITION,
            );
        }
    }

    private function readyRoot(): string
    {
        try {
            $ready = PathGuard::normalizeAbsolute($this->config->transferRoot . '/ready', 'publication_path_invalid');
            PathGuard::assertNoSymlinkAncestors($ready, 'publication_path_invalid');
        } catch (AgentError $error) {
            throw new AgentError('publication_path_invalid', 'publication ready path is non-canonical or traverses a link', ExitCode::CONFIG);
        }
        return $ready;
    }

    private function ensureReadyDirectory(string $readyRoot): string
    {
        try {
            return FileUtil::ensurePrivateDirectory($readyRoot, 'publication_path_invalid');
        } catch (AgentError $error) {
            throw new AgentError('publication_path_invalid', 'publication ready directory is missing or insecure', ExitCode::CONFIG);
        }
    }

    /**
     * @param array<string, mixed> $sealed
     * @return array<string, array{size: int, sha256: string}>
     */
    private function expectedEntries(array $sealed): array
    {
        $manifestSize = $sealed['manifest_size'] ?? null;
        $manifestSha = $sealed['manifest_sha256'] ?? null;
        $signatureSize = $sealed['signature_size'] ?? null;
        $signatureSha = $sealed['signature_sha256'] ?? null;
        if (!is_int($manifestSize) || $manifestSize < 0 || $manifestSize > ManifestValidator::MAX_MANIFEST_BYTES
            || !is_string($manifestSha) || preg_match('/^[0-9a-f]{64}$/', $manifestSha) !== 1
            || !is_int($signatureSize) || $signatureSize !== Signer::SIGNATURE_BYTES
            || !is_string($signatureSha) || preg_match('/^[0-9a-f]{64}$/', $signatureSha) !== 1) {
            throw self::packageFailure('sealed manifest or signature summary is invalid');
        }
        $artifacts = $sealed['artifacts'] ?? null;
        if (!is_array($artifacts) || !array_is_list($artifacts)
            || count($artifacts) < 1 || count($artifacts) > ManifestValidator::MAX_ARTIFACTS) {
            throw self::packageFailure('sealed artifact summary is invalid');
        }
        $expected = [
            'manifest.json' => ['size' => $manifestSize, 'sha256' => $manifestSha],
            'manifest.sig' => ['size' => $signatureSize, 'sha256' => $signatureSha],
        ];
        foreach ($artifacts as $artifact) {
            if (!is_array($artifact)) {
                throw self::packageFailure('sealed artifact entry is invalid');
            }
            $name = $artifact['name'] ?? null;
            $size = $artifact['ciphertext_size_bytes'] ?? null;
            $sha = $artifact['ciphertext_sha256'] ?? null;
            if (!is_string($name) || !isset(ManifestValidator::ARTIFACT_SPECS[$name]) || isset($expected[$name])
                || !is_int($size) || $size < 1
                || !is_string($sha) || preg_match('/^[0-9a-f]{64}$/', $sha) !== 1) {
                throw self::packageFailure('sealed artifact entry is invalid');
            }
            $expected[$name] = ['size' => $size, 'sha256' => $sha];
        }
        ksort($expected, SORT_STRING);
        return $expected;
    }

    /** @param array<string, array{size: int, sha256: string}> $expected */
    private function packageBytes(array $expected): int
    {
        $total = 0;
        foreach ($expected as $spec) {
            if ($total > PHP_INT_MAX - $spec['size']) {
                throw self::packageFailure('sealed package size exceeds the supported range');
            }
            $total += $spec['size'];
        }
        return $total;
    }

    /** @param array<string, array{size: int, sha256: string}> $expected */
    private function inspectPackage(string $directory, array $expected): void
    {
        try {
            $directory = FileUtil::assertPrivateDirectory($directory, 'package_verification_failed');
        } catch (AgentError $error) {
            throw self::packageFailure('package directory is missing or has insecure permissions');
        }
        $raw = @scandir($directory);
        if (!is_array($raw)) {
            throw self::packageFailure('unable to list package directory');
        }
        $actual = [];
        foreach ($raw as $entry) {
            if ($entry === '.' || $entry === '..') {
                continue;
            }
            if (preg_match('/[\x00-\x1F\x7F\/\\\\]/', $entry) === 1 || strlen($entry) > 128) {
                throw self::packageFailure('package contains an invalid entry name');
            }
            $actual[] = $entry;
        }
        sort($actual, SORT_STRING);
        $expectedNames = array_keys($expected);
        sort($expectedNames, SORT_STRING);
        if ($actual !== $expectedNames) {
            throw self::packageFailure('package entries do not match the verified sealed package');
        }
        foreach ($expected as $name => $spec) {
            $path = $directory . '/' . $name;
            clearstatcache(true, $path);
            $stat = @lstat($path);
            if (!is_array($stat)) {
                throw self::packageFailure('unable to inspect package entry');
            }
            $kind = ((int) $stat['mode']) & 0170000;
            if ($kind === 0120000) {
                throw self::packageFailure('package entry must not be a symbolic link');
            }
            if ($kind !== 0100000) {
                throw self::packageFailure('package entry must be a regular file');
            }
            if ((int) ($stat['nlink'] ?? 1) > 1) {
                throw new AgentError('hardlink_rejected', 'hard-linked package entry rejected during publication', ExitCode::PRECONDITION);
            }
            try {
                Platform::assertSecretFile($path, 'package_verification_failed');
            } catch (AgentError $error) {
                throw self::packageFailure('package entry permissions or owner are insecure');
            }
            if ((int) $stat['size'] !== $spec['size']) {
                throw self::packageFailure('package entry size does not match the verified sealed package');
            }
        }
    }

    private function copyEntry(string $source, string $destination, int $expectedSize, string $expectedSha256): void
    {
        $in = null;
        $out = null;
        try {
            clearstatcache(true, $source);
            $sourceStat = @lstat($source);
            if (!is_array($sourceStat) || (((int) $sourceStat['mode']) & 0170000) !== 0100000
                || (int) ($sourceStat['nlink'] ?? 1) > 1) {
                throw self::packageFailure('source package entry changed before copy');
            }
            try {
                Platform::assertSecretFile($source, 'package_verification_failed');
            } catch (AgentError $error) {
                throw self::packageFailure('source package entry permissions changed before copy');
            }
            $in = @fopen($source, 'rb');
            if ($in === false) {
                $in = null;
                throw new AgentError('publication_write_failed', 'unable to open source package entry for publication', ExitCode::ERROR);
            }
            $opened = @fstat($in);
            if (!is_array($opened)
                || (int) ($opened['dev'] ?? -1) !== (int) $sourceStat['dev']
                || (int) ($opened['ino'] ?? -1) !== (int) $sourceStat['ino']
                || (((int) $opened['mode']) & 0170000) !== 0100000
                || (int) ($opened['nlink'] ?? 1) > 1) {
                throw self::packageFailure('source package entry changed before copy');
            }
            $previousUmask = umask(0077);
            try {
                $out = @fopen($destination, 'xb');
            } finally {
                umask($previousUmask);
            }
            if ($out === false) {
                $out = null;
                throw new AgentError('publication_write_failed', 'unable to create publication package entry', ExitCode::ERROR);
            }
            @chmod($destination, 0600);
            $context = hash_init('sha256');
            $bytes = 0;
            while (!feof($in)) {
                $chunk = @fread($in, 65536);
                if ($chunk === false) {
                    throw new AgentError('publication_write_failed', 'unable to read source package entry', ExitCode::ERROR);
                }
                if ($chunk === '') {
                    if (feof($in)) {
                        break;
                    }
                    throw new AgentError('publication_write_failed', 'unable to read source package entry', ExitCode::ERROR);
                }
                $bytes += strlen($chunk);
                if ($bytes > $expectedSize) {
                    throw self::packageFailure('source package entry exceeds the verified size');
                }
                hash_update($context, $chunk);
                $offset = 0;
                $length = strlen($chunk);
                while ($offset < $length) {
                    $written = @fwrite($out, substr($chunk, $offset));
                    if ($written === false || $written === 0) {
                        throw new AgentError('publication_write_failed', 'unable to write publication package entry', ExitCode::ERROR);
                    }
                    $offset += $written;
                }
            }
            @fflush($out);
            if (function_exists('fsync')) {
                @fsync($out);
            }
            @fclose($out);
            $out = null;
            @fclose($in);
            $in = null;
            @chmod($destination, 0600);
            if ($bytes !== $expectedSize || !hash_equals($expectedSha256, hash_final($context))) {
                throw self::packageFailure('source package entry does not match the sealed summary during copy');
            }
            try {
                Platform::assertSecretFile($destination, 'publication_write_failed');
            } catch (AgentError $error) {
                throw new AgentError('publication_write_failed', 'copied package entry permissions are insecure', ExitCode::ERROR);
            }
        } catch (\Throwable $error) {
            if (is_resource($out)) {
                @fclose($out);
            }
            if (is_resource($in)) {
                @fclose($in);
            }
            if (file_exists($destination) || is_link($destination)) {
                @unlink($destination);
            }
            throw $error;
        }
    }

    /**
     * @param array<string, mixed> $sealed
     * @return array{already_published: bool, publication: array<string, mixed>}
     */
    private function reconcileExistingTarget(string $target, string $jobId, string $type, array $sealed): array
    {
        if (is_link($target) || !is_dir($target)) {
            throw self::collision();
        }
        try {
            $this->verifyDirectory($target, $jobId, $type, $sealed);
        } catch (AgentError $error) {
            throw self::collision();
        }
        return [
            'already_published' => true,
            'publication' => $this->publicationSummary($sealed, $jobId, Clock::nowUtc()),
        ];
    }

    /** @param array<string, mixed> $sealed */
    private function verifyDirectory(string $directory, string $jobId, string $type, array $sealed): array
    {
        $expected = $this->expectedEntries($sealed);
        $verified = (new PackageVerifier())->verify(
            $this->config,
            $directory,
            $jobId,
            $type,
            (int) $sealed['sequence_number'],
        );
        if (!self::sameSealedSummary($verified, $sealed)) {
            throw self::publicationFailure('published package does not match the sealed summary');
        }
        $this->inspectPackage($directory, $expected);
        return $verified;
    }

    /** @param array<string, mixed> $sealed */
    private function publicationSummary(array $sealed, string $jobId, string $publishedAt): array
    {
        $artifacts = $sealed['artifacts'] ?? null;
        if (!is_array($artifacts)) {
            throw self::packageFailure('sealed artifact summary is invalid');
        }
        $summaryArtifacts = [];
        foreach ($artifacts as $artifact) {
            if (!is_array($artifact)) {
                throw self::packageFailure('sealed artifact entry is invalid');
            }
            $summaryArtifacts[] = [
                'name' => (string) ($artifact['name'] ?? ''),
                'ciphertext_size_bytes' => (int) ($artifact['ciphertext_size_bytes'] ?? 0),
                'ciphertext_sha256' => (string) ($artifact['ciphertext_sha256'] ?? ''),
            ];
        }
        return [
            'verified' => true,
            'backend' => $this->effectiveBackend(),
            'publication_dir' => 'ready/' . $jobId,
            'backup_id' => $jobId,
            'sequence_number' => (int) $sealed['sequence_number'],
            'manifest_sha256' => (string) $sealed['manifest_sha256'],
            'signature_sha256' => (string) $sealed['signature_sha256'],
            'artifacts' => $summaryArtifacts,
            'published_at' => $publishedAt,
            'encrypted' => true,
            'signed' => true,
        ];
    }

    private function probeFreeSpace(): int|float|false
    {
        if ($this->freeSpaceProbe !== null) {
            $result = ($this->freeSpaceProbe)($this->config->transferRoot);
            return is_int($result) || is_float($result) || $result === false ? $result : false;
        }
        return @disk_free_space($this->config->transferRoot);
    }

    private function assertSameFilesystem(string $source, string $destination): void
    {
        clearstatcache(true, $source);
        clearstatcache(true, $destination);
        $sourceStat = @stat($source);
        $destinationStat = @stat($destination);
        if (!is_array($sourceStat) || !is_array($destinationStat)
            || !isset($sourceStat['dev'], $destinationStat['dev'])
            || (int) $sourceStat['dev'] !== (int) $destinationStat['dev']) {
            throw new AgentError(
                'publication_cross_device',
                'publication staging and ready directory must share the same filesystem',
                ExitCode::PRECONDITION,
            );
        }
    }

    private function pathExistsNoFollow(string $path): bool
    {
        clearstatcache(true, $path);
        return @lstat($path) !== false;
    }

    private function removeCandidate(string $candidate, string $stagingDir): void
    {
        if ($this->pathExistsNoFollow($candidate)) {
            FileUtil::removeOwnedTree($candidate, $stagingDir);
        }
    }

    /** @param array<string, mixed> $left @param array<string, mixed> $right */
    private static function sameSealedSummary(array $left, array $right): bool
    {
        foreach (self::SUMMARY_FIELDS as $field) {
            if (!array_key_exists($field, $left) || !array_key_exists($field, $right)
                || CanonicalJson::encodeData($left[$field]) !== CanonicalJson::encodeData($right[$field])) {
                return false;
            }
        }
        return true;
    }

    private static function collision(): AgentError
    {
        return new AgentError(
            'publish_target_exists',
            'publication target already exists with different or invalid content',
            ExitCode::CONFLICT,
        );
    }

    private static function packageFailure(string $message): AgentError
    {
        return new AgentError('package_verification_failed', $message, ExitCode::ERROR);
    }

    private static function publicationFailure(string $message): AgentError
    {
        return new AgentError('publication_verification_failed', $message, ExitCode::ERROR);
    }
}
