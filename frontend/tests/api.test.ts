import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError, httpApi, isErrorEnvelope } from '@/api/client';
import { apiForMode } from '@/api';
import { mockApi } from '@/api/mock/api';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('API client', () => {
  it('selecciona explícitamente el cliente según el modo', () => {
    expect(apiForMode('mock')).toBe(mockApi);
    expect(apiForMode('local')).toBe(httpApi);
  });

  it('valida el sobre canónico de errores', () => {
    expect(isErrorEnvelope({ error: { code: 'not_found', message: 'No existe' }, request_id: 'req-1' })).toBe(true);
    expect(isErrorEnvelope({ error: { code: 500, message: 'No válido' } })).toBe(false);
    expect(isErrorEnvelope(null)).toBe(false);
  });

  it('convierte errores HTTP canónicos en ApiError', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      error: { code: 'system_not_found', message: 'Sistema no encontrado' },
      request_id: 'req-demo',
    }), { status: 404, headers: { 'Content-Type': 'application/json' } })));

    await expect(httpApi.getSystem('system-1')).rejects.toMatchObject({
      name: 'ApiError',
      status: 404,
      code: 'system_not_found',
      requestId: 'req-demo',
    });
  });

  it('distingue errores de red de errores de la API', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
    await expect(httpApi.getHealth()).rejects.toMatchObject({
      status: 0,
      code: 'network_error',
    });
  });
});

describe('API mock', () => {
  it('entrega salud y dashboard deterministas', async () => {
    const health = await mockApi.getHealth();
    expect(health.real_operations_enabled).toBe(false);
    expect(health.simulated_only).toBe(true);

    const dashboard = await mockApi.getDashboard();
    expect(dashboard.demo_records.systems).toBeGreaterThan(0);
    expect(dashboard.recent_executions.length).toBeGreaterThan(0);
  });

  it('pagina y filtra sistemas', async () => {
    const page = await mockApi.listSystems({ page: 1, page_size: 2 });
    expect(page.items).toHaveLength(2);
    expect(page.page).toBe(1);
    expect(page.page_size).toBe(2);
    expect(page.pages).toBeGreaterThan(1);

    const searched = await mockApi.listSystems({ page: 1, page_size: 100, search: 'tienda' });
    expect(searched.items.length).toBeGreaterThan(0);
    expect(searched.items.every((system) => JSON.stringify(system).toLowerCase().includes('tienda'))).toBe(true);
  });

  it('crea una restauración simulada y la completa sin ejecutar recuperación real', async () => {
    const backups = await mockApi.listBackups({ page: 1, page_size: 100, verification_status: 'VERIFIED' });
    const artifact = backups.items[0];
    expect(artifact).toBeDefined();

    const request = await mockApi.createRestoration({
      backup_artifact_id: artifact!.id,
      authorized_destination: 'restore/testing',
      execution_mode: 'SIMULATED',
    });
    expect(request.status).toBe('REQUESTED');
    expect(request.execution_mode).toBe('SIMULATED');

    const simulation = await mockApi.simulateRestoration(request.id, { scenario: 'success' });
    expect(simulation.simulated).toBe(true);
    expect(simulation.request.status).toBe('COMPLETED');
    expect(simulation.request.verification_result).toBe('VERIFIED');
    expect(simulation.request.recovery_report_reference).toContain('mock-restore-');
  });

  it('calcula retención solo como vista previa y nunca borra', async () => {
    const plan = await mockApi.previewRetention({ dry_run: true });
    expect(plan.dry_run).toBe(true);
    expect(plan.execution_enabled).toBe(false);
    expect(plan.deletion_performed).toBe(false);
    expect(plan.total_artifacts).toBe(plan.candidates.length + plan.retained.length);
  });

  it('falla con un código de dominio cuando el recurso no existe', async () => {
    await expect(mockApi.getSystem('inexistente')).rejects.toMatchObject({
      status: 404,
      code: 'system_not_found',
    });
  });
});

describe('ApiError', () => {
  it('conserva detalles y request id', () => {
    const error = new ApiError(422, 'validation_error', 'Datos inválidos', { field: 'name' }, 'req-2');
    expect(error).toBeInstanceOf(Error);
    expect(error.details).toEqual({ field: 'name' });
    expect(error.requestId).toBe('req-2');
  });
});
