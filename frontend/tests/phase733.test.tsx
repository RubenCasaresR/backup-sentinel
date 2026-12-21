import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AppProviders } from '@/app/providers';
import { queryClient } from '@/app/queryClient';
import { ApiError } from '@/api/client';
import { mockApi } from '@/api/mock/api';
import { mockArtifacts } from '@/api/mock/data';
import { RestorationDetailPage } from '@/features/restorations/RestorationDetailPage';
import { SimulateRestoreModal } from '@/features/restorations/RestoreForm';
import {
  isRestoreSimulationEligible,
  RESTORE_TERMINAL_SIMULATION_MESSAGE,
} from '@/lib/restore';
import type { RestoreRequest, RestoreSimulationResponse } from '@/types/api';

const COMPLETED_ID = '99999999-9999-4999-8999-999999999901';

function renderDetail(restorationId: string) {
  return render(
    <AppProviders>
      <MemoryRouter initialEntries={[`/restorations/${restorationId}`]}>
        <Routes>
          <Route path="/restorations/:restorationId" element={<RestorationDetailPage />} />
        </Routes>
      </MemoryRouter>
    </AppProviders>,
  );
}

async function createRequestedRestoration(): Promise<RestoreRequest> {
  return mockApi.createRestoration({
    backup_artifact_id: mockArtifacts[0]!.id,
    authorized_destination: 'restore/phase733',
  });
}

async function openSimulation() {
  const trigger = await screen.findByRole('button', { name: 'Simular' });
  await userEvent.click(trigger);
  return screen.findByRole('dialog');
}

async function closeDialogWithFooterButton() {
  const dialog = screen.getByRole('dialog');
  const closeButtons = screen.getAllByRole('button', { name: 'Cerrar' });
  await userEvent.click(closeButtons.at(-1)!);
  await waitFor(() => expect(dialog).not.toBeInTheDocument());
}

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem('bs-api-mode', 'mock');
  queryClient.clear();
  document.body.style.overflow = '';
  vi.restoreAllMocks();
});

describe('Fase 7.3.3 · estabilidad de simulación de restauraciones', () => {
  it('solo considera simulables las solicitudes simuladas y no terminales', () => {
    expect(isRestoreSimulationEligible({ status: 'REQUESTED', execution_mode: 'SIMULATED' })).toBe(true);
    expect(isRestoreSimulationEligible({ status: 'BLOCKED', execution_mode: 'SIMULATED' })).toBe(true);
    for (const status of ['COMPLETED', 'FAILED', 'REJECTED', 'CANCELLED'] as const) {
      expect(isRestoreSimulationEligible({ status, execution_mode: 'SIMULATED' })).toBe(false);
    }
    expect(isRestoreSimulationEligible({ status: 'REQUESTED', execution_mode: 'REAL' })).toBe(false);
  });

  it('oculta Simular en una solicitud completada', async () => {
    renderDetail(COMPLETED_ID);

    expect(await screen.findByText('Ficha de la solicitud')).toBeInTheDocument();
    expect(screen.getByText('Restauración simulada completada.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Simular' })).not.toBeInTheDocument();
  });

  it('actualiza el detalle inmediatamente tras una simulación exitosa y conserva el historial', async () => {
    const request = await createRequestedRestoration();
    renderDetail(request.id);

    await openSimulation();
    await userEvent.click(screen.getByRole('button', { name: 'Ejecutar simulación' }));
    expect(await screen.findByText('Resultado: Completado')).toBeInTheDocument();

    await closeDialogWithFooterButton();

    expect(screen.queryByRole('button', { name: 'Simular' })).not.toBeInTheDocument();
    expect(screen.getByText('Restauración simulada completada.')).toBeInTheDocument();
    const stored = await mockApi.getRestoration(request.id);
    expect(stored.status).toBe('COMPLETED');
    expect(stored.recovery_report_reference).toBeTruthy();
    const history = await mockApi.listRestorations({ page: 1, page_size: 100 });
    expect(history.items.some((item) => item.id === request.id)).toBe(true);
  });

  it('conserva el resultado de una simulación fallida y bloquea otra ejecución', async () => {
    const request = await createRequestedRestoration();
    renderDetail(request.id);

    const dialog = await openSimulation();
    await userEvent.selectOptions(screen.getByLabelText('Escenario'), 'failure');
    await userEvent.click(screen.getByRole('button', { name: 'Ejecutar simulación' }));
    expect(await screen.findByText('Resultado: Fallido')).toBeInTheDocument();
    expect(within(dialog).getByText('Restauración demo fallida.')).toBeInTheDocument();

    await closeDialogWithFooterButton();

    expect(screen.queryByRole('button', { name: 'Simular' })).not.toBeInTheDocument();
    const stored = await mockApi.getRestoration(request.id);
    expect(stored.status).toBe('FAILED');
    expect(stored.recovery_report_reference).toBeNull();
  });

  it('muestra un mensaje claro en español y no permite reintentar ante un conflicto terminal', async () => {
    const request = await createRequestedRestoration();
    const simulate = vi.spyOn(mockApi, 'simulateRestoration').mockRejectedValue(
      new ApiError(409, 'restore_finished', 'The restore request is already in a terminal state'),
    );
    renderDetail(request.id);

    await openSimulation();
    await userEvent.click(screen.getByRole('button', { name: 'Ejecutar simulación' }));

    expect(await screen.findByText(RESTORE_TERMINAL_SIMULATION_MESSAGE)).toBeInTheDocument();
    expect(screen.queryByText('The restore request is already in a terminal state')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Ejecutar simulación' })).not.toBeInTheDocument();
    expect(simulate).toHaveBeenCalledTimes(1);
  });

  it('deshabilita el botón y evita un segundo envío mientras la simulación está en curso', async () => {
    const request = await createRequestedRestoration();
    const original = mockApi.simulateRestoration.bind(mockApi);
    let release!: () => void;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    const simulate = vi.spyOn(mockApi, 'simulateRestoration').mockImplementation(async (id, payload) => {
      await gate;
      return original(id, payload);
    });

    render(
      <AppProviders>
        <SimulateRestoreModal open restoration={request} onClose={vi.fn()} />
      </AppProviders>,
    );

    await userEvent.click(screen.getByRole('button', { name: 'Ejecutar simulación' }));
    const pendingButton = screen.getByRole('button', { name: 'Simulando…' });
    expect(pendingButton).toBeDisabled();
    await userEvent.click(pendingButton);
    expect(simulate).toHaveBeenCalledTimes(1);

    release();
    expect(await screen.findByText('Resultado: Completado')).toBeInTheDocument();
  });

  it('el mock rechaza una segunda simulación terminal sin alterar el registro', async () => {
    const before = await mockApi.getRestoration(COMPLETED_ID);
    const totalBefore = (await mockApi.listRestorations({ page: 1, page_size: 100 })).total;

    await expect(
      mockApi.simulateRestoration(COMPLETED_ID, { scenario: 'success' }),
    ).rejects.toMatchObject({ status: 409, code: 'restore_finished' });

    const after = await mockApi.getRestoration(COMPLETED_ID);
    expect(after).toEqual(before);
    expect((await mockApi.listRestorations({ page: 1, page_size: 100 })).total).toBe(totalBefore);
  });

  it('normaliza la respuesta de simulación y mantiene el modo simulado', async () => {
    const request = await createRequestedRestoration();
    const response: RestoreSimulationResponse = await mockApi.simulateRestoration(request.id, { scenario: 'success' });
    expect(response.simulated).toBe(true);
    expect(response.mode).toBe('SIMULATED');
    expect(response.provenance).toBe('mock');
    expect(response.request.id).toBe(request.id);
  });
});
