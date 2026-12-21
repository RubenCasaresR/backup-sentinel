<?php
declare(strict_types=1);

$root = dirname(__DIR__);
spl_autoload_register(static function (string $class) use ($root): void {
    $prefix = 'BackupSentinel\\Agent\\';
    if (!str_starts_with($class, $prefix)) {
        return;
    }
    $path = $root . '/src/' . str_replace('\\', '/', substr($class, strlen($prefix))) . '.php';
    if (is_file($path)) {
        require_once $path;
    }
});

use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\Platform;

$tests = 0;
$failures = 0;

function uidTest(string $name, callable $fn): void
{
    global $tests, $failures;
    $tests++;
    try {
        $fn();
        fwrite(STDOUT, 'ok - ' . $name . "\n");
    } catch (Throwable $error) {
        $failures++;
        fwrite(STDOUT, 'not ok - ' . $name . ': ' . $error->getMessage() . "\n");
    }
}

function uidCheck(bool $condition, string $message = 'assertion failed'): void
{
    if (!$condition) {
        throw new RuntimeException($message);
    }
}

function uidSame(mixed $expected, mixed $actual, string $message = ''): void
{
    if ($expected !== $actual) {
        throw new RuntimeException(
            ($message !== '' ? $message . ': ' : '') . 'expected ' . var_export($expected, true) . ', got ' . var_export($actual, true)
        );
    }
}

function uidError(callable $fn): void
{
    try {
        $fn();
    } catch (AgentError $error) {
        uidSame('platform_permissions_unverified', $error->errorCode, 'error code');
        return;
    }
    throw new RuntimeException('expected AgentError platform_permissions_unverified');
}

function uidRemoveTree(string $path): void
{
    if (is_link($path) || is_file($path)) {
        @unlink($path);
        return;
    }
    if (!is_dir($path)) {
        return;
    }
    foreach (array_diff(scandir($path) ?: [], ['.', '..']) as $entry) {
        uidRemoveTree($path . '/' . $entry);
    }
    @rmdir($path);
}

$validStatus = "Name:\tphp\nUid:\t1144\t1144\t1144\t1144\nGid:\t1144\t1144\t1144\t1144\n";

uidTest('proc status accepts four numeric UIDs and uses the effective UID', static function () use ($validStatus): void {
    uidSame(1144, Platform::effectiveUidFromProcStatus($validStatus));
});

uidTest('proc status rejects a missing Uid field', static function (): void {
    uidError(static fn (): int => Platform::effectiveUidFromProcStatus("Name:\tphp\nGid:\t1144\t1144\t1144\t1144\n"));
});

uidTest('proc status rejects duplicate Uid fields', static function () use ($validStatus): void {
    uidError(static fn (): int => Platform::effectiveUidFromProcStatus($validStatus . "Uid:\t1144\t1144\t1144\t1144\n"));
});

uidTest('proc status rejects a non-numeric UID', static function (): void {
    uidError(static fn (): int => Platform::effectiveUidFromProcStatus("Uid:\t1144\t1144x\t1144\t1144\n"));
});

uidTest('proc status rejects a negative UID', static function (): void {
    uidError(static fn (): int => Platform::effectiveUidFromProcStatus("Uid:\t-1\t1144\t1144\t1144\n"));
});

uidTest('proc status rejects an incomplete Uid field', static function (): void {
    uidError(static fn (): int => Platform::effectiveUidFromProcStatus("Uid:\t1144\t1144\t1144\n"));
});

uidTest('proc status rejects an extra Uid value', static function (): void {
    uidError(static fn (): int => Platform::effectiveUidFromProcStatus("Uid:\t1144\t1144\t1144\t1144\t1144\n"));
});

uidTest('proc status rejects an out-of-range UID', static function (): void {
    uidError(static fn (): int => Platform::effectiveUidFromProcStatus("Uid:\t4294967296\t4294967296\t4294967296\t4294967296\n"));
});

uidTest('proc status rejects inconsistent effective and filesystem UIDs', static function (): void {
    uidError(static fn (): int => Platform::effectiveUidFromProcStatus("Uid:\t1144\t1144\t1144\t1145\n"));
});

uidTest('effective UID resolution matches the available runtime source', static function (): void {
    $expected = function_exists('posix_geteuid') ? posix_geteuid() : null;
    $actual = Platform::effectiveUid();
    if ($expected !== null) {
        uidSame($expected, $actual);
    } else {
        uidCheck($actual >= 0, 'fallback UID is invalid');
    }
    $status = Platform::ownerVerificationStatus();
    uidSame(true, $status['available']);
    uidSame(
        function_exists('posix_geteuid') ? 'posix_geteuid' : 'proc_self_status',
        $status['source'],
    );
    uidSame(true, $status['fileowner_available']);
});

uidTest('private directory and secret file ownership checks remain enforced', static function (): void {
    $base = sys_get_temp_dir() . '/bs_uid_' . bin2hex(random_bytes(6));
    mkdir($base, 0700);
    chmod($base, 0700);
    $file = $base . '/secret';
    file_put_contents($file, "secret\n");
    chmod($file, 0600);
    try {
        Platform::assertPrivateDirectory($base);
        Platform::assertSecretFile($file);
        chmod($base, 0755);
        try {
            Platform::assertPrivateDirectory($base);
            throw new RuntimeException('insecure private directory accepted');
        } catch (AgentError $error) {
            uidSame('private_dir_insecure', $error->errorCode);
        }
        chmod($base, 0700);
        chmod($file, 0644);
        try {
            Platform::assertSecretFile($file);
            throw new RuntimeException('insecure secret file accepted');
        } catch (AgentError $error) {
            uidSame('secret_file_insecure', $error->errorCode);
        }
        chmod($file, 0600);
        $link = $base . '/secret-link';
        symlink($file, $link);
        try {
            Platform::assertSecretFile($link);
            throw new RuntimeException('symlinked secret file accepted');
        } catch (AgentError $error) {
            uidSame('secret_file_insecure', $error->errorCode);
        }
    } finally {
        uidRemoveTree($base);
    }
});

fwrite(STDOUT, sprintf("%d uid hotfix tests, %d failures\n", $tests, $failures));
exit($failures === 0 ? 0 : 1);
