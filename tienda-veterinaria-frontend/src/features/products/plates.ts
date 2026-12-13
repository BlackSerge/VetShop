/**
 * Sistema de láminas: cada categoría tiene un número y un color fijos, iguales en la tienda, el panel y las
 * imágenes de ejemplo. Se asignan por slug (no por posición) para que no cambien según qué categorías existan.
 */
const KNOWN_PLATES: Record<string, number> = {
  alimentos: 1,
  medicamentos: 2,
  'higiene-y-cuidado': 3,
  accesorios: 4,
  'juguetes-y-enriquecimiento': 5,
  'suplementos-y-vitaminas': 6,
  'equipamiento-clinico-pequeno': 7,
  servicios: 8,
};

// Clases literales: Tailwind solo genera las que aparecen escritas en el código.
const PLATE_BG = ['bg-plate-1', 'bg-plate-2', 'bg-plate-3', 'bg-plate-4', 'bg-plate-5', 'bg-plate-6', 'bg-plate-7', 'bg-plate-8'];
const PLATE_TEXT = ['text-plate-1', 'text-plate-2', 'text-plate-3', 'text-plate-4', 'text-plate-5', 'text-plate-6', 'text-plate-7', 'text-plate-8'];

export interface Plate {
  number: number;
  label: string;
  bgClass: string;
  textClass: string;
}

const hashSlug = (slug: string) => [...slug].reduce((acc, ch) => (acc * 31 + ch.charCodeAt(0)) >>> 0, 7);

export const plateFor = (slug?: string | null): Plate => {
  const number = (slug && KNOWN_PLATES[slug]) || (slug ? (hashSlug(slug) % 8) + 1 : 1);
  const index = number - 1;
  return {
    number,
    label: `Lámina ${String(number).padStart(2, '0')}`,
    bgClass: PLATE_BG[index],
    textClass: PLATE_TEXT[index],
  };
};

/** Las imágenes de ejemplo del catálogo de demostración (no son fotos del producto). */
export const isSampleImage = (url?: string | null) => !!url && url.includes('/seed/placeholder_');

export const productNumber = (id: number) => `Nº ${String(id).padStart(3, '0')}`;
