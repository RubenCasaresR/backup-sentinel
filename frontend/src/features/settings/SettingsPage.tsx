import { useQuery } from '@tanstack/react-query';
import { Check, Database, MonitorCog, Moon, ServerCog, Sun } from 'lucide-react';
import { useApi } from '@/hooks/useApi';
import { useTheme } from '@/app/ThemeProvider';
import { usePreferences, type DateFormat, type Density, type UnitSystem } from '@/app/PreferencesProvider';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';
import { API_BASE_URL } from '@/api';
import { PageHeader } from '@/components/ui/PageHeader';
import { Card, CardBody, CardHeader } from '@/components/ui/Card';
import { Field, SelectInput } from '@/components/ui/Field';
import { Badge, BooleanBadge, StatusBadge } from '@/components/ui/Badge';
import { DetailItem, DetailList } from '@/components/ui/DetailList';
import { Notice } from '@/components/ui/Notice';
import { cn } from '@/lib/cn';

export function SettingsPage() {
  useDocumentTitle('Configuración');
  const { api, mode, setMode, label } = useApi();
  const { theme, setTheme } = useTheme();
  const preferences = usePreferences();
  const health = useQuery({
    queryKey: ['health', mode, 'settings'],
    queryFn: () => api.getHealth(),
    retry: false,
    staleTime: 30_000,
  });

  return (
    <div>
      <PageHeader
        eyebrow="Preferencias y entorno"
        title="Configuración"
        description="Ajustes locales de presentación y selección explícita de la fuente de datos. No hay configuración de cuenta, credenciales ni políticas en esta pantalla."
      />

      <div className="grid gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader title="Apariencia" description="Se aplica al instante y se conserva en este navegador." action={<MonitorCog className="h-4 w-4 text-muted" aria-hidden="true" />} />
          <CardBody className="space-y-6">
            <div>
              <p className="field-label">Tema</p>
              <div className="grid grid-cols-2 gap-3">
                <button type="button" className={cn('rounded-xl border p-4 text-left transition', theme === 'dark' ? 'border-accent/40 bg-accent/5' : 'border-line bg-elevated/30 hover:border-accent/25')} onClick={() => setTheme('dark')} aria-pressed={theme === 'dark'}>
                  <Moon className="h-5 w-5 text-accent" aria-hidden="true" />
                  <p className="mt-2 text-sm font-semibold text-ink">Oscuro</p>
                  <p className="mt-0.5 text-xs text-muted">Base azul marino del design system.</p>
                </button>
                <button type="button" className={cn('rounded-xl border p-4 text-left transition', theme === 'light' ? 'border-accent/40 bg-accent/5' : 'border-line bg-elevated/30 hover:border-accent/25')} onClick={() => setTheme('light')} aria-pressed={theme === 'light'}>
                  <Sun className="h-5 w-5 text-warning" aria-hidden="true" />
                  <p className="mt-2 text-sm font-semibold text-ink">Claro</p>
                  <p className="mt-0.5 text-xs text-muted">Superficies claras con contraste AA.</p>
                </button>
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Formato de fecha" htmlFor="settings-date-format">
                <SelectInput id="settings-date-format" value={preferences.dateFormat} onChange={(event) => preferences.update('dateFormat', event.target.value as DateFormat)}>
                  <option value="short">Corto · 07 dic 2026, 14:30</option>
                  <option value="long">Largo · 7 de diciembre de 2026</option>
                </SelectInput>
              </Field>
              <Field label="Unidades de tamaño" htmlFor="settings-units">
                <SelectInput id="settings-units" value={preferences.units} onChange={(event) => preferences.update('units', event.target.value as UnitSystem)}>
                  <option value="binary">Binarias · KiB, MiB, GiB</option>
                  <option value="decimal">Decimales · KB, MB, GB</option>
                </SelectInput>
              </Field>
              <Field label="Densidad de la interfaz" htmlFor="settings-density" className="sm:col-span-2">
                <SelectInput id="settings-density" value={preferences.density} onChange={(event) => preferences.update('density', event.target.value as Density)}>
                  <option value="comfortable">Cómoda</option>
                  <option value="compact">Compacta</option>
                </SelectInput>
              </Field>
            </div>
            <p className="text-xs text-muted">Las preferencias son locales. Las fechas y tamaños de las vistas todavía usan el formato de la aplicación; la opción de densidad ya se aplica al documento.</p>
          </CardBody>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader title="Fuente de datos" description="Cambiar de modo limpia la caché de consultas. No existe fallback automático." action={<Database className="h-4 w-4 text-muted" aria-hidden="true" />} />
            <CardBody className="space-y-3">
              <button
                type="button"
                className={cn('w-full rounded-xl border p-4 text-left transition', mode === 'mock' ? 'border-info/40 bg-info/5' : 'border-line bg-elevated/30 hover:border-accent/25')}
                onClick={() => setMode('mock')}
                aria-pressed={mode === 'mock'}
              >
                <div className="flex items-center justify-between gap-3"><p className="text-sm font-semibold text-ink">MOCK</p>{mode === 'mock' ? <Check className="h-4 w-4 text-info" aria-label="Activo" /> : null}</div>
                <p className="mt-1 text-xs leading-5 text-muted">Datos demo en memoria. No requiere API ni persistencia. Reinicia al recargar.</p>
              </button>
              <button
                type="button"
                className={cn('w-full rounded-xl border p-4 text-left transition', mode === 'local' ? 'border-accent/40 bg-accent/5' : 'border-line bg-elevated/30 hover:border-accent/25')}
                onClick={() => setMode('local')}
                aria-pressed={mode === 'local'}
              >
                <div className="flex items-center justify-between gap-3"><p className="text-sm font-semibold text-ink">LOCAL DEMO</p>{mode === 'local' ? <Check className="h-4 w-4 text-accent" aria-label="Activo" /> : null}</div>
                <p className="mt-1 text-xs leading-5 text-muted">Consulta la API local en {API_BASE_URL}. Requiere el backend iniciado manualmente en loopback.</p>
              </button>
              <div className="flex items-center justify-between rounded-xl border border-line bg-elevated/20 px-4 py-3">
                <span className="text-xs text-muted">Modo actual</span>
                <Badge tone={mode === 'mock' ? 'info' : 'accent'} dot>{label}</Badge>
              </div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Entorno de la API" description={mode === 'mock' ? 'El modo MOCK no llama al backend; esta sección muestra valores simulados.' : 'Lectura de /health en loopback.'} action={<ServerCog className="h-4 w-4 text-muted" aria-hidden="true" />} />
            <CardBody>
              {health.isLoading ? <p className="text-sm text-muted">Consultando…</p> : health.isError ? (
                <Notice tone="danger" title="API no disponible">Cambia a MOCK o inicia el backend local. La consola no reintenta ni cae a datos mock de forma automática.</Notice>
              ) : health.data ? (
                <DetailList>
                  <DetailItem label="Servicio">{health.data.service}</DetailItem>
                  <DetailItem label="Versión">{health.data.version}</DetailItem>
                  <DetailItem label="Estado"><StatusBadge value={health.data.status.toUpperCase()} /></DetailItem>
                  <DetailItem label="Entorno">{health.data.environment}</DetailItem>
                  <DetailItem label="Base de datos"><StatusBadge value={health.data.database_ok ? 'ONLINE' : 'OFFLINE'} /></DetailItem>
                  <DetailItem label="Dialecto">{health.data.database_dialect}</DetailItem>
                  <DetailItem label="Solo simulación"><BooleanBadge value={health.data.simulated_only} /></DetailItem>
                  <DetailItem label="Operaciones reales"><BooleanBadge value={health.data.real_operations_enabled} trueLabel="Habilitadas" falseLabel="Deshabilitadas" /></DetailItem>
                </DetailList>
              ) : null}
            </CardBody>
          </Card>
        </div>
      </div>

      <Notice tone="warning" className="mt-6" title="Configuración fuera de alcance">
        No se editan variables de entorno, credenciales, agentes ni opciones de seguridad desde la UI. La API key y el modo real permanecen deshabilitados en este entorno de desarrollo.
      </Notice>
    </div>
  );
}
