import type { BackupArtifact, RestoreRequest, RestoreStatus } from '@/types/api';

export type RestorableArtifact = Pick<
  BackupArtifact,
  'verification_status' | 'authenticity_status' | 'encryption_status' | 'catalog_status' | 'execution_mode'
>;

export const RESTORE_TERMINAL_STATUSES: readonly RestoreStatus[] = [
  'COMPLETED',
  'FAILED',
  'REJECTED',
  'CANCELLED',
];

export function isRestoreEligible(artifact: RestorableArtifact): boolean {
  return (
    artifact.execution_mode !== 'PILOT'
    && artifact.execution_mode !== 'LOCAL_LAB'
    && artifact.verification_status === 'VERIFIED'
    && artifact.authenticity_status === 'VERIFIED'
    && artifact.encryption_status === 'ENCRYPTED'
    && artifact.catalog_status !== 'INVALID'
    && artifact.catalog_status !== 'MISSING'
  );
}

export function isRestoreTerminal(status: RestoreStatus): boolean {
  return RESTORE_TERMINAL_STATUSES.includes(status);
}

export function isRestoreSimulationEligible(
  request: Pick<RestoreRequest, 'status' | 'execution_mode'>,
): boolean {
  return request.execution_mode === 'SIMULATED' && !isRestoreTerminal(request.status);
}

export const RESTORE_TERMINAL_SIMULATION_MESSAGE =
  'La solicitud está en un estado terminal y no admite otra simulación. Crea una nueva solicitud si necesitas repetirla.';

const RESTORE_SIMULATION_ERRORS: Record<string, string> = {
  restore_finished: RESTORE_TERMINAL_SIMULATION_MESSAGE,
  invalid_restore_transition:
    'El estado actual de la solicitud no permite esta simulación. Actualiza los datos y crea una nueva solicitud si es necesario.',
  artifact_not_recoverable:
    'El artefacto asociado no es recuperable, por lo que la simulación no puede completarse.',
  simulations_disabled: 'Las simulaciones están deshabilitadas en este entorno.',
  real_operations_disabled: 'Las operaciones reales están bloqueadas. Solo se permiten simulaciones.',
  not_found: 'La solicitud ya no existe. Actualiza el listado de restauraciones.',
};

export function restoreSimulationErrorMessage(code: string | null | undefined): string {
  if (code && RESTORE_SIMULATION_ERRORS[code]) return RESTORE_SIMULATION_ERRORS[code];
  return 'No fue posible simular la restauración. Actualiza la solicitud e inténtalo de nuevo.';
}

export const RESTORE_ELIGIBILITY_REQUIREMENTS =
  'Se requieren verificación, autenticidad y cifrado confirmados, un artefacto catalogado y un modo distinto de piloto o laboratorio local.';
