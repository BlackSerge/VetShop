import React, { ReactNode } from 'react';
import SkeletonLoader from '@/features/products/components/ProductCardSkeleton';

interface TableHeader {
  field: string;
  label: string;
}

interface AdminTableProps {
  headers: TableHeader[];
  data: Record<string, unknown>[];
  renderRowActions?: (row: Record<string, unknown>) => ReactNode;
  isLoading?: boolean;
}

export default function AdminTable({
  headers,
  data,
  renderRowActions,
  isLoading = false
}: AdminTableProps): React.JSX.Element {
  if (isLoading) {
    return (
      <div className="overflow-hidden rounded-md border border-line bg-sheet">
        <SkeletonLoader type="table" count={5} />
      </div>
    );
  }

  if (!data || data.length === 0) {
    return (
      <div className="rounded-md border border-dashed border-line-strong px-6 py-14 text-center">
        <p className="text-ink-soft">No hay registros que mostrar.</p>
      </div>
    );
  }

  return (
    <div className="overflow-hidden rounded-md border border-line bg-sheet">
      <div className="relative w-full overflow-x-auto">
        <table className="min-w-full text-sm">
          <thead className="border-b border-line bg-sunken/60">
            <tr>
              {headers.map((headerConfig, index) => (
                <th
                  key={index}
                  scope="col"
                  className="whitespace-nowrap px-4 py-3 text-left text-xs font-semibold text-ink-soft first:pl-6 last:pr-6"
                >
                  {headerConfig.label || headerConfig.field}
                </th>
              ))}
              {renderRowActions ? (
                <th scope="col" className="whitespace-nowrap px-4 py-3 text-right text-xs font-semibold text-ink-soft last:pr-6">
                  <span className="sr-only">Acciones</span>
                </th>
              ) : null}
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {data.map((row, rowIndex) => (
              <tr key={typeof row.id === 'string' || typeof row.id === 'number' ? row.id || rowIndex : rowIndex} className="transition-colors duration-150 hover:bg-sunken/60">
                {headers.map((headerConfig, colIndex) => {
                  const fieldName = headerConfig.field;
                  const rawValue = row[fieldName];
                  let displayValue: ReactNode;

                  if (typeof rawValue === 'boolean') {
                    displayValue = rawValue ? (
                      <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-ok">
                        <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true" />Sí
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-ink-faint">
                        <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true" />No
                      </span>
                    );
                  }
                  else if (typeof rawValue === 'object' && rawValue !== null && !React.isValidElement(rawValue) && 'nombre' in rawValue) {
                    displayValue = String(rawValue.nombre);
                  }
                  else if (rawValue === null || rawValue === undefined || rawValue === '') {
                    displayValue = <span className="text-ink-faint">—</span>;
                  }
                  else if (typeof rawValue === 'string' || typeof rawValue === 'number' || React.isValidElement(rawValue)) {
                    displayValue = rawValue;
                  }
                  else {
                    displayValue = String(rawValue);
                  }

                  return (
                    <td key={colIndex} className={`whitespace-nowrap px-4 py-3 text-ink first:pl-6 ${typeof rawValue === 'number' ? 'tabular' : ''}`}>
                      {displayValue}
                    </td>
                  );
                })}
                {renderRowActions ? (
                  <td className="whitespace-nowrap px-4 py-3 text-right last:pr-6">
                    <div className="inline-flex items-center gap-1">{renderRowActions(row)}</div>
                  </td>
                ) : null}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
