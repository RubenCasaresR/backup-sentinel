import { describe, expect, it } from 'vitest';
import { mockApi } from '@/api/mock/api';

describe('Fase 6 — automatización mock', () => {
  it('crea, previsualiza y deshabilita un schedule sin ejecutar respaldos', async () => {
    const systems = await mockApi.listSystems({ page: 1, page_size: 100, status: 'ACTIVE' });
    const system = systems.items[0];
    expect(system).toBeDefined();

    const schedule = await mockApi.createSchedule({
      system_id: system!.id,
      name: `Schedule de prueba ${Date.now()}`,
      kind: 'DAILY',
      timezone: 'Europe/Madrid',
      local_time: '02:15',
      task_type: 'BACKUP_FILES',
      priority: 40,
      enabled: true,
    });
    expect(schedule.enabled).toBe(true);
    expect(schedule.next_run_at).not.toBeNull();

    const preview = await mockApi.previewSchedule({
      kind: 'DAILY',
      timezone: 'Europe/Madrid',
      local_time: '02:15',
      count: 3,
    });
    expect(preview.runs).toHaveLength(3);
    expect(preview.simulated).toBe(true);

    const disabled = await mockApi.updateSchedule(schedule.id, { enabled: false });
    expect(disabled.enabled).toBe(false);
    expect(disabled.next_run_at).toBeNull();
  });

  it('expone resumen, historial, cola y tick manual simulado', async () => {
    const summary = await mockApi.getAutomationSummary();
    expect(summary.simulated).toBe(true);
    expect(summary.schedules_total).toBeGreaterThan(0);
    expect(summary.queue_queued + summary.queue_running + summary.queue_dead_letter).toBeGreaterThan(0);

    const history = await mockApi.listAutomationHistory({ page: 1, page_size: 10 });
    expect(history.items.length).toBeGreaterThan(0);
    expect(history.items.every((item) => item.schedule_id.length > 0)).toBe(true);

    const jobs = await mockApi.listAutomationJobs({ page: 1, page_size: 10 });
    expect(jobs.items.length).toBeGreaterThan(0);

    const tick = await mockApi.runAutomationOnce();
    expect(tick.simulated).toBe(true);
    expect(tick.processed).toBeLessThanOrEqual(1);
  });
});

describe('Fase 6 — monitorización mock', () => {
  it('calcula salud, RPO y métricas sin declarar saludable lo desconocido', async () => {
    const summary = await mockApi.getMonitoringSummary();
    expect(summary.components.length).toBe(13);
    expect(summary.simulated).toBe(true);
    expect(summary.rpo.threshold_hours).toBe(24);
    expect(summary.rpo.systems_total).toBe(summary.rpo.items.length);
    expect(summary.components.some((component) => component.component === 'NEUBOX' && component.status === 'UNKNOWN')).toBe(true);

    const check = await mockApi.runMonitoringCheck();
    expect(check.checked).toBe(13);
    expect(check.simulated).toBe(true);

    const repeated = await mockApi.runMonitoringCheck();
    expect(repeated.alerts_created).toBe(0);
  });

  it('gestiona alertas con reconocimiento y resolución que exige evidencia', async () => {
    const alert = await mockApi.createAlert({
      system_id: null,
      severity: 'MEDIUM',
      category: 'phase6_test',
      title: `Alerta de prueba ${Date.now()}`,
      message: 'Alerta creada por la prueba de Fase 6.',
    });

    const acknowledged = await mockApi.updateAlert(alert.id, { action: 'ACKNOWLEDGE' });
    expect(acknowledged.status).toBe('ACKNOWLEDGED');

    await expect(mockApi.updateAlert(alert.id, { action: 'RESOLVE', evidence: 'abc' })).rejects.toMatchObject({
      status: 422,
      code: 'validation_error',
    });

    const resolved = await mockApi.updateAlert(alert.id, {
      action: 'RESOLVE',
      evidence: 'Comprobación simulada completada.',
    });
    expect(resolved.status).toBe('RESOLVED');
    expect(resolved.resolved_at).not.toBeNull();
  });

  it('lista y marca notificaciones locales como leídas', async () => {
    const unread = await mockApi.listNotifications({ page: 1, page_size: 100, status: 'UNREAD' });
    expect(unread.items.length).toBeGreaterThan(0);
    const notification = unread.items[0]!;
    expect(notification.delivery_status).toBe('STORED_LOCAL');

    const read = await mockApi.markNotificationRead(notification.id);
    expect(read.status).toBe('READ');
    expect(read.read_at).not.toBeNull();

    const again = await mockApi.markNotificationRead(notification.id);
    expect(again.read_at).toBe(read.read_at);
  });
});
