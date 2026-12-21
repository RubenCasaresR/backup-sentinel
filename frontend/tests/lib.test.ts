import { beforeEach, describe, expect, it } from 'vitest';
import {
  formatBytes,
  formatDuration,
  formatNumber,
  percentage,
  shortId,
} from '@/lib/format';
import { actionLabel, enumLabel, statusTone } from '@/lib/status';

describe('format helpers', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it('formatea tamaños binarios y decimales', () => {
    expect(formatBytes(1024)).toBe('1 KiB');
    expect(formatBytes(1_048_576)).toBe('1 MiB');
    expect(formatBytes(null)).toBe('—');
    localStorage.setItem('bs-units', 'decimal');
    expect(formatBytes(1000)).toBe('1 KB');
  });

  it('formatea números, porcentajes e identificadores cortos', () => {
    expect(formatNumber(1234)).toMatch(/1[.,]234/);
    expect(formatNumber(Number.NaN)).toBe('—');
    expect(percentage(25, 200)).toBe(12.5);
    expect(percentage(10, 0)).toBeNull();
    expect(shortId('1234567890')).toBe('12345678');
    expect(shortId('abc', 8)).toBe('abc');
  });

  it('formatea duraciones válidas sin inventar valores', () => {
    expect(formatDuration('2026-01-01T00:00:00Z', '2026-01-01T00:00:45Z')).toBe('45 s');
    expect(formatDuration('2026-01-01T00:00:00Z', '2026-01-01T01:02:03Z')).toBe('1 h 2 min');
    expect(formatDuration('2026-01-02T00:00:00Z', '2026-01-01T00:00:00Z')).toBe('—');
  });
});

describe('status helpers', () => {
  it('traduce estados y asigna tonos conocidos', () => {
    expect(enumLabel('CRITICAL')).toBe('Crítica');
    expect(enumLabel('OPEN')).toBe('Abierta');
    expect(enumLabel('valor_desconocido')).toBe('valor desconocido');
    expect(statusTone('VERIFIED')).toBe('success');
    expect(statusTone('FAILED')).toBe('danger');
    expect(statusTone(undefined)).toBe('neutral');
  });

  it('genera etiquetas legibles para acciones de auditoría', () => {
    expect(actionLabel('backup_job.create')).toBe('Creación · backup job');
    expect(actionLabel('restore.simulate')).toBe('Simulación · restore');
    expect(actionLabel('sin_separador')).toBe('sin separador');
  });
});
