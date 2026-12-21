import base64
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
from nacl.public import PrivateKey, SealedBox
from nacl.signing import SigningKey

sys.path.insert(0, str(Path(__file__).resolve().parent))
from php_native import PHP_EXE, native_php_env
from test_phase1032_php_core import Fixture, _chmod

from sentinel_neubox.decrypt import (
    KeyEnvelopeDecoder,
    SecretStreamDecryptor,
    derive_public_key,
)
from sentinel_neubox.protocol import (
    CryptoError,
    KeyEnvelopeError,
    ManifestError,
    PackageError,
    ProtocolError,
    SignatureError,
    artifact_aad_bytes,
    artifact_aad_sha256,
    canonical_json,
    canonical_json_document,
    ciphertext_size,
    decode_canonical_json_document,
    decode_json_strict,
    manifest_signing_message,
    verify_manifest_signature,
)
from sentinel_neubox.verify import PackageVerifier

REPO = Path(__file__).resolve().parents[1]
HELPER = REPO / "agent" / "php" / "tests" / "crypto_helper.php"
JOB_A = "11111111-1111-4111-8111-111111111111"
JOB_B = "22222222-2222-4222-8222-222222222222"
DUMP_MARKER = b"CREATE TABLE users (id INT);\n-- Dump completed on 2026-12-17 12:00:00\n"


@pytest.fixture
def fixture():
    f = Fixture()
    yield f
    shutil.rmtree(f.root, ignore_errors=True)


def run_helper(*args, expect=0):
    result = subprocess.run(
        [str(PHP_EXE), str(HELPER), *[str(arg) for arg in args]],
        check=False,
        capture_output=True,
        text=True,
        env=native_php_env(),
    )
    if expect is not None and result.returncode != expect:
        raise AssertionError(
            f"helper exit {result.returncode} (expected {expect})\nSTDOUT: {result.stdout}\nSTDERR: {result.stderr}"
        )
    payload = None
    error = None
    if result.stdout.strip():
        payload = json.loads(result.stdout.splitlines()[-1])
    if result.stderr.strip():
        error = json.loads(result.stderr.splitlines()[-1])
    return result, payload, error


def write_private(path: Path, data: bytes) -> None:
    path.write_bytes(data)
    _chmod(path, 0o600)


class CryptoFixture:
    def __init__(self, fixture: Fixture) -> None:
        self.recipient = PrivateKey.generate()
        self.signing = SigningKey.generate()
        keys = fixture.private / "crypto_keys"
        keys.mkdir(mode=0o700)
        _chmod(keys, 0o700)
        self.encryption_public_file = keys / "recovery.pub"
        self.signing_seed_file = keys / "manifest.signing.seed"
        self.signing_public_file = keys / "manifest.signing.pub"
        write_private(self.encryption_public_file, self.recipient.public_key.encode())
        write_private(self.signing_seed_file, self.signing.encode())
        write_private(self.signing_public_file, self.signing.verify_key.encode())
        self.crypto = {
            "encryption_key_id": "recovery-v1",
            "encryption_public_key_file": str(self.encryption_public_file),
            "signing_key_id": "manifest-v1",
            "signing_private_key_file": str(self.signing_seed_file),
            "signing_public_key_file": str(self.signing_public_file),
        }
        fixture.write_config(fixture.make_config(lambda c: c.update({"crypto": self.crypto})))

    @property
    def recipient_public(self) -> bytes:
        return self.recipient.public_key.encode()

    @property
    def recipient_secret(self) -> bytes:
        return self.recipient.encode()

    @property
    def signing_public(self) -> bytes:
        return self.signing.verify_key.encode()

    @property
    def trusted_tuple(self) -> dict:
        return {("site_fixture", "source_fixture", "agent_fixture", "manifest-v1"): self.signing_public}


def seal_job(fixture: Fixture, crypto: CryptoFixture, backup_type="FILES", sequence=7):
    _, prepared, error = fixture.prepare(backup_type)
    assert error is None, prepared
    job_id = prepared["job_id"]
    token = prepared["token"]
    if backup_type in ("DATABASE", "FULL"):
        fixture.write_dump_result(job_id, DUMP_MARKER)
        _, finalized, error = fixture.cli(
            "finalize",
            f"--config={fixture.config_path}",
            f"--job={job_id}",
            f"--token={token}",
        )
        assert error is None, finalized
        assert finalized["state"] == "capture_complete_private"
    staging = fixture.staging_dir(job_id)
    plaintext = {}
    if backup_type in ("FILES", "FULL"):
        plaintext["files.zip"] = (staging / "files.zip").read_bytes()
    if backup_type in ("DATABASE", "FULL"):
        plaintext["database.sql"] = (staging / "database.sql").read_bytes()
    state_before = (fixture.state / "jobs" / job_id / "state.json").read_bytes()
    _, sealed, error = fixture.cli(
        "seal",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
        f"--sequence={sequence}",
    )
    assert error is None, sealed
    return job_id, token, sealed, staging / "sealed", plaintext, state_before


def resign_package(package: Path, signing_key: SigningKey, mutate) -> None:
    manifest_bytes = (package / "manifest.json").read_bytes()
    manifest = decode_canonical_json_document(manifest_bytes)
    mutate(manifest)
    rewritten = canonical_json_document(manifest, max_depth=24)
    for name, content in (
        ("manifest.json", rewritten),
        (
            "manifest.sig",
            signing_key.sign(manifest_signing_message(rewritten)).signature,
        ),
    ):
        path = package / name
        path.write_bytes(content)
        _chmod(path, 0o600)


def test_canonical_json_and_aad_match_php_and_reject_noncanonical_input(tmp_path):
    data = {
        "z": [1, True, None, -9007199254740991, 9007199254740991],
        "a": {
            "unicode": "ñ\u2028😀",
            "escapes": 'quotes"\\\n\t\x01\x7f',
        },
        "empty_object": {},
        "empty_list": [],
    }
    raw_input = tmp_path / "input.json"
    raw_input.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    out = tmp_path / "canonical.json"
    _, payload, error = run_helper("canonical-file", raw_input, out)
    assert error is None, payload
    canonical = canonical_json_document(data, max_depth=24)
    assert out.read_bytes() == canonical
    assert payload["canonical_size"] == len(canonical)
    assert decode_canonical_json_document(canonical) == data

    for bad in (
        b'{"a":1,"a":2}\n',
        b'{"a":1.0}\n',
        b'{"a":-0}\n',
        b'{"a":9007199254740992}\n',
        b'{"a":NaN}\n',
        b'\xef\xbb\xbf{"a":1}\n',
        b'{"a":"\xed\xa0\x80"}\n',
    ):
        with pytest.raises(ProtocolError):
            decode_json_strict(bad)
    for noncanonical in (
        b'{"a": 1}\n',
        b'{"b":1,"a":2}\n',
        b'{"a":1}',
        b'{"a":1}\r\n',
    ):
        with pytest.raises(ProtocolError):
            decode_canonical_json_document(noncanonical)
    with pytest.raises(ProtocolError):
        canonical_json({"a": 1.5})
    with pytest.raises(ProtocolError):
        canonical_json({"a": 9007199254740992})
    with pytest.raises(ProtocolError):
        canonical_json({"a": "\ud800"})

    _, php_aad, error = run_helper(
        "aad-hash", JOB_A, "files.zip.enc", "recovery-v1", "zip", "225"
    )
    assert error is None, php_aad
    assert php_aad["aad_sha256"] == "50c255b887a5279d3b7e6cb36fc0c53db8dbb4f5ec57c4aef78cc5bae8cbf4b3"
    assert php_aad["aad_sha256"] == artifact_aad_sha256(
        JOB_A, "files.zip.enc", "recovery-v1", "zip", 225
    )
    assert base64.b64decode(php_aad["aad_base64"]) == artifact_aad_bytes(
        JOB_A, "files.zip.enc", "recovery-v1", "zip", 225
    )


def test_secretstream_php_encrypt_python_decrypt_boundaries_and_authentication(tmp_path):
    key = os.urandom(32)
    aad = artifact_aad_bytes(JOB_A, "files.zip.enc", "recovery-v1", "zip", 5)
    key_file = tmp_path / "key.bin"
    aad_file = tmp_path / "aad.bin"
    write_private(key_file, key)
    write_private(aad_file, aad)
    for size in (0, 1, 1048575, 1048576, 1048577):
        plaintext = os.urandom(size)
        plain_file = tmp_path / f"plain-{size}.bin"
        cipher_file = tmp_path / f"cipher-{size}.bin"
        write_private(plain_file, plaintext)
        _, result, error = run_helper(
            "secretstream-encrypt", key_file, aad_file, plain_file, cipher_file
        )
        assert error is None, result
        wire = cipher_file.read_bytes()
        assert len(wire) == ciphertext_size(size) == result["ciphertext_size"]
        assert result["ciphertext_sha256"] == hashlib.sha256(wire).hexdigest()
        structure = SecretStreamDecryptor.validate_structure_bytes(wire, size)
        assert structure["frames"] == size // 1048576 + 1
        assert structure["plaintext_size"] == size
        assert (
            SecretStreamDecryptor.decrypt_bytes(
                wire, key, aad, expected_plaintext_size=size
            )
            == plaintext
        )

    basic_plain = tmp_path / "basic-plain.bin"
    basic_cipher = tmp_path / "basic-cipher.bin"
    write_private(basic_plain, b"hello")
    run_helper("secretstream-encrypt", key_file, aad_file, basic_plain, basic_cipher)
    wire = basic_cipher.read_bytes()
    assert len(wire) == ciphertext_size(5)

    tampered_payload = bytearray(wire)
    tampered_payload[-1] ^= 0x01
    with pytest.raises(CryptoError):
        SecretStreamDecryptor.decrypt_bytes(
            bytes(tampered_payload), key, aad, expected_plaintext_size=5
        )
    with pytest.raises(CryptoError):
        SecretStreamDecryptor.decrypt_bytes(wire, os.urandom(32), aad, expected_plaintext_size=5)
    with pytest.raises(CryptoError):
        SecretStreamDecryptor.decrypt_bytes(wire, key, aad + b"\n", expected_plaintext_size=5)
    with pytest.raises(ProtocolError):
        SecretStreamDecryptor.decrypt_bytes(wire[:-1], key, aad, expected_plaintext_size=5)
    with pytest.raises(ProtocolError):
        SecretStreamDecryptor.decrypt_bytes(wire + b"\x00", key, aad, expected_plaintext_size=5)
    bad_prefix = bytearray(wire)
    bad_prefix[27] ^= 0x01
    with pytest.raises(ProtocolError):
        SecretStreamDecryptor.decrypt_bytes(bytes(bad_prefix), key, aad)
    with pytest.raises(ProtocolError):
        SecretStreamDecryptor.decrypt_bytes(wire[:27], key, aad)
    with pytest.raises(ProtocolError):
        SecretStreamDecryptor.decrypt_bytes(b"", key, aad)


def test_key_envelope_interoperability_and_canonical_base64(tmp_path):
    recipient = PrivateKey.generate()
    public = recipient.public_key.encode()
    secret = recipient.encode()
    content = os.urandom(32)
    content_file = tmp_path / "content.bin"
    public_file = tmp_path / "recovery.pub"
    sealed_file = tmp_path / "sealed.bin"
    write_private(content_file, content)
    write_private(public_file, public)
    _, result, error = run_helper("envelope-seal", content_file, public_file, sealed_file)
    assert error is None, result
    sealed = sealed_file.read_bytes()
    assert len(sealed) == 80 == result["sealed_size"]
    assert KeyEnvelopeDecoder.open_raw(sealed, public, secret) == content
    envelope = {
        "format": "sodium-box-seal-x25519-xsalsa20poly1305/v1",
        "recipient_key_id": "recovery-v1",
        "sealed_key_base64": base64.b64encode(sealed).decode("ascii"),
    }
    assert KeyEnvelopeDecoder.open(envelope, public, secret, expected_recipient_key_id="recovery-v1") == content
    other = PrivateKey.generate()
    with pytest.raises(KeyEnvelopeError):
        KeyEnvelopeDecoder.open_raw(sealed, other.public_key.encode(), other.encode())
    for bad_b64 in (
        envelope["sealed_key_base64"] + "\n",
        envelope["sealed_key_base64"].rstrip("="),
        " " + envelope["sealed_key_base64"],
        base64.b64encode(os.urandom(79)).decode("ascii"),
    ):
        bad = dict(envelope, sealed_key_base64=bad_b64)
        with pytest.raises(KeyEnvelopeError):
            KeyEnvelopeDecoder.decode(bad)
    with pytest.raises(KeyEnvelopeError):
        KeyEnvelopeDecoder.open(envelope, public, secret, expected_recipient_key_id="other")

    python_sealed = SealedBox(recipient.public_key).encrypt(content)
    assert len(python_sealed) == 80
    python_sealed_file = tmp_path / "python-sealed.bin"
    public_copy = tmp_path / "public-copy.bin"
    secret_file = tmp_path / "secret.bin"
    opened_content = tmp_path / "opened-content.bin"
    write_private(python_sealed_file, python_sealed)
    write_private(public_copy, public)
    write_private(secret_file, secret)
    _, result, error = run_helper(
        "envelope-open", python_sealed_file, public_copy, secret_file, opened_content
    )
    assert error is None, result
    assert opened_content.read_bytes() == content
    assert derive_public_key(secret) == public


def test_signing_interoperability_domain_and_tamper_rejection(tmp_path):
    signing = SigningKey.generate()
    seed = signing.encode()
    public = signing.verify_key.encode()
    manifest = canonical_json_document({"kind": "fixture", "value": "ñ"}, max_depth=24)
    manifest_file = tmp_path / "manifest.json"
    seed_file = tmp_path / "seed.bin"
    public_file = tmp_path / "public.bin"
    signature_file = tmp_path / "manifest.sig"
    write_private(manifest_file, manifest)
    write_private(seed_file, seed)
    write_private(public_file, public)
    _, result, error = run_helper("sign", manifest_file, seed_file, public_file, signature_file)
    assert error is None, result
    signature = signature_file.read_bytes()
    assert len(signature) == 64
    verify_manifest_signature(manifest, signature, public)
    _, result, error = run_helper("verify-signature", manifest_file, signature_file, public_file)
    assert error is None, result

    python_signature = signing.sign(manifest_signing_message(manifest)).signature
    assert python_signature == signature
    python_sig_file = tmp_path / "python.sig"
    write_private(python_sig_file, python_signature)
    _, _, error = run_helper("verify-signature", manifest_file, python_sig_file, public_file)
    assert error is None
    raw_signature = signing.sign(manifest).signature
    with pytest.raises(SignatureError):
        verify_manifest_signature(manifest, raw_signature, public)
    tampered = bytearray(signature)
    tampered[0] ^= 0x01
    with pytest.raises(SignatureError):
        verify_manifest_signature(manifest, bytes(tampered), public)
    with pytest.raises(SignatureError):
        verify_manifest_signature(manifest + b" ", signature, public)
    with pytest.raises(SignatureError):
        verify_manifest_signature(manifest, signature, SigningKey.generate().verify_key.encode())
    tampered_sig_file = tmp_path / "tampered.sig"
    write_private(tampered_sig_file, bytes(tampered))
    _, _, error = run_helper(
        "verify-signature", manifest_file, tampered_sig_file, public_file, expect=1
    )
    assert error["error"]["code"] == "signature_invalid"


def test_crypto_config_is_optional_and_validated(fixture):
    _, _, error = fixture.cli("probe", f"--config={fixture.config_path}")
    assert error is None
    assert fixture.config.get("crypto") is None
    crypto = CryptoFixture(fixture)
    _, _, error = fixture.cli("probe", f"--config={fixture.config_path}")
    assert error is None

    bad = dict(crypto.crypto, signing_key_id=crypto.crypto["encryption_key_id"])
    fixture.write_config(fixture.make_config(lambda c: c.update({"crypto": bad})))
    _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
    assert error["error"]["code"] == "config_invalid"

    bad = dict(crypto.crypto)
    bad.pop("signing_public_key_file")
    fixture.write_config(fixture.make_config(lambda c: c.update({"crypto": bad})))
    _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
    assert error["error"]["code"] == "config_invalid"

    bad = dict(crypto.crypto, extra="field")
    fixture.write_config(fixture.make_config(lambda c: c.update({"crypto": bad})))
    _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
    assert error["error"]["code"] == "config_invalid"

    fixture.write_config(fixture.make_config(lambda c: c.update({"crypto": crypto.crypto})))
    _chmod(crypto.signing_seed_file, 0o644)
    try:
        _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
        assert error["error"]["code"] == "secret_file_insecure"
    finally:
        _chmod(crypto.signing_seed_file, 0o600)

    write_private(crypto.signing_seed_file, b"short")
    _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
    assert error["error"]["code"] == "key_file_invalid"

    write_private(crypto.signing_seed_file, SigningKey.generate().encode())
    _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
    assert error["error"]["code"] == "key_file_invalid"

    outside = fixture.root / "outside.pub"
    write_private(outside, os.urandom(32))
    bad = dict(crypto.crypto, encryption_public_key_file=str(outside))
    fixture.write_config(fixture.make_config(lambda c: c.update({"crypto": bad})))
    _, _, error = fixture.cli("probe", f"--config={fixture.config_path}", expect=3)
    assert error["error"]["code"] == "secret_file_insecure"


@pytest.mark.parametrize("backup_type", ["FILES", "DATABASE", "FULL"])
def test_sealed_package_verify_decrypt_cleanup_and_no_ready(fixture, tmp_path, backup_type):
    crypto = CryptoFixture(fixture)
    expected_artifact_names = {
        "FILES": ["files.zip.enc"],
        "DATABASE": ["database.sql.enc"],
        "FULL": ["files.zip.enc", "database.sql.enc"],
    }[backup_type]
    job_id, token, sealed, package, plaintexts, _ = seal_job(fixture, crypto, backup_type, 7)
    assert sealed["ok"] is True
    assert sealed["command"] == "seal"
    assert sealed["job_id"] == job_id
    assert sealed["type"] == backup_type
    assert sealed["state"] == "sealed_private"
    assert sealed["sequence_number"] == 7
    assert sealed["encrypted"] is True
    assert sealed["signed"] is True
    assert sealed["publishable"] is False
    assert sealed["sealed"]["package_dir"] == "sealed"

    staging = fixture.staging_dir(job_id)
    assert package.is_dir()
    assert stat.S_IMODE(os.stat(package).st_mode) == 0o700
    expected_entries = {"manifest.json", "manifest.sig", *expected_artifact_names}
    assert set(os.listdir(package)) == expected_entries
    for entry in expected_entries:
        assert stat.S_IMODE(os.stat(package / entry).st_mode) == 0o600
    assert not (fixture.private / "ready").exists()
    assert not (fixture.root / "ready").exists()

    manifest_bytes = (package / "manifest.json").read_bytes()
    manifest = decode_canonical_json_document(manifest_bytes)
    assert manifest["backup_id"] == job_id
    assert manifest["backup_type"] == backup_type
    assert manifest["sequence_number"] == 7
    assert manifest["status"] == "complete"
    assert [entry["name"] for entry in manifest["artifacts"]] == expected_artifact_names
    assert manifest["encryption"]["encryption_key_id"] == "recovery-v1"
    assert manifest["signature"]["key_id"] == "manifest-v1"
    assert "publishable" not in manifest

    verifier = PackageVerifier(trusted_keys=crypto.trusted_tuple)
    summary = verifier.verify(
        package,
        expected_job_id=job_id,
        expected_type=backup_type,
        expected_sequence=7,
        expected_identity=("site_fixture", "source_fixture", "agent_fixture"),
    )
    assert summary["verified"] is True
    assert summary["encrypted"] is True
    assert summary["signed"] is True
    assert summary["publishable"] is False
    assert summary["decryption_verified"] is False
    assert summary["job_type"] == backup_type
    assert summary["sequence_number"] == 7
    assert [artifact["name"] for artifact in summary["artifacts"]] == expected_artifact_names
    assert summary["manifest_sha256"] == hashlib.sha256(manifest_bytes).hexdigest()

    restored_dir = tmp_path / f"restored-{backup_type}"
    decrypted = verifier.verify_and_decrypt(
        package,
        recovery_secret_key=crypto.recipient_secret,
        recipient_public_key=crypto.recipient_public,
        output_dir=restored_dir,
        expected_job_id=job_id,
        expected_type=backup_type,
        expected_sequence=7,
        expected_identity=("site_fixture", "source_fixture", "agent_fixture"),
    )
    assert decrypted["verified"] is True
    assert decrypted["decryption_verified"] is True
    assert decrypted["restored"] is True
    assert stat.S_IMODE(os.stat(restored_dir).st_mode) == 0o700
    for name, content in plaintexts.items():
        assert (restored_dir / name).read_bytes() == content
        assert stat.S_IMODE(os.stat(restored_dir / name).st_mode) == 0o600
    assert set(os.listdir(restored_dir)) == set(plaintexts)

    if backup_type == "FILES":
        memory_only = verifier.verify_and_decrypt(
            package, recovery_secret_key=crypto.recipient_secret
        )
        assert memory_only["decryption_verified"] is True
        assert memory_only["restored"] is False
        assert memory_only["output_dir"] is None
        existing_dir = tmp_path / "existing-restored"
        existing_dir.mkdir(mode=0o700)
        _chmod(existing_dir, 0o700)
        in_place = verifier.verify_and_decrypt(
            package,
            recovery_secret_key=crypto.recipient_secret,
            output_dir=existing_dir,
        )
        assert in_place["restored"] is True
        assert (existing_dir / "files.zip").read_bytes() == plaintexts["files.zip"]
        assert stat.S_IMODE(os.stat(existing_dir).st_mode) == 0o700
        assert stat.S_IMODE(os.stat(existing_dir / "files.zip").st_mode) == 0o600

    _, verified, error = fixture.cli("verify", f"--config={fixture.config_path}", f"--job={job_id}")
    assert error is None, verified
    verification = verified["verification"]
    assert verification["verified"] is True
    assert verification["capture_state"] == "sealed_private"
    assert verification["encrypted"] is True
    assert verification["signed"] is True
    assert verification["publishable"] is False
    assert verification["sealed"]["verified"] is True
    assert verification["sealed"]["encrypted"] is True
    assert verification["sealed"]["signed"] is True
    assert [artifact["name"] for artifact in verification["sealed"]["artifacts"]] == expected_artifact_names
    if backup_type in ("FILES", "FULL"):
        assert verification["files"]["files_count"] == 4
    if backup_type in ("DATABASE", "FULL"):
        assert verification["database"]["marker_valid"] is True

    _, cleaned, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None, cleaned
    assert cleaned["state"] == "sealed_private"
    assert cleaned["artifacts_preserved"] is True
    assert cleaned["lock_released"] is True
    assert cleaned["verify"]["sealed"]["verified"] is True
    assert not fixture.lock_dir().exists()
    assert not fixture.work_dir(job_id).exists()
    if backup_type in ("FILES", "FULL"):
        assert staging.joinpath("files.zip").exists()
    assert package.joinpath("manifest.json").exists()
    for name in plaintexts:
        assert (staging / name).exists()
    assert (package / "manifest.json").read_bytes() == manifest_bytes

    audit = fixture.audit_path.read_text(encoding="utf-8")
    assert "job.sealed" in audit
    assert "job.cleanup" in audit
    assert "job.verify" in audit
    log_output = json.dumps(sealed) + json.dumps(verified) + json.dumps(cleaned) + audit
    assert crypto.signing.encode().hex() not in log_output
    assert base64.b64encode(crypto.signing.encode()).decode("ascii") not in log_output
    assert crypto.recipient_secret.hex() not in log_output
    assert "fixture-pass-123456" not in log_output


def test_package_tampering_wrong_bindings_and_authenticated_decryption(fixture, tmp_path):
    crypto = CryptoFixture(fixture)
    job_id, _, _sealed, package, plaintexts, _ = seal_job(fixture, crypto, "FILES", 7)
    baseline = PackageVerifier(trusted_keys=crypto.trusted_tuple)
    assert baseline.verify(
        package,
        expected_job_id=job_id,
        expected_type="FILES",
        expected_sequence=7,
        expected_identity=("site_fixture", "source_fixture", "agent_fixture"),
    )["verified"] is True

    def clone(name):
        target = tmp_path / name
        shutil.copytree(package, target)
        return target

    altered_manifest = clone("altered-manifest")
    manifest = decode_canonical_json_document((altered_manifest / "manifest.json").read_bytes())
    manifest["sequence_number"] = 8
    (altered_manifest / "manifest.json").write_bytes(canonical_json_document(manifest))
    with pytest.raises(SignatureError):
        baseline.verify(altered_manifest)

    bad_sig = clone("bad-sig")
    sig = bytearray((bad_sig / "manifest.sig").read_bytes())
    sig[0] ^= 0x01
    (bad_sig / "manifest.sig").write_bytes(bytes(sig))
    with pytest.raises(SignatureError):
        baseline.verify(bad_sig)

    noncanonical = clone("noncanonical")
    raw_manifest = (noncanonical / "manifest.json").read_bytes()
    (noncanonical / "manifest.json").write_bytes(raw_manifest + b" ")
    with pytest.raises(ManifestError):
        baseline.verify(noncanonical)

    artifact_tampered = clone("artifact-tampered")
    artifact_path = artifact_tampered / "files.zip.enc"
    data = bytearray(artifact_path.read_bytes())
    data[-1] ^= 0x01
    artifact_path.write_bytes(bytes(data))
    with pytest.raises(PackageError):
        baseline.verify(artifact_tampered)

    extra = clone("extra")
    extra_file = extra / "unexpected.bin"
    write_private(extra_file, b"unexpected")
    with pytest.raises(PackageError):
        baseline.verify(extra)

    missing = clone("missing")
    (missing / "files.zip.enc").unlink()
    with pytest.raises(PackageError):
        baseline.verify(missing)

    symlinked = clone("symlinked")
    target = tmp_path / "outside-artifact.bin"
    write_private(target, (symlinked / "files.zip.enc").read_bytes())
    (symlinked / "files.zip.enc").unlink()
    os.symlink(target, symlinked / "files.zip.enc")
    with pytest.raises(PackageError):
        baseline.verify(symlinked)

    if os.name == "posix":
        insecure_dir = clone("insecure-dir")
        _chmod(insecure_dir, 0o755)
        with pytest.raises(PackageError):
            baseline.verify(insecure_dir)
        _chmod(insecure_dir, 0o700)
        assert baseline.verify(insecure_dir, expected_job_id=job_id, expected_type="FILES", expected_sequence=7)["verified"] is True

        insecure_file = clone("insecure-file")
        _chmod(insecure_file / "files.zip.enc", 0o644)
        with pytest.raises(PackageError):
            baseline.verify(insecure_file)
        _chmod(insecure_file / "files.zip.enc", 0o600)
        assert baseline.verify(insecure_file, expected_job_id=job_id, expected_type="FILES", expected_sequence=7)["verified"] is True

    bad_envelope = clone("bad-envelope")
    replacement = base64.b64encode(os.urandom(80)).decode("ascii")

    def mutate_envelope(manifest_obj):
        manifest_obj["artifacts"][0]["encryption"]["key_envelope"]["sealed_key_base64"] = replacement

    resign_package(bad_envelope, crypto.signing, mutate_envelope)
    assert baseline.verify(bad_envelope, expected_job_id=job_id, expected_type="FILES", expected_sequence=7)["verified"] is True
    bad_output = tmp_path / "bad-output"
    with pytest.raises(KeyEnvelopeError):
        baseline.verify_and_decrypt(
            bad_envelope,
            recovery_secret_key=crypto.recipient_secret,
            output_dir=bad_output,
        )
    assert not bad_output.exists()

    rehashed_tamper = clone("rehashed-tamper")
    artifact = rehashed_tamper / "files.zip.enc"
    tampered_bytes = bytearray(artifact.read_bytes())
    tampered_bytes[-1] ^= 0x01
    artifact.write_bytes(bytes(tampered_bytes))
    new_hash = hashlib.sha256(bytes(tampered_bytes)).hexdigest()

    def mutate_hash(manifest_obj):
        manifest_obj["artifacts"][0]["ciphertext_sha256"] = new_hash

    resign_package(rehashed_tamper, crypto.signing, mutate_hash)
    assert baseline.verify(rehashed_tamper, expected_job_id=job_id, expected_type="FILES", expected_sequence=7)["verified"] is True
    existing_output = tmp_path / "existing-empty"
    existing_output.mkdir(mode=0o700)
    _chmod(existing_output, 0o700)
    with pytest.raises(CryptoError):
        baseline.verify_and_decrypt(
            rehashed_tamper,
            recovery_secret_key=crypto.recipient_secret,
            output_dir=existing_output,
        )
    assert existing_output.is_dir()
    assert list(existing_output.iterdir()) == []

    with pytest.raises(KeyEnvelopeError):
        baseline.verify_and_decrypt(package, recovery_secret_key=PrivateKey.generate().encode())
    with pytest.raises(KeyEnvelopeError):
        baseline.verify_and_decrypt(
            package,
            recovery_secret_key=crypto.recipient_secret,
            recipient_public_key=PrivateKey.generate().public_key.encode(),
        )

    def mutate_aad(manifest_obj):
        manifest_obj["artifacts"][0]["encryption"]["aad_sha256"] = "0" * 64

    bad_aad = clone("bad-aad")
    resign_package(bad_aad, crypto.signing, mutate_aad)
    with pytest.raises(ManifestError):
        baseline.verify(bad_aad)

    future = clone("future")
    future_timestamp = "2999-01-01T00:00:00Z"

    def mutate_future(manifest_obj):
        manifest_obj["created_at_utc"] = future_timestamp
        manifest_obj["completed_at_utc"] = future_timestamp

    resign_package(future, crypto.signing, mutate_future)
    with pytest.raises(ManifestError):
        baseline.verify(future)

    trusted_by_id = PackageVerifier(trusted_keys={"manifest-v1": crypto.signing_public})
    assert trusted_by_id.verify(
        package,
        expected_job_id=job_id,
        expected_type="FILES",
        expected_sequence=7,
        expected_identity=("site_fixture", "source_fixture", "agent_fixture"),
    )["verified"] is True
    for kwargs in (
        {"expected_job_id": JOB_B},
        {"expected_type": "FULL"},
        {"expected_sequence": 8},
        {"expected_identity": ("site_fixture", "source_fixture", "other_agent")},
        {"expected_identity": {"site_id": "site_fixture", "source_id": "source_fixture", "agent_id": "other_agent"}},
    ):
        with pytest.raises(ManifestError):
            trusted_by_id.verify(package, **kwargs)
    with pytest.raises(SignatureError):
        PackageVerifier(signing_public_key=SigningKey.generate().verify_key.encode()).verify(package)
    with pytest.raises(SignatureError):
        PackageVerifier().verify(package)

    unknown_key = clone("unknown-key")

    def mutate_unknown(manifest_obj):
        manifest_obj["signature"]["key_id"] = "unknown-v1"

    resign_package(unknown_key, crypto.signing, mutate_unknown)
    with pytest.raises(SignatureError):
        trusted_by_id.verify(unknown_key)
    with pytest.raises(SignatureError):
        baseline.verify(unknown_key)

    wrong_resign = clone("wrong-resign")
    resign_package(wrong_resign, SigningKey.generate(), lambda manifest_obj: None)
    with pytest.raises(SignatureError):
        trusted_by_id.verify(wrong_resign)

    assert plaintexts["files.zip"] == (fixture.staging_dir(job_id) / "files.zip").read_bytes()


def test_cli_seal_rejects_invalid_inputs_and_preserves_state(fixture, tmp_path):
    CryptoFixture(fixture)
    _, prepared, error = fixture.prepare("FILES")
    assert error is None
    job_id = prepared["job_id"]
    token = prepared["token"]

    for sequence in ("0", "-1", "abc", "9007199254740992"):
        _, _, error = fixture.cli(
            "seal",
            f"--config={fixture.config_path}",
            f"--job={job_id}",
            f"--token={token}",
            f"--sequence={sequence}",
            expect=2,
        )
        assert error["error"]["code"] == "usage_invalid"
        assert fixture.lock_dir().exists()
    _, _, error = fixture.cli(
        "seal",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={'0' * 64}",
        "--sequence=7",
        expect=4,
    )
    assert error["error"]["code"] == "lock_not_owned"
    assert fixture.lock_dir().exists()
    assert not fixture.staging_dir(job_id).joinpath("sealed").exists()

    state_path = fixture.state / "jobs" / job_id / "state.json"
    old_state = tmp_path / "old-state.json"
    write_private(old_state, state_path.read_bytes())
    _, sealed, error = fixture.cli(
        "seal",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
        "--sequence=7",
    )
    assert error is None, sealed
    assert sealed["state"] == "sealed_private"

    _, _, error = fixture.cli(
        "seal",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
        "--sequence=7",
        expect=7,
    )
    assert error["error"]["code"] == "state_conflict"

    _, _, error = run_helper(
        "seal-package",
        f"--config={fixture.config_path}",
        f"--state={old_state}",
        f"--job={job_id}",
        "--sequence=7",
        expect=1,
    )
    assert error["error"]["code"] == "sealed_package_exists"
    assert (fixture.staging_dir(job_id) / "sealed" / "manifest.json").is_file()
    assert not list(fixture.staging_dir(job_id).glob(".sealing.*"))

    _, cleaned, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None, cleaned
    assert cleaned["state"] == "sealed_private"
    assert not fixture.lock_dir().exists()

    _, prepared_db, error = fixture.prepare("DATABASE")
    assert error is None
    db_job = prepared_db["job_id"]
    db_token = prepared_db["token"]
    _, _, error = fixture.cli(
        "seal",
        f"--config={fixture.config_path}",
        f"--job={db_job}",
        f"--token={db_token}",
        "--sequence=7",
        expect=7,
    )
    assert error["error"]["code"] == "state_conflict"
    assert not fixture.staging_dir(db_job).joinpath("sealed").exists()
    assert fixture.lock_dir().exists()
    _, failed, error = fixture.cli(
        "fail",
        f"--config={fixture.config_path}",
        f"--job={db_job}",
        f"--token={db_token}",
        "--reason=database_dump_failed",
    )
    assert error is None, failed
    _, cleaned_db, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={db_job}",
        f"--token={db_token}",
    )
    assert error is None, cleaned_db
    assert cleaned_db["artifacts_preserved"] is False
    assert not fixture.lock_dir().exists()


def test_cli_seal_without_crypto_config_fails_closed_and_cleanup_works(fixture):
    _, prepared, error = fixture.prepare("FILES")
    assert error is None
    job_id = prepared["job_id"]
    token = prepared["token"]
    _, _, error = fixture.cli(
        "seal",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
        "--sequence=7",
        expect=3,
    )
    assert error["error"]["code"] == "crypto_not_configured"
    assert not fixture.staging_dir(job_id).joinpath("sealed").exists()
    assert fixture.lock_dir().exists()
    _, cleaned, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None, cleaned
    assert cleaned["state"] == "capture_complete_private"
    assert not fixture.lock_dir().exists()


def test_cli_verify_and_cleanup_reject_tampered_sealed_package(fixture):
    crypto = CryptoFixture(fixture)
    job_id, token, _, package, _, _ = seal_job(fixture, crypto, "FILES", 7)
    artifact = package / "files.zip.enc"
    original = artifact.read_bytes()
    tampered = bytearray(original)
    tampered[-1] ^= 0x01
    artifact.write_bytes(bytes(tampered))
    _chmod(artifact, 0o600)
    _, _, error = fixture.cli("verify", f"--config={fixture.config_path}", f"--job={job_id}", expect=1)
    assert error["error"]["code"] == "package_verification_failed"
    _, _, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
        expect=1,
    )
    assert error["error"]["code"] == "package_verification_failed"
    assert fixture.lock_dir().exists()
    assert fixture.staging_dir(job_id).joinpath("private-metadata.json").is_file()
    artifact.write_bytes(original)
    _chmod(artifact, 0o600)
    _, verified, error = fixture.cli("verify", f"--config={fixture.config_path}", f"--job={job_id}")
    assert error is None, verified
    extra = package / "extra.bin"
    write_private(extra, b"extra")
    _, _, error = fixture.cli("verify", f"--config={fixture.config_path}", f"--job={job_id}", expect=1)
    assert error["error"]["code"] == "package_verification_failed"
    extra.unlink()
    _, cleaned, error = fixture.cli(
        "cleanup",
        f"--config={fixture.config_path}",
        f"--job={job_id}",
        f"--token={token}",
    )
    assert error is None, cleaned
    assert cleaned["artifacts_preserved"] is True


def test_hardlink_from_excluded_and_external_paths_rejected(fixture):
    excluded = fixture.source / "site" / "skip.txt"
    hardlink = fixture.source / "site" / "linked-excluded.txt"
    os.link(excluded, hardlink)
    try:
        _, _, error = fixture.prepare("FILES", expect=5)
        assert error["error"]["code"] == "hardlink_rejected"
        assert not fixture.lock_dir().exists()
        assert not fixture.staging_dir(JOB_A).exists()
    finally:
        hardlink.unlink()

    external = fixture.root / "outside-source.txt"
    external.write_text("outside\n", encoding="utf-8")
    _chmod(external, 0o600)
    hardlink = fixture.source / "site" / "linked-external.txt"
    os.link(external, hardlink)
    try:
        _, _, error = fixture.prepare("FILES", expect=5)
        assert error["error"]["code"] == "hardlink_rejected"
        assert not fixture.lock_dir().exists()
    finally:
        hardlink.unlink()
        external.unlink()
