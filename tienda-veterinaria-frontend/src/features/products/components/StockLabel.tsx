interface StockLabelProps {
  stock: number;
  showCount?: boolean;
}

const LOW_STOCK = 5;

/** Estado de stock como dato de ficha: punto de color y texto, nunca solo color. */
export default function StockLabel({ stock, showCount = false }: StockLabelProps) {
  const state = stock <= 0 ? 'out' : stock <= LOW_STOCK ? 'low' : 'in';
  const text =
    state === 'out' ? 'Agotado' : state === 'low' ? `Quedan ${stock}` : showCount ? `En stock (${stock})` : 'En stock';
  const color = state === 'out' ? 'text-danger' : state === 'low' ? 'text-warn' : 'text-ok';

  return (
    <span className={`inline-flex items-center gap-1.5 text-xs font-semibold ${color}`}>
      <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true" />
      <span className="tabular">{text}</span>
    </span>
  );
}
