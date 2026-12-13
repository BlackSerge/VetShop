import type { LucideIcon } from 'lucide-react';
import { Bone, Pill, Bath, Tag, Volleyball, Leaf, Stethoscope, HeartPulse } from 'lucide-react';

/**
 * Color e icono de cada categoría, iguales en la tienda, el panel y las imágenes de ejemplo. Se asignan por slug
 * (no por posición) para que no cambien según qué categorías existan.
 */
const KNOWN: Record<string, number> = {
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
const FILL = ['plate-fill-1', 'plate-fill-2', 'plate-fill-3', 'plate-fill-4', 'plate-fill-5', 'plate-fill-6', 'plate-fill-7', 'plate-fill-8'];
const ICONS: LucideIcon[] = [Bone, Pill, Bath, Tag, Volleyball, Leaf, Stethoscope, HeartPulse];

export interface Plate {
  /** Orden fijo de la categoría (1–8): sirve para ordenar, no se muestra. */
  number: number;
  bgClass: string;
  Icon: LucideIcon;
}

const hashSlug = (slug: string) => [...slug].reduce((acc, ch) => (acc * 31 + ch.charCodeAt(0)) >>> 0, 7);

export const plateFor = (slug?: string | null): Plate => {
  const number = (slug && KNOWN[slug]) || (slug ? (hashSlug(slug) % 8) + 1 : 1);
  return { number, bgClass: FILL[number - 1], Icon: ICONS[number - 1] };
};

/** Las imágenes de ejemplo del catálogo de demostración (no son fotos del producto). */
export const isSampleImage = (url?: string | null) => !!url && url.includes('/seed/placeholder_');

export const productNumber = (id: number) => `Nº ${String(id).padStart(3, '0')}`;
