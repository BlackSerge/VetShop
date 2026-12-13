import { useState, useEffect } from 'react';
import { useParams, Link, useNavigate } from 'react-router-dom';
import { ShoppingCart, ArrowLeft, Minus, Plus } from 'lucide-react';
import { toast } from 'react-toastify';
import { Helmet } from 'react-helmet-async';
import { useProductDetail } from '../hooks/useProductQueries';
import { LoadingSpinner } from '@/shared';
import ProductReviews from '../components/ProductReviews';
import StockLabel from '../components/StockLabel';
import { useCartStore } from '../../cart';
import { formatPrice } from '@/utils/format';
import { isSampleImage, plateFor, productNumber } from '../plates';

export default function ProductDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const addItem = useCartStore((state) => state.addItem);

  const [selectedImage, setSelectedImage] = useState<string | undefined>(undefined);
  const [quantity, setQuantity] = useState(1);
  // Se guarda qué imagen terminó de cargar (no un booleano): una imagen en caché dispara onLoad antes de que un
  // efecto pudiera reiniciar el estado, y la foto se quedaba invisible. Lo mismo vale para la imagen que falló.
  const [loadedImage, setLoadedImage] = useState<string | undefined>(undefined);
  const [failedImage, setFailedImage] = useState<string | undefined>(undefined);
  const { data: product, isLoading, isError, refetch } = useProductDetail(id);

  useEffect(() => {
    if (product) {
      const mainImg = (product.imagenes && product.imagenes.find(img => img.is_feature)) ||
                      (product.imagenes && product.imagenes[0]);
      setSelectedImage(mainImg ? mainImg.imagen : undefined);
    }
  }, [product]);

  useEffect(() => {
    if (isError) {
      toast.error("Producto no encontrado.");
      navigate('/products');
    }
  }, [isError, navigate]);

  const handleAddToCart = () => {
    if (!product) return;
    addItem(product, quantity);
  };

  if (isLoading) return <div className="flex min-h-[60vh] items-center justify-center"><LoadingSpinner /></div>;
  if (!product) return null;

  const stock = product.stock !== undefined ? product.stock : 50;
  const isOutOfStock = stock <= 0;
  const currentPrice = product.get_precio_actual || product.precio;
  const onSale = Number(product.precio) > Number(currentPrice);
  const categoryName = product.categoria_info?.nombre || product.categoria || "General";
  const description = product.descripcion_larga || "Descripción detallada no disponible para este producto.";

  const plate = plateFor(product.categoria_info?.slug);
  const showImage = !!selectedImage && failedImage !== selectedImage;
  const imageLoaded = selectedImage !== undefined && loadedImage === selectedImage;
  const sample = isSampleImage(selectedImage);

  return (
    <div className="mx-auto w-full max-w-7xl px-4 py-10 sm:px-6 lg:px-8">
      <Helmet>
        <title>{product.nombre} | VetShop</title>
        <meta name="description" content={product.descripcion_corta || `Compra ${product.nombre} al mejor precio.`} />
      </Helmet>

      <Link
        to="/products"
        className="mb-6 inline-flex items-center gap-2 rounded-sm text-sm font-medium text-ink-soft transition-colors duration-200 hover:text-ink"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Volver a la tienda
      </Link>

      <div className="grid grid-cols-1 gap-8 lg:grid-cols-2 lg:gap-12">
        <div
          className={`relative aspect-square overflow-hidden rounded-md border border-line ${showImage && !sample ? 'bg-sheet' : plate.bgClass}`}
        >
          {showImage ? (
            <>
              {!imageLoaded && <div className="absolute inset-0 animate-pulse bg-sunken motion-reduce:animate-none" aria-hidden="true" />}
              <img
                src={selectedImage}
                alt={product.nombre}
                className={`h-full w-full transition-opacity duration-300 ease-out-expo ${sample ? 'object-cover' : 'object-contain p-6'} ${imageLoaded ? 'opacity-100' : 'opacity-0'}`}
                onLoad={() => setLoadedImage(selectedImage)}
                onError={() => setFailedImage(selectedImage)}
              />
            </>
          ) : (
            <div className="flex h-full w-full flex-col justify-between p-6 text-white" role="img" aria-label={`${product.nombre}: sin imagen`}>
              <span className="text-xs font-bold tracking-[0.12em] opacity-80">{plate.label.toUpperCase()}</span>
              <span className="font-display text-3xl font-extrabold leading-tight">{categoryName}</span>
            </div>
          )}
        </div>

        <div className="flex flex-col">
          <div className="flex items-center gap-2 text-sm text-ink-soft">
            <span className={`h-2.5 w-2.5 shrink-0 rounded-[2px] ${plate.bgClass}`} aria-hidden="true" />
            <span className="font-medium">{categoryName}</span>
            <span className="tabular text-ink-faint">{productNumber(product.id)}</span>
          </div>

          <h1 className="mt-3 font-display text-3xl font-extrabold tracking-tight text-ink sm:text-4xl">{product.nombre}</h1>

          <div className="mt-6 flex flex-wrap items-end gap-x-4 gap-y-2 border-y border-line py-5">
            <p className={`tabular font-display text-4xl font-extrabold ${onSale ? 'text-danger' : 'text-ink'}`}>
              {formatPrice(currentPrice)}
            </p>
            {onSale && (
              <p className="tabular mb-1 text-lg text-ink-faint line-through">{formatPrice(product.precio)}</p>
            )}
            <div className="mb-1.5 ml-auto">
              <StockLabel stock={stock} showCount />
            </div>
          </div>

          <p className="mt-6 text-lg leading-relaxed text-ink-soft">
            {product.descripcion_corta || product.nombre}
          </p>

          <div className="mt-6 flex flex-col gap-3 sm:flex-row">
            <div className="flex h-12 w-fit items-center rounded-sm border border-line-strong bg-sheet">
              <button
                type="button"
                onClick={() => setQuantity(q => Math.max(1, q - 1))}
                disabled={isOutOfStock || quantity <= 1}
                aria-label="Reducir cantidad"
                className="flex h-full w-11 items-center justify-center text-ink transition-colors duration-200 hover:bg-sunken disabled:cursor-not-allowed disabled:text-ink-faint disabled:hover:bg-transparent"
              >
                <Minus className="h-4 w-4" aria-hidden="true" />
              </button>
              <span className="tabular w-10 text-center font-semibold text-ink" aria-live="polite" aria-label={`Cantidad: ${quantity}`}>{quantity}</span>
              <button
                type="button"
                onClick={() => setQuantity(q => Math.min(stock, q + 1))}
                disabled={isOutOfStock || quantity >= stock}
                aria-label="Aumentar cantidad"
                className="flex h-full w-11 items-center justify-center text-ink transition-colors duration-200 hover:bg-sunken disabled:cursor-not-allowed disabled:text-ink-faint disabled:hover:bg-transparent"
              >
                <Plus className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>

            <button
              type="button"
              onClick={handleAddToCart}
              disabled={isOutOfStock}
              className="inline-flex h-12 flex-1 items-center justify-center gap-2 rounded-sm bg-brand px-6 text-sm font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover disabled:cursor-not-allowed disabled:bg-sunken disabled:text-ink-faint"
            >
              <ShoppingCart className="h-5 w-5" aria-hidden="true" />
              {isOutOfStock ? 'Agotado' : 'Añadir al carrito'}
            </button>
          </div>

          <section className="mt-10" aria-labelledby="product-details-title">
            <h2 id="product-details-title" className="font-display text-xl font-bold text-ink">Detalles del producto</h2>
            <p className="mt-3 whitespace-pre-line leading-relaxed text-ink-soft">{description}</p>
          </section>
        </div>
      </div>

      <div className="mt-12 max-w-3xl">
        <ProductReviews
          productId={product.id}
          reviews={product.reviews}
          onReviewAdded={refetch}
        />
      </div>
    </div>
  );
}
