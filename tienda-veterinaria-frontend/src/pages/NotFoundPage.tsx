import { Link } from "react-router-dom";
import { Helmet } from 'react-helmet-async';

export default function NotFoundPage() {
  return (
    <div className="mx-auto w-full max-w-md px-4 py-16 sm:py-24">
      <Helmet>
        <title>Página no encontrada | VetShop</title>
      </Helmet>

      <p className="tabular font-display text-6xl font-extrabold tracking-tight text-brand-ink">404</p>
      <h1 className="mt-4 font-display text-3xl font-extrabold tracking-tight text-ink sm:text-4xl">
        Página no encontrada
      </h1>
      <p className="mt-2 text-ink-soft">
        La dirección no existe o la página se ha movido. Vuelve a la tienda para seguir comprando.
      </p>

      <div className="mt-8 flex flex-col gap-3 sm:flex-row">
        <Link
          to="/products"
          className="inline-flex h-11 items-center justify-center rounded-sm bg-brand px-5 text-sm font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover"
        >
          Ir a la tienda
        </Link>
        <Link
          to="/"
          className="inline-flex h-11 items-center justify-center rounded-sm border border-line-strong px-5 text-sm font-semibold text-ink transition-colors duration-200 hover:bg-sunken"
        >
          Volver al inicio
        </Link>
      </div>
    </div>
  );
}
