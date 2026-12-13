import { ChevronLeft, ChevronRight } from 'lucide-react';

interface AdminPaginationProps {
  page: number;
  totalPages: number;
  onChange: (page: number) => void;
  summary?: string;
}

const pageItems = (page: number, total: number): (number | '…')[] => {
  const items: (number | '…')[] = [1];
  const from = Math.max(2, page - 1);
  const to = Math.min(total - 1, page + 1);
  if (from > 2) items.push('…');
  for (let i = from; i <= to; i++) items.push(i);
  if (to < total - 1) items.push('…');
  if (total > 1) items.push(total);
  return items;
};

export default function AdminPagination({ page, totalPages, onChange, summary }: AdminPaginationProps) {
  return (
    <div className="mt-6 flex flex-col items-center justify-between gap-4 sm:flex-row">
      <p className="tabular text-sm text-ink-soft">{summary}</p>
      {totalPages > 1 && (
        <nav className="flex items-center gap-1" aria-label="Paginación">
          <button
            type="button"
            onClick={() => onChange(page - 1)}
            disabled={page === 1}
            aria-label="Página anterior"
            className="inline-flex h-9 w-9 items-center justify-center rounded-sm text-ink hover:bg-sunken disabled:pointer-events-none disabled:opacity-35"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>
          {pageItems(page, totalPages).map((item, i) =>
            item === '…' ? (
              <span key={`gap-${i}`} className="w-7 text-center text-ink-faint">…</span>
            ) : (
              <button
                key={item}
                type="button"
                onClick={() => onChange(item)}
                aria-current={item === page ? 'page' : undefined}
                className={`tabular h-9 min-w-9 rounded-sm px-2 text-sm font-semibold transition-colors ${
                  item === page ? 'bg-brand text-on-brand' : 'text-ink hover:bg-sunken'
                }`}
              >
                {item}
              </button>
            )
          )}
          <button
            type="button"
            onClick={() => onChange(page + 1)}
            disabled={page === totalPages}
            aria-label="Página siguiente"
            className="inline-flex h-9 w-9 items-center justify-center rounded-sm text-ink hover:bg-sunken disabled:pointer-events-none disabled:opacity-35"
          >
            <ChevronRight className="h-4 w-4" />
          </button>
        </nav>
      )}
    </div>
  );
}
