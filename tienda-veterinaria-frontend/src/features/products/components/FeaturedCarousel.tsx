import ProductCard from './ProductCard';
import type { Product } from '../types';

interface FeaturedCarouselProps {
  products: Product[];
  onAdd: (product: Product) => void;
  paused: boolean;
}

// Cada mitad de la cinta tiene que ser más ancha que la pantalla para que el bucle no deje un hueco.
const MIN_PER_HALF = 8;

/**
 * Cinta de destacados que avanza sola y se para con el ratón, el foco o el botón de pausa. La cinta tiene dos mitades
 * iguales y se desplaza media longitud, así el final empalma con el principio. Con «reducir movimiento» no se anima:
 * queda una fila que se desliza a mano.
 */
export default function FeaturedCarousel({ products, onAdd, paused }: FeaturedCarouselProps) {
  const half = Array.from({ length: Math.ceil(MIN_PER_HALF / products.length) }, () => products).flat();
  const items = [...half, ...half];

  return (
    <div
      role="region"
      aria-roledescription="carrusel"
      aria-label="Productos destacados"
      className="overflow-x-auto motion-safe:overflow-hidden [mask-image:linear-gradient(to_right,transparent,black_3%,black_97%,transparent)]"
    >
      <ul
        className={`marquee-track flex w-max py-2 ${paused ? 'marquee-paused' : ''}`}
        style={{ ['--marquee-duration' as string]: `${half.length * 5}s` }}
      >
        {items.map((product, index) => {
          // Separación con padding y no con gap: así media cinta mide justo la mitad y el empalme no salta.
          // Lectores de pantalla y teclado solo recorren la primera aparición de cada producto.
          const repeated = index >= products.length;
          return (
            <li
              key={`${product.id}-${index}`}
              className={`w-64 shrink-0 pr-4 sm:w-72 ${repeated ? 'motion-reduce:hidden' : ''}`}
              aria-hidden={repeated || undefined}
              inert={repeated || undefined}
            >
              <ProductCard product={product} onAdd={onAdd} />
            </li>
          );
        })}
      </ul>
    </div>
  );
}
