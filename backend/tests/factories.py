"""Small factories used only by the Phase 3 tests."""
from backend.app.services.demo import seed_demo


def account_payload(**updates):
    payload = {
        'name': 'Account One',
        'provider': 'NEUBOX',
        'host': 'account.example',
        'connection_protocol': 'FTPS',
        'credentials_reference': 'secret-ref://tests/account',
        'status': 'ACTIVE',
    }
    payload.update(updates)
    return payload


def create_account(client, **updates):
    response = client.post('/api/v1/hosting-accounts', json=account_payload(**updates))
    assert response.status_code == 201, response.text
    return response.json()


def system_payload(account_id, **updates):
    payload = {
        'hosting_account_id': account_id,
        'name': 'System One',
        'domain': 'system.example',
        'system_type': 'WEBSITE',
        'authorized_directories': ['public_html'],
        'database_references': ['system_db'],
        'criticality': 'MEDIUM',
        'status': 'ACTIVE',
    }
    payload.update(updates)
    return payload


def create_system(client, account_id, **updates):
    response = client.post('/api/v1/systems', json=system_payload(account_id, **updates))
    assert response.status_code == 201, response.text
    return response.json()


def policy_payload(system_id, **updates):
    payload = {
        'system_id': system_id,
        'name': 'Policy One',
        'frequency': 'DAILY',
        'backup_type': 'FULL',
        'storage_budget_bytes': 64 * 1024 * 1024,
    }
    payload.update(updates)
    return payload


def create_policy(client, system_id, **updates):
    response = client.post('/api/v1/policies', json=policy_payload(system_id, **updates))
    assert response.status_code == 201, response.text
    return response.json()


def create_job(client, system_id, **updates):
    payload = {'system_id': system_id, 'job_type': 'FULL'}
    payload.update(updates)
    response = client.post('/api/v1/jobs', json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def seed(session):
    return seed_demo(session)
