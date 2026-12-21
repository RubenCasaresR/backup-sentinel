import {
  Activity,
  Archive,
  Bell,
  BellRing,
  Bot,
  CalendarClock,
  ClipboardCheck,
  Database,
  HardDrive,
  KeyRound,
  LayoutDashboard,
  RotateCcw,
  ScrollText,
  Server,
  Settings,
  ShieldAlert,
  ShieldCheck,
  TimerReset,
  Users,
  Workflow,
  type LucideIcon,
} from 'lucide-react';

export interface NavItem {
  label: string;
  to: string;
  icon: LucideIcon;
  end?: boolean;
  permission?: string;
}

export interface NavGroup {
  label: string;
  items: NavItem[];
}

export const navigation: NavGroup[] = [
  {
    label: 'Control',
    items: [
      { label: 'Dashboard', to: '/dashboard', icon: LayoutDashboard, end: true, permission: 'dashboard.read' },
      { label: 'Cuentas de hosting', to: '/hosting-accounts', icon: Server, permission: 'hosting.read' },
      { label: 'Sistemas', to: '/systems', icon: Database, permission: 'systems.read' },
      { label: 'Agentes', to: '/agents', icon: Bot, permission: 'agents.read' },
    ],
  },
  {
    label: 'Protección',
    items: [
      { label: 'Respaldos', to: '/backups', icon: Archive, permission: 'backups.read' },
      { label: 'Trabajos', to: '/jobs', icon: Workflow, permission: 'jobs.read' },
      { label: 'Automatización', to: '/automation', icon: CalendarClock, permission: 'automation.read' },
      { label: 'Almacenamiento', to: '/storage', icon: HardDrive, permission: 'storage.read' },
      { label: 'Retención', to: '/retention', icon: TimerReset, permission: 'retention.preview' },
      { label: 'Restauración', to: '/restorations', icon: RotateCcw, permission: 'restorations.read' },
      { label: 'NEUBOX piloto', to: '/neubox', icon: ShieldCheck, permission: 'neubox.read' },
    ],
  },
  {
    label: 'Observabilidad',
    items: [
      { label: 'Monitorización', to: '/monitoring', icon: Activity, permission: 'monitoring.read' },
      { label: 'Alertas', to: '/alerts', icon: Bell, permission: 'alerts.read' },
      { label: 'Notificaciones', to: '/notifications', icon: BellRing, permission: 'notifications.read' },
      { label: 'Auditoría', to: '/audit', icon: ScrollText, permission: 'audit.read' },
      { label: 'Configuración', to: '/settings', icon: Settings },
    ],
  },
  {
    label: 'Administración',
    items: [
      { label: 'Seguridad', to: '/security', icon: ShieldAlert, permission: 'security.summary.read' },
      { label: 'Usuarios', to: '/users', icon: Users, permission: 'users.read' },
      { label: 'Roles y permisos', to: '/roles', icon: KeyRound, permission: 'roles.read' },
      { label: 'Aprobaciones', to: '/approvals', icon: ClipboardCheck, permission: 'approvals.read' },
    ],
  },
];

export const brand = {
  name: 'Backup Sentinel',
  subtitle: 'Centro de control',
  icon: ShieldCheck,
  activity: Activity,
};
