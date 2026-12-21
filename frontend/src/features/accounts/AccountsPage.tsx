import { useQuery } from '@tanstack/react-query';
import { ChevronRight, Plus, Server } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useApi } from '@/hooks/useApi';
import { useAuth } from '@/app/AuthProvider';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import { useDebouncedValue } from '@/hooks/useDebouncedValue';
import type { AccountStatus } from '@/types/api';
import { ACCOUNT_STATUSES } from '@/types/api';
import { enumLabel } from '@/lib/status';
import { formatDate, formatRelative } from '@/lib/format';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card } from '@/components/ui/Card';
import { SearchField } from '@/components/ui/SearchField';
import { SelectInput } from '@/components/ui/Field';
import { StatusBadge, BooleanBadge } from '@/components/ui/Badge';
import { LoadingState } from '@/components/ui/LoadingState';
import { ErrorState } from '@/components/ui/ErrorState';
import { EmptyState } from '@/components/ui/EmptyState';
import { Pagination } from '@/components/ui/Pagination';
import { AccountFormModal } from '@/features/accounts/AccountForm';

export function AccountsPage() {
  useDocumentTitle('Cuentas de hosting');
  const { api, mode } = useApi();
  const { hasPermission } = useAuth();
  const canWrite = hasPermission('hosting.write');
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState<AccountStatus | ''>('');
  const debouncedSearch = useDebouncedValue(search);
  const [createOpen, setCreateOpen] = useState(false);

  const query = useQuery({
    queryKey: ['accounts', mode, page, debouncedSearch, status],
    queryFn: () =>
      api.listAccounts({
        page,
        page_size: 15,
        search: debouncedSearch || undefined,
        status: status || undefined,
      }),
  });

  const changeSearch = (value: string) => {
    setSearch(value);
    setPage(1);
  };

  return (
    <div>
      <PageHeader
        eyebrow="Infraestructura"
        title="Cuentas de hosting"
        description="Administra las cuentas declaradas para los sistemas de demostración. Las credenciales se referencian, nunca se muestran ni se prueban contra un servidor real."
        actions={canWrite ? (
          <button type="button" className="btn-primary" onClick={() => setCreateOpen(true)}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            Nueva cuenta
          </button>
        ) : undefined}
      />

      <Card>
        <div className="flex flex-col gap-3 border-b border-line p-4 sm:flex-row sm:items-center">
          <SearchField value={search} onChange={changeSearch} placeholder="Buscar por nombre, host o proveedor…" />
          <div className="sm:w-48">
            <label className="sr-only" htmlFor="account-status-filter">Filtrar por estado</label>
            <SelectInput
              id="account-status-filter"
              value={status}
              onChange={(event) => {
                setStatus(event.target.value as AccountStatus | '');
                setPage(1);
              }}
            >
              <option value="">Todos los estados</option>
              {ACCOUNT_STATUSES.map((item) => (
                <option key={item} value={item}>{enumLabel(item)}</option>
              ))}
            </SelectInput>
          </div>
          <span className="text-xs text-muted sm:ml-auto">{query.data?.total ?? 0} cuentas</span>
        </div>

        {query.isLoading ? (
          <LoadingState />
        ) : query.isError ? (
          <ErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : query.data?.items.length ? (
          <>
            <div className="table-shell">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Cuenta</th>
                    <th>Proveedor / host</th>
                    <th>Protocolo</th>
                    <th>Credenciales</th>
                    <th>Estado</th>
                    <th>Última verificación</th>
                    <th aria-label="Acciones" />
                  </tr>
                </thead>
                <tbody>
                  {query.data.items.map((account) => (
                    <tr key={account.id}>
                      <td>
                        <div className="flex items-center gap-3">
                          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-accent/10 text-accent">
                            <Server className="h-4 w-4" aria-hidden="true" />
                          </span>
                          <div className="min-w-0">
                            <Link to={`/hosting-accounts/${account.id}`} className="font-semibold text-ink hover:text-accent">
                              {account.name}
                            </Link>
                            <p className="mt-0.5 text-[0.68rem] text-muted">Creada {formatDate(account.created_at)}</p>
                          </div>
                        </div>
                      </td>
                      <td>
                        <p className="font-medium text-ink">{account.provider}</p>
                        <p className="mono mt-0.5 text-[0.68rem] text-muted">{account.host}</p>
                      </td>
                      <td><span className="mono">{account.connection_protocol}</span></td>
                      <td><BooleanBadge value={account.credentials_configured} trueLabel="Referenciadas" falseLabel="Faltantes" /></td>
                      <td><StatusBadge value={account.status} /></td>
                      <td className="whitespace-nowrap text-muted">
                        {account.last_checked_at ? formatRelative(account.last_checked_at) : 'Nunca'}
                      </td>
                      <td>
                        <Link to={`/hosting-accounts/${account.id}`} className="icon-button" aria-label={`Abrir ${account.name}`}>
                          <ChevronRight className="h-4 w-4" aria-hidden="true" />
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {query.data ? (
              <Pagination
                page={query.data.page}
                pages={query.data.pages}
                total={query.data.total}
                pageSize={query.data.page_size}
                onPageChange={setPage}
              />
            ) : null}
          </>
        ) : (
          <EmptyState
            title="No hay cuentas que coincidan"
            description="Ajusta la búsqueda o registra una cuenta de hosting de demostración."
            action={<button type="button" className="btn-secondary" onClick={() => setCreateOpen(true)}>Crear cuenta</button>}
          />
        )}
      </Card>

      <AccountFormModal open={createOpen} onClose={() => setCreateOpen(false)} />
    </div>
  );
}
