import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts';
import { ArrowRight } from 'lucide-react';

import SkeletonLoader from '@/features/products/components/ProductCardSkeleton';
import { useThemeStore } from '@/shared';
import adminService from '../services/adminService';
import AdminPageHeader from '../components/AdminPageHeader';
import { formatPrice } from '@/utils/format';
import type { DashboardStats } from '../types';

interface OrderByStatus {
  status: string;
  count: number;
  total?: number;
}

const PERIODS = [
  { id: '7d', label: '7 días' },
  { id: '30d', label: '30 días' },
  { id: '90d', label: '3 meses' },
  { id: '1y', label: '1 año' },
];

const STATUS_LABELS: Record<string, { label: string; tone: string }> = {
  PAID: { label: 'Pagados', tone: 'text-ok' },
  PENDING: { label: 'Pendientes', tone: 'text-warn' },
  SHIPPED: { label: 'Enviados', tone: 'text-ok' },
  CANCELLED: { label: 'Cancelados', tone: 'text-danger' },
};

// Recharts dibuja en SVG con atributos de color, que no leen las variables CSS del tema: se eligen aquí, validados
// para cada superficie (marca en claro, violeta más claro en oscuro), con ejes y rejilla en tintas recesivas.
const CHART_COLORS = {
  light: { bar: '#5b21b6', grid: 'rgba(27,21,37,0.08)', tick: '#5d5470', cursor: 'rgba(27,21,37,0.05)' },
  dark: { bar: '#9575e8', grid: 'rgba(238,233,245,0.08)', tick: '#a79eb6', cursor: 'rgba(238,233,245,0.06)' },
};

interface TooltipPayload {
  value?: number | string;
}

function ChartTooltip({ active, payload, label }: { active?: boolean; payload?: TooltipPayload[]; label?: string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-sm border border-line bg-sheet px-3 py-2 text-sm shadow-float">
      <p className="text-xs text-ink-soft">{label}</p>
      <p className="tabular font-semibold text-ink">{formatPrice(payload[0].value)}</p>
    </div>
  );
}

function Trend({ value, days }: { value?: number | null; days?: number }) {
  if (value === undefined) return null;
  if (value === null) {
    return <p className="mt-2 text-xs text-ink-faint">Sin datos del periodo anterior</p>;
  }
  const tone = value > 0 ? 'text-ok' : value < 0 ? 'text-danger' : 'text-ink-soft';
  const sign = value > 0 ? '+' : '';
  return (
    <p className="mt-2 text-xs text-ink-soft">
      <span className={`tabular font-semibold ${tone}`}>
        {sign}
        {value}%
      </span>{' '}
      frente a los {days ?? ''} días anteriores
    </p>
  );
}

function Stat({ label, value, children }: { label: string; value: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="rounded-md border border-line bg-sheet p-5">
      <p className="text-sm font-medium text-ink-soft">{label}</p>
      <p className="tabular mt-2 font-display text-3xl font-extrabold tracking-tight text-ink">{value}</p>
      {children}
    </div>
  );
}

export default function AdminPanelPage(): React.JSX.Element {
  const theme = useThemeStore((state) => state.theme);
  const colors = CHART_COLORS[theme === 'dark' ? 'dark' : 'light'];
  const [period, setPeriod] = useState<string>(() => localStorage.getItem('adminDashboardPeriod') || '30d');

  useEffect(() => {
    localStorage.setItem('adminDashboardPeriod', period);
  }, [period]);

  const { data: stats, isLoading } = useQuery({
    queryKey: ['adminStats', period],
    queryFn: () => adminService.getDashboardStats(period),
    refetchInterval: 30000,
  }) as { data?: DashboardStats; isLoading: boolean };

  const periodPicker = (
    <div className="inline-flex rounded-sm border border-line bg-sheet p-1" role="group" aria-label="Periodo">
      {PERIODS.map((p) => (
        <button
          key={p.id}
          type="button"
          onClick={() => setPeriod(p.id)}
          aria-pressed={period === p.id}
          className={`rounded-[4px] px-3 py-1.5 text-sm font-medium transition-colors duration-200 ${
            period === p.id ? 'bg-brand text-on-brand' : 'text-ink-soft hover:bg-sunken hover:text-ink'
          }`}
        >
          {p.label}
        </button>
      ))}
    </div>
  );

  if (isLoading) {
    return (
      <div className="w-full">
        <AdminPageHeader title="Resumen" description="Ventas, pedidos y catálogo del periodo." actions={periodPicker} />
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <SkeletonLoader type="admin-dashboard" count={4} />
        </div>
      </div>
    );
  }

  if (!stats) {
    return (
      <div className="rounded-md border border-dashed border-line-strong px-6 py-14 text-center text-ink-soft">
        No se pudieron cargar los datos del resumen.
      </div>
    );
  }

  const trends = stats.trends as { sales_trend?: number | null; orders_trend?: number | null; customers_trend?: number | null } | undefined;
  const ordersByStatus = (stats.orders_by_status as OrderByStatus[] | undefined) || [];
  const categorySales = (stats.sales_by_category || []).map((c) => ({
    name: c.product__categoria__nombre || 'Sin categoría',
    total: Number(c.total_sales) || 0,
  }));
  const maxCategory = Math.max(1, ...categorySales.map((c) => c.total));

  return (
    <div className="w-full space-y-6">
      <AdminPageHeader title="Resumen" description="Ventas, pedidos y catálogo del periodo." actions={periodPicker} />

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Ingresos" value={formatPrice(stats.period_sales)}>
          <Trend value={trends?.sales_trend} days={stats.period_days} />
        </Stat>
        <Stat label="Pedidos" value={stats.period_orders}>
          <Trend value={trends?.orders_trend} days={stats.period_days} />
        </Stat>
        <Stat label="Clientes activos" value={stats.active_customers}>
          <Trend value={trends?.customers_trend} days={stats.period_days} />
        </Stat>
        <Stat label="Productos en catálogo" value={stats.total_products} />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <section className="min-w-0 rounded-md border border-line bg-sheet p-5 lg:col-span-2" aria-labelledby="sales-chart-title">
          <h2 id="sales-chart-title" className="text-base font-bold text-ink">Ingresos por día</h2>
          <p className="mt-0.5 text-sm text-ink-soft">Pedidos pagados en el periodo.</p>
          <div className="mt-5 h-72 w-full">
            {stats.chart_data && stats.chart_data.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={stats.chart_data} margin={{ top: 4, right: 4, left: 0, bottom: 0 }} barCategoryGap={2}>
                  <CartesianGrid stroke={colors.grid} vertical={false} />
                  <XAxis dataKey="label" axisLine={false} tickLine={false} tick={{ fill: colors.tick, fontSize: 12 }} dy={6} />
                  <YAxis
                    axisLine={false}
                    tickLine={false}
                    width={56}
                    tick={{ fill: colors.tick, fontSize: 12 }}
                    tickFormatter={(v: number) => formatPrice(v).replace('.00', '')}
                  />
                  <Tooltip content={<ChartTooltip />} cursor={{ fill: colors.cursor }} />
                  <Bar dataKey="sales" name="Ingresos" fill={colors.bar} radius={[4, 4, 0, 0]} maxBarSize={40} />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="flex h-full items-center justify-center text-sm text-ink-soft">No hay ventas pagadas en este periodo.</div>
            )}
          </div>
        </section>

        <section className="flex min-w-0 flex-col rounded-md border border-line bg-sheet p-5" aria-labelledby="top-products-title">
          <h2 id="top-products-title" className="text-base font-bold text-ink">Más vendidos</h2>
          {stats.top_products && stats.top_products.length > 0 ? (
            <ol className="mt-4 flex-1 divide-y divide-line">
              {stats.top_products.map((prod, index) => (
                <li key={`${prod.product__nombre}-${index}`} className="flex items-center gap-3 py-3">
                  <span className="tabular w-5 text-sm font-semibold text-ink-faint">{index + 1}</span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium text-ink">{prod.product__nombre}</p>
                    <p className="tabular text-xs text-ink-soft">
                      {prod.total_quantity} {prod.total_quantity === 1 ? 'unidad' : 'unidades'}
                    </p>
                  </div>
                  <span className="tabular text-sm font-semibold text-ink">{formatPrice(prod.total_revenue)}</span>
                </li>
              ))}
            </ol>
          ) : (
            <p className="flex-1 py-10 text-center text-sm text-ink-soft">Todavía no hay ventas en este periodo.</p>
          )}
          <Link
            to="/admin-panel/productos"
            className="mt-4 inline-flex items-center gap-1.5 self-start text-sm font-semibold text-brand-ink hover:underline"
          >
            Ver productos <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </Link>
        </section>
      </div>

      <section className="min-w-0 rounded-md border border-line bg-sheet p-5" aria-labelledby="category-sales-title">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <h2 id="category-sales-title" className="text-base font-bold text-ink">Ventas por categoría</h2>
            <p className="mt-0.5 text-sm text-ink-soft">Importe pagado en el periodo.</p>
          </div>
          {ordersByStatus.length > 0 && (
            <dl className="flex flex-wrap gap-x-6 gap-y-2">
              {ordersByStatus.map((s) => {
                const meta = STATUS_LABELS[s.status] ?? { label: s.status, tone: 'text-ink-soft' };
                return (
                  <div key={s.status} title={`Importe total: ${formatPrice(s.total)}`}>
                    <dt className="text-xs text-ink-soft">{meta.label}</dt>
                    <dd className={`tabular text-lg font-bold ${meta.tone}`}>{s.count}</dd>
                  </div>
                );
              })}
            </dl>
          )}
        </div>

        {categorySales.length > 0 ? (
          <ul className="mt-6 space-y-3">
            {categorySales.map((c) => (
              <li key={c.name} className="grid grid-cols-[minmax(0,10rem)_1fr_auto] items-center gap-3">
                <span className="truncate text-sm text-ink">{c.name}</span>
                <span className="h-2.5 overflow-hidden rounded-[4px] bg-sunken" aria-hidden="true">
                  <span
                    className="block h-full rounded-[4px] bg-brand transition-[width] duration-500 ease-out-expo"
                    style={{ width: `${Math.max(2, (c.total / maxCategory) * 100)}%` }}
                  />
                </span>
                <span className="tabular text-right text-sm font-semibold text-ink sm:w-24">{formatPrice(c.total)}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-6 text-sm text-ink-soft">Sin ventas por categoría en este periodo.</p>
        )}
      </section>
    </div>
  );
}
