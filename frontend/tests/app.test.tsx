import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';
import { App } from '@/app/App';
import { AppProviders } from '@/app/providers';
import { queryClient } from '@/app/queryClient';

describe('aplicación', () => {
  beforeEach(() => {
    localStorage.clear();
    queryClient.clear();
    window.history.replaceState({}, '', '/dashboard');
  });

  function renderAt(path: string) {
    window.history.replaceState({}, '', path);
    return render(
      <AppProviders>
        <App />
      </AppProviders>,
    );
  }

  it('renderiza el dashboard en modo MOCK sin llamar a la API', async () => {
    render(
      <AppProviders>
        <App />
      </AppProviders>,
    );

    expect(await screen.findByRole('heading', { level: 1, name: 'Estado de la protección' })).toBeInTheDocument();
    expect(screen.getAllByText(/Modo MOCK/).length).toBeGreaterThan(0);
    expect(screen.getByRole('link', { name: 'Sistemas' })).toBeInTheDocument();
  });

  it('renderiza el centro de automatización', async () => {
    renderAt('/automation');
    expect(await screen.findByRole('heading', { level: 1, name: 'Automatización' })).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: /Ejecutar tick/ })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Automatización' })).toBeInTheDocument();
  });

  it('renderiza monitorización con RPO y componentes', async () => {
    renderAt('/monitoring');
    expect(await screen.findByRole('heading', { level: 1, name: 'Monitorización' })).toBeInTheDocument();
    expect(await screen.findByText('RPO por sistema')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Comprobar ahora/ })).toBeInTheDocument();
  });

  it('renderiza la bandeja de notificaciones', async () => {
    renderAt('/notifications');
    expect(await screen.findByRole('heading', { level: 1, name: 'Notificaciones' })).toBeInTheDocument();
    expect(await screen.findByText('Solo almacenamiento local')).toBeInTheDocument();
  });

  it('renderiza NEUBOX piloto y completa el flujo local simulado', async () => {
    const user = userEvent.setup();
    renderAt('/neubox');
    expect(await screen.findByRole('heading', { level: 1, name: 'NEUBOX piloto' })).toBeInTheDocument();
    expect(screen.getByText('Alcance piloto de solo lectura')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'NEUBOX piloto' })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Sincronizar/ }));
    expect(await screen.findByText('Sincronización local completada')).toBeInTheDocument();
    expect(await screen.findByRole('link', { name: 'Abrir artefacto en catálogo' })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Verificar localmente/ }));
    expect(await screen.findByText('Paquete verificado localmente')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Preparar restauración controlada/ }));
    expect(await screen.findByText(/Preparación de restauración registrada|Solicitud de restauración reutilizada/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Ver solicitud bloqueada' })).toBeInTheDocument();

    await user.type(screen.getByLabelText('Nombre de la programación'), 'Ventana NEUBOX demo');
    await user.click(screen.getByRole('button', { name: /Crear programación PILOT/ }));
    expect(await screen.findByText('Programación piloto creada')).toBeInTheDocument();
  });
});
