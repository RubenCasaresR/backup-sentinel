"""Central API errors with a stable, non-leaking response envelope."""
class APIError(Exception):
    def __init__(self, status_code, code, message, details=None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


def not_found(entity):
    return APIError(404, 'not_found', f'{entity} not found')


def conflict(code='conflict', message='The requested change conflicts with existing data'):
    return APIError(409, code, message)


def invalid(code, message, details=None):
    return APIError(422, code, message, details)


def real_operations_disabled():
    return APIError(403, 'real_operations_disabled', 'Real backup, transfer and restore operations are disabled in Phase 3')
