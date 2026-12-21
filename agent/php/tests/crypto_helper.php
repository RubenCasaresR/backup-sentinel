<?php
declare(strict_types=1);

require dirname(__DIR__) . '/src/bootstrap.php';

use BackupSentinel\Agent\Config\ConfigLoader;
use BackupSentinel\Agent\Crypto\CryptoKeys;
use BackupSentinel\Agent\Crypto\KeyEnvelope;
use BackupSentinel\Agent\Crypto\PackageSealer;
use BackupSentinel\Agent\Crypto\PackageVerifier;
use BackupSentinel\Agent\Crypto\SecretStream;
use BackupSentinel\Agent\Crypto\Signer;
use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\CanonicalJson;
use BackupSentinel\Agent\Support\FileUtil;
use BackupSentinel\Agent\Support\PathGuard;
use BackupSentinel\Agent\Support\StrictJson;

function failUsage(string $message): never
{
    fwrite(STDERR, json_encode(['error' => ['code' => 'usage_invalid', 'message' => $message]]) . "\n");
    exit(2);
}

function readBytes(string $path, int $max): string
{
    $normalized = PathGuard::assertExistingFile($path, 'file_read_failed', false);
    return FileUtil::readLimited($normalized, $max, 'file_read_failed');
}

function writePrivateBytes(string $path, string $bytes): void
{
    $normalized = PathGuard::normalizeAbsolute($path, 'path_invalid');
    if (file_exists($normalized) || is_link($normalized)) {
        throw new AgentError('file_already_exists', 'target file already exists');
    }
    FileUtil::atomicWrite($normalized, $bytes, 0600, true);
    @chmod($normalized, 0600);
}

function option(array $argv, string $name, bool $required = true): ?string
{
    $prefix = '--' . $name . '=';
    $value = null;
    foreach ($argv as $arg) {
        if (str_starts_with($arg, $prefix)) {
            if ($value !== null) {
                failUsage('duplicate option --' . $name);
            }
            $value = substr($arg, strlen($prefix));
        }
    }
    if ($required && ($value === null || $value === '')) {
        failUsage('missing option --' . $name);
    }
    return $value;
}

function emit(array $payload): never
{
    fwrite(STDOUT, json_encode($payload, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE) . "\n");
    exit(0);
}

try {
    $command = $argv[1] ?? '';
    $args = array_slice($argv, 2);
    switch ($command) {
        case 'secretstream-encrypt':
            if (count($args) !== 4) {
                failUsage('secretstream-encrypt KEY AAD INPUT OUTPUT');
            }
            [$keyPath, $aadPath, $inputPath, $outputPath] = $args;
            $key = readBytes($keyPath, 32);
            $aad = readBytes($aadPath, 65536);
            $input = PathGuard::assertExistingFile($inputPath, 'file_read_failed', false);
            $output = PathGuard::normalizeAbsolute($outputPath, 'path_invalid');
            $result = SecretStream::encryptFile($input, $output, $key, $aad);
            emit($result + ['ok' => true]);
        case 'secretstream-decrypt':
            if (count($args) !== 4) {
                failUsage('secretstream-decrypt KEY AAD INPUT OUTPUT');
            }
            [$keyPath, $aadPath, $inputPath, $outputPath] = $args;
            $key = readBytes($keyPath, 32);
            $aad = readBytes($aadPath, 65536);
            $input = PathGuard::assertExistingFile($inputPath, 'file_read_failed', false);
            $output = PathGuard::normalizeAbsolute($outputPath, 'path_invalid');
            $result = SecretStream::decryptFile($input, $output, $key, $aad);
            emit($result + ['ok' => true]);
        case 'secretstream-validate':
            if (count($args) !== 2 || preg_match('/^[0-9]+$/', $args[1]) !== 1) {
                failUsage('secretstream-validate CIPHERTEXT PLAINTEXT_SIZE');
            }
            $input = PathGuard::assertExistingFile($args[0], 'file_read_failed', false);
            SecretStream::validateCiphertextStructureFile($input, (int) $args[1]);
            emit(['ok' => true]);
        case 'envelope-seal':
            if (count($args) !== 3) {
                failUsage('envelope-seal CONTENT_KEY_FILE RECIPIENT_PUBLIC_KEY_FILE OUTPUT_BASE64_FILE');
            }
            [$contentPath, $recipientPath, $outputPath] = $args;
            $contentKey = readBytes($contentPath, 32);
            $recipientPublic = readBytes($recipientPath, 32);
            $sealed = KeyEnvelope::sealRaw($contentKey, $recipientPublic);
            writePrivateBytes($outputPath, $sealed);
            emit(['ok' => true, 'sealed_size' => strlen($sealed)]);
        case 'envelope-open':
            if (count($args) !== 4) {
                failUsage('envelope-open SEALED_FILE RECIPIENT_PUBLIC_KEY_FILE RECIPIENT_SECRET_KEY_FILE OUTPUT_CONTENT_KEY_FILE');
            }
            [$sealedPath, $recipientPublicPath, $recipientSecretPath, $outputPath] = $args;
            $sealed = readBytes($sealedPath, 80);
            $recipientPublic = readBytes($recipientPublicPath, 32);
            $recipientSecret = readBytes($recipientSecretPath, 32);
            $contentKey = KeyEnvelope::openRaw($sealed, $recipientPublic, $recipientSecret);
            writePrivateBytes($outputPath, $contentKey);
            emit(['ok' => true, 'content_key_size' => strlen($contentKey)]);
        case 'sign':
            if (count($args) !== 4) {
                failUsage('sign MANIFEST_FILE SIGNING_SEED_FILE SIGNING_PUBLIC_KEY_FILE OUTPUT_SIGNATURE_FILE');
            }
            [$manifestPath, $seedPath, $signingPublicPath, $signaturePath] = $args;
            $manifest = readBytes($manifestPath, 65536);
            $seed = readBytes($seedPath, 32);
            $public = readBytes($signingPublicPath, 32);
            $pair = sodium_crypto_sign_seed_keypair($seed);
            if (!hash_equals(sodium_crypto_sign_publickey($pair), $public)) {
                throw new AgentError('key_file_invalid', 'signing public key does not match the private seed');
            }
            $signature = Signer::sign($manifest, sodium_crypto_sign_secretkey($pair));
            writePrivateBytes($signaturePath, $signature);
            emit(['ok' => true, 'signature_size' => strlen($signature)]);
        case 'verify-signature':
            if (count($args) !== 3) {
                failUsage('verify-signature MANIFEST_FILE SIGNATURE_FILE SIGNING_PUBLIC_KEY_FILE');
            }
            [$manifestPath, $signaturePath, $publicPath] = $args;
            $manifest = readBytes($manifestPath, 65536);
            $signature = readBytes($signaturePath, 64);
            $public = readBytes($publicPath, 32);
            Signer::verify($manifest, $signature, $public);
            emit(['ok' => true]);
        case 'seal-package':
            $configPath = option($argv, 'config');
            $statePath = option($argv, 'state');
            $jobId = option($argv, 'job');
            $sequenceRaw = option($argv, 'sequence');
            $nowRaw = option($argv, 'now', false);
            if (preg_match('/^[1-9][0-9]{0,15}$/', (string) $sequenceRaw) !== 1) {
                failUsage('sequence must be a positive decimal integer');
            }
            $sequence = (int) $sequenceRaw;
            $now = $nowRaw === null ? null : (int) $nowRaw;
            $config = ConfigLoader::load((string) $configPath);
            $stateBytes = readBytes((string) $statePath, 2097152);
            $state = CanonicalJson::decodeDataExact($stateBytes, 2097152, 24);
            if (!is_array($state)) {
                throw new AgentError('state_invalid', 'state must be an object');
            }
            $summary = (new PackageSealer($config))->seal((string) $jobId, $state, $sequence, $now);
            emit(['ok' => true, 'sealed' => $summary]);
        case 'verify-package':
            $configPath = option($argv, 'config');
            $packageDir = option($argv, 'package');
            $jobId = option($argv, 'job');
            $type = option($argv, 'type');
            $sequenceRaw = option($argv, 'sequence', false);
            $nowRaw = option($argv, 'now', false);
            $config = ConfigLoader::load((string) $configPath);
            $summary = (new PackageVerifier())->verify(
                $config,
                (string) $packageDir,
                (string) $jobId,
                (string) $type,
                $sequenceRaw === null ? null : (int) $sequenceRaw,
                $nowRaw === null ? null : (int) $nowRaw,
            );
            emit(['ok' => true, 'verification' => $summary]);
        case 'aad-hash':
            if (count($args) !== 5 || preg_match('/^[0-9]+$/', $args[4]) !== 1) {
                failUsage('aad-hash BACKUP_ID ARTIFACT_NAME KEY_ID PLAINTEXT_FORMAT PLAINTEXT_SIZE');
            }
            [$backupId, $artifactName, $keyId, $plaintextFormat, $plaintextSize] = $args;
            $aad = \BackupSentinel\Agent\Crypto\ArtifactAad::build(
                $backupId,
                $artifactName,
                $keyId,
                $plaintextFormat,
                (int) $plaintextSize,
            );
            emit([
                'ok' => true,
                'aad_sha256' => hash('sha256', $aad),
                'aad_size' => strlen($aad),
                'aad_base64' => base64_encode($aad),
            ]);
        case 'canonical-file':
            if (count($args) !== 2) {
                failUsage('canonical-file INPUT_JSON OUTPUT_CANONICAL');
            }
            [$inputPath, $outputPath] = $args;
            $raw = readBytes($inputPath, 1048576);
            $decoded = StrictJson::decode($raw, 1048576, 24);
            $canonical = CanonicalJson::encodeDocument($decoded, 24);
            writePrivateBytes($outputPath, $canonical);
            emit(['ok' => true, 'canonical_size' => strlen($canonical)]);
        case 'derive-signing-public':
            if (count($args) !== 2) {
                failUsage('derive-signing-public SEED_FILE OUTPUT_PUBLIC_FILE');
            }
            [$seedPath, $publicPath] = $args;
            $seed = readBytes($seedPath, 32);
            $pair = sodium_crypto_sign_seed_keypair($seed);
            writePrivateBytes($publicPath, sodium_crypto_sign_publickey($pair));
            emit(['ok' => true, 'public_key_size' => 32]);
        default:
            failUsage('unknown command');
    }
} catch (AgentError $error) {
    fwrite(STDERR, json_encode(['error' => ['code' => $error->errorCode, 'message' => $error->getMessage()]]) . "\n");
    exit(1);
} catch (Throwable $error) {
    fwrite(STDERR, json_encode(['error' => ['code' => 'internal_error', 'message' => 'internal error']]) . "\n");
    exit(1);
}
