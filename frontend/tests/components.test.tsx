import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorState } from '@/components/ui/ErrorState';
import { Field, TextInput } from '@/components/ui/Field';
import { Notice } from '@/components/ui/Notice';
import { PageHeader } from '@/components/ui/PageHeader';
import { ApiError } from '@/api/client';

describe('componentes de interfaz', () => {
  it('presenta encabezados y campos con etiquetas accesibles', () => {
    render(
      <div>
        <PageHeader eyebrow="Control" title="Sistemas" description="Sistemas gestionados" />
        <Field label="Nombre" htmlFor="name">
          <TextInput id="name" />
        </Field>
      </div>,
    );

    expect(screen.getByRole('heading', { level: 1, name: 'Sistemas' })).toBeInTheDocument();
    expect(screen.getByLabelText('Nombre')).toBeInTheDocument();
  });

  it('traduce badges de estado y severidad', () => {
    render(<div><StatusBadge value="VERIFIED" /><StatusBadge value="HIGH" /><Badge tone="warning">Demo</Badge></div>);
    expect(screen.getByText('Verificado')).toBeInTheDocument();
    expect(screen.getByText('Alta')).toBeInTheDocument();
    expect(screen.getByText('Demo')).toBeInTheDocument();
  });

  it('anuncia avisos y errores con roles adecuados', () => {
    render(
      <div>
        <Notice tone="success" title="Todo listo">Datos cargados</Notice>
        <Notice tone="danger" title="Error">No fue posible guardar</Notice>
      </div>,
    );
    expect(screen.getByRole('status')).toHaveTextContent('Datos cargados');
    expect(screen.getByRole('alert')).toHaveTextContent('No fue posible guardar');
  });

  it('muestra el estado vacío con su acción', () => {
    render(<EmptyState title="Sin respaldos" description="No hay artefactos" action={<button type="button">Crear</button>} />);
    expect(screen.getByRole('heading', { name: 'Sin respaldos' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Crear' })).toBeInTheDocument();
  });

  it('permite reintentar desde el estado de error', async () => {
    const onRetry = vi.fn();
    render(<ErrorState error={new ApiError(503, 'offline', 'API no disponible', undefined, 'req-3')} onRetry={onRetry} />);
    expect(screen.getByRole('alert')).toHaveTextContent('API no disponible');
    expect(screen.getByText('offline · request req-3')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Reintentar' }));
    expect(onRetry).toHaveBeenCalledOnce();
  });
});
