import { useState } from 'react';
import { Outlet, Navigate } from 'react-router-dom';
import { Menu, Sun, Moon } from 'lucide-react';
import { LoadingSpinner, useThemeStore } from '@/shared';
import AdminSidebar from './AdminSidebar';
import { useAuthStore } from '../../auth';

export default function AdminLayout() {
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);
  const isStaff = useAuthStore((state) => state.isStaff);
  const loading = useAuthStore((state) => state.isLoading);
  const user = useAuthStore((state) => state.user);
  const theme = useThemeStore((state) => state.theme);
  const toggleTheme = useThemeStore((state) => state.toggleTheme);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const themeLabel = theme === 'dark' ? 'Cambiar a tema claro' : 'Cambiar a tema oscuro';

  if (loading) return <div className="flex min-h-screen items-center justify-center bg-paper"><LoadingSpinner /></div>;
  if (!isAuthenticated || !isStaff) return <Navigate to="/login" replace />;

  return (
    <div className="min-h-screen bg-paper text-ink">
      {sidebarOpen && (
        <div className="fixed inset-0 z-40 bg-[rgb(20_16_25/0.55)] lg:hidden" onClick={() => setSidebarOpen(false)} aria-hidden="true" />
      )}
      <AdminSidebar isOpen={sidebarOpen} onClose={() => setSidebarOpen(false)} />

      <div className="flex min-h-screen flex-col lg:pl-64">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-line bg-paper px-4 sm:px-6 lg:px-8">
          <button
            type="button"
            onClick={() => setSidebarOpen(true)}
            aria-label="Abrir menú"
            className="-ml-2 rounded-sm p-2 text-ink-soft hover:bg-sunken lg:hidden"
          >
            <Menu className="h-5 w-5" />
          </button>
          <div className="ml-auto flex items-center gap-2">
            <button
              type="button"
              onClick={toggleTheme}
              aria-label={themeLabel}
              title={themeLabel}
              className="inline-flex h-10 w-10 items-center justify-center rounded-sm text-ink-soft transition-colors hover:bg-sunken hover:text-ink"
            >
              {theme === 'dark' ? <Sun className="h-5 w-5" /> : <Moon className="h-5 w-5" />}
            </button>
            <span className="mx-1 h-6 w-px bg-line" aria-hidden="true" />
            <span className="flex items-center gap-2 text-sm font-medium text-ink">
              <span className="flex h-8 w-8 items-center justify-center rounded-full bg-brand-wash text-sm font-bold text-brand-ink" aria-hidden="true">
                {user?.username?.charAt(0).toUpperCase()}
              </span>
              <span className="hidden sm:inline">{user?.username}</span>
            </span>
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-8 sm:px-6 lg:px-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
