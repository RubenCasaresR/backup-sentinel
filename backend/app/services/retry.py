"""Bounded retry policy with permanent failure classification."""
from dataclasses import dataclass

PERMANENT_FAILURES = frozenset({
    'authentication_failed',
    'authorization_failed',
    'authenticity_failed',
    'credentials_invalid',
    'integrity_failed',
    'invalid_configuration',
    'invalid_task',
    'permission_denied',
    'real_operations_disabled',
    'signature_invalid',
    'unsafe_configuration',
    'verification_failed',
    'artifact_checksum_mismatch',
    'artifact_not_encrypted',
    'artifact_size_mismatch',
    'completed_artifact_mismatch',
    'invalid_lab_item',
    'invalid_lab_mode',
    'invalid_lab_task',
    'invalid_run_key',
    'job_system_mismatch',
    'real_operations_not_blocked',
    'remote_size_mismatch',
    'secure_manifest_encryption',
    'secure_manifest_identity',
    'secure_manifest_integrity',
    'secure_manifest_provenance',
    'secure_manifest_schema',
    'secure_manifest_signing',
    'trust_key_mismatch',
    'unsafe_lab_path',
    'unsafe_lab_root',
    'unsafe_key_path',
})


@dataclass(frozen=True)
class RetryDecision:
    retry: bool
    attempt: int
    delay_seconds: int
    permanent: bool
    reason: str


class RetryPolicyService:
    def __init__(self, base_seconds=60, cap_seconds=3600, max_attempts=3):
        self.base_seconds = max(0, base_seconds)
        self.cap_seconds = max(0, cap_seconds)
        self.max_attempts = max(1, max_attempts)

    @staticmethod
    def is_permanent(code):
        return code in PERMANENT_FAILURES

    def delay_for(self, attempt):
        if self.base_seconds == 0:
            return 0
        exponent = max(0, attempt - 1)
        return min(self.cap_seconds, self.base_seconds * (2 ** exponent))

    def decide(self, attempts, code, max_attempts=None):
        maximum = max_attempts or self.max_attempts
        if self.is_permanent(code):
            return RetryDecision(False, attempts, 0, True, 'permanent_failure')
        if attempts >= maximum:
            return RetryDecision(False, attempts, 0, False, 'attempts_exhausted')
        return RetryDecision(True, attempts, self.delay_for(attempts), False, 'transient_failure')
