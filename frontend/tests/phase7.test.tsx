import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '@/app/App';
import { AppProviders } from '@/app/providers';
import { queryClient } from '@/app/queryClient';
import { httpApi } from '@/api/client';

function renderAt(path: string) {
  window.history.replaceState({}, '', path);
  return render(
    <AppProviders>
      <App />
    </AppProviders>,
  );
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

beforeEach(() => {
  localStorage.clear();
  queryClient.clear();
  document.cookie = 'sentinel_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/';
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('Fase 7 · autenticación y seguridad', () => {
  it('redirige a /login cuando LOCAL DEMO no tiene sesión', async () => {
    localStorage.setItem('bs-api-mode', 'local');
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        jsonResponse(
          { error: { code: 'authentication_required', message: 'A valid administrative session is required' }, request_id: 'req-401' },
          401,
        ),
      ),
    );

    renderAt('/users');
    expect(await screen.findByRole('heading', { level: 1, name: 'Iniciar sesión' })).toBeInTheDocument();
    expect(screen.getAllByText(/identidad simulada/i).length).toBeGreaterThan(0);
  });

  it('aplica el modo solicitado por URL y retira el parámetro', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        jsonResponse(
          { error: { code: 'authentication_required', message: 'A valid administrative session is required' }, request_id: 'req-401' },
          401,
        ),
      ),
    );

    renderAt('/login?mode=local');
    expect(await screen.findByRole('heading', { level: 1, name: 'Iniciar sesión' })).toBeInTheDocument();
    await waitFor(() => expect(window.location.search).toBe(''));
    expect(localStorage.getItem('bs-api-mode')).toBe('local');
  });

  it('envía cookies y CSRF en mutaciones del cliente HTTP', async () => {
    document.cookie = 'sentinel_csrf=csrf-demo; path=/';
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ id: 'approval-1' }, 201));
    vi.stubGlobal('fetch', fetchMock);

    await httpApi.createApproval({
      operation: 'RESTORE_REAL',
      resource_type: 'restoration',
      reason: 'Solicitud de prueba desde el cliente',
    });

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toContain('/api/v1/approvals');
    expect(init.credentials).toBe('include');
    expect((init.headers as Record<string, string>)['X-CSRF-Token']).toBe('csrf-demo');
  });

  it('muestra la identidad simulada y las páginas de administración en MOCK', async () => {
    renderAt('/users');
    expect(await screen.findByRole('heading', { level: 1, name: 'Usuarios' })).toBeInTheDocument();
    expect(screen.getAllByText(/identidad simulada/i).length).toBeGreaterThan(0);
    expect(screen.getByRole('link', { name: 'Roles y permisos' })).toBeInTheDocument();
  });

  it('renderiza el catálogo de roles y permisos', async () => {
    renderAt('/roles');
    expect(await screen.findByRole('heading', { level: 1, name: 'Roles y permisos' })).toBeInTheDocument();
    expect((await screen.findAllByText('dashboard.read')).length).toBeGreaterThan(0);
    expect(screen.getAllByText('ADMIN').length).toBeGreaterThan(0);
  });

  it('renderiza el centro de seguridad con sesiones y eventos', async () => {
    renderAt('/security');
    expect(await screen.findByRole('heading', { level: 1, name: 'Centro de seguridad' })).toBeInTheDocument();
    expect((await screen.findAllByText('demo-admin')).length).toBeGreaterThan(0);
    expect(screen.getAllByText('auth.login').length).toBeGreaterThan(0);
  });

  it('mantiene la ejecución bloqueada en aprobaciones', async () => {
    renderAt('/approvals');
    expect(await screen.findByRole('heading', { level: 1, name: 'Aprobaciones' })).toBeInTheDocument();
    expect(await screen.findByText('Restauración real')).toBeInTheDocument();
    expect(screen.getAllByText('Bloqueada').length).toBeGreaterThan(0);
    expect(screen.getByText('effective_simulation_only')).toBeInTheDocument();
  });
});
