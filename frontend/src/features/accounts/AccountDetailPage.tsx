import { useQuery } from '@tanstack/react-query';
import { ArrowLeft, Bot, Edit3, Server, ShieldCheck } from 'lucide-react';
import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useApi } from '@/hooks/useApi';
import { useAuth } from '@/app/AuthProvider';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card, CardBody, CardHeader } from '@/components/ui/Card';
import { Badge, BooleanBadge, StatusBadge } from '@/components/ui/Badge';
import { DetailItem, DetailList } from '@/components/ui/DetailList';
import { ErrorState } from '@/components/ui/ErrorState';
import { LoadingState } from '@/components/ui/LoadingState';
import { AccountFormModal } from '@/features/accounts/AccountForm';
import { enumLabel } from '@/lib/status';
import { formatDateTime, formatRelative, shortId } from '@/lib/format';

export function AccountDetailPage() {
  const { accountId = '' } = useParams();
  const { api, mode } = useApi();
  const { hasPermission } = useAuth();
  const canWrite = hasPermission('hosting.write');
  const [editOpen, setEditOpen] = useState(false);
  useDocumentTitle('Detalle de cuenta');

  const accountQuery = useQuery({
    queryKey: ['account', mode, accountId],
    queryFn: () => api.getAccount(accountId),
    enabled: Boolean(accountId),
  });
  const systemsQuery = useQuery({
    queryKey: ['systems', mode, 'account', accountId],
    queryFn: () => api.listSystems({ page: 1, page_size: 100, hosting_account_id: accountId }),
    enabled: Boolean(accountId),
  });
  const agentsQuery = useQuery({
    queryKey: ['agents', mode, 'account', accountId],
    queryFn: () => api.listAgents({ page: 1, page_size: 100, hosting_account_id: accountId }),
    enabled: Boolean(accountId),
  });

  if (accountQuery.isLoading) return <LoadingState rows={7} />;
  if (accountQuery.isError || !accountQuery.data) {
    return (
      <div>
        <Link to="/hosting-accounts" className="link mb-5 inline-flex items-center gap-1 text-xs">
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" /> Volver a cuentas
        </Link>
        <Card><ErrorState error={accountQuery.error} onRetry={() => void accountQuery.refetch()} /></Card>
      </div>
    );
  }

  const account = accountQuery.data;

  return (
    <div>
      <PageHeader
        eyebrow="Cuenta de hosting"
        title={account.name}
        description={`${account.provider} · ${account.host}`}
        actions={
          <>
            <Link to="/hosting-accounts" className="btn-secondary">
              <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Volver
            </Link>
            {canWrite ? (
              <button type="button" className="btn-primary" onClick={() => setEditOpen(true)}>
                <Edit3 className="h-4 w-4" aria-hidden="true" /> Editar
              </button>
            ) : null}
          </>
        }
      />

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.15fr)_minmax(320px,0.7fr)]">
        <Card>
          <CardHeader
            title="Información de la cuenta"
            description="Configuración local de demostración."
            action={<StatusBadge value={account.status} />}
          />
          <CardBody>
            <DetailList>
              <DetailItem label="Identificador" mono>{account.id}</DetailItem>
              <DetailItem label="Proveedor">{account.provider}</DetailItem>
              <DetailItem label="Host" mono>{account.host}</DetailItem>
              <DetailItem label="Protocolo"><span className="mono">{account.connection_protocol}</span></DetailItem>
              <DetailItem label="Credenciales"><BooleanBadge value={account.credentials_configured} trueLabel="Referencia configurada" falseLabel="Sin referencia" /></DetailItem>
              <DetailItem label="Demo"><Badge tone={account.is_demo ? 'info' : 'neutral'}>{account.is_demo ? 'Registro demo' : 'Local'}</Badge></DetailItem>
              <DetailItem label="Creada">{formatDateTime(account.created_at)}</DetailItem>
              <DetailItem label="Actualizada">{formatDateTime(account.updated_at)}</DetailItem>
              <DetailItem label="Última verificación">{account.last_checked_at ? formatDateTime(account.last_checked_at) : 'Nunca verificada'}</DetailItem>
              <DetailItem label="ID corto" mono>{shortId(account.id, 12)}</DetailItem>
            </DetailList>
          </CardBody>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader title="Sistemas asociados" description={`${systemsQuery.data?.total ?? 0} sistemas`} action={<Server className="h-4 w-4 text-muted" aria-hidden="true" />} />
            {systemsQuery.isLoading ? (
              <LoadingState rows={3} />
            ) : systemsQuery.data?.items.length ? (
              <div className="divide-y divide-line/70">
                {systemsQuery.data.items.map((system) => (
                  <Link key={system.id} to={`/systems/${system.id}`} className="flex items-center justify-between gap-3 px-5 py-3.5 transition hover:bg-elevated/50">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold text-ink">{system.name}</p>
                      <p className="mono mt-0.5 truncate text-[0.68rem] text-muted">{system.domain}</p>
                    </div>
                    <StatusBadge value={system.status} />
                  </Link>
                ))}
              </div>
            ) : (
              <p className="px-5 py-6 text-sm text-muted">No hay sistemas asociados.</p>
            )}
          </Card>

          <Card>
            <CardHeader title="Agentes asociados" description={`${agentsQuery.data?.total ?? 0} agentes`} action={<Bot className="h-4 w-4 text-muted" aria-hidden="true" />} />
            {agentsQuery.isLoading ? (
              <LoadingState rows={2} />
            ) : agentsQuery.data?.items.length ? (
              <div className="divide-y divide-line/70">
                {agentsQuery.data.items.map((agent) => (
                  <Link key={agent.id} to={`/agents/${agent.id}`} className="flex items-center justify-between gap-3 px-5 py-3.5 transition hover:bg-elevated/50">
                    <div>
                      <p className="text-sm font-semibold text-ink">{agent.name}</p>
                      <p className="mt-0.5 text-[0.68rem] text-muted">{agent.version} · {agent.last_communication_at ? formatRelative(agent.last_communication_at) : 'sin comunicación'}</p>
                    </div>
                    <StatusBadge value={agent.status} />
                  </Link>
                ))}
              </div>
            ) : (
              <p className="px-5 py-6 text-sm text-muted">No hay agentes asociados.</p>
            )}
          </Card>

          <Card>
            <CardBody className="flex items-start gap-3 text-xs leading-5 text-muted">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-success" aria-hidden="true" />
              <p>
                Esta ficha administra metadatos. No verifica credenciales, no abre sesiones remotas y no modifica servidores.
                {mode === 'mock' ? ' Los cambios MOCK viven solo en memoria.' : ' Los cambios LOCAL DEMO quedan en la base SQLite local.'}
              </p>
            </CardBody>
          </Card>
        </div>
      </div>

      <div className="mt-6 rounded-xl border border-line bg-elevated/30 px-4 py-3 text-xs text-muted">
        Estado administrativo: <span className="font-semibold text-ink">{enumLabel(account.status)}</span>. Un estado ACTIVE no implica conectividad verificada.
      </div>

      <AccountFormModal open={editOpen} account={account} onClose={() => setEditOpen(false)} />
    </div>
  );
}
