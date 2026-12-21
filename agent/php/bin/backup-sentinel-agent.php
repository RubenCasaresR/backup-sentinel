#!/usr/bin/env php
<?php
declare(strict_types=1);

if (PHP_SAPI !== 'cli') {
    http_response_code(404);
    exit(1);
}

umask(0077);

require dirname(__DIR__) . '/src/bootstrap.php';

use BackupSentinel\Agent\Cli\Application;

$application = new Application();
$result = $application->execute(array_slice($argv, 1));
if ($result['stdout'] !== '') {
    fwrite(STDOUT, $result['stdout']);
}
if ($result['stderr'] !== '') {
    fwrite(STDERR, $result['stderr']);
}
exit($result['exit']);
