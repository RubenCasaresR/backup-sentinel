import { ChevronsLeft, ChevronsRight, X } from 'lucide-react';
import { NavLink } from 'react-router-dom';
import { useAuth } from '@/app/AuthProvider';
import { brand, navigation } from '@/components/layout/navigation';
import { cn } from '@/lib/cn';

export function Sidebar({
  collapsed,
  onToggleCollapsed,
  mobileOpen,
  onCloseMobile,
}: {
  collapsed: boolean;
  onToggleCollapsed: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}) {
  const BrandIcon = brand.icon;
  const { hasPermission } = useAuth();
  const visibleNavigation = navigation
    .map((group) => ({ ...group, items: group.items.filter((item) => hasPermission(item.permission)) }))
    .filter((group) => group.items.length > 0);
  return (
    <>
      {mobileOpen ? (
        <button
          type="button"
          className="fixed inset-0 z-40 bg-[#020814]/65 backdrop-blur-sm lg:hidden"
          aria-label="Cerrar navegación"
          onClick={onCloseMobile}
        />
      ) : null}
      <aside
        className={cn(
          'fixed inset-y-0 left-0 z-50 flex flex-col border-r border-line bg-sidebar transition-all duration-300 ease-smooth lg:translate-x-0',
          collapsed ? 'w-[5.25rem]' : 'w-[17.5rem]',
          mobileOpen ? 'translate-x-0' : '-translate-x-full',
        )}
        aria-label="Navegación principal"
      >
        <div className={cn('flex h-[4.5rem] items-center border-b border-line px-4', collapsed ? 'justify-center' : 'justify-between')}>
          <NavLink to="/dashboard" className="flex min-w-0 items-center gap-3" onClick={onCloseMobile}>
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-accent/15 text-accent ring-1 ring-accent/25">
              <BrandIcon className="h-5 w-5" aria-hidden="true" />
            </span>
            {!collapsed ? (
              <span className="min-w-0">
                <span className="block truncate text-sm font-semibold tracking-tight text-ink">{brand.name}</span>
                <span className="block truncate text-[0.68rem] uppercase tracking-[0.17em] text-muted">{brand.subtitle}</span>
              </span>
            ) : null}
          </NavLink>
          <button type="button" className="icon-button lg:hidden" onClick={onCloseMobile} aria-label="Cerrar menú">
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <nav className="min-h-0 flex-1 space-y-6 overflow-y-auto px-3 py-5">
          {visibleNavigation.map((group) => (
            <div key={group.label}>
              {!collapsed ? <p className="eyebrow mb-2 px-3">{group.label}</p> : null}
              <div className="space-y-1">
                {group.items.map((item) => {
                  const Icon = item.icon;
                  return (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      end={item.end}
                      onClick={onCloseMobile}
                      title={collapsed ? item.label : undefined}
                      className={({ isActive }) =>
                        cn('sidebar-link', collapsed && 'justify-center px-0', isActive && 'sidebar-link-active')
                      }
                    >
                      <Icon className="h-[1.1rem] w-[1.1rem] shrink-0" aria-hidden="true" />
                      {!collapsed ? <span className="truncate">{item.label}</span> : <span className="sr-only">{item.label}</span>}
                    </NavLink>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>

        <div className="border-t border-line p-3">
          <div className={cn('rounded-xl border border-line bg-elevated/50 p-3', collapsed && 'px-2 text-center')}>
            {!collapsed ? (
              <>
                <p className="text-xs font-semibold text-ink">Entorno seguro</p>
                <p className="mt-1 text-[0.68rem] leading-4 text-muted">Operaciones reales deshabilitadas</p>
              </>
            ) : (
              <span className="text-[0.62rem] font-semibold uppercase tracking-wider text-warning">Safe</span>
            )}
          </div>
          <button
            type="button"
            className={cn('sidebar-link mt-2 hidden w-full lg:flex', collapsed && 'justify-center px-0')}
            onClick={onToggleCollapsed}
            aria-label={collapsed ? 'Expandir barra lateral' : 'Contraer barra lateral'}
          >
            {collapsed ? (
              <ChevronsRight className="h-4 w-4" aria-hidden="true" />
            ) : (
              <>
                <ChevronsLeft className="h-4 w-4" aria-hidden="true" />
                <span>Contraer</span>
              </>
            )}
          </button>
        </div>
      </aside>
    </>
  );
}
