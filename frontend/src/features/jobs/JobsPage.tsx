import { useQuery } from '@tanstack/react-query';
import { ChevronRight, Plus, Workflow } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useApi } from '@/hooks/useApi';
import { useAuth } from '@/app/AuthProvider';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import { useDebouncedValue } from '@/hooks/useDebouncedValue';
import type { JobStatus, JobType } from '@/types/api';
import { JOB_STATUSES, JOB_TYPES } from '@/types/api';
import { enumLabel } from '@/lib/status';
import { formatDateTime, shortId } from '@/lib/format';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card } from '@/components/ui/Card';
import { SearchField } from '@/components/ui/SearchField';
import { SelectInput } from '@/components/ui/Field';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { LoadingState } from '@/components/ui/LoadingState';
import { ErrorState } from '@/components/ui/ErrorState';
import { EmptyState } from '@/components/ui/EmptyState';
import { Pagination } from '@/components/ui/Pagination';
import { JobFormModal } from '@/features/jobs/JobForm';

export function JobsPage() {
  useDocumentTitle('Trabajos');
  const { api, mode } = useApi();
  const { hasPermission } = useAuth();
  const canWrite = hasPermission('jobs.write');
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState<JobStatus | ''>('');
  const [jobType, setJobType] = useState<JobType | ''>('');
  const [createOpen, setCreateOpen] = useState(false);
  const debouncedSearch = useDebouncedValue(search);

  const query = useQuery({
    queryKey: ['jobs', mode, page, debouncedSearch, status, jobType],
    queryFn: () =>
      api.listJobs({
        page,
        page_size: 20,
        search: debouncedSearch || undefined,
        status: status || undefined,
        job_type: jobType || undefined,
      }),
  });
  const systemsQuery = useQuery({
    queryKey: ['systems', mode, 'job-names'],
    queryFn: () => api.listSystems({ page: 1, page_size: 100 }),
  });
  const systemNames = new Map(systemsQuery.data?.items.map((system) => [system.id, system.name]) ?? []);

  return (
    <div>
      <PageHeader
        eyebrow="Operación"
        title="Trabajos"
        description="Cola y resultados de trabajos simulados. Los estados son administrativos; no reflejan un proceso real en ejecución ni proporcionan progreso porcentual."
        actions={canWrite ? <button type="button" className="btn-primary" onClick={() => setCreateOpen(true)}><Plus className="h-4 w-4" aria-hidden="true" />Nuevo trabajo</button> : undefined}
      />

      <Card>
        <div className="flex flex-col gap-3 border-b border-line p-4 xl:flex-row xl:items-center">
          <SearchField value={search} onChange={(value) => { setSearch(value); setPage(1); }} placeholder="Buscar por ID o resultado…" />
          <div className="grid grid-cols-2 gap-2 sm:flex">
            <div className="sm:w-48">
              <label className="sr-only" htmlFor="job-status-filter">Estado</label>
              <SelectInput id="job-status-filter" value={status} onChange={(event) => { setStatus(event.target.value as JobStatus | ''); setPage(1); }}>
                <option value="">Todos los estados</option>
                {JOB_STATUSES.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
              </SelectInput>
            </div>
            <div className="sm:w-36">
              <label className="sr-only" htmlFor="job-type-filter">Tipo</label>
              <SelectInput id="job-type-filter" value={jobType} onChange={(event) => { setJobType(event.target.value as JobType | ''); setPage(1); }}>
                <option value="">Todo tipo</option>
                {JOB_TYPES.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
              </SelectInput>
            </div>
          </div>
          <span className="text-xs text-muted xl:ml-auto">{query.data?.total ?? 0} trabajos</span>
        </div>

        {query.isLoading ? <LoadingState /> : query.isError ? (
          <ErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : query.data?.items.length ? (
          <>
            <div className="table-shell">
              <table className="data-table min-w-[860px]">
                <thead><tr><th>Trabajo</th><th>Sistema</th><th>Tipo</th><th>Estado</th><th>Prioridad</th><th>Intentos</th><th>Solicitado</th><th aria-label="Abrir" /></tr></thead>
                <tbody>
                  {query.data.items.map((job) => (
                    <tr key={job.id}>
                      <td>
                        <div className="flex items-center gap-3">
                          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-accent/10 text-accent"><Workflow className="h-4 w-4" aria-hidden="true" /></span>
                          <div>
                            <Link to={`/jobs/${job.id}`} className="font-semibold text-ink hover:text-accent">{shortId(job.id, 12)}</Link>
                            <p className="mt-0.5 text-[0.68rem] text-muted">{enumLabel(job.execution_mode)}</p>
                          </div>
                        </div>
                      </td>
                      <td className="max-w-44 truncate text-muted">{systemNames.get(job.system_id) ?? shortId(job.system_id)}</td>
                      <td>{enumLabel(job.job_type)}</td>
                      <td><StatusBadge value={job.status} /></td>
                      <td><Badge tone={job.priority >= 80 ? 'warning' : 'neutral'}>{job.priority}</Badge></td>
                      <td className="text-muted">{job.attempts}</td>
                      <td className="whitespace-nowrap text-muted">{formatDateTime(job.requested_at)}</td>
                      <td><Link to={`/jobs/${job.id}`} className="icon-button" aria-label="Abrir trabajo"><ChevronRight className="h-4 w-4" aria-hidden="true" /></Link></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {query.data ? <Pagination page={query.data.page} pages={query.data.pages} total={query.data.total} pageSize={query.data.page_size} onPageChange={setPage} /> : null}
          </>
        ) : (
          <EmptyState title="Sin trabajos" description="No hay trabajos que coincidan. Crea una solicitud simulada para ver el flujo." action={canWrite ? <button type="button" className="btn-secondary" onClick={() => setCreateOpen(true)}>Crear trabajo</button> : undefined} />
        )}
      </Card>

      <JobFormModal open={createOpen} onClose={() => setCreateOpen(false)} />
    </div>
  );
}
