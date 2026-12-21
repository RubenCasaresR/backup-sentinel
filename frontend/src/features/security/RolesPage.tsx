import { useQuery } from '@tanstack/react-query';
import { KeyRound, ShieldCheck } from 'lucide-react';
import { useApi } from '@/hooks/useApi';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card, CardBody, CardHeader } from '@/components/ui/Card';
import { Badge } from '@/components/ui/Badge';
import { LoadingState } from '@/components/ui/LoadingState';
import { ErrorState } from '@/components/ui/ErrorState';
import { Notice } from '@/components/ui/Notice';

const TONES: Record<string, 'danger' | 'accent' | 'info' | 'neutral'> = {
  ADMIN: 'danger',
  OPERATOR: 'accent',
  AUDITOR: 'info',
  VIEWER: 'neutral',
};

export function RolesPage() {
  useDocumentTitle('Roles y permisos');
  const { api, mode } = useApi();
  const rolesQuery = useQuery({ queryKey: ['roles', mode, 'catalog'], queryFn: () => api.listRoles(), staleTime: 60_000 });
  const permissionsQuery = useQuery({ queryKey: ['permissions', mode], queryFn: () => api.listPermissions(), staleTime: 60_000 });

  return (
    <div>
      <PageHeader
        eyebrow="Control de acceso"
        title="Roles y permisos"
        description="Catálogo global de roles del backend. Los permisos se aplican en la API; la interfaz solo oculta rutas no autorizadas."
        actions={<Badge tone="neutral"><KeyRound className="h-3.5 w-3.5" aria-hidden="true" />Catálogo de solo lectura</Badge>}
      />

      <Notice tone="info" className="mb-6" title="RBAC global">
        No hay aislamiento multi-tenant. Un rol concede permisos globales y las operaciones sensibles requieren además aprobación; aprobar nunca habilita ejecución real.
      </Notice>

      {rolesQuery.isLoading ? <LoadingState /> : rolesQuery.isError ? (
        <ErrorState error={rolesQuery.error} onRetry={() => void rolesQuery.refetch()} />
      ) : (
        <div className="grid gap-5 xl:grid-cols-2">
          {(rolesQuery.data ?? []).map((role) => (
            <Card key={role.id}>
              <CardHeader
                title={<span className="flex items-center gap-2"><ShieldCheck className="h-4 w-4 text-accent" aria-hidden="true" />{role.name}</span>}
                description={role.description}
                action={<Badge tone={TONES[role.name] ?? 'neutral'} dot>{role.permissions.length} permisos</Badge>}
              />
              <CardBody>
                <div className="flex flex-wrap gap-1.5">
                  {role.permissions.map((permission) => (
                    <span key={permission.code} className="mono rounded-md border border-line bg-elevated/50 px-2 py-1 text-[0.65rem] text-muted" title={permission.description}>
                      {permission.code}
                    </span>
                  ))}
                </div>
              </CardBody>
            </Card>
          ))}
        </div>
      )}

      <Card className="mt-6">
        <CardHeader
          title="Catálogo de permisos"
          description="Códigos evaluados de forma deny-by-default por el middleware del backend."
          action={permissionsQuery.data ? <Badge tone="neutral">{permissionsQuery.data.length} códigos</Badge> : null}
        />
        {permissionsQuery.isLoading ? <LoadingState /> : permissionsQuery.isError ? (
          <ErrorState error={permissionsQuery.error} onRetry={() => void permissionsQuery.refetch()} />
        ) : (
          <div className="table-shell">
            <table className="data-table min-w-[760px]">
              <thead><tr><th>Código</th><th>Descripción</th></tr></thead>
              <tbody>
                {(permissionsQuery.data ?? []).map((permission) => (
                  <tr key={permission.id}>
                    <td className="mono whitespace-nowrap text-xs text-accent">{permission.code}</td>
                    <td className="text-muted">{permission.description}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
