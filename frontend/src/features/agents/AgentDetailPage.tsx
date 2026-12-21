import { useQuery } from '@tanstack/react-query';
import { ArrowLeft, Bot, ExternalLink, KeyRound, ShieldOff } from 'lucide-react';
import { Link, useParams } from 'react-router-dom';
import { useApi } from '@/hooks/useApi';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card, CardBody, CardHeader } from '@/components/ui/Card';
import { Badge, StatusBadge } from '@/components/ui/Badge';
import { DetailItem, DetailList } from '@/components/ui/DetailList';
import { JsonBlock } from '@/components/ui/JsonBlock';
import { ErrorState } from '@/components/ui/ErrorState';
import { LoadingState } from '@/components/ui/LoadingState';
import { Notice } from '@/components/ui/Notice';
import { formatDateTime, formatRelative, shortId } from '@/lib/format';

export function AgentDetailPage() {
  const { agentId = '' } = useParams();
  const { api, mode } = useApi();
  useDocumentTitle('Detalle de agente');

  const agentQuery = useQuery({
    queryKey: ['agent', mode, agentId],
    queryFn: () => api.getAgent(agentId),
    enabled: Boolean(agentId),
  });
  const agent = agentQuery.data;
  const accountQuery = useQuery({
    queryKey: ['account', mode, agent?.hosting_account_id],
    queryFn: () => api.getAccount(agent!.hosting_account_id),
    enabled: Boolean(agent?.hosting_account_id),
  });

  if (agentQuery.isLoading) return <LoadingState rows={7} />;
  if (agentQuery.isError || !agent) {
    return (
      <div>
        <Link to="/agents" className="link mb-5 inline-flex items-center gap-1 text-xs"><ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />Volver a agentes</Link>
        <Card><ErrorState error={agentQuery.error} onRetry={() => void agentQuery.refetch()} /></Card>
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        eyebrow="Agente registrado"
        title={agent.name}
        description={`Versión ${agent.version} · ${accountQuery.data?.name ?? 'Cuenta no disponible'}`}
        actions={<Link to="/agents" className="btn-secondary"><ArrowLeft className="h-4 w-4" aria-hidden="true" />Volver</Link>}
      />

      <div className="mb-6 flex flex-wrap items-center gap-2">
        <StatusBadge value={agent.status} />
        <Badge tone="info">{agent.public_key_ids.length} claves públicas</Badge>
        <Badge tone={agent.is_demo ? 'info' : 'neutral'}>{agent.is_demo ? 'Demo' : 'Local'}</Badge>
        <span className="mono text-xs text-muted">{shortId(agent.id, 12)}</span>
      </div>

      <Notice tone="warning" className="mb-6" title="Solo lectura">
        No existe todavía un canal de registro, rotación de claves ni envío de comandos. Esta ficha no puede habilitar un agente ni iniciar comunicación.
      </Notice>

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(320px,0.75fr)]">
        <Card>
          <CardHeader title="Ficha del agente" action={accountQuery.data ? <Link to={`/hosting-accounts/${accountQuery.data.id}`} className="link inline-flex items-center gap-1 text-xs">Cuenta <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" /></Link> : null} />
          <CardBody>
            <DetailList>
              <DetailItem label="Nombre">{agent.name}</DetailItem>
              <DetailItem label="Versión" mono>{agent.version}</DetailItem>
              <DetailItem label="Cuenta">{accountQuery.data?.name ?? shortId(agent.hosting_account_id)}</DetailItem>
              <DetailItem label="Estado"><StatusBadge value={agent.status} /></DetailItem>
              <DetailItem label="Última comunicación">{agent.last_communication_at ? formatDateTime(agent.last_communication_at) : 'Nunca'}</DetailItem>
              <DetailItem label="Antigüedad">{agent.last_communication_at ? formatRelative(agent.last_communication_at) : '—'}</DetailItem>
              <DetailItem label="Creado">{formatDateTime(agent.created_at)}</DetailItem>
              <DetailItem label="Actualizado">{formatDateTime(agent.updated_at)}</DetailItem>
              <DetailItem label="ID" mono className="sm:col-span-2">{agent.id}</DetailItem>
            </DetailList>
          </CardBody>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader title="Claves públicas" action={<KeyRound className="h-4 w-4 text-muted" aria-hidden="true" />} />
            <CardBody>
              {agent.public_key_ids.length ? (
                <div className="space-y-2">
                  {agent.public_key_ids.map((key) => <div key={key} className="mono rounded-lg border border-line bg-elevated/50 px-3 py-2 text-xs text-muted">{key}</div>)}
                </div>
              ) : <p className="text-sm text-muted">No hay claves públicas registradas.</p>}
            </CardBody>
          </Card>
          <Card>
            <CardBody className="flex items-start gap-3 text-xs leading-5 text-muted">
              <ShieldOff className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden="true" />
              No se muestran claves privadas, tokens de agente ni secretos. Cualquier operación de registro pertenece a una fase posterior.
            </CardBody>
          </Card>
        </div>
      </div>

      <Card className="mt-6">
        <CardHeader title="Perfil de capacidades" description="Información declarada por el agente de demostración." action={<Bot className="h-4 w-4 text-muted" aria-hidden="true" />} />
        <CardBody><JsonBlock value={agent.capability_profile} /></CardBody>
      </Card>

      <p className="mt-4 text-xs text-muted">Modo {mode === 'mock' ? 'MOCK' : 'LOCAL DEMO'}. Los datos no acreditan conectividad real.</p>
    </div>
  );
}
