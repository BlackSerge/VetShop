import React, { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { motion, AnimatePresence } from "framer-motion";
import { X, Search, ChevronLeft, ChevronRight, SlidersHorizontal } from "lucide-react";
import { Helmet } from "react-helmet-async";
import { useCartStore } from "../../cart";
import { productService } from "../services/productService";
import { useProducts, useCategories, useBrands, type ProductFilters } from "../hooks/useProductQueries";
import ProductCard from "../components/ProductCard";
import ProductCardSkeleton from "../components/ProductCardSkeleton";
import { plateFor } from "../plates";

const PAGE_SIZE = 12;

const PET_TYPES = [
  { value: "todos", label: "Todas" },
  { value: "perro", label: "Perro" },
  { value: "gato", label: "Gato" },
  { value: "ave", label: "Ave" },
  { value: "roedor", label: "Roedor" },
  { value: "reptil", label: "Reptil" },
  { value: "otros", label: "Otros" },
];

const SORT_OPTIONS = [
  { value: "", label: "Relevancia" },
  { value: "price-asc", label: "Precio: menor a mayor" },
  { value: "price-desc", label: "Precio: mayor a menor" },
  { value: "name-asc", label: "Nombre (A-Z)" },
];

type Filters = Required<ProductFilters>;

const EMPTY_FILTERS: Filters = {
  categorySlug: "todos",
  search: "",
  priceMin: "",
  priceMax: "",
  brand: "Todas",
  petType: "todos",
  sort: "",
};

const fieldClass =
  "h-10 w-full rounded-sm border border-line-strong bg-sheet px-3 text-sm text-ink placeholder:text-ink-faint focus:border-brand focus:outline-none";
const labelClass = "mb-2 block text-xs font-bold tracking-[0.08em] text-ink-soft";

const filtersFromParams = (params: URLSearchParams): Filters => ({
  ...EMPTY_FILTERS,
  categorySlug: params.get("categoria") || "todos",
  search: params.get("q") || "",
});

export default function ProductsPage() {
  const addItem = useCartStore((state) => state.addItem);
  const [searchParams, setSearchParams] = useSearchParams();

  const [filters, setFilters] = useState<Filters>(() => filtersFromParams(searchParams));
  const [draft, setDraft] = useState<Filters>(filters);
  const [searchQuery, setSearchQuery] = useState(filters.search);
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [currentPage, setCurrentPage] = useState(1);
  const searchTimeout = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Los enlaces de la portada (?categoria=…, ?q=…) también llegan cuando ya estás en el catálogo.
  const paramsKey = searchParams.toString();
  useEffect(() => {
    const fromUrl = filtersFromParams(new URLSearchParams(paramsKey));
    setFilters((prev) => ({ ...prev, categorySlug: fromUrl.categorySlug, search: fromUrl.search }));
    setDraft((prev) => ({ ...prev, categorySlug: fromUrl.categorySlug }));
    setSearchQuery(fromUrl.search);
    setCurrentPage(1);
  }, [paramsKey]);

  const { data: categoriesData } = useCategories();
  const categories = [...(categoriesData || [])].sort((a, b) => plateFor(a.slug).number - plateFor(b.slug).number);
  const { data: brandsData } = useBrands();
  const brands = (brandsData || []).filter((b) => b && b.trim() !== "");

  const { data: productsData, isLoading, isPlaceholderData } = useProducts(filters, currentPage, PAGE_SIZE);
  const products = productsData?.results || [];
  const productsCount = productsData?.count || 0;
  const totalPages = Math.ceil(productsCount / PAGE_SIZE);

  const syncUrl = (next: Filters) => {
    const params = new URLSearchParams();
    if (next.categorySlug !== "todos") params.set("categoria", next.categorySlug);
    if (next.search) params.set("q", next.search);
    setSearchParams(params, { replace: true });
  };

  const applyFilters = (next: Filters) => {
    setFilters(next);
    setDraft(next);
    setCurrentPage(1);
    syncUrl(next);
  };

  const selectCategory = (slug: string) => {
    applyFilters({ ...filters, categorySlug: slug });
    setFiltersOpen(false);
  };

  const onSearchChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const query = e.target.value;
    setSearchQuery(query);
    if (searchTimeout.current) clearTimeout(searchTimeout.current);
    searchTimeout.current = setTimeout(async () => {
      if (query.length >= 2 || (query === "" && filters.search !== "")) {
        applyFilters({ ...filters, search: query.length >= 2 ? query : "" });
      }
      if (query.length >= 1) {
        try {
          const data = await productService.getProducts(`search=${encodeURIComponent(query)}&page_size=5`);
          setSuggestions([...new Set(data.results.map((p) => p.nombre))]);
        } catch {
          setSuggestions([]);
        }
      } else {
        setSuggestions([]);
      }
    }, 300);
  };

  const pickSuggestion = (name: string) => {
    setSearchQuery(name);
    setSuggestions([]);
    applyFilters({ ...filters, search: name });
  };

  const clearSearch = () => {
    setSearchQuery("");
    setSuggestions([]);
    applyFilters({ ...filters, search: "" });
  };

  const clearAll = () => {
    setSearchQuery("");
    setSuggestions([]);
    applyFilters(EMPTY_FILTERS);
    setFiltersOpen(false);
  };

  const chips: { key: keyof Filters; label: string; reset: Partial<Filters> }[] = [];
  if (filters.categorySlug !== "todos")
    chips.push({
      key: "categorySlug",
      label: categories.find((c) => c.slug === filters.categorySlug)?.nombre || filters.categorySlug,
      reset: { categorySlug: "todos" },
    });
  if (filters.petType !== "todos")
    chips.push({ key: "petType", label: PET_TYPES.find((p) => p.value === filters.petType)?.label || filters.petType, reset: { petType: "todos" } });
  if (filters.brand !== "Todas") chips.push({ key: "brand", label: filters.brand, reset: { brand: "Todas" } });
  if (filters.priceMin || filters.priceMax)
    chips.push({ key: "priceMin", label: `$${filters.priceMin || "0"} – $${filters.priceMax || "…"}`, reset: { priceMin: "", priceMax: "" } });
  if (filters.search) chips.push({ key: "search", label: `«${filters.search}»`, reset: { search: "" } });

  const removeChip = (reset: Partial<Filters>) => {
    if ("search" in reset) setSearchQuery("");
    applyFilters({ ...filters, ...reset });
  };

  const pageItems = (): (number | "…")[] => {
    const items: (number | "…")[] = [1];
    const from = Math.max(2, currentPage - 1);
    const to = Math.min(totalPages - 1, currentPage + 1);
    if (from > 2) items.push("…");
    for (let i = from; i <= to; i++) items.push(i);
    if (to < totalPages - 1) items.push("…");
    if (totalPages > 1) items.push(totalPages);
    return items;
  };

  const filterPanel = (
    <div className="space-y-7">
      <div>
        <p className={labelClass}>CATEGORÍA</p>
        <ul className="space-y-0.5">
          {[{ id: 0, slug: "todos", nombre: "Todas" }, ...categories].map((cat) => {
            const active = filters.categorySlug === cat.slug;
            const plate = cat.slug === "todos" ? null : plateFor(cat.slug);
            return (
              <li key={cat.slug}>
                <button
                  type="button"
                  onClick={() => selectCategory(cat.slug)}
                  aria-pressed={active}
                  className={`flex w-full items-center gap-2.5 rounded-sm px-2.5 py-2 text-left text-sm transition-colors duration-200 ${
                    active ? "bg-brand-wash font-semibold text-brand-ink" : "text-ink hover:bg-sunken"
                  }`}
                >
                  <span
                    className={`h-3 w-3 shrink-0 rounded-[3px] ${plate ? plate.bgClass : "border border-line-strong"}`}
                    aria-hidden="true"
                  />
                  <span className="flex-1">{cat.nombre}</span>
                  {plate && <span className="tabular text-xs text-ink-faint">{String(plate.number).padStart(2, "0")}</span>}
                </button>
              </li>
            );
          })}
        </ul>
      </div>

      <div>
        <p className={labelClass}>PRECIO</p>
        <div className="flex items-center gap-2">
          <label className="sr-only" htmlFor="price-min">Precio mínimo</label>
          <input
            id="price-min"
            type="number"
            min="0"
            inputMode="decimal"
            placeholder="Mín."
            value={draft.priceMin}
            onChange={(e) => (e.target.value === "" || Number(e.target.value) >= 0) && setDraft({ ...draft, priceMin: e.target.value })}
            className={`${fieldClass} tabular`}
          />
          <span className="text-ink-faint" aria-hidden="true">–</span>
          <label className="sr-only" htmlFor="price-max">Precio máximo</label>
          <input
            id="price-max"
            type="number"
            min="0"
            inputMode="decimal"
            placeholder="Máx."
            value={draft.priceMax}
            onChange={(e) => (e.target.value === "" || Number(e.target.value) >= 0) && setDraft({ ...draft, priceMax: e.target.value })}
            className={`${fieldClass} tabular`}
          />
        </div>
      </div>

      <div>
        <label htmlFor="filter-brand" className={labelClass}>MARCA</label>
        <select id="filter-brand" value={draft.brand} onChange={(e) => setDraft({ ...draft, brand: e.target.value })} className={fieldClass}>
          <option value="Todas">Todas</option>
          {brands.map((b) => (
            <option key={b} value={b}>{b}</option>
          ))}
        </select>
      </div>

      <div>
        <label htmlFor="filter-pet" className={labelClass}>MASCOTA</label>
        <select id="filter-pet" value={draft.petType} onChange={(e) => setDraft({ ...draft, petType: e.target.value })} className={fieldClass}>
          {PET_TYPES.map((p) => (
            <option key={p.value} value={p.value}>{p.label}</option>
          ))}
        </select>
      </div>

      <div className="flex flex-col gap-2 border-t border-line pt-5">
        <button
          type="button"
          onClick={() => {
            applyFilters({ ...filters, priceMin: draft.priceMin, priceMax: draft.priceMax, brand: draft.brand, petType: draft.petType });
            setFiltersOpen(false);
          }}
          className="h-10 rounded-sm bg-brand text-sm font-semibold text-on-brand transition-colors hover:bg-brand-hover"
        >
          Aplicar filtros
        </button>
        <button type="button" onClick={clearAll} className="h-10 rounded-sm text-sm font-semibold text-ink-soft transition-colors hover:bg-sunken hover:text-ink">
          Quitar todos
        </button>
      </div>
    </div>
  );

  return (
    <section className="mx-auto w-full max-w-7xl px-4 pb-16 pt-8 sm:px-6 lg:px-8">
      <Helmet>
        <title>Catálogo | VetShop</title>
      </Helmet>

      <div className="mb-8 flex flex-col gap-5 md:flex-row md:items-end md:justify-between">
        <div>
          <h1 className="font-display text-4xl font-extrabold tracking-tight text-ink">Catálogo</h1>
          <p className="tabular mt-1 text-sm text-ink-soft" aria-live="polite">
            {isLoading ? "Cargando productos…" : `${productsCount} ${productsCount === 1 ? "producto" : "productos"}`}
          </p>
        </div>

        <div className="relative w-full md:max-w-md">
          <label htmlFor="catalog-search" className="sr-only">Buscar productos</label>
          <Search className="pointer-events-none absolute left-3 top-1/2 h-5 w-5 -translate-y-1/2 text-ink-faint" aria-hidden="true" />
          <input
            id="catalog-search"
            type="search"
            autoComplete="off"
            placeholder="Buscar por nombre…"
            value={searchQuery}
            onChange={onSearchChange}
            onBlur={() => setTimeout(() => setSuggestions([]), 150)}
            className="h-11 w-full rounded-sm border border-line-strong bg-sheet pl-10 pr-10 text-base text-ink placeholder:text-ink-faint focus:border-brand focus:outline-none"
          />
          {searchQuery && (
            <button
              type="button"
              onClick={clearSearch}
              aria-label="Borrar búsqueda"
              className="absolute right-2 top-1/2 -translate-y-1/2 rounded-sm p-1.5 text-ink-faint hover:bg-sunken hover:text-ink"
            >
              <X className="h-4 w-4" />
            </button>
          )}
          {suggestions.length > 0 && (
            <ul className="absolute z-30 mt-1 w-full overflow-hidden rounded-sm border border-line bg-sheet shadow-float" role="listbox">
              {suggestions.map((s) => (
                <li key={s}>
                  <button
                    type="button"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => pickSuggestion(s)}
                    className="flex w-full items-center gap-3 px-3 py-2.5 text-left text-sm text-ink hover:bg-sunken"
                  >
                    <Search className="h-4 w-4 text-ink-faint" aria-hidden="true" /> {s}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <div className="grid gap-8 lg:grid-cols-[15rem_1fr]">
        <aside className="hidden lg:block" aria-label="Filtros">
          <div className="sticky top-24">{filterPanel}</div>
        </aside>

        <div className="min-w-0">
          <div className="mb-5 flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setFiltersOpen(true)}
              className="inline-flex h-9 items-center gap-2 rounded-sm border border-line-strong px-3 text-sm font-semibold text-ink hover:bg-sunken lg:hidden"
            >
              <SlidersHorizontal className="h-4 w-4" aria-hidden="true" /> Filtros
              {chips.length > 0 && <span className="tabular rounded-full bg-brand px-1.5 text-xs text-on-brand">{chips.length}</span>}
            </button>

            {chips.map((chip) => (
              <button
                key={chip.key}
                type="button"
                onClick={() => removeChip(chip.reset)}
                className="inline-flex h-9 items-center gap-1.5 rounded-sm bg-brand-wash px-3 text-sm font-medium text-brand-ink transition-colors hover:bg-sunken"
                aria-label={`Quitar filtro ${chip.label}`}
              >
                {chip.label} <X className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            ))}

            <div className="ml-auto flex items-center gap-2">
              <label htmlFor="sort" className="text-sm text-ink-soft">Ordenar</label>
              <select
                id="sort"
                value={filters.sort}
                onChange={(e) => applyFilters({ ...filters, sort: e.target.value })}
                className="h-9 rounded-sm border border-line-strong bg-sheet px-2 text-sm text-ink focus:border-brand focus:outline-none"
              >
                {SORT_OPTIONS.map((o) => (
                  <option key={o.value} value={o.value}>{o.label}</option>
                ))}
              </select>
            </div>
          </div>

          {isLoading ? (
            <div className="grid grid-cols-2 gap-4 md:grid-cols-3">
              <ProductCardSkeleton count={6} />
            </div>
          ) : products.length > 0 ? (
            <div className={`grid grid-cols-2 gap-4 transition-opacity duration-200 md:grid-cols-3 ${isPlaceholderData ? "opacity-60" : ""}`}>
              {products.map((product) => (
                <ProductCard key={product.id} product={product} onAdd={(p) => addItem(p)} />
              ))}
            </div>
          ) : (
            <div className="rounded-md border border-dashed border-line-strong px-6 py-16 text-center">
              <h2 className="font-display text-xl font-bold text-ink">No hay productos con estos filtros</h2>
              <p className="mt-2 text-ink-soft">Prueba con otra categoría o quita algún filtro.</p>
              <button
                type="button"
                onClick={clearAll}
                className="mt-6 h-10 rounded-sm bg-brand px-5 text-sm font-semibold text-on-brand hover:bg-brand-hover"
              >
                Ver todo el catálogo
              </button>
            </div>
          )}

          {totalPages > 1 && (
            <nav className="mt-10 flex items-center justify-center gap-1" aria-label="Paginación">
              <button
                type="button"
                onClick={() => setCurrentPage((p) => Math.max(p - 1, 1))}
                disabled={currentPage === 1 || isPlaceholderData}
                aria-label="Página anterior"
                className="inline-flex h-10 w-10 items-center justify-center rounded-sm text-ink hover:bg-sunken disabled:pointer-events-none disabled:opacity-35"
              >
                <ChevronLeft className="h-5 w-5" />
              </button>
              {pageItems().map((item, i) =>
                item === "…" ? (
                  <span key={`gap-${i}`} className="w-8 text-center text-ink-faint">…</span>
                ) : (
                  <button
                    key={item}
                    type="button"
                    onClick={() => setCurrentPage(item)}
                    aria-current={item === currentPage ? "page" : undefined}
                    className={`tabular h-10 min-w-10 rounded-sm px-2 text-sm font-semibold transition-colors ${
                      item === currentPage ? "bg-brand text-on-brand" : "text-ink hover:bg-sunken"
                    }`}
                  >
                    {item}
                  </button>
                )
              )}
              <button
                type="button"
                onClick={() => setCurrentPage((p) => Math.min(p + 1, totalPages))}
                disabled={currentPage === totalPages || isPlaceholderData}
                aria-label="Página siguiente"
                className="inline-flex h-10 w-10 items-center justify-center rounded-sm text-ink hover:bg-sunken disabled:pointer-events-none disabled:opacity-35"
              >
                <ChevronRight className="h-5 w-5" />
              </button>
            </nav>
          )}
        </div>
      </div>

      <AnimatePresence>
        {filtersOpen && (
          <div className="fixed inset-0 z-[60] lg:hidden">
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className="absolute inset-0 bg-[rgb(20_16_25/0.55)]"
              onClick={() => setFiltersOpen(false)}
            />
            <motion.div
              role="dialog"
              aria-modal="true"
              aria-label="Filtros"
              initial={{ x: "-100%" }}
              animate={{ x: 0 }}
              exit={{ x: "-100%" }}
              transition={{ duration: 0.32, ease: [0.16, 1, 0.3, 1] }}
              className="absolute inset-y-0 left-0 w-[min(22rem,88vw)] overflow-y-auto border-r border-line bg-paper p-5"
            >
              <div className="mb-6 flex items-center justify-between">
                <h2 className="font-display text-xl font-bold text-ink">Filtros</h2>
                <button
                  type="button"
                  onClick={() => setFiltersOpen(false)}
                  aria-label="Cerrar filtros"
                  className="rounded-sm p-2 text-ink-soft hover:bg-sunken hover:text-ink"
                >
                  <X className="h-5 w-5" />
                </button>
              </div>
              {filterPanel}
            </motion.div>
          </div>
        )}
      </AnimatePresence>
    </section>
  );
}
