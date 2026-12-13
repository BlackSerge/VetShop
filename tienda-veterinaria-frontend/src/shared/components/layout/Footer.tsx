import { Link } from "react-router-dom";
import BrandMark from "../ui/BrandMark";

export default function Footer() {
  return (
    <footer className="mt-auto border-t border-line bg-sheet">
      <div className="mx-auto flex max-w-7xl flex-col gap-6 px-4 py-10 sm:px-6 md:flex-row md:items-center md:justify-between lg:px-8">
        <div className="flex items-center gap-2.5">
          <BrandMark className="h-7 w-7" />
          <span className="font-display text-lg font-extrabold tracking-tight text-ink">VetShop</span>
        </div>
        <nav className="flex gap-6 text-sm font-medium text-ink-soft" aria-label="Pie de página">
          <Link to="/products" className="hover:text-ink">Tienda</Link>
          <Link to="/cart" className="hover:text-ink">Carrito</Link>
          <Link to="/profile" className="hover:text-ink">Mi cuenta</Link>
        </nav>
      </div>
      <div className="border-t border-line">
        <div className="mx-auto flex max-w-7xl flex-col gap-1 px-4 py-5 text-sm text-ink-soft sm:px-6 md:flex-row md:justify-between lg:px-8">
          <p>© {new Date().getFullYear()} VetShop. Todos los derechos reservados.</p>
          <p>Desarrollado con mucho ❤️ para Daniela</p>
        </div>
      </div>
    </footer>
  );
}
