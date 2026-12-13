import { Link, NavLink, useNavigate } from "react-router-dom";
import { useState } from "react";
import { Sun, Moon, ShoppingCart, User, LogOut, Settings, Menu, X } from "lucide-react";

import { useThemeStore } from "@/shared/store/useThemeStore";
import { useAuthStore } from "@/features/auth";
import { useCartStore } from "@/features/cart";
import ConfirmModal from "../ui/ConfirmModal";
import BrandMark from "../ui/BrandMark";

const navLinkClass = ({ isActive }: { isActive: boolean }) =>
  `px-3 py-2 rounded-sm text-[15px] font-medium transition-colors duration-200 ${
    isActive ? "text-brand-ink bg-brand-wash" : "text-ink-soft hover:text-ink hover:bg-sunken"
  }`;

const iconButtonClass =
  "relative inline-flex h-10 w-10 items-center justify-center rounded-sm text-ink-soft transition-colors duration-200 hover:bg-sunken hover:text-ink";

export default function Header() {
  const { theme, toggleTheme } = useThemeStore();
  const { user, isAuthenticated, logout, isStaff } = useAuthStore();
  const cartCount = useCartStore((state) => state.count);
  const isAnimating = useCartStore((state) => state.isAnimating);

  const navigate = useNavigate();
  const [isLogoutModalOpen, setIsLogoutModalOpen] = useState(false);
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);

  const isDark = theme === "dark";
  const themeLabel = isDark ? "Cambiar a tema claro" : "Cambiar a tema oscuro";

  const openLogout = () => {
    setIsMobileMenuOpen(false);
    setIsLogoutModalOpen(true);
  };

  const confirmLogout = () => {
    logout();
    navigate("/");
    setIsLogoutModalOpen(false);
  };

  const closeMenu = () => setIsMobileMenuOpen(false);

  const cartLink = (
    <Link to="/cart" className={iconButtonClass} aria-label={`Carrito, ${cartCount} ${cartCount === 1 ? 'producto' : 'productos'}`} onClick={closeMenu}>
      <ShoppingCart className={`h-5 w-5 ${isAnimating ? "scale-110 text-brand-ink" : ""} transition-transform duration-300`} />
      {cartCount > 0 && (
        <span className="tabular absolute -right-0.5 -top-0.5 flex h-5 min-w-5 items-center justify-center rounded-full bg-brand px-1 text-[11px] font-bold text-on-brand">
          {cartCount}
        </span>
      )}
    </Link>
  );

  return (
    <header className="sticky top-0 z-50 border-b border-line bg-paper">
      <div className="mx-auto flex h-16 max-w-7xl items-center gap-6 px-4 sm:px-6 lg:px-8">
        <Link to="/" className="flex items-center gap-2.5 rounded-sm" onClick={closeMenu}>
          <BrandMark />
          <span className="font-display text-xl font-extrabold tracking-tight text-ink">VetShop</span>
        </Link>

        <nav className="hidden items-center gap-1 lg:flex" aria-label="Principal">
          <NavLink to="/products" className={navLinkClass}>
            Tienda
          </NavLink>
          {isStaff && (
            <NavLink to="/admin-panel" className={navLinkClass}>
              Administración
            </NavLink>
          )}
        </nav>

        <div className="ml-auto hidden items-center gap-1 lg:flex">
          {cartLink}
          <button type="button" onClick={toggleTheme} className={iconButtonClass} aria-label={themeLabel} title={themeLabel}>
            {isDark ? <Sun className="h-5 w-5" /> : <Moon className="h-5 w-5" />}
          </button>

          <span className="mx-2 h-6 w-px bg-line" aria-hidden="true" />

          {isAuthenticated ? (
            <>
              <NavLink to="/profile" className={navLinkClass}>
                <span className="flex items-center gap-2">
                  <User className="h-4 w-4" />
                  {user?.username}
                </span>
              </NavLink>
              <button type="button" onClick={openLogout} className={iconButtonClass} aria-label="Cerrar sesión" title="Cerrar sesión">
                <LogOut className="h-5 w-5" />
              </button>
            </>
          ) : (
            <>
              <NavLink to="/login" className={navLinkClass}>
                Iniciar sesión
              </NavLink>
              <Link
                to="/register"
                className="ml-1 inline-flex h-10 items-center rounded-sm bg-brand px-4 text-[15px] font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover"
              >
                Crear cuenta
              </Link>
            </>
          )}
        </div>

        <div className="ml-auto flex items-center gap-1 lg:hidden">
          <button type="button" onClick={toggleTheme} className={iconButtonClass} aria-label={themeLabel}>
            {isDark ? <Sun className="h-5 w-5" /> : <Moon className="h-5 w-5" />}
          </button>
          {cartLink}
          <button
            type="button"
            onClick={() => setIsMobileMenuOpen(!isMobileMenuOpen)}
            className={iconButtonClass}
            aria-label={isMobileMenuOpen ? "Cerrar menú" : "Abrir menú"}
            aria-expanded={isMobileMenuOpen}
          >
            {isMobileMenuOpen ? <X className="h-6 w-6" /> : <Menu className="h-6 w-6" />}
          </button>
        </div>
      </div>

      {isMobileMenuOpen && (
        <div className="border-t border-line bg-sheet lg:hidden">
          <nav className="mx-auto flex max-w-7xl flex-col px-4 py-3 sm:px-6" aria-label="Menú móvil">
            <Link to="/products" onClick={closeMenu} className="rounded-sm px-3 py-3 text-base font-semibold text-ink hover:bg-sunken">
              Tienda
            </Link>
            {isStaff && (
              <Link
                to="/admin-panel"
                onClick={closeMenu}
                className="flex items-center gap-3 rounded-sm px-3 py-3 text-base font-semibold text-ink hover:bg-sunken"
              >
                <Settings className="h-5 w-5 text-ink-soft" /> Administración
              </Link>
            )}
            <div className="my-2 h-px bg-line" />
            {isAuthenticated ? (
              <>
                <Link
                  to="/profile"
                  onClick={closeMenu}
                  className="flex items-center gap-3 rounded-sm px-3 py-3 text-base font-semibold text-ink hover:bg-sunken"
                >
                  <User className="h-5 w-5 text-ink-soft" /> Mi cuenta
                </Link>
                <button
                  type="button"
                  onClick={openLogout}
                  className="flex items-center gap-3 rounded-sm px-3 py-3 text-left text-base font-semibold text-danger hover:bg-danger-wash"
                >
                  <LogOut className="h-5 w-5" /> Cerrar sesión
                </button>
              </>
            ) : (
              <div className="grid grid-cols-2 gap-3 py-2">
                <Link
                  to="/login"
                  onClick={closeMenu}
                  className="inline-flex h-11 items-center justify-center rounded-sm border border-line-strong text-base font-semibold text-ink hover:bg-sunken"
                >
                  Iniciar sesión
                </Link>
                <Link
                  to="/register"
                  onClick={closeMenu}
                  className="inline-flex h-11 items-center justify-center rounded-sm bg-brand text-base font-semibold text-on-brand hover:bg-brand-hover"
                >
                  Crear cuenta
                </Link>
              </div>
            )}
          </nav>
        </div>
      )}

      <ConfirmModal
        isOpen={isLogoutModalOpen}
        onClose={() => setIsLogoutModalOpen(false)}
        onConfirm={confirmLogout}
        title="Cerrar sesión"
        message="Para volver a ver tu carrito y tus pedidos tendrás que iniciar sesión de nuevo."
        confirmLabel="Cerrar sesión"
        tone="brand"
      />
    </header>
  );
}
