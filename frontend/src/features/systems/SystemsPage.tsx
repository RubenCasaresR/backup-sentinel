import { useQuery } from '@tanstack/react-query';
import { ChevronRight, Database, Globe2, LayoutGrid, List, Plus } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useApi } from '@/hooks/useApi';
import { useAuth } from '@/app/AuthProvider';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import { useDebouncedValue } from '@/hooks/useDebouncedValue';
import type { Criticality, SystemStatus } from '@/types/api';
import { CRITICALITIES, SYSTEM_STATUSES } from '@/types/api';
import { enumLabel } from '@/lib/status';
import { formatRelative, shortId } from '@/lib/format';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card } from '@/components/ui/Card';
import { SearchField } from '@/components/ui/SearchField';
import { SelectInput } from '@/components/ui/Field';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { LoadingState } from '@/components/ui/LoadingState';
import { ErrorState } from '@/components/ui/ErrorState';
import { EmptyState } from '@/components/ui/EmptyState';
import { Pagination } from '@/components/ui/Pagination';
import { SystemFormModal } from '@/features/systems/SystemForm';

export function SystemsPage() {
  useDocumentTitle('Sistemas');
  const { api, mode } = useApi();
  const { hasPermission } = useAuth();
  const canWrite = hasPermission('systems.write');
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState<SystemStatus | ''>('');
  const [criticality, setCriticality] = useState<Criticality | ''>('');
  const [view, setView] = useState<'table' | 'cards'>('table');
  const [createOpen, setCreateOpen] = useState(false);
  const debouncedSearch = useDebouncedValue(search);

  const query = useQuery({
    queryKey: ['systems', mode, page, debouncedSearch, status, criticality],
    queryFn: () =>
      api.listSystems({
        page,
        page_size: 15,
        search: debouncedSearch || undefined,
        status: status || undefined,
        criticality: criticality || undefined,
      }),
  });
  const accountsQuery = useQuery({
    queryKey: ['accounts', mode, 'system-names'],
    queryFn: () => api.listAccounts({ page: 1, page_size: 100 }),
  });
  const accountNames = new Map(accountsQuery.data?.items.map((account) => [account.id, account.name]) ?? []);

  const resetPage = (callback: () => void) => {
    callback();
    setPage(1);
  };

  return (
    <div>
      <PageHeader
        eyebrow="Infraestructura"
        title="Sistemas administrados"
        description="Sitios, aplicaciones y bases de datos declarados. La consola muestra su estado administrativo y relación con cuentas y agentes; no inspecciona contenido remoto."
        actions={canWrite ? <button type="button" className="btn-primary" onClick={() => setCreateOpen(true)}><Plus className="h-4 w-4" aria-hidden="true" />Nuevo sistema</button> : undefined}
      />

      <Card>
        <div className="flex flex-col gap-3 border-b border-line p-4 xl:flex-row xl:items-center">
          <SearchField value={search} onChange={(value) => resetPage(() => setSearch(value))} placeholder="Buscar por nombre o dominio…" />
          <div className="grid grid-cols-2 gap-2 sm:flex">
            <div className="sm:w-44">
              <label className="sr-only" htmlFor="system-status-filter">Estado</label>
              <SelectInput id="system-status-filter" value={status} onChange={(event) => resetPage(() => setStatus(event.target.value as SystemStatus | ''))}>
                <option value="">Todos los estados</option>
                {SYSTEM_STATUSES.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
              </SelectInput>
            </div>
            <div className="sm:w-40">
              <label className="sr-only" htmlFor="system-criticality-filter">Criticidad</label>
              <SelectInput id="system-criticality-filter" value={criticality} onChange={(event) => resetPage(() => setCriticality(event.target.value as Criticality | ''))}>
                <option value="">Toda criticidad</option>
                {CRITICALITIES.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
              </SelectInput>
            </div>
          </div>
          <div className="flex items-center gap-2 xl:ml-auto">
            <span className="mr-1 text-xs text-muted">{query.data?.total ?? 0} sistemas</span>
            <div className="flex rounded-lg border border-line bg-elevated/50 p-0.5">
              <button type="button" className={view === 'table' ? 'tab tab-active px-2.5 py-1.5' : 'tab px-2.5 py-1.5'} onClick={() => setView('table')} aria-label="Vista de tabla" aria-pressed={view === 'table'}>
                <List className="h-4 w-4" aria-hidden="true" />
              </button>
              <button type="button" className={view === 'cards' ? 'tab tab-active px-2.5 py-1.5' : 'tab px-2.5 py-1.5'} onClick={() => setView('cards')} aria-label="Vista de tarjetas" aria-pressed={view === 'cards'}>
                <LayoutGrid className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
          </div>
        </div>

        {query.isLoading ? (
          <LoadingState />
        ) : query.isError ? (
          <ErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : query.data?.items.length ? (
          <>
            {view === 'table' ? (
              <div className="table-shell">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Sistema</th>
                      <th>Cuenta</th>
                      <th>Tipo</th>
                      <th>Criticidad</th>
                      <th>Estado</th>
                      <th>Actualizado</th>
                      <th aria-label="Abrir" />
                    </tr>
                  </thead>
                  <tbody>
                    {query.data.items.map((system) => (
                      <tr key={system.id}>
                        <td>
                          <Link to={`/systems/${system.id}`} className="font-semibold text-ink hover:text-accent">{system.name}</Link>
                          <p className="mono mt-0.5 text-[0.68rem] text-muted">{system.domain}</p>
                        </td>
                        <td className="max-w-44 truncate text-muted">{accountNames.get(system.hosting_account_id) ?? shortId(system.hosting_account_id)}</td>
                        <td>{enumLabel(system.system_type)}</td>
                        <td><Badge tone={system.criticality === 'CRITICAL' || system.criticality === 'HIGH' ? 'danger' : 'neutral'}>{enumLabel(system.criticality)}</Badge></td>
                        <td><StatusBadge value={system.status} /></td>
                        <td className="whitespace-nowrap text-muted">{formatRelative(system.updated_at)}</td>
                        <td><Link to={`/systems/${system.id}`} className="icon-button" aria-label={`Abrir ${system.name}`}><ChevronRight className="h-4 w-4" aria-hidden="true" /></Link></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="grid gap-4 p-4 md:grid-cols-2 2xl:grid-cols-3">
                {query.data.items.map((system) => (
                  <Link key={system.id} to={`/systems/${system.id}`} className="group rounded-2xl border border-line bg-elevated/35 p-4 transition hover:border-accent/35 hover:bg-elevated/60">
                    <div className="flex items-start justify-between gap-3">
                      <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-accent/10 text-accent"><Database className="h-4 w-4" aria-hidden="true" /></span>
                      <StatusBadge value={system.status} />
                    </div>
                    <h2 className="mt-4 text-sm font-semibold text-ink group-hover:text-accent">{system.name}</h2>
                    <p className="mt-1 flex items-center gap-1.5 truncate text-xs text-muted"><Globe2 className="h-3.5 w-3.5" aria-hidden="true" />{system.domain}</p>
                    <div className="mt-4 flex flex-wrap items-center gap-2">
                      <Badge tone="neutral">{enumLabel(system.system_type)}</Badge>
                      <Badge tone={system.criticality === 'CRITICAL' || system.criticality === 'HIGH' ? 'danger' : 'neutral'}>{enumLabel(system.criticality)}</Badge>
                    </div>
                    <div className="mt-4 border-t border-line/70 pt-3 text-[0.68rem] text-muted">
                      {accountNames.get(system.hosting_account_id) ?? 'Cuenta desconocida'} · {system.authorized_directories.length} rutas
                    </div>
                  </Link>
                ))}
              </div>
            )}
            {query.data ? (
              <Pagination page={query.data.page} pages={query.data.pages} total={query.data.total} pageSize={query.data.page_size} onPageChange={setPage} />
            ) : null}
          </>
        ) : (
          <EmptyState title="Sin sistemas" description="Ajusta los filtros o registra un sistema de demostración." action={<button type="button" className="btn-secondary" onClick={() => setCreateOpen(true)}>Crear sistema</button>} />
        )}
      </Card>

      <SystemFormModal open={createOpen} onClose={() => setCreateOpen(false)} />
    </div>
  );
}
