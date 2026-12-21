import { useQuery } from '@tanstack/react-query';
import { Archive, ChevronRight, LockKeyhole, Pin } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useApi } from '@/hooks/useApi';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import { useDebouncedValue } from '@/hooks/useDebouncedValue';
import type { JobType, VerificationStatus } from '@/types/api';
import { JOB_TYPES, VERIFICATION_STATUSES } from '@/types/api';
import { enumLabel } from '@/lib/status';
import { formatBytes, formatDateTime, shortId } from '@/lib/format';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card } from '@/components/ui/Card';
import { SearchField } from '@/components/ui/SearchField';
import { SelectInput } from '@/components/ui/Field';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { LoadingState } from '@/components/ui/LoadingState';
import { ErrorState } from '@/components/ui/ErrorState';
import { EmptyState } from '@/components/ui/EmptyState';
import { Pagination } from '@/components/ui/Pagination';

export function BackupsPage() {
  useDocumentTitle('Respaldos');
  const { api, mode } = useApi();
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [verification, setVerification] = useState<VerificationStatus | ''>('');
  const [backupType, setBackupType] = useState<JobType | ''>('');
  const [pinned, setPinned] = useState<'all' | 'true' | 'false'>('all');
  const debouncedSearch = useDebouncedValue(search);

  const query = useQuery({
    queryKey: ['backups', mode, page, debouncedSearch, verification, backupType, pinned],
    queryFn: () =>
      api.listBackups({
        page,
        page_size: 20,
        search: debouncedSearch || undefined,
        verification_status: verification || undefined,
        backup_type: backupType || undefined,
        is_pinned: pinned === 'all' ? undefined : pinned === 'true',
      }),
  });
  const systemsQuery = useQuery({
    queryKey: ['systems', mode, 'backup-names'],
    queryFn: () => api.listSystems({ page: 1, page_size: 100 }),
  });
  const storageQuery = useQuery({
    queryKey: ['storage', mode, 'backup-names'],
    queryFn: () => api.listStorage({ page: 1, page_size: 100 }),
  });
  const systemNames = new Map(systemsQuery.data?.items.map((system) => [system.id, system.name]) ?? []);
  const storageNames = new Map(storageQuery.data?.items.map((location) => [location.id, location.name]) ?? []);

  return (
    <div>
      <PageHeader
        eyebrow="Catálogo"
        title="Respaldos"
        description="Artefactos catalogados y sus estados de integridad. La información es de demostración; no se leen archivos, checksums ni discos reales desde la interfaz."
      />

      <Card>
        <div className="flex flex-col gap-3 border-b border-line p-4 xl:flex-row xl:items-center">
          <SearchField value={search} onChange={(value) => { setSearch(value); setPage(1); }} placeholder="Buscar checksum, referencia o ID…" />
          <div className="grid grid-cols-2 gap-2 sm:flex">
            <div className="sm:w-44">
              <label className="sr-only" htmlFor="backup-verification-filter">Verificación</label>
              <SelectInput id="backup-verification-filter" value={verification} onChange={(event) => { setVerification(event.target.value as VerificationStatus | ''); setPage(1); }}>
                <option value="">Toda verificación</option>
                {VERIFICATION_STATUSES.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
              </SelectInput>
            </div>
            <div className="sm:w-36">
              <label className="sr-only" htmlFor="backup-type-filter">Tipo</label>
              <SelectInput id="backup-type-filter" value={backupType} onChange={(event) => { setBackupType(event.target.value as JobType | ''); setPage(1); }}>
                <option value="">Todo tipo</option>
                {JOB_TYPES.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
              </SelectInput>
            </div>
            <div className="sm:w-36">
              <label className="sr-only" htmlFor="backup-pin-filter">Pin</label>
              <SelectInput id="backup-pin-filter" value={pinned} onChange={(event) => { setPinned(event.target.value as 'all' | 'true' | 'false'); setPage(1); }}>
                <option value="all">Todos</option>
                <option value="true">Con pin</option>
                <option value="false">Sin pin</option>
              </SelectInput>
            </div>
          </div>
          <span className="text-xs text-muted xl:ml-auto">{query.data?.total ?? 0} artefactos</span>
        </div>

        {query.isLoading ? <LoadingState /> : query.isError ? (
          <ErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : query.data?.items.length ? (
          <>
            <div className="table-shell">
              <table className="data-table min-w-[980px]">
                <thead><tr><th>Artefacto</th><th>Sistema</th><th>Tipo</th><th>Tamaño</th><th>Verificación</th><th>Integridad</th><th>Almacenamiento</th><th>Fecha</th><th aria-label="Abrir" /></tr></thead>
                <tbody>
                  {query.data.items.map((artifact) => (
                    <tr key={artifact.id}>
                      <td>
                        <div className="flex items-center gap-3">
                          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-accent/10 text-accent"><Archive className="h-4 w-4" aria-hidden="true" /></span>
                          <div className="min-w-0">
                            <Link to={`/backups/${artifact.id}`} className="font-semibold text-ink hover:text-accent">{shortId(artifact.id, 12)}</Link>
                            <p className="mono mt-0.5 max-w-48 truncate text-[0.65rem] text-muted">{artifact.sha256}</p>
                          </div>
                        </div>
                      </td>
                      <td className="max-w-44 truncate text-muted">{systemNames.get(artifact.system_id) ?? shortId(artifact.system_id)}</td>
                      <td>{enumLabel(artifact.backup_type)}</td>
                      <td className="whitespace-nowrap">{formatBytes(artifact.size_bytes)}</td>
                      <td><StatusBadge value={artifact.verification_status} /></td>
                      <td>
                        <div className="flex flex-wrap gap-1">
                          <Badge tone={artifact.encryption_status === 'ENCRYPTED' ? 'success' : 'warning'}>
                            <LockKeyhole className="h-3 w-3" aria-hidden="true" />{enumLabel(artifact.encryption_status)}
                          </Badge>
                          {artifact.is_pinned ? <Badge tone="accent"><Pin className="h-3 w-3" aria-hidden="true" />Pin</Badge> : null}
                        </div>
                      </td>
                      <td className="max-w-40 truncate text-muted">{storageNames.get(artifact.storage_location_id) ?? shortId(artifact.storage_location_id)}</td>
                      <td className="whitespace-nowrap text-muted">{formatDateTime(artifact.created_at)}</td>
                      <td><Link to={`/backups/${artifact.id}`} className="icon-button" aria-label="Abrir respaldo"><ChevronRight className="h-4 w-4" aria-hidden="true" /></Link></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {query.data ? <Pagination page={query.data.page} pages={query.data.pages} total={query.data.total} pageSize={query.data.page_size} onPageChange={setPage} /> : null}
          </>
        ) : (
          <EmptyState title="Sin respaldos" description="No hay artefactos que coincidan con los filtros actuales." />
        )}
      </Card>
    </div>
  );
}
