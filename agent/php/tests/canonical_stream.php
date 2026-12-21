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
        require $path;
    }
});

use BackupSentinel\Agent\Support\CanonicalJson;
use BackupSentinel\Agent\Support\JsonObject;
use BackupSentinel\Agent\Support\StrictJson;

$input = stream_get_contents(STDIN);
if (!is_string($input)) {
    fwrite(STDERR, "input read failed\n");
    exit(1);
}
foreach (explode("\n", trim($input)) as $line) {
    if ($line === '') {
        continue;
    }
    $decodedJson = base64_decode($line, true);
    if (!is_string($decodedJson)) {
        fwrite(STDERR, "invalid base64\n");
        exit(1);
    }
    $value = StrictJson::decode($decodedJson, 1048576, 64, 1048576, 4096, 4096);
    $canonical = CanonicalJson::encodeDataDocument($value instanceof JsonObject ? $value : $value, 64);
    fwrite(STDOUT, base64_encode($canonical) . "\n");
}
