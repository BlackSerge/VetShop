import { Link, NavLink } from 'react-router-dom';
import { LayoutDashboard, Package, FolderTree, Users, X, Store } from 'lucide-react';
import BrandMark from '@/shared/components/ui/BrandMark';

interface AdminSidebarProps {
  isOpen: boolean;
  onClose: () => void;
}

const LINKS = [
  { to: '/admin-panel', label: 'Resumen', icon: LayoutDashboard, end: true },
  { to: '/admin-panel/productos', label: 'Productos', icon: Package, end: false },
  { to: '/admin-panel/categorias', label: 'Categorías', icon: FolderTree, end: false },
  { to: '/admin-panel/usuarios', label: 'Usuarios', icon: Users, end: false },
];

const linkClass = ({ isActive }: { isActive: boolean }) =>
  `flex items-center gap-3 rounded-sm px-3 py-2.5 text-sm font-medium transition-colors duration-200 ${
    isActive ? 'bg-brand-wash text-brand-ink' : 'text-ink-soft hover:bg-sunken hover:text-ink'
  }`;

export default function AdminSidebar({ isOpen, onClose }: AdminSidebarProps) {
  return (
    <aside
      className={`fixed inset-y-0 left-0 z-50 flex w-64 flex-col border-r border-line bg-sheet transition-transform duration-300 ease-out-expo lg:translate-x-0 ${
        isOpen ? 'translate-x-0' : '-translate-x-full'
      }`}
      aria-label="Administración"
    >
      <div className="flex h-16 items-center justify-between border-b border-line px-5">
        <Link to="/admin-panel" className="flex items-center gap-2.5 rounded-sm" onClick={onClose}>
          <BrandMark className="h-7 w-7" />
          <span className="font-display text-lg font-extrabold tracking-tight text-ink">VetShop</span>
          <span className="rounded-sm bg-sunken px-1.5 py-0.5 text-[11px] font-semibold text-ink-soft">Admin</span>
        </Link>
        <button type="button" onClick={onClose} aria-label="Cerrar menú" className="rounded-sm p-1.5 text-ink-soft hover:bg-sunken lg:hidden">
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav className="flex-1 space-y-1 px-3 py-5">
        {LINKS.map(({ to, label, icon: Icon, end }) => (
          <NavLink key={to} to={to} end={end} className={linkClass} onClick={onClose}>
            <Icon className="h-[18px] w-[18px]" aria-hidden="true" />
            {label}
          </NavLink>
        ))}
      </nav>

      <div className="border-t border-line p-3">
        <Link to="/" className="flex items-center gap-3 rounded-sm px-3 py-2.5 text-sm font-medium text-ink-soft hover:bg-sunken hover:text-ink">
          <Store className="h-[18px] w-[18px]" aria-hidden="true" /> Ver la tienda
        </Link>
      </div>
    </aside>
  );
}
