import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ReactNode } from 'react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiModeProvider } from '@/app/ApiModeProvider';
import { AccountFormModal } from '@/features/accounts/AccountForm';
import { BackupDetailPage } from '@/features/backups/BackupDetailPage';
import { RestoreFormModal } from '@/features/restorations/RestoreForm';
import { isRestoreEligible, type RestorableArtifact } from '@/lib/restore';
import type { BackupArtifact } from '@/types/api';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function page(items: unknown[]) {
  return { items, total: items.length, page: 1, page_size: 100, pages: 1 };
}

function renderWithProviders(ui: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ApiModeProvider>{ui}</ApiModeProvider>
    </QueryClientProvider>,
  );
}

function artifact(overrides: Partial<BackupArtifact> = {}): BackupArtifact {
  return {
    id: 'artifact-sede-demo',
    system_id: 'system-sede-demo',
    hosting_account_id: null,
    retention_policy_id: null,
    storage_location_id: 'storage-primary',
    backup_type: 'FULL',
    agent_identity: null,
    size_bytes: 180 * 1024 ** 2,
    sha256: 'a'.repeat(64),
    encryption_status: 'ENCRYPTED',
    authenticity_status: 'VERIFIED',
    verification_status: 'VERIFIED',
    catalog_status: 'CATALOGED',
    recovery_status: 'NOT_REQUESTED',
    storage_reference: 'demo/sede-demo/file.age',
    manifest_version: '1',
    manifest_valid: true,
    physical_expected: true,
    is_pinned: false,
    pin_reason: null,
    key_id: 'demo-key',
    last_verified_at: '2026-12-09T00:00:00Z',
    execution_mode: 'SIMULATED',
    created_at: '2026-12-09T00:00:00Z',
    updated_at: '2026-12-09T00:00:00Z',
    is_demo: true,
    ...overrides,
  };
}

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem('bs-api-mode', 'local');
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('Fase 7.3.1 · referencias de credenciales', () => {
  it('valida el formato en el cliente y no envía una referencia inválida', async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    renderWithProviders(<AccountFormModal open onClose={vi.fn()} />);

    await userEvent.type(screen.getByLabelText('Nombre'), 'Servicio Demo');
    await userEvent.type(screen.getByLabelText('Host'), 'servicio-demo.example');
    await userEvent.type(screen.getByLabelText('Referencia de credenciales'), 'Servicio Demo-2026!');
    await userEvent.click(screen.getByRole('button', { name: 'Crear cuenta' }));

    expect(await screen.findByText(/Usa el formato secret-ref:\/\/<ámbito>\/<nombre>/)).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('mapea el detalle 422 del backend al campo de credenciales sin mostrar el valor', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({
      error: {
        code: 'validation_error',
        message: 'Request validation failed',
        details: [{
          loc: ['body', 'credentials_reference'],
          msg: 'Value error, credentials_reference must be a secret-ref:// reference',
          type: 'value_error',
        }],
      },
      request_id: 'req-731',
    }, 422));
    vi.stubGlobal('fetch', fetchMock);
    renderWithProviders(<AccountFormModal open onClose={vi.fn()} />);

    await userEvent.type(screen.getByLabelText('Nombre'), 'Servicio Demo');
    await userEvent.type(screen.getByLabelText('Host'), 'servicio-demo.example');
    await userEvent.type(screen.getByLabelText('Referencia de credenciales'), 'secret-ref://demo/servicio-demo-ftps');
    await userEvent.click(screen.getByRole('button', { name: 'Crear cuenta' }));

    expect(await screen.findByText(/Usa el formato secret-ref:\/\/<ámbito>\/<nombre>/)).toBeInTheDocument();
    expect(screen.getByText('Revisa los campos marcados para corregir la solicitud.')).toBeInTheDocument();
    expect(screen.queryByText('Request validation failed')).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(String(init.body)).toContain('secret-ref://demo/servicio-demo-ftps');
  });
});

describe('Fase 7.3.1 · elegibilidad de restauración', () => {
  it('considera elegible un artefacto catalogado y rechaza estados inválidos o incompletos', () => {
    const base: RestorableArtifact = {
      verification_status: 'VERIFIED',
      authenticity_status: 'VERIFIED',
      encryption_status: 'ENCRYPTED',
      catalog_status: 'CATALOGED',
      execution_mode: 'SIMULATED',
    };
    expect(isRestoreEligible(base)).toBe(true);
    expect(isRestoreEligible({ ...base, catalog_status: 'INVALID' })).toBe(false);
    expect(isRestoreEligible({ ...base, catalog_status: 'MISSING' })).toBe(false);
    expect(isRestoreEligible({ ...base, verification_status: 'PENDING' })).toBe(false);
    expect(isRestoreEligible({ ...base, encryption_status: 'PENDING' })).toBe(false);
    expect(isRestoreEligible({ ...base, execution_mode: 'PILOT' })).toBe(false);
    expect(isRestoreEligible({ ...base, execution_mode: 'LOCAL_LAB' })).toBe(false);
  });

  it('muestra un aviso claro y bloquea el envío para un sistema sin artefactos elegibles', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/api/v1/systems')) {
        return Promise.resolve(jsonResponse(page([{ id: 'qa-system', name: 'Backup Sentinel QA', status: 'ACTIVE' }])));
      }
      if (url.includes('/api/v1/backups')) {
        return Promise.resolve(jsonResponse(page([])));
      }
      return Promise.resolve(jsonResponse({ error: { code: 'not_found', message: 'Not found' } }, 404));
    });
    vi.stubGlobal('fetch', fetchMock);
    renderWithProviders(<RestoreFormModal open onClose={vi.fn()} />);

    await waitFor(() => expect(screen.getByRole('option', { name: 'Backup Sentinel QA' })).toBeInTheDocument());
    await userEvent.selectOptions(screen.getByLabelText('Sistema'), 'qa-system');
    await userEvent.click(screen.getByRole('button', { name: /Siguiente/ }));

    expect(await screen.findByText('Sin artefactos elegibles')).toBeInTheDocument();
    expect(screen.getByText(/Selecciona otro sistema/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Crear solicitud' })).toBeDisabled();
  });

  it('habilita la solicitud en el detalle para un artefacto CATALOGED elegible', async () => {
    const eligible = artifact();
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const path = new URL(String(input), 'http://localhost').pathname;
      if (path === '/api/v1/backups/artifact-sede-demo') return Promise.resolve(jsonResponse(eligible));
      if (path === '/api/v1/backups/artifact-sede-demo/copies') return Promise.resolve(jsonResponse(page([])));
      if (path === '/api/v1/systems/system-sede-demo') return Promise.resolve(jsonResponse({
        id: 'system-sede-demo',
        name: 'Sede Demo',
        status: 'ACTIVE',
        domain: 'sede-demo.example',
        system_type: 'WEBSITE',
        criticality: 'HIGH',
      }));
      if (path === '/api/v1/storage/storage-primary') return Promise.resolve(jsonResponse({
        id: 'storage-primary',
        name: 'Almacenamiento local principal',
        status: 'ACTIVE',
        storage_type: 'LOCAL',
      }));
      if (path === '/api/v1/storage') return Promise.resolve(jsonResponse(page([])));
      return Promise.resolve(jsonResponse({ error: { code: 'not_found', message: 'Not found' } }, 404));
    });
    vi.stubGlobal('fetch', fetchMock);
    renderWithProviders(
      <MemoryRouter initialEntries={['/backups/artifact-sede-demo']}>
        <Routes>
          <Route path="/backups/:artifactId" element={<BackupDetailPage />} />
        </Routes>
      </MemoryRouter>,
    );

    const link = await screen.findByRole('link', { name: 'Solicitar restauración' });
    expect(link).toHaveClass('btn-primary');
    expect(screen.queryByText('Restauración no disponible')).not.toBeInTheDocument();
  });

  it('ofrece y permite seleccionar un artefacto CATALOGED elegible', async () => {
    const eligible = artifact();
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/api/v1/systems')) {
        return Promise.resolve(jsonResponse(page([{ id: 'system-sede-demo', name: 'Sede Demo', status: 'ACTIVE' }])));
      }
      if (url.includes('/api/v1/backups')) {
        return Promise.resolve(jsonResponse(page([eligible])));
      }
      return Promise.resolve(jsonResponse({ error: { code: 'not_found', message: 'Not found' } }, 404));
    });
    vi.stubGlobal('fetch', fetchMock);
    renderWithProviders(<RestoreFormModal open onClose={vi.fn()} />);

    await waitFor(() => expect(screen.getByRole('option', { name: 'Sede Demo' })).toBeInTheDocument());
    await userEvent.selectOptions(screen.getByLabelText('Sistema'), 'system-sede-demo');
    await userEvent.click(screen.getByRole('button', { name: /Siguiente/ }));

    const artifactSelect = await screen.findByLabelText('Artefacto elegible');
    expect(artifactSelect).toBeInTheDocument();
    await userEvent.selectOptions(artifactSelect, eligible.id);
    expect(screen.getByRole('button', { name: 'Crear solicitud' })).toBeEnabled();
  });
});
