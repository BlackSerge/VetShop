import { FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, LayoutGrid, Pause, Play, Search } from "lucide-react";
import { Helmet } from "react-helmet-async";
import { useCartStore } from "../features/cart";
import { useFeaturedProducts, useCategories, FeaturedCarousel, ProductCardSkeleton } from "../features/products";
import { plateFor } from "../features/products/plates";

export default function Home() {
  const navigate = useNavigate();
  const addItem = useCartStore((state) => state.addItem);
  const [query, setQuery] = useState("");
  const [carouselPaused, setCarouselPaused] = useState(false);

  const { featuredProducts, loading, error, fetchFeatured } = useFeaturedProducts();
  const { data: categories, isLoading: categoriesLoading } = useCategories();
  const activeCategories = (categories || [])
    .filter((c) => c.is_active !== false)
    .sort((a, b) => plateFor(a.slug).number - plateFor(b.slug).number);

  const onSearch = (e: FormEvent) => {
    e.preventDefault();
    const q = query.trim();
    navigate(q ? `/products?q=${encodeURIComponent(q)}` : "/products");
  };

  return (
    <div className="w-full">
      <Helmet>
        <title>VetShop · Tienda veterinaria online</title>
        <meta
          name="description"
          content="Alimentos, medicamentos, higiene, accesorios y juguetes para tu mascota, con precio y stock a la vista."
        />
      </Helmet>

      <section className="mx-auto grid max-w-7xl gap-10 px-4 pb-14 pt-10 sm:px-6 md:pt-16 lg:grid-cols-12 lg:gap-12 lg:px-8">
        <div className="flex flex-col justify-center lg:col-span-5">
          <h1 className="font-display text-[clamp(2.4rem,4.6vw,3.9rem)] font-extrabold leading-[1.02] tracking-[-0.03em] text-ink">
            Lo que tu mascota necesita, <span className="marker">bien ordenado.</span>
          </h1>
          <p className="mt-5 max-w-md text-lg leading-relaxed text-ink-soft">
            Alimentos, medicamentos, higiene, accesorios y juguetes, con el precio y el stock de cada producto a la vista.
          </p>

          <form onSubmit={onSearch} role="search" className="mt-8 flex max-w-md gap-2">
            <label htmlFor="home-search" className="sr-only">
              Buscar productos
            </label>
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-5 w-5 -translate-y-1/2 text-ink-faint" aria-hidden="true" />
              <input
                id="home-search"
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Pienso, antiparasitario, collar…"
                className="h-12 w-full rounded-sm border border-line-strong bg-sheet pl-10 pr-3 text-base text-ink placeholder:text-ink-faint focus:border-brand focus:outline-none"
              />
            </div>
            <button
              type="submit"
              className="h-12 rounded-sm bg-brand px-5 text-base font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover"
            >
              Buscar
            </button>
          </form>
        </div>

        <nav aria-label="Categorías" className="lg:col-span-7">
          <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            {categoriesLoading &&
              Array.from({ length: 6 }, (_, i) => (
                <li key={i} className="aspect-[4/3] animate-pulse rounded-md bg-sunken motion-reduce:animate-none" />
              ))}
            {activeCategories.map((category) => {
              const plate = plateFor(category.slug);
              return (
                <li key={category.id}>
                  <Link
                    to={`/products?categoria=${encodeURIComponent(category.slug)}`}
                    className={`group relative flex aspect-[4/3] flex-col justify-between overflow-hidden rounded-md p-4 text-white transition-[transform,box-shadow] duration-300 ease-out-expo hover:-translate-y-0.5 hover:shadow-float sm:p-5 ${plate.bgClass}`}
                  >
                    <plate.Icon className="h-8 w-8 self-end text-white/90 transition-transform duration-300 ease-out-expo group-hover:-rotate-6 group-hover:scale-110 sm:h-10 sm:w-10" aria-hidden="true" />
                    <span className="flex items-end justify-between gap-2">
                      <span className="hyphens-auto font-display text-lg font-extrabold leading-tight xl:text-xl">{category.nombre}</span>
                      <ArrowRight
                        className="h-5 w-5 shrink-0 -translate-x-1 opacity-0 transition-all duration-300 ease-out-expo group-hover:translate-x-0 group-hover:opacity-100"
                        aria-hidden="true"
                      />
                    </span>
                  </Link>
                </li>
              );
            })}
            {!categoriesLoading && (
              <li>
                <Link
                  to="/products"
                  className="flex aspect-[4/3] flex-col justify-between rounded-md border border-line-strong bg-sheet p-4 text-ink transition-colors duration-200 hover:bg-sunken sm:p-5"
                >
                  <LayoutGrid className="h-8 w-8 self-end text-brand-ink sm:h-10 sm:w-10" aria-hidden="true" />
                  <span className="flex items-end justify-between gap-2">
                    <span className="font-display text-lg font-extrabold leading-tight xl:text-xl">Todo el catálogo</span>
                    <ArrowRight className="h-5 w-5 shrink-0 text-brand-ink" aria-hidden="true" />
                  </span>
                </Link>
              </li>
            )}
          </ul>
        </nav>
      </section>

      <section className="border-t border-line bg-sheet">
        <div className="mx-auto max-w-7xl px-4 py-14 sm:px-6 lg:px-8">
          <div className="mb-8 flex items-end justify-between gap-4">
            <h2 className="font-display text-3xl font-extrabold text-ink">Destacados</h2>
            <div className="flex items-center gap-3">
              {featuredProducts.length > 0 && (
                <button
                  type="button"
                  onClick={() => setCarouselPaused((p) => !p)}
                  className="hidden h-9 w-9 items-center justify-center rounded-full border border-line-strong text-ink-soft transition-colors duration-200 hover:bg-sunken hover:text-ink motion-safe:inline-flex"
                  aria-label={carouselPaused ? "Reanudar el carrusel" : "Pausar el carrusel"}
                  title={carouselPaused ? "Reanudar" : "Pausar"}
                >
                  {carouselPaused ? <Play className="h-4 w-4" aria-hidden="true" /> : <Pause className="h-4 w-4" aria-hidden="true" />}
                </button>
              )}
              <Link
                to="/products"
                className="inline-flex items-center gap-1.5 rounded-sm text-sm font-semibold text-brand-ink hover:underline"
              >
                Ver todo el catálogo <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
            </div>
          </div>

          {loading ? (
            <div className="grid grid-cols-2 gap-4 md:grid-cols-3 lg:grid-cols-4">
              <ProductCardSkeleton count={4} />
            </div>
          ) : error ? (
            <div className="rounded-md border border-line bg-paper px-6 py-10 text-center">
              <p className="text-ink-soft">No se pudieron cargar los productos destacados.</p>
              <button
                type="button"
                onClick={fetchFeatured}
                className="mt-4 h-10 rounded-sm bg-brand px-5 text-sm font-semibold text-on-brand hover:bg-brand-hover"
              >
                Reintentar
              </button>
            </div>
          ) : featuredProducts.length > 0 ? (
            <FeaturedCarousel products={featuredProducts} onAdd={(p) => addItem(p)} paused={carouselPaused} />
          ) : (
            <p className="text-ink-soft">Todavía no hay productos destacados.</p>
          )}
        </div>
      </section>

      <section className="mx-auto max-w-7xl px-4 py-14 sm:px-6 lg:px-8">
        <div className="flex flex-col gap-6 rounded-md border border-line bg-sheet p-6 sm:p-8 md:flex-row md:items-center md:justify-between">
          <div>
            <h2 className="font-display text-2xl font-extrabold text-ink">Sigue tus pedidos</h2>
            <p className="mt-2 max-w-xl text-ink-soft">
              Con una cuenta puedes consultar tus pedidos y en qué estado está cada uno.
            </p>
          </div>
          <div className="flex flex-col gap-2 sm:flex-row">
            <Link
              to="/register"
              className="inline-flex h-11 items-center justify-center rounded-sm bg-brand px-5 text-sm font-semibold text-on-brand hover:bg-brand-hover"
            >
              Crear cuenta
            </Link>
            <Link
              to="/login"
              className="inline-flex h-11 items-center justify-center rounded-sm border border-line-strong px-5 text-sm font-semibold text-ink hover:bg-sunken"
            >
              Iniciar sesión
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}
