import { useState, useEffect, useCallback } from 'react';
import { useParams, Link, useNavigate } from 'react-router-dom';
import { toast } from 'react-toastify';
import { ArrowLeft, Pencil } from 'lucide-react';
import adminService from '../services/adminService';
import AdminPageHeader from '../components/AdminPageHeader';
import { LoadingSpinner } from '@/shared';
import { formatPrice } from '@/utils/format';
import type { AdminUserDetail, Order } from '../types';
import AdminUserEditForm from '../components/AdminUserEditForm';
import { accountPermissions } from '../permissions';
import { useAuthStore } from '@/features/auth';

const ORDER_STATUS_LABEL: Record<string, string> = {
  PAID: 'Pagado',
  PENDING: 'Pendiente',
  CANCELLED: 'Cancelado',
  SHIPPED: 'Enviado',
};

const ORDER_STATUS_TONE: Record<string, string> = {
  PAID: 'text-ok',
  SHIPPED: 'text-ok',
  PENDING: 'text-warn',
  CANCELLED: 'text-danger',
};

const labelClass = 'text-xs font-medium text-ink-soft';

export default function AdminUserDetailPage(): React.JSX.Element {
  const { id } = useParams<{ id?: string }>();
  const navigate = useNavigate();
  const me = useAuthStore((state) => state.user);
  const [editing, setEditing] = useState(false);

  const [user, setUser] = useState<AdminUserDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [activeTab, setActiveTab] = useState<'activity' | 'orders'>('activity');
  const [orders, setOrders] = useState<Order[]>([]);
  const [loadingOrders, setLoadingOrders] = useState(false);

  const fetchUser = useCallback(async (): Promise<void> => {
    try {
      const data = await adminService.getUser(id);
      setUser(data);
    } catch (err) {
      console.error(err);
      toast.error("Error al cargar usuario.");
      navigate('/admin-panel/usuarios');
    } finally {
      setLoading(false);
    }
  }, [id, navigate]);

  useEffect(() => {
    fetchUser();
  }, [fetchUser]);

  const fetchOrders = useCallback(async (): Promise<void> => {
    if (activeTab === 'orders' && orders.length === 0) {
      setLoadingOrders(true);
      try {
        const data = await adminService.getUserOrders(id);
        const ordersData = data.results || [];
        setOrders(ordersData);
      } catch (err) {
        console.error("Error fetching orders:", err);
      } finally {
        setLoadingOrders(false);
      }
    }
  }, [activeTab, id, orders.length]);

  useEffect(() => {
    fetchOrders();
  }, [fetchOrders]);

  if (loading) return <div className="flex min-h-[50vh] items-center justify-center"><LoadingSpinner /></div>;
  if (!user) return <div className="p-6 text-center text-danger">Error al cargar usuario</div>;

  const can = accountPermissions(me, user);

  const tabClass = (tab: 'activity' | 'orders') =>
    `-mb-px border-b-2 px-4 pb-2.5 text-sm font-semibold transition-colors duration-200 ${
      activeTab === tab ? 'border-brand text-brand-ink' : 'border-transparent text-ink-soft hover:text-ink'
    }`;

  return (
    <div className="w-full">
      <AdminPageHeader
        back={
          <Link to="/admin-panel/usuarios" className="inline-flex items-center gap-1.5 text-sm font-medium text-ink-soft hover:text-ink">
            <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Volver a usuarios
          </Link>
        }
        title={user.username}
        description={`ID: ${user.id} • ${user.email}`}
        actions={user.is_vip ? <span className="text-sm font-semibold text-warn">VIP</span> : undefined}
      />

      <div className="grid gap-6 lg:grid-cols-3">
        <section className="rounded-md border border-line bg-sheet lg:col-span-1" aria-labelledby="user-profile-title">
          <div className="p-6">
            <div className="mb-5 flex items-center justify-between gap-3">
              <h2 id="user-profile-title" className="text-base font-bold text-ink">Perfil</h2>
              {can.canEdit && !editing && (
                <button
                  type="button"
                  onClick={() => setEditing(true)}
                  className="inline-flex h-8 items-center gap-1.5 rounded-sm border border-line-strong px-3 text-sm font-semibold text-ink hover:bg-sunken"
                >
                  <Pencil className="h-3.5 w-3.5" aria-hidden="true" /> Editar
                </button>
              )}
            </div>
            {!can.canEdit && <p className="mb-5 rounded-sm bg-sunken p-3 text-sm text-ink-soft">{can.reason}</p>}
            {editing ? (
              <AdminUserEditForm
                user={user}
                can={can}
                onCancel={() => setEditing(false)}
                onSaved={() => {
                  setEditing(false);
                  fetchUser();
                }}
              />
            ) : (
            <dl className="grid gap-5">
              <div>
                <dt className={labelClass}>Nombre completo</dt>
                <dd className="mt-1 font-medium text-ink">{[user.first_name, user.last_name].filter(Boolean).join(' ') || '—'}</dd>
              </div>
              <div>
                <dt className={labelClass}>Rol</dt>
                <dd className="mt-1 text-ink">{user.is_superuser ? "Superusuario" : user.is_staff ? "Staff" : "Cliente"}</dd>
              </div>
              <div>
                <dt className={labelClass}>Estado</dt>
                <dd className={`mt-1 inline-flex items-center gap-1.5 text-xs font-semibold ${user.is_active ? 'text-ok' : 'text-danger'}`}>
                  <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true" />
                  {user.is_active ? "Activo" : "Bloqueado"}
                </dd>
              </div>
              <div>
                <dt className={labelClass}>Registrado</dt>
                <dd className="tabular mt-1 text-ink">{new Date(user.date_joined).toLocaleDateString()}</dd>
              </div>
              <div>
                <dt className={labelClass}>Última conexión</dt>
                <dd className="tabular mt-1 text-ink">{user.last_login ? new Date(user.last_login).toLocaleDateString() : 'Nunca'}</dd>
              </div>
            </dl>
            )}
          </div>
          <div className="border-t border-line p-6">
            <h2 className="mb-5 text-base font-bold text-ink">Compras</h2>
            <dl className="grid grid-cols-2 gap-5">
              <div>
                <dt className={labelClass}>Total de pedidos</dt>
                <dd className="tabular mt-1 text-2xl font-extrabold text-ink">{user.total_orders || 0}</dd>
              </div>
              <div>
                <dt className={labelClass}>Gasto total</dt>
                <dd className="tabular mt-1 text-2xl font-extrabold text-ink">{formatPrice(user.total_spent || '0.00')}</dd>
              </div>
            </dl>
          </div>
        </section>

        <div className="lg:col-span-2">
          <div role="tablist" aria-label="Actividad del usuario" className="mb-4 flex border-b border-line">
            <button
              type="button"
              role="tab"
              id="tab-activity"
              aria-selected={activeTab === 'activity'}
              aria-controls="panel-activity"
              onClick={() => setActiveTab('activity')}
              className={tabClass('activity')}
            >
              Historial de actividad
            </button>
            <button
              type="button"
              role="tab"
              id="tab-orders"
              aria-selected={activeTab === 'orders'}
              aria-controls="panel-orders"
              onClick={() => setActiveTab('orders')}
              className={tabClass('orders')}
            >
              Pedidos
            </button>
          </div>

          {activeTab === 'activity' && (
            <div id="panel-activity" role="tabpanel" aria-labelledby="tab-activity" className="overflow-hidden rounded-md border border-line bg-sheet">
              <div className="overflow-x-auto">
                <table className="min-w-full text-left text-sm">
                  <thead className="border-b border-line bg-sunken/60">
                    <tr>
                      <th scope="col" className="px-4 py-3 text-xs font-semibold text-ink-soft first:pl-6">Acción</th>
                      <th scope="col" className="px-4 py-3 text-xs font-semibold text-ink-soft">Detalle</th>
                      <th scope="col" className="px-4 py-3 text-xs font-semibold text-ink-soft">IP</th>
                      <th scope="col" className="px-4 py-3 text-xs font-semibold text-ink-soft last:pr-6">Fecha</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {user.activity_logs && user.activity_logs.length > 0 ? (
                      user.activity_logs.map((log) => (
                        <tr key={log.id} className="transition-colors duration-150 hover:bg-sunken/60">
                          <td className="px-4 py-3 font-medium text-ink first:pl-6">{log.action}</td>
                          <td className="px-4 py-3 text-ink-soft">{log.details || '—'}</td>
                          <td className="tabular whitespace-nowrap px-4 py-3 text-xs text-ink-faint">{log.ip_address || 'Unknown'}</td>
                          <td className="tabular whitespace-nowrap px-4 py-3 text-xs text-ink-soft last:pr-6">
                            {new Date(log.timestamp).toLocaleString()}
                          </td>
                        </tr>
                      ))
                    ) : (
                      <tr>
                        <td colSpan={4} className="px-6 py-12 text-center text-ink-soft">No hay actividad registrada.</td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {activeTab === 'orders' && (
            <div id="panel-orders" role="tabpanel" aria-labelledby="tab-orders">
              {loadingOrders ? (
                <div className="flex justify-center py-8"><LoadingSpinner /></div>
              ) : orders.length === 0 ? (
                <div className="rounded-md border border-dashed border-line-strong px-6 py-14 text-center">
                  <p className="text-ink-soft">Este usuario no ha realizado pedidos.</p>
                </div>
              ) : (
                <ul className="divide-y divide-line overflow-hidden rounded-md border border-line bg-sheet">
                  {orders.map(order => (
                    <li key={order.id} className="p-6">
                      <div className="flex items-start justify-between gap-4">
                        <div>
                          <p className="tabular font-semibold text-ink">Pedido #{order.id}</p>
                          <p className="tabular mt-1 text-xs text-ink-soft">{new Date(order.created_at).toLocaleString()}</p>
                        </div>
                        <div className="text-right">
                          <span className={`inline-flex items-center gap-1.5 text-xs font-semibold ${ORDER_STATUS_TONE[order.status ?? ''] ?? 'text-ink-faint'}`}>
                            <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true" />
                            {ORDER_STATUS_LABEL[order.status ?? ''] ?? order.status}
                          </span>
                          <p className="tabular mt-1 text-lg font-bold text-ink">{formatPrice(order.total)}</p>
                        </div>
                      </div>

                      <div className="mt-4 border-t border-line pt-4 text-sm">
                        <p className={`${labelClass} mb-2`}>Productos</p>
                        <ul className="space-y-1">
                          {order.items && order.items.map(item => (
                            <li key={item.id} className="flex justify-between gap-4 text-ink">
                              <span><span className="tabular">{item.quantity}</span>× {item.product_name}</span>
                              <span className="tabular text-ink-soft">{formatPrice(item.price)}</span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
