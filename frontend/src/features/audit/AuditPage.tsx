import { useQuery } from '@tanstack/react-query';
import { ChevronDown, ChevronUp, ScrollText } from 'lucide-react';
import { Fragment, useState } from 'react';
import { useApi } from '@/hooks/useApi';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import { useDebouncedValue } from '@/hooks/useDebouncedValue';
import type { AuditOutcome } from '@/types/api';
import { AUDIT_OUTCOMES } from '@/types/api';
import { actionLabel, enumLabel } from '@/lib/status';
import { formatDateTime, shortId } from '@/lib/format';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card } from '@/components/ui/Card';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { SearchField } from '@/components/ui/SearchField';
import { SelectInput } from '@/components/ui/Field';
import { JsonBlock } from '@/components/ui/JsonBlock';
import { Pagination } from '@/components/ui/Pagination';
import { LoadingState } from '@/components/ui/LoadingState';
import { ErrorState } from '@/components/ui/ErrorState';
import { EmptyState } from '@/components/ui/EmptyState';
import { Notice } from '@/components/ui/Notice';

export function AuditPage() {
  useDocumentTitle('Auditoría');
  const { api, mode } = useApi();
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [outcome, setOutcome] = useState<AuditOutcome | ''>('');
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const debouncedSearch = useDebouncedValue(search);

  const auditQuery = useQuery({
    queryKey: ['audit', mode, page, debouncedSearch, outcome],
    queryFn: () =>
      api.listAuditEvents({
        page,
        page_size: 20,
        search: debouncedSearch || undefined,
        outcome: outcome || undefined,
      }),
  });

  return (
    <div>
      <PageHeader
        eyebrow="Trazabilidad"
        title="Auditoría"
        description="Registro administrativo de solo lectura con eventos de creación, simulación, reconciliación y vista previa."
        actions={<Badge tone="neutral"><ScrollText className="h-3.5 w-3.5" aria-hidden="true" />Solo lectura</Badge>}
      />

      <Notice tone="info" className="mb-6" title="Auditoría append-only">
        Los eventos se consultan desde el registro del backend; la consola no permite editar ni eliminar entradas. Los datos mostrados corresponden a la semilla demo y a las acciones ejecutadas durante esta sesión.
      </Notice>

      <Card>
        <div className="flex flex-col gap-3 border-b border-line p-4 sm:flex-row sm:items-center">
          <SearchField value={search} onChange={(value) => { setSearch(value); setPage(1); }} placeholder="Buscar acción, entidad o ID…" />
          <div className="sm:w-44">
            <label className="sr-only" htmlFor="audit-outcome">Resultado</label>
            <SelectInput id="audit-outcome" value={outcome} onChange={(event) => { setOutcome(event.target.value as AuditOutcome | ''); setPage(1); }}>
              <option value="">Todos los resultados</option>
              {AUDIT_OUTCOMES.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
            </SelectInput>
          </div>
          <span className="text-xs text-muted sm:ml-auto">{auditQuery.data?.total ?? 0} eventos</span>
        </div>

        {auditQuery.isLoading ? <LoadingState /> : auditQuery.isError ? (
          <ErrorState error={auditQuery.error} onRetry={() => void auditQuery.refetch()} />
        ) : auditQuery.data?.items.length ? (
          <>
            <div className="table-shell">
              <table className="data-table min-w-[860px]">
                <thead><tr><th>Fecha</th><th>Actor</th><th>Acción</th><th>Entidad</th><th>Resultado</th><th>Request ID</th><th aria-label="Detalles" /></tr></thead>
                <tbody>
                  {auditQuery.data.items.map((event) => (
                    <Fragment key={event.id}>
                      <tr>
                        <td className="whitespace-nowrap text-muted">{formatDateTime(event.occurred_at)}</td>
                        <td><span className="text-ink">{event.actor || 'sistema'}</span></td>
                        <td>
                          <p className="font-medium text-ink">{actionLabel(event.action)}</p>
                          <p className="mono mt-0.5 text-[0.62rem] text-muted">{event.action}</p>
                        </td>
                        <td>
                          <p className="text-xs text-ink">{enumLabel(event.entity_type)}</p>
                          <p className="mono mt-0.5 text-[0.62rem] text-muted">{shortId(event.entity_id, 14)}</p>
                        </td>
                        <td><StatusBadge value={event.outcome} /></td>
                        <td className="mono text-[0.65rem] text-muted">{event.request_id ? shortId(event.request_id, 12) : '—'}</td>
                        <td>
                          <button
                            type="button"
                            className="icon-button"
                            aria-label={expandedId === event.id ? 'Ocultar detalles' : 'Ver detalles'}
                            aria-expanded={expandedId === event.id}
                            onClick={() => setExpandedId(expandedId === event.id ? null : event.id)}
                          >
                            {expandedId === event.id ? <ChevronUp className="h-4 w-4" aria-hidden="true" /> : <ChevronDown className="h-4 w-4" aria-hidden="true" />}
                          </button>
                        </td>
                      </tr>
                      {expandedId === event.id ? (
                        <tr>
                          <td colSpan={7} className="bg-elevated/30 p-4">
                            <JsonBlock value={event.details} label="Detalles del evento" />
                          </td>
                        </tr>
                      ) : null}
                    </Fragment>
                  ))}
                </tbody>
              </table>
            </div>
            {auditQuery.data ? <Pagination page={auditQuery.data.page} pages={auditQuery.data.pages} total={auditQuery.data.total} pageSize={auditQuery.data.page_size} onPageChange={setPage} /> : null}
          </>
        ) : (
          <EmptyState title="Sin eventos" description="No hay eventos que coincidan con la búsqueda o el resultado seleccionado." />
        )}
      </Card>
    </div>
  );
}
