import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ChevronLeft, ChevronRight, Play, Save, ShieldCheck } from 'lucide-react';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ApiError } from '@/api/client';
import { useApi } from '@/hooks/useApi';
import type { BackupArtifact, RestoreRequest, RestoreSimulationResponse, SimulationScenario } from '@/types/api';
import { SIMULATION_SCENARIOS } from '@/types/api';
import { enumLabel } from '@/lib/status';
import { formatBytes, formatDateTime, shortId } from '@/lib/format';
import {
  isRestoreEligible,
  isRestoreSimulationEligible,
  isRestoreTerminal,
  RESTORE_ELIGIBILITY_REQUIREMENTS,
  RESTORE_TERMINAL_SIMULATION_MESSAGE,
  restoreSimulationErrorMessage,
} from '@/lib/restore';
import { Modal } from '@/components/ui/Modal';
import { Field, SelectInput } from '@/components/ui/Field';
import { Notice } from '@/components/ui/Notice';

const DESTINATIONS = [
  { value: 'restore/review', label: 'restore/review — revisión' },
  { value: 'restore/verification', label: 'restore/verification — verificación' },
  { value: 'restore/incident-recovery', label: 'restore/incident-recovery — recuperación' },
];

export function RestoreFormModal({
  open,
  defaultArtifactId,
  onClose,
  onCreated,
}: {
  open: boolean;
  defaultArtifactId?: string;
  onClose: () => void;
  onCreated?: (request: RestoreRequest) => void;
}) {
  const { api } = useApi();
  const queryClient = useQueryClient();
  const [systemId, setSystemId] = useState('');
  const [artifactId, setArtifactId] = useState(defaultArtifactId ?? '');
  const [destination, setDestination] = useState(DESTINATIONS[0]!.value);
  const [step, setStep] = useState(defaultArtifactId ? 2 : 1);
  const [error, setError] = useState<string | null>(null);

  const systemsQuery = useQuery({
    queryKey: ['systems', 'restore-form'],
    queryFn: () => api.listSystems({ page: 1, page_size: 100, status: 'ACTIVE' }),
    enabled: open,
  });
  const defaultArtifactQuery = useQuery({
    queryKey: ['backup', 'restore-form-default', defaultArtifactId],
    queryFn: () => api.getBackup(defaultArtifactId!),
    enabled: open && Boolean(defaultArtifactId),
  });
  const backupsQuery = useQuery({
    queryKey: ['backups', 'restore-form', systemId],
    queryFn: () => api.listBackups({
      page: 1,
      page_size: 100,
      system_id: systemId,
      verification_status: 'VERIFIED',
      authenticity_status: 'VERIFIED',
      encryption_status: 'ENCRYPTED',
    }),
    enabled: open && Boolean(systemId),
  });
  const defaultArtifact: BackupArtifact | undefined = defaultArtifactQuery.data;
  const eligibleArtifacts = (backupsQuery.data?.items ?? []).filter(isRestoreEligible);
  const defaultArtifactEligible = defaultArtifact ? isRestoreEligible(defaultArtifact) : false;
  useEffect(() => {
    if (!open) return;
    setArtifactId(defaultArtifactId ?? '');
    setStep(defaultArtifactId ? 2 : 1);
    setSystemId('');
    setDestination(DESTINATIONS[0]!.value);
    setError(null);
  }, [open, defaultArtifactId]);

  useEffect(() => {
    if (!open || !defaultArtifact) return;
    setSystemId(defaultArtifact.system_id);
  }, [open, defaultArtifact]);

  const selectedArtifact = defaultArtifact?.id === artifactId
    ? defaultArtifact
    : eligibleArtifacts.find((item) => item.id === artifactId);
  const artifactCanBeRestored = defaultArtifact?.id === artifactId
    ? defaultArtifactEligible
    : Boolean(selectedArtifact && isRestoreEligible(selectedArtifact));

  const mutation = useMutation({
    mutationFn: () => api.createRestoration({ backup_artifact_id: artifactId, authorized_destination: destination, execution_mode: 'SIMULATED' }),
    onSuccess: (request) => {
      void queryClient.invalidateQueries({ queryKey: ['restorations'] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      onCreated?.(request);
      onClose();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'No fue posible crear la solicitud.'),
  });

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!artifactId) {
      setError('Selecciona un artefacto elegible.');
      return;
    }
    if (!artifactCanBeRestored) {
      setError(`El artefacto seleccionado no es elegible. ${RESTORE_ELIGIBILITY_REQUIREMENTS}`);
      return;
    }
    if (!destination.startsWith('restore/') || destination.includes('..')) {
      setError('El destino debe ser una ruta relativa bajo restore/.');
      return;
    }
    setError(null);
    mutation.mutate();
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Solicitar restauración simulada"
      description="La solicitud crea un registro de demostración. No copia archivos, no monta discos y no restaura un sistema real."
      size="lg"
      footer={
        <>
          <button type="button" className="btn-secondary" onClick={onClose} disabled={mutation.isPending}>Cancelar</button>
          {step > 1 && !defaultArtifactId ? (
            <button type="button" className="btn-secondary" onClick={() => setStep(step - 1)} disabled={mutation.isPending}>
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />Atrás
            </button>
          ) : null}
          {step < 2 ? (
            <button type="button" className="btn-primary" onClick={() => setStep(step + 1)} disabled={!systemId && !artifactId}>
              Siguiente<ChevronRight className="h-4 w-4" aria-hidden="true" />
            </button>
          ) : (
            <button type="submit" form="restore-form" className="btn-primary" disabled={mutation.isPending || !artifactCanBeRestored}>
              <Save className="h-4 w-4" aria-hidden="true" />{mutation.isPending ? 'Creando…' : 'Crear solicitud'}
            </button>
          )}
        </>
      }
    >
      <form id="restore-form" className="space-y-5" onSubmit={submit}>
        <ol className="grid gap-2 sm:grid-cols-3">
          {['Sistema', 'Artefacto elegible', 'Solicitud'].map((label, index) => (
            <li key={label} className={step >= index + 1 ? 'rounded-xl border border-accent/30 bg-accent/5 px-3 py-2 text-xs font-semibold text-ink' : 'rounded-xl border border-line bg-elevated/30 px-3 py-2 text-xs text-muted'}>
              <span className="mr-2 text-[0.65rem] text-accent">0{index + 1}</span>{label}
            </li>
          ))}
        </ol>

        {step === 1 ? (
          <Field label="Sistema" htmlFor="restore-system" hint="Selecciona un sistema activo; el siguiente paso muestra solo artefactos elegibles.">
            <SelectInput id="restore-system" value={systemId} onChange={(event) => { setSystemId(event.target.value); setArtifactId(''); }}>
              <option value="">Selecciona un sistema</option>
              {systemsQuery.data?.items.map((system) => <option key={system.id} value={system.id}>{system.name}</option>)}
            </SelectInput>
          </Field>
        ) : (
          <>
            {defaultArtifact ? (
              <>
                <div className="rounded-xl border border-success/25 bg-success/5 p-4">
                  <div className="flex items-center justify-between gap-3"><p className="text-sm font-semibold text-ink">Artefacto preseleccionado</p><ShieldCheck className="h-4 w-4 text-success" aria-hidden="true" /></div>
                  <p className="mono mt-2 text-xs text-muted">{defaultArtifact.id}</p>
                  <p className="mt-1 text-xs text-muted">{formatBytes(defaultArtifact.size_bytes)} · {formatDateTime(defaultArtifact.created_at)}</p>
                </div>
                {!defaultArtifactEligible ? (
                  <Notice tone="warning" title="Artefacto no elegible">
                    {RESTORE_ELIGIBILITY_REQUIREMENTS} Cierra el formulario y elige otro artefacto o sistema.
                  </Notice>
                ) : null}
              </>
            ) : (
              <Field label="Artefacto elegible" htmlFor="restore-artifact">
                <SelectInput id="restore-artifact" value={artifactId} onChange={(event) => setArtifactId(event.target.value)} disabled={backupsQuery.isLoading || eligibleArtifacts.length === 0}>
                  <option value="">Selecciona un artefacto</option>
                  {eligibleArtifacts.map((artifact) => (
                    <option key={artifact.id} value={artifact.id}>{shortId(artifact.id, 12)} · {formatBytes(artifact.size_bytes)} · {formatDateTime(artifact.created_at)}</option>
                  ))}
                </SelectInput>
              </Field>
            )}
            {backupsQuery.isError ? (
              <Notice tone="danger" title="No se pudieron cargar los artefactos">
                {backupsQuery.error instanceof ApiError ? backupsQuery.error.message : 'Revisa la conexión con el backend local e inténtalo de nuevo.'}
              </Notice>
            ) : null}
            {!defaultArtifact && backupsQuery.isSuccess && eligibleArtifacts.length === 0 ? (
              <Notice tone="warning" title="Sin artefactos elegibles">
                Este sistema no tiene artefactos que cumplan los requisitos de restauración. {RESTORE_ELIGIBILITY_REQUIREMENTS} Selecciona otro sistema.
              </Notice>
            ) : null}
            {selectedArtifact ? (
              <div className="grid gap-3 rounded-xl border border-line bg-elevated/35 p-4 text-xs sm:grid-cols-3">
                <span><strong className="block text-ink">Tipo</strong>{enumLabel(selectedArtifact.backup_type)}</span>
                <span><strong className="block text-ink">Tamaño</strong>{formatBytes(selectedArtifact.size_bytes)}</span>
                <span><strong className="block text-ink">Verificación</strong>{enumLabel(selectedArtifact.verification_status)}</span>
              </div>
            ) : null}
            <Field label="Destino autorizado" htmlFor="restore-destination" hint="Ruta relativa de demostración bajo restore/.">
              <SelectInput id="restore-destination" value={destination} onChange={(event) => setDestination(event.target.value)}>
                {DESTINATIONS.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
              </SelectInput>
            </Field>
            <div className="rounded-xl border border-line bg-elevated/35 px-4 py-3 text-xs leading-5 text-muted">
              Modo de ejecución: <span className="font-semibold text-ink">SIMULATED</span>. No se copian archivos ni se modifica el entorno de origen.
            </div>
          </>
        )}
        {error ? <Notice tone="danger" title="No se creó la solicitud">{error}</Notice> : null}
      </form>
    </Modal>
  );
}

export function SimulateRestoreModal({
  open,
  restoration,
  onClose,
}: {
  open: boolean;
  restoration: RestoreRequest;
  onClose: () => void;
}) {
  const { api, mode } = useApi();
  const queryClient = useQueryClient();
  const [scenario, setScenario] = useState<SimulationScenario>('success');
  const [result, setResult] = useState<RestoreSimulationResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);
  const submitLock = useRef(false);
  const terminal = isRestoreTerminal(restoration.status);
  const simulationEligible = isRestoreSimulationEligible(restoration) && !conflict;
  const blockedMessage = terminal
    ? RESTORE_TERMINAL_SIMULATION_MESSAGE
    : 'La solicitud cambió de estado o ya no permite simulación. Actualiza los datos y crea una nueva solicitud si es necesario.';

  useEffect(() => {
    if (!open) return;
    setScenario('success');
    setResult(null);
    setError(null);
    setConflict(false);
  }, [open]);

  const mutation = useMutation({
    mutationFn: () => api.simulateRestoration(restoration.id, { scenario }),
    onSuccess: (response) => {
      setResult(response);
      queryClient.setQueryData(['restoration', mode, response.request.id], response.request);
      void queryClient.invalidateQueries({ queryKey: ['restorations'] });
      void queryClient.invalidateQueries({ queryKey: ['restoration'] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      void queryClient.invalidateQueries({ queryKey: ['audit'] });
    },
    onError: (err) => {
      setError(
        err instanceof ApiError
          ? restoreSimulationErrorMessage(err.code)
          : 'No fue posible simular la restauración. Actualiza la solicitud e inténtalo de nuevo.',
      );
      if (err instanceof ApiError && err.status === 409) {
        setConflict(true);
        void queryClient.invalidateQueries({ queryKey: ['restorations'] });
        void queryClient.invalidateQueries({ queryKey: ['restoration'] });
        void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      }
    },
    onSettled: () => {
      submitLock.current = false;
    },
  });

  const executeSimulation = () => {
    if (submitLock.current || mutation.isPending) return;
    if (!simulationEligible) {
      setError(blockedMessage);
      return;
    }
    submitLock.current = true;
    setError(null);
    mutation.mutate();
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Simular restauración"
      description="Actualiza el registro de demostración con el resultado indicado. No se recupera ningún archivo."
      footer={result || !simulationEligible ? <button type="button" className="btn-primary" onClick={onClose}>Cerrar</button> : (
        <>
          <button type="button" className="btn-secondary" onClick={onClose} disabled={mutation.isPending}>Cancelar</button>
          <button type="button" className="btn-primary" onClick={executeSimulation} disabled={mutation.isPending}><Play className="h-4 w-4" aria-hidden="true" />{mutation.isPending ? 'Simulando…' : 'Ejecutar simulación'}</button>
        </>
      )}
    >
      {result ? (
        <div className="space-y-4">
          <Notice tone={result.request.status === 'COMPLETED' ? 'success' : 'warning'} title={`Resultado: ${enumLabel(result.request.status)}`}>{result.request.result ?? 'Sin mensaje adicional.'}</Notice>
          <div className="grid gap-3 sm:grid-cols-2 text-sm">
            <span><strong className="block text-xs text-muted">Verificación</strong>{enumLabel(result.request.verification_result)}</span>
            <span><strong className="block text-xs text-muted">Reporte</strong>{result.request.recovery_report_reference ?? '—'}</span>
          </div>
        </div>
      ) : !simulationEligible ? (
        <div className="space-y-4">
          <Notice tone="warning" title="Simulación no disponible">{blockedMessage}</Notice>
          {error && error !== blockedMessage ? <Notice tone="danger" title="La simulación falló">{error}</Notice> : null}
        </div>
      ) : (
        <div className="space-y-4">
          <Field label="Escenario" htmlFor="restore-scenario">
            <SelectInput id="restore-scenario" value={scenario} onChange={(event) => setScenario(event.target.value as SimulationScenario)}>
              {SIMULATION_SCENARIOS.map((item) => <option key={item} value={item}>{enumLabel(item)}</option>)}
            </SelectInput>
          </Field>
          <Notice tone="info">El backend no restaura archivos; solo cambia el estado de la solicitud simulada.</Notice>
          {error ? <Notice tone="danger" title="La simulación falló">{error}</Notice> : null}
        </div>
      )}
    </Modal>
  );
}
