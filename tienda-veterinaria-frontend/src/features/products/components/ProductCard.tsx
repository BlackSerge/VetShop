import { useState } from "react";
import { Link } from "react-router-dom";
import { ShoppingCart, Star } from "lucide-react";
import { formatPrice } from '@/utils/format';
import type { Product } from '../types';
import { isSampleImage, plateFor, productNumber } from '../plates';
import StockLabel from './StockLabel';

interface ProductCardProps {
  product: Product;
  onAdd?: (product: Product) => void;
}

export default function ProductCard({ product, onAdd }: ProductCardProps) {
  const [imageFailed, setImageFailed] = useState(false);

  const featuredImage = product.imagenes?.find(img => img.is_feature) || product.imagenes?.[0];
  const imageUrl = featuredImage?.imagen;
  const plate = plateFor(product.categoria_info?.slug);
  const showImage = !!imageUrl && !imageFailed;
  const sample = isSampleImage(imageUrl);
  const rating = product.rating_average || 0;
  const isOutOfStock = product.stock <= 0;
  const onSale = !!product.precio_oferta && Number(product.precio_oferta) < Number(product.precio);

  return (
    <article className="group flex h-full flex-col overflow-hidden rounded-md border border-line bg-sheet transition-[border-color,box-shadow] duration-300 ease-out-expo hover:border-line-strong hover:shadow-raise">
      <Link
        to={`/products/${product.slug}`}
        className={`relative block aspect-square overflow-hidden ${showImage && !sample ? 'bg-sheet' : plate.bgClass}`}
        tabIndex={-1}
        aria-hidden="true"
      >
        {showImage ? (
          <img
            src={imageUrl}
            alt=""
            loading="lazy"
            onError={() => setImageFailed(true)}
            className={`h-full w-full transition-transform duration-500 ease-out-expo group-hover:scale-[1.03] ${sample ? 'object-cover' : 'object-contain p-6'}`}
          />
        ) : (
          <div className="flex h-full w-full flex-col justify-between p-5 text-white">
            <span className="text-xs font-bold tracking-[0.12em] opacity-80">{plate.label.toUpperCase()}</span>
            <span className="font-display text-2xl font-extrabold leading-tight">{product.categoria_info?.nombre ?? 'VetShop'}</span>
          </div>
        )}
        {product.is_featured && (
          <span className="absolute right-3 top-3 rounded-sm bg-sheet px-2 py-1 text-[11px] font-bold text-brand-ink shadow-raise">
            Destacado
          </span>
        )}
      </Link>

      <div className="flex flex-1 flex-col gap-3 p-4">
        <div className="flex items-center justify-between gap-2 text-xs text-ink-soft">
          <span className="flex min-w-0 items-center gap-1.5">
            <span className={`h-2.5 w-2.5 shrink-0 rounded-[2px] ${plate.bgClass}`} aria-hidden="true" />
            <span className="truncate font-medium">{product.categoria_info?.nombre ?? 'Sin categoría'}</span>
          </span>
          <span className="tabular hidden shrink-0 text-ink-faint sm:inline">{productNumber(product.id)}</span>
        </div>

        <Link to={`/products/${product.slug}`} className="rounded-sm">
          <h3 className="line-clamp-2 font-display text-[17px] font-bold leading-snug text-ink transition-colors group-hover:text-brand-ink">
            {product.nombre}
          </h3>
        </Link>

        {rating > 0 && (
          <p className="flex items-center gap-1 text-xs text-ink-soft">
            <Star className="h-3.5 w-3.5 fill-current text-brand-ink" aria-hidden="true" />
            <span className="tabular font-semibold text-ink">{rating.toFixed(1)}</span>
            <span>({product.review_count ?? 0})</span>
          </p>
        )}

        <div className="mt-auto flex items-end justify-between gap-2">
          <div className="flex flex-col">
            {onSale && <span className="tabular text-xs text-ink-faint line-through">{formatPrice(product.precio)}</span>}
            <span className={`tabular font-display text-xl font-extrabold ${onSale ? 'text-danger' : 'text-ink'}`}>
              {formatPrice(product.get_precio_actual)}
            </span>
          </div>
          <StockLabel stock={product.stock} />
        </div>

        <div>
          <button
            type="button"
            onClick={() => onAdd?.(product)}
            disabled={isOutOfStock}
            className="inline-flex h-10 w-full items-center justify-center gap-2 rounded-sm bg-brand text-sm font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover disabled:cursor-not-allowed disabled:bg-sunken disabled:text-ink-faint"
          >
            <ShoppingCart className="h-4 w-4" aria-hidden="true" />
            {isOutOfStock ? 'Agotado' : 'Añadir'}
          </button>
        </div>
      </div>
    </article>
  );
}
