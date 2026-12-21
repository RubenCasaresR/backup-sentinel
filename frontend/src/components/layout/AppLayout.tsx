import { Suspense, useEffect, useState } from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import { FooterStatus } from '@/components/layout/FooterStatus';
import { Sidebar } from '@/components/layout/Sidebar';
import { Topbar } from '@/components/layout/Topbar';
import { PageLoading } from '@/components/ui/LoadingState';
import { cn } from '@/lib/cn';

function storedCollapsed(): boolean {
  try {
    return localStorage.getItem('bs-sidebar-collapsed') === 'true';
  } catch {
    return false;
  }
}

export function AppLayout() {
  const [collapsed, setCollapsed] = useState(storedCollapsed);
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();

  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname]);

  const toggleCollapsed = () => {
    setCollapsed((current) => {
      const next = !current;
      try {
        localStorage.setItem('bs-sidebar-collapsed', String(next));
      } catch {
        // La preferencia visual se mantiene durante la sesión.
      }
      return next;
    });
  };

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <a
        href="#main-content"
        className="fixed left-4 top-3 z-[60] -translate-y-16 rounded-lg bg-accent px-3 py-2 text-sm font-semibold text-white transition focus:translate-y-0"
      >
        Saltar al contenido
      </a>
      <Sidebar
        collapsed={collapsed}
        onToggleCollapsed={toggleCollapsed}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
      />
      <div className={cn('flex min-h-screen flex-col transition-[margin] duration-300 ease-smooth', collapsed ? 'lg:ml-[5.25rem]' : 'lg:ml-[17.5rem]')}>
        <Topbar onOpenMobile={() => setMobileOpen(true)} />
        <main id="main-content" className="flex-1 px-4 py-6 sm:px-6 lg:px-8">
          <div className="mx-auto max-w-[1600px] page-enter">
            <Suspense fallback={<PageLoading />}>
              <Outlet />
            </Suspense>
          </div>
        </main>
        <FooterStatus />
      </div>
    </div>
  );
}
