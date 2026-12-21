import { useQuery } from '@tanstack/react-query';
import { Bot, ChevronRight, KeyRound, WifiOff } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useApi } from '@/hooks/useApi';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import { useDebouncedValue } from '@/hooks/useDebouncedValue';
import type { AgentStatus } from '@/types/api';
import { AGENT_STATUSES } from '@/types/api';
import { enumLabel } from '@/lib/status';
import { formatRelative } from '@/lib/format';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card } from '@/components/ui/Card';
import { SearchField } from '@/components/ui/SearchField';
import { SelectInput } from '@/components/ui/Field';
import { StatusBadge } from '@/components/ui/Badge';
import { LoadingState } from '@/components/ui/LoadingState';
import { ErrorState } from '@/components/ui/ErrorState';
import { EmptyState } from '@/components/ui/EmptyState';
import { Pagination } from '@/components/ui/Pagination';

export function AgentsPage() {
  useDocumentTitle('Agentes');
  const { api, mode } = useApi();
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState<AgentStatus | ''>('');
  const debouncedSearch = useDebouncedValue(search);

  const query = useQuery({
    queryKey: ['agents', mode, page, debouncedSearch, status],
    queryFn: () =>
      api.listAgents({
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
        title="Agentes"
        description="Agentes registrados en el catálogo local. Esta fase es de solo lectura: el canal de registro y comunicación de agentes todavía no existe en el backend."
      />

      <Card>
        <div className="flex flex-col gap-3 border-b border-line p-4 sm:flex-row sm:items-center">
          <SearchField value={search} onChange={changeSearch} placeholder="Buscar agente o versión…" />
          <div className="sm:w-52">
            <label className="sr-only" htmlFor="agent-status-filter">Estado del agente</label>
            <SelectInput id="agent-status-filter" value={status} onChange={(event) => { setStatus(event.target.value as AgentStatus | ''); setPage(1); }}>
              <option value="">Todos los estados</option>
              {AGENT_STATUSES.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
            </SelectInput>
          </div>
          <span className="text-xs text-muted sm:ml-auto">{query.data?.total ?? 0} agentes</span>
        </div>

        {query.isLoading ? <LoadingState /> : query.isError ? (
          <ErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : query.data?.items.length ? (
          <>
            <div className="table-shell">
              <table className="data-table">
                <thead><tr><th>Agente</th><th>Versión</th><th>Capacidades</th><th>Estado</th><th>Última comunicación</th><th>Claves públicas</th><th aria-label="Abrir" /></tr></thead>
                <tbody>
                  {query.data.items.map((agent) => (
                    <tr key={agent.id}>
                      <td>
                        <div className="flex items-center gap-3">
                          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-info/10 text-info"><Bot className="h-4 w-4" aria-hidden="true" /></span>
                          <Link to={`/agents/${agent.id}`} className="font-semibold text-ink hover:text-accent">{agent.name}</Link>
                        </div>
                      </td>
                      <td><span className="mono">{agent.version}</span></td>
                      <td>
                        <div className="flex max-w-52 flex-wrap gap-1">
                          {Object.entries(agent.capability_profile).slice(0, 3).map(([key, value]) => (
                            <span key={key} className="rounded bg-elevated px-1.5 py-0.5 text-[0.65rem] text-muted">{key}: {String(value)}</span>
                          ))}
                        </div>
                      </td>
                      <td><StatusBadge value={agent.status} /></td>
                      <td className="whitespace-nowrap text-muted">{agent.last_communication_at ? formatRelative(agent.last_communication_at) : 'Nunca'}</td>
                      <td><span className="inline-flex items-center gap-1 text-xs text-muted"><KeyRound className="h-3.5 w-3.5" aria-hidden="true" />{agent.public_key_ids.length}</span></td>
                      <td><Link to={`/agents/${agent.id}`} className="icon-button" aria-label={`Abrir ${agent.name}`}><ChevronRight className="h-4 w-4" aria-hidden="true" /></Link></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {query.data ? <Pagination page={query.data.page} pages={query.data.pages} total={query.data.total} pageSize={query.data.page_size} onPageChange={setPage} /> : null}
          </>
        ) : (
          <EmptyState title="Sin agentes" description="No hay agentes que coincidan. El alta de agentes queda fuera de esta fase." />
        )}
      </Card>

      <div className="mt-6 flex items-start gap-3 rounded-xl border border-line bg-elevated/30 px-4 py-3 text-xs leading-5 text-muted">
        <WifiOff className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
        Un estado OFFLINE o STALE es informativo. El frontend no intenta reconectar ni enviar comandos.
      </div>
    </div>
  );
}
