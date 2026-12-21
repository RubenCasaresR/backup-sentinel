<?php
declare(strict_types=1);

namespace BackupSentinel\Agent\Crypto;

use BackupSentinel\Agent\Support\AgentError;
use BackupSentinel\Agent\Support\ExitCode;

final class SecretStream
{
    public const SUITE = 'sodium-secretstream-xchacha20poly1305/v1';
    public const CHUNK_SIZE_BYTES = 1048576;
    public const HEADER_BYTES = 24;
    public const ABYTES = 17;
    public const KEY_BYTES = 32;
    public const MAX_PLAINTEXT_BYTES = 8589934592;
    public const TAG_MESSAGE = SODIUM_CRYPTO_SECRETSTREAM_XCHACHA20POLY1305_TAG_MESSAGE;
    public const TAG_FINAL = SODIUM_CRYPTO_SECRETSTREAM_XCHACHA20POLY1305_TAG_FINAL;

    public static function ciphertextSize(int $plaintextSize): int
    {
        if ($plaintextSize < 0 || $plaintextSize > self::MAX_PLAINTEXT_BYTES) {
            throw new AgentError('crypto_protocol_error', 'plaintext size exceeds the secretstream limit', ExitCode::ERROR);
        }
        $frames = intdiv($plaintextSize, self::CHUNK_SIZE_BYTES) + 1;
        return self::HEADER_BYTES + $frames * 4 + $plaintextSize + $frames * self::ABYTES;
    }

    public static function encryptString(string $plaintext, string $key, string $aad): string
    {
        self::assertPrimitives();
        self::assertKeyAndAad($key, $aad);
        if (strlen($plaintext) > self::MAX_PLAINTEXT_BYTES) {
            throw new AgentError('crypto_protocol_error', 'plaintext exceeds the protocol limit', ExitCode::ERROR);
        }
        [$state, $header] = sodium_crypto_secretstream_xchacha20poly1305_init_push($key);
        $output = $header;
        $length = strlen($plaintext);
        $offset = 0;
        while ($length - $offset >= self::CHUNK_SIZE_BYTES) {
            $cipher = sodium_crypto_secretstream_xchacha20poly1305_push(
                $state,
                substr($plaintext, $offset, self::CHUNK_SIZE_BYTES),
                $aad,
                self::TAG_MESSAGE,
            );
            if (!is_string($cipher)) {
                throw new AgentError('crypto_authentication_failed', 'secretstream encryption failed', ExitCode::ERROR);
            }
            $output .= pack('N', strlen($cipher)) . $cipher;
            $offset += self::CHUNK_SIZE_BYTES;
        }
        $cipher = sodium_crypto_secretstream_xchacha20poly1305_push(
            $state,
            substr($plaintext, $offset),
            $aad,
            self::TAG_FINAL,
        );
        if (!is_string($cipher)) {
            throw new AgentError('crypto_authentication_failed', 'secretstream final frame encryption failed', ExitCode::ERROR);
        }
        return $output . pack('N', strlen($cipher)) . $cipher;
    }

    public static function decryptString(string $wire, string $key, string $aad): string
    {
        self::assertPrimitives();
        self::assertKeyAndAad($key, $aad);
        $total = strlen($wire);
        if ($total < self::HEADER_BYTES) {
            throw new AgentError('crypto_protocol_error', 'secretstream header is truncated', ExitCode::ERROR);
        }
        $header = substr($wire, 0, self::HEADER_BYTES);
        $state = sodium_crypto_secretstream_xchacha20poly1305_init_pull($header, $key);
        $output = '';
        $cursor = self::HEADER_BYTES;
        while (true) {
            if ($cursor + 4 > $total) {
                throw new AgentError('crypto_protocol_error', 'secretstream frame prefix is truncated or missing final', ExitCode::ERROR);
            }
            $unpacked = unpack('Nlength', substr($wire, $cursor, 4));
            $frameLength = (int) ($unpacked['length'] ?? 0);
            $cursor += 4;
            if ($frameLength < self::ABYTES || $frameLength > self::CHUNK_SIZE_BYTES + self::ABYTES) {
                throw new AgentError('crypto_protocol_error', 'secretstream frame length is outside the allowed range', ExitCode::ERROR);
            }
            if ($cursor + $frameLength > $total) {
                throw new AgentError('crypto_protocol_error', 'secretstream frame ciphertext is truncated', ExitCode::ERROR);
            }
            $cipher = substr($wire, $cursor, $frameLength);
            $cursor += $frameLength;
            $opened = sodium_crypto_secretstream_xchacha20poly1305_pull($state, $cipher, $aad);
            if (!is_array($opened) || !isset($opened[0], $opened[1])) {
                throw new AgentError('crypto_authentication_failed', 'secretstream authentication failed', ExitCode::ERROR);
            }
            [$plaintext, $tag] = $opened;
            if ($frameLength === self::CHUNK_SIZE_BYTES + self::ABYTES) {
                if ($tag !== self::TAG_MESSAGE) {
                    throw new AgentError('crypto_protocol_error', 'full secretstream frame must use TAG_MESSAGE', ExitCode::ERROR);
                }
                if (strlen($output) + strlen($plaintext) > self::MAX_PLAINTEXT_BYTES) {
                    throw new AgentError('crypto_protocol_error', 'plaintext exceeds the protocol limit', ExitCode::ERROR);
                }
                $output .= $plaintext;
                continue;
            }
            if ($tag !== self::TAG_FINAL) {
                throw new AgentError('crypto_protocol_error', 'final secretstream frame is missing or invalid', ExitCode::ERROR);
            }
            if (strlen($output) + strlen($plaintext) > self::MAX_PLAINTEXT_BYTES) {
                throw new AgentError('crypto_protocol_error', 'plaintext exceeds the protocol limit', ExitCode::ERROR);
            }
            $output .= $plaintext;
            if ($cursor !== $total) {
                throw new AgentError('crypto_protocol_error', 'secretstream has data after TAG_FINAL', ExitCode::ERROR);
            }
            break;
        }
        return $output;
    }

    /** @return array{plaintext_size: int, ciphertext_size: int, ciphertext_sha256: string} */
    public static function encryptFile(string $source, string $destination, string $key, string $aad): array
    {
        self::assertPrimitives();
        self::assertKeyAndAad($key, $aad);
        if (is_link($source) || !is_file($source)) {
            throw new AgentError('sealing_failed', 'plaintext artifact is missing or is a symbolic link', ExitCode::ERROR);
        }
        $input = @fopen($source, 'rb');
        if ($input === false) {
            throw new AgentError('sealing_failed', 'unable to open plaintext artifact', ExitCode::ERROR);
        }
        $output = self::createDestination($destination);
        $hash = hash_init('sha256');
        $created = true;
        try {
            [$state, $header] = sodium_crypto_secretstream_xchacha20poly1305_init_push($key);
            self::writeAll($output, $header, $hash);
            $plaintextSize = 0;
            while (true) {
                $chunk = self::readUpTo($input, self::CHUNK_SIZE_BYTES);
                if (strlen($chunk) === self::CHUNK_SIZE_BYTES) {
                    $cipher = sodium_crypto_secretstream_xchacha20poly1305_push(
                        $state,
                        $chunk,
                        $aad,
                        self::TAG_MESSAGE,
                    );
                    if (!is_string($cipher)) {
                        throw new AgentError('crypto_authentication_failed', 'secretstream encryption failed', ExitCode::ERROR);
                    }
                    $plaintextSize += self::CHUNK_SIZE_BYTES;
                    if ($plaintextSize > self::MAX_PLAINTEXT_BYTES) {
                        throw new AgentError('crypto_protocol_error', 'plaintext artifact exceeds the protocol limit', ExitCode::ERROR);
                    }
                    self::writeAll($output, pack('N', strlen($cipher)) . $cipher, $hash);
                    continue;
                }
                $cipher = sodium_crypto_secretstream_xchacha20poly1305_push($state, $chunk, $aad, self::TAG_FINAL);
                if (!is_string($cipher)) {
                    throw new AgentError('crypto_authentication_failed', 'secretstream final frame encryption failed', ExitCode::ERROR);
                }
                $plaintextSize += strlen($chunk);
                if ($plaintextSize > self::MAX_PLAINTEXT_BYTES) {
                    throw new AgentError('crypto_protocol_error', 'plaintext artifact exceeds the protocol limit', ExitCode::ERROR);
                }
                self::writeAll($output, pack('N', strlen($cipher)) . $cipher, $hash);
                break;
            }
            @fflush($output);
            if (function_exists('fsync')) {
                @fsync($output);
            }
            @fclose($output);
            $output = null;
            $ciphertextHash = hash_final($hash);
        } catch (\Throwable $error) {
            if (is_resource($output)) {
                @fclose($output);
            }
            @fclose($input);
            if ($created && is_file($destination) && !is_link($destination)) {
                @unlink($destination);
            }
            throw $error;
        }
        @fclose($input);
        @chmod($destination, 0600);
        clearstatcache(true, $destination);
        $ciphertextSize = @filesize($destination);
        if (!is_int($ciphertextSize) || $ciphertextSize !== self::ciphertextSize($plaintextSize)) {
            @unlink($destination);
            throw new AgentError('sealing_failed', 'ciphertext size does not match the protocol formula', ExitCode::ERROR);
        }
        return [
            'plaintext_size' => $plaintextSize,
            'ciphertext_size' => $ciphertextSize,
            'ciphertext_sha256' => $ciphertextHash,
        ];
    }

    /** @return array{plaintext_size: int, ciphertext_size: int, ciphertext_sha256: string} */
    public static function decryptFile(string $source, string $destination, string $key, string $aad): array
    {
        self::assertPrimitives();
        self::assertKeyAndAad($key, $aad);
        if (is_link($source) || !is_file($source)) {
            throw new AgentError('crypto_protocol_error', 'ciphertext artifact is missing or is a symbolic link', ExitCode::ERROR);
        }
        $input = @fopen($source, 'rb');
        if ($input === false) {
            throw new AgentError('crypto_protocol_error', 'unable to open ciphertext artifact', ExitCode::ERROR);
        }
        $output = self::createDestination($destination);
        try {
            [$plaintextSize, $ciphertextSize, $ciphertextHash] = self::decryptStream($input, $output, $key, $aad);
            @fflush($output);
            if (function_exists('fsync')) {
                @fsync($output);
            }
            @fclose($output);
            $output = null;
            @fclose($input);
            $input = null;
            @chmod($destination, 0600);
            return [
                'plaintext_size' => $plaintextSize,
                'ciphertext_size' => $ciphertextSize,
                'ciphertext_sha256' => $ciphertextHash,
            ];
        } catch (\Throwable $error) {
            if (is_resource($output)) {
                @fclose($output);
            }
            if (is_resource($input)) {
                @fclose($input);
            }
            if (is_file($destination) && !is_link($destination)) {
                @unlink($destination);
            }
            throw $error;
        }
    }

    public static function validateCiphertextStructureFile(string $path, int $plaintextSize): void
    {
        if ($plaintextSize < 0 || $plaintextSize > self::MAX_PLAINTEXT_BYTES) {
            throw new AgentError('crypto_protocol_error', 'plaintext size exceeds the protocol limit', ExitCode::ERROR);
        }
        $expectedSize = self::ciphertextSize($plaintextSize);
        if (is_link($path) || !is_file($path)) {
            throw new AgentError('crypto_protocol_error', 'ciphertext artifact must be a regular file without symbolic links', ExitCode::ERROR);
        }
        clearstatcache(true, $path);
        $stat = @lstat($path);
        $actualSize = is_array($stat) ? (int) $stat['size'] : -1;
        if ($actualSize !== $expectedSize) {
            throw new AgentError('crypto_protocol_error', 'ciphertext size does not match the framing formula', ExitCode::ERROR);
        }
        $handle = @fopen($path, 'rb');
        if ($handle === false) {
            throw new AgentError('crypto_protocol_error', 'unable to open ciphertext artifact', ExitCode::ERROR);
        }
        try {
            $openedStat = @fstat($handle);
            if (!is_array($openedStat) || (int) $openedStat['size'] !== $expectedSize) {
                throw new AgentError('crypto_protocol_error', 'ciphertext file changed while validating', ExitCode::ERROR);
            }
            $header = self::readExact($handle, self::HEADER_BYTES, 'secretstream header is truncated');
            if (strlen($header) !== self::HEADER_BYTES) {
                throw new AgentError('crypto_protocol_error', 'secretstream header is truncated', ExitCode::ERROR);
            }
            $frames = intdiv($plaintextSize, self::CHUNK_SIZE_BYTES) + 1;
            $remainder = $plaintextSize % self::CHUNK_SIZE_BYTES;
            $offset = self::HEADER_BYTES;
            for ($index = 0; $index < $frames; $index++) {
                $currentStat = @fstat($handle);
                if (!is_array($currentStat) || (int) $currentStat['size'] !== $expectedSize) {
                    throw new AgentError('crypto_protocol_error', 'ciphertext file changed while validating', ExitCode::ERROR);
                }
                $plainLength = $index < $frames - 1 ? self::CHUNK_SIZE_BYTES : $remainder;
                $expectedFrame = $plainLength + self::ABYTES;
                if (@fseek($handle, $offset) !== 0) {
                    throw new AgentError('crypto_protocol_error', 'unable to inspect ciphertext frame prefix', ExitCode::ERROR);
                }
                $prefix = self::readExact($handle, 4, 'secretstream frame prefix is truncated');
                if (strlen($prefix) !== 4) {
                    throw new AgentError('crypto_protocol_error', 'secretstream frame prefix is truncated', ExitCode::ERROR);
                }
                $unpacked = unpack('Nlength', $prefix);
                if ((int) ($unpacked['length'] ?? 0) !== $expectedFrame) {
                    throw new AgentError('crypto_protocol_error', 'secretstream frame length does not match deterministic framing', ExitCode::ERROR);
                }
                $offset += 4 + $expectedFrame;
            }
            if ($offset !== $actualSize) {
                throw new AgentError('crypto_protocol_error', 'ciphertext contains unexpected trailing bytes', ExitCode::ERROR);
            }
        } finally {
            @fclose($handle);
        }
    }

    /**
     * @param resource $input
     * @param resource $output
     * @return array{0: int, 1: int, 2: string}
     */
    private static function decryptStream($input, $output, string $key, string $aad): array
    {
        $hash = hash_init('sha256');
        $ciphertextSize = 0;
        $header = self::readExact($input, self::HEADER_BYTES, 'secretstream header is truncated');
        if (strlen($header) !== self::HEADER_BYTES) {
            throw new AgentError('crypto_protocol_error', 'secretstream header is truncated', ExitCode::ERROR);
        }
        hash_update($hash, $header);
        $ciphertextSize += self::HEADER_BYTES;
        $state = sodium_crypto_secretstream_xchacha20poly1305_init_pull($header, $key);
        $plaintextSize = 0;
        while (true) {
            $prefix = self::readExact($input, 4, 'secretstream frame prefix is truncated or missing final');
            if (strlen($prefix) < 4) {
                throw new AgentError('crypto_protocol_error', 'secretstream frame prefix is truncated or missing final', ExitCode::ERROR);
            }
            hash_update($hash, $prefix);
            $ciphertextSize += 4;
            $unpacked = unpack('Nlength', $prefix);
            $frameLength = (int) ($unpacked['length'] ?? 0);
            if ($frameLength < self::ABYTES || $frameLength > self::CHUNK_SIZE_BYTES + self::ABYTES) {
                throw new AgentError('crypto_protocol_error', 'secretstream frame length is outside the allowed range', ExitCode::ERROR);
            }
            $cipher = self::readExact($input, $frameLength, 'secretstream frame ciphertext is truncated');
            if (strlen($cipher) !== $frameLength) {
                throw new AgentError('crypto_protocol_error', 'secretstream frame ciphertext is truncated', ExitCode::ERROR);
            }
            hash_update($hash, $cipher);
            $ciphertextSize += $frameLength;
            $opened = sodium_crypto_secretstream_xchacha20poly1305_pull($state, $cipher, $aad);
            if (!is_array($opened) || !isset($opened[0], $opened[1])) {
                throw new AgentError('crypto_authentication_failed', 'secretstream authentication failed', ExitCode::ERROR);
            }
            [$plaintext, $tag] = $opened;
            $plaintextSize += strlen($plaintext);
            if ($plaintextSize > self::MAX_PLAINTEXT_BYTES) {
                throw new AgentError('crypto_protocol_error', 'plaintext exceeds the protocol limit', ExitCode::ERROR);
            }
            if ($frameLength === self::CHUNK_SIZE_BYTES + self::ABYTES) {
                if ($tag !== self::TAG_MESSAGE) {
                    throw new AgentError('crypto_protocol_error', 'full secretstream frame must use TAG_MESSAGE', ExitCode::ERROR);
                }
                self::writeAll($output, $plaintext);
                continue;
            }
            if ($tag !== self::TAG_FINAL) {
                throw new AgentError('crypto_protocol_error', 'final secretstream frame is missing or invalid', ExitCode::ERROR);
            }
            self::writeAll($output, $plaintext);
            $extra = @fread($input, 1);
            if (!is_string($extra) || $extra !== '') {
                throw new AgentError('crypto_protocol_error', 'secretstream has data after TAG_FINAL', ExitCode::ERROR);
            }
            break;
        }
        return [$plaintextSize, $ciphertextSize, hash_final($hash)];
    }

    /** @param resource $handle */
    private static function readUpTo($handle, int $length): string
    {
        $data = '';
        while (strlen($data) < $length && !feof($handle)) {
            $chunk = @fread($handle, $length - strlen($data));
            if ($chunk === false) {
                throw new AgentError('sealing_failed', 'error reading plaintext artifact', ExitCode::ERROR);
            }
            if ($chunk === '') {
                break;
            }
            $data .= $chunk;
        }
        return $data;
    }

    /** @param resource $handle */
    private static function readExact($handle, int $length, string $message): string
    {
        $data = '';
        while (strlen($data) < $length && !feof($handle)) {
            $chunk = @fread($handle, $length - strlen($data));
            if ($chunk === false) {
                throw new AgentError('crypto_protocol_error', 'error reading ciphertext artifact', ExitCode::ERROR);
            }
            if ($chunk === '') {
                break;
            }
            $data .= $chunk;
        }
        if (strlen($data) < $length) {
            throw new AgentError('crypto_protocol_error', $message, ExitCode::ERROR);
        }
        return $data;
    }

    /** @return resource */
    private static function createDestination(string $destination)
    {
        if (file_exists($destination) || is_link($destination)) {
            throw new AgentError('sealing_failed', 'destination artifact already exists', ExitCode::ERROR);
        }
        $previousUmask = umask(0077);
        try {
            $handle = @fopen($destination, 'xb');
        } finally {
            umask($previousUmask);
        }
        if ($handle === false) {
            throw new AgentError('sealing_failed', 'unable to create private artifact', ExitCode::ERROR);
        }
        @chmod($destination, 0600);
        return $handle;
    }

    /** @param resource $handle */
    private static function writeAll($handle, string $bytes, mixed $hash = null): void
    {
        if (is_object($hash)) {
            hash_update($hash, $bytes);
        }
        $length = strlen($bytes);
        $offset = 0;
        while ($offset < $length) {
            $written = @fwrite($handle, substr($bytes, $offset));
            if ($written === false || $written === 0) {
                throw new AgentError('sealing_failed', 'unable to write private artifact', ExitCode::ERROR);
            }
            $offset += $written;
        }
    }

    private static function assertPrimitives(): void
    {
        if (!extension_loaded('sodium')) {
            throw new AgentError('crypto_unavailable', 'PHP sodium extension is required', ExitCode::PRECONDITION);
        }
    }

    private static function assertKeyAndAad(string $key, string $aad): void
    {
        if (strlen($key) !== self::KEY_BYTES) {
            throw new AgentError('crypto_protocol_error', 'secretstream key must be 32 bytes', ExitCode::ERROR);
        }
    }
}
