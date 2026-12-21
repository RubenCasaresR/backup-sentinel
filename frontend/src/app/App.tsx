import { lazy, useEffect, type ReactNode } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { useAuth } from '@/app/AuthProvider';
import { AppLayout } from '@/components/layout/AppLayout';

const LoginPage = lazy(() => import('@/features/auth/LoginPage').then((module) => ({ default: module.LoginPage })));
const ChangePasswordPage = lazy(() => import('@/features/auth/ChangePasswordPage').then((module) => ({ default: module.ChangePasswordPage })));
const DashboardPage = lazy(() => import('@/features/dashboard/DashboardPage').then((module) => ({ default: module.DashboardPage })));
const AccountsPage = lazy(() => import('@/features/accounts/AccountsPage').then((module) => ({ default: module.AccountsPage })));
const AccountDetailPage = lazy(() => import('@/features/accounts/AccountDetailPage').then((module) => ({ default: module.AccountDetailPage })));
const SystemsPage = lazy(() => import('@/features/systems/SystemsPage').then((module) => ({ default: module.SystemsPage })));
const SystemDetailPage = lazy(() => import('@/features/systems/SystemDetailPage').then((module) => ({ default: module.SystemDetailPage })));
const AgentsPage = lazy(() => import('@/features/agents/AgentsPage').then((module) => ({ default: module.AgentsPage })));
const AgentDetailPage = lazy(() => import('@/features/agents/AgentDetailPage').then((module) => ({ default: module.AgentDetailPage })));
const BackupsPage = lazy(() => import('@/features/backups/BackupsPage').then((module) => ({ default: module.BackupsPage })));
const BackupDetailPage = lazy(() => import('@/features/backups/BackupDetailPage').then((module) => ({ default: module.BackupDetailPage })));
const JobsPage = lazy(() => import('@/features/jobs/JobsPage').then((module) => ({ default: module.JobsPage })));
const JobDetailPage = lazy(() => import('@/features/jobs/JobDetailPage').then((module) => ({ default: module.JobDetailPage })));
const StoragePage = lazy(() => import('@/features/storage/StoragePage').then((module) => ({ default: module.StoragePage })));
const StorageDetailPage = lazy(() => import('@/features/storage/StorageDetailPage').then((module) => ({ default: module.StorageDetailPage })));
const RetentionPage = lazy(() => import('@/features/retention/RetentionPage').then((module) => ({ default: module.RetentionPage })));
const RestorationsPage = lazy(() => import('@/features/restorations/RestorationsPage').then((module) => ({ default: module.RestorationsPage })));
const RestorationDetailPage = lazy(() => import('@/features/restorations/RestorationDetailPage').then((module) => ({ default: module.RestorationDetailPage })));
const NeuboxPage = lazy(() => import('@/features/neubox/NeuboxPage').then((module) => ({ default: module.NeuboxPage })));
const AlertsPage = lazy(() => import('@/features/alerts/AlertsPage').then((module) => ({ default: module.AlertsPage })));
const AlertDetailPage = lazy(() => import('@/features/alerts/AlertDetailPage').then((module) => ({ default: module.AlertDetailPage })));
const AutomationPage = lazy(() => import('@/features/automation/AutomationPage').then((module) => ({ default: module.AutomationPage })));
const MonitoringPage = lazy(() => import('@/features/monitoring/MonitoringPage').then((module) => ({ default: module.MonitoringPage })));
const NotificationsPage = lazy(() => import('@/features/notifications/NotificationsPage').then((module) => ({ default: module.NotificationsPage })));
const AuditPage = lazy(() => import('@/features/audit/AuditPage').then((module) => ({ default: module.AuditPage })));
const UsersPage = lazy(() => import('@/features/security/UsersPage').then((module) => ({ default: module.UsersPage })));
const RolesPage = lazy(() => import('@/features/security/RolesPage').then((module) => ({ default: module.RolesPage })));
const SecurityPage = lazy(() => import('@/features/security/SecurityPage').then((module) => ({ default: module.SecurityPage })));
const ApprovalsPage = lazy(() => import('@/features/security/ApprovalsPage').then((module) => ({ default: module.ApprovalsPage })));
const SettingsPage = lazy(() => import('@/features/settings/SettingsPage').then((module) => ({ default: module.SettingsPage })));
const NotFoundPage = lazy(() => import('@/features/errors/NotFoundPage').then((module) => ({ default: module.NotFoundPage })));

function ScrollToTop() {
  const location = useLocation();
  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [location.pathname]);
  return null;
}

function FullPageLoading() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas text-sm text-muted" role="status">
      Comprobando sesión…
    </div>
  );
}

function RequireAuth({ children }: { children: ReactNode }) {
  const { status, isAuthenticated, mustChangePassword } = useAuth();
  const location = useLocation();
  if (status === 'loading') return <FullPageLoading />;
  if (!isAuthenticated) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (mustChangePassword) return <Navigate to="/change-password" replace />;
  return children;
}

export function App() {
  return (
    <BrowserRouter>
      <ScrollToTop />
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/change-password" element={<ChangePasswordPage />} />
        <Route path="/" element={<RequireAuth><AppLayout /></RequireAuth>}>
          <Route index element={<Navigate to="/dashboard" replace />} />
          <Route path="dashboard" element={<DashboardPage />} />
          <Route path="hosting-accounts" element={<AccountsPage />} />
          <Route path="hosting-accounts/:accountId" element={<AccountDetailPage />} />
          <Route path="systems" element={<SystemsPage />} />
          <Route path="systems/:systemId" element={<SystemDetailPage />} />
          <Route path="agents" element={<AgentsPage />} />
          <Route path="agents/:agentId" element={<AgentDetailPage />} />
          <Route path="backups" element={<BackupsPage />} />
          <Route path="backups/:artifactId" element={<BackupDetailPage />} />
          <Route path="jobs" element={<JobsPage />} />
          <Route path="jobs/:jobId" element={<JobDetailPage />} />
          <Route path="storage" element={<StoragePage />} />
          <Route path="storage/:locationId" element={<StorageDetailPage />} />
          <Route path="retention" element={<RetentionPage />} />
          <Route path="restorations" element={<RestorationsPage />} />
          <Route path="restorations/:restorationId" element={<RestorationDetailPage />} />
          <Route path="neubox" element={<NeuboxPage />} />
          <Route path="alerts" element={<AlertsPage />} />
          <Route path="alerts/:alertId" element={<AlertDetailPage />} />
          <Route path="automation" element={<AutomationPage />} />
          <Route path="monitoring" element={<MonitoringPage />} />
          <Route path="notifications" element={<NotificationsPage />} />
          <Route path="audit" element={<AuditPage />} />
          <Route path="users" element={<UsersPage />} />
          <Route path="roles" element={<RolesPage />} />
          <Route path="security" element={<SecurityPage />} />
          <Route path="approvals" element={<ApprovalsPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
