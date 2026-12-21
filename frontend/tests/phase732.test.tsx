import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';
import { AppProviders } from '@/app/providers';
import { ApiModeProvider } from '@/app/ApiModeProvider';
import { queryClient } from '@/app/queryClient';
import { AccountFormModal } from '@/features/accounts/AccountForm';
import { UsersPage } from '@/features/security/UsersPage';

beforeEach(() => {
  localStorage.clear();
  queryClient.clear();
  document.body.style.overflow = '';
});

async function openUserModal() {
  render(
    <AppProviders>
      <UsersPage />
    </AppProviders>,
  );
  const trigger = await screen.findByRole('button', { name: 'Nuevo usuario' });
  await userEvent.click(trigger);
  const dialog = await screen.findByRole('dialog');
  return {
    trigger,
    dialog,
    close: within(dialog).getByRole('button', { name: 'Cerrar' }),
    name: within(dialog).getByLabelText('Nombre'),
  };
}

describe('Fase 7.3.2 · foco del modal de usuarios', () => {
  it('abre el modal y establece el foco inicial una sola vez', async () => {
    const { dialog, close } = await openUserModal();
    expect(dialog).toBeInTheDocument();
    expect(close).toHaveFocus();
  });

  it('mantiene el foco y el valor al escribir varios caracteres en nombre y usuario', async () => {
    const { dialog, name } = await openUserModal();
    const username = within(dialog).getByLabelText('Usuario');

    await userEvent.click(name);
    await userEvent.keyboard('Ana');
    expect(name).toHaveFocus();
    expect(name).toHaveValue('Ana');

    await userEvent.click(username);
    await userEvent.keyboard('ana.demo');
    expect(username).toHaveFocus();
    expect(username).toHaveValue('ana.demo');
  });

  it('mantiene el foco en email, contraseña y selección de roles tras actualizar el estado', async () => {
    const { dialog } = await openUserModal();
    const email = within(dialog).getByLabelText('Email');
    const password = within(dialog).getByLabelText('Contraseña temporal');
    const viewer = within(dialog).getByRole('checkbox', { name: /VIEWER/ });

    await userEvent.click(email);
    await userEvent.keyboard('ana@example.test');
    expect(email).toHaveFocus();
    expect(email).toHaveValue('ana@example.test');

    await userEvent.click(password);
    await userEvent.keyboard('Temporal-2026!');
    expect(password).toHaveFocus();
    expect(password).toHaveValue('Temporal-2026!');
    expect(password).toHaveAttribute('type', 'password');
    expect(password).toHaveAttribute('autocomplete', 'new-password');

    expect(viewer).toBeChecked();
    await userEvent.click(viewer);
    expect(viewer).not.toBeChecked();
    expect(viewer).toHaveFocus();
    await userEvent.click(viewer);
    expect(viewer).toBeChecked();
    expect(viewer).toHaveFocus();
  });

  it('permite navegar con Tab y Shift+Tab sin saltar al botón de cierre', async () => {
    const { dialog, close, name } = await openUserModal();
    const username = within(dialog).getByLabelText('Usuario');

    await userEvent.tab();
    expect(name).toHaveFocus();
    await userEvent.tab();
    expect(username).toHaveFocus();
    await userEvent.tab({ shift: true });
    expect(name).toHaveFocus();
    await userEvent.tab({ shift: true });
    expect(close).toHaveFocus();
  });

  it('cierra con Escape y devuelve el foco al elemento que abrió el modal', async () => {
    const { trigger } = await openUserModal();

    await userEvent.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(trigger).toHaveFocus();
  });

  it('cierra voluntariamente con el botón X y restaura el foco', async () => {
    const { trigger, close } = await openUserModal();

    await userEvent.click(close);
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(trigger).toHaveFocus();
  });

  it('mantiene el foco en la edición de usuario', async () => {
    render(
      <AppProviders>
        <UsersPage />
      </AppProviders>,
    );
    await waitFor(() => expect(screen.queryAllByRole('button').length).toBeGreaterThan(1));
    const edit = screen.getAllByRole('button', { name: /Editar / })[0];
    await userEvent.click(edit);
    const dialog = await screen.findByRole('dialog');
    const name = within(dialog).getByLabelText('Nombre');

    await userEvent.click(name);
    await userEvent.keyboard('!');
    expect(name).toHaveFocus();
  });

  it('mantiene el foco en el modal compartido de nueva cuenta de hosting', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <ApiModeProvider>
          <AccountFormModal open onClose={() => undefined} />
        </ApiModeProvider>
      </QueryClientProvider>,
    );
    const name = screen.getByLabelText('Nombre');

    await userEvent.click(name);
    await userEvent.keyboard('Cuenta demo');
    expect(name).toHaveFocus();
    expect(name).toHaveValue('Cuenta demo');
  });

  it('crea un usuario con rol VIEWER y conserva los controles de contraseña', async () => {
    const { dialog, trigger } = await openUserModal();
    const suffix = Date.now();
    const username = `viewer.${suffix}`;
    const password = 'Temporal-2026!';

    await userEvent.type(within(dialog).getByLabelText('Nombre'), 'Viewer Focus');
    await userEvent.type(within(dialog).getByLabelText('Usuario'), username);
    await userEvent.type(within(dialog).getByLabelText('Email'), `${username}@example.test`);
    await userEvent.type(within(dialog).getByLabelText('Contraseña temporal'), password);
    expect(within(dialog).getByRole('checkbox', { name: /VIEWER/ })).toBeChecked();
    expect(within(dialog).getByRole('checkbox', { name: /Exigir cambio de contraseña/ })).toBeChecked();

    await userEvent.click(within(dialog).getByRole('button', { name: 'Crear usuario' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(await screen.findByText('Viewer Focus')).toBeInTheDocument();
    expect(screen.queryByText(password)).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });
});
