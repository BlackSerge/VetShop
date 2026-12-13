import { useState, useEffect, type ChangeEvent, type FormEvent } from 'react';
import { isAxiosError } from 'axios';
import { Link, useNavigate } from 'react-router-dom';
import { toast } from 'react-toastify';
import { ChevronDown } from 'lucide-react';
import authService from '../services/authService';
import { LoadingSpinner } from '@/shared';
import { ConfirmModal, WhatsAppHelp } from '@/shared';
import { useAuthStore } from '../store/useAuthStore';
import { Helmet } from 'react-helmet-async';
import { formatPrice } from '@/utils/format';
import type { Order } from '../types';

const isWrongCurrentPassword = (err: unknown) =>
  isAxiosError<{ current_password?: unknown }>(err) && Boolean(err.response?.data?.current_password);

const ORDER_STATUS_LABELS: Record<string, string> = {
  PAID: 'Pagado',
  PENDING: 'Pendiente',
  CANCELLED: 'Cancelado',
  SHIPPED: 'Enviado',
};

const orderStatusLabel = (status?: string) => (status ? ORDER_STATUS_LABELS[status] ?? status : '');

const orderStatusClass = (status?: string) => {
  if (status === 'PAID' || status === 'SHIPPED') return 'bg-ok-wash text-ok';
  if (status === 'CANCELLED') return 'bg-danger-wash text-danger';
  return 'bg-warn-wash text-warn';
};

const inputClass =
  'h-11 w-full rounded-sm border border-line-strong bg-sheet px-3 text-base text-ink placeholder:text-ink-faint focus:border-brand focus:outline-none';
const labelClass = 'mb-1.5 block text-sm font-medium text-ink';

export default function ProfilePage() {
  const { user, updateProfileLocal, logout } = useAuthStore();
  const navigate = useNavigate();

  const [activeTab, setActiveTab] = useState('profile');
  const [orders, setOrders] = useState<Order[]>([]);
  const [loadingOrders, setLoadingOrders] = useState(false);
  const [expandedOrderId, setExpandedOrderId] = useState<number | null>(null);

  const [profileData, setProfileData] = useState({
    first_name: '',
    last_name: '',
    email: '',
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [isDeleteModalOpen, setIsDeleteModalOpen] = useState(false);
  const [currentPassword, setCurrentPassword] = useState('');
  const [deletePassword, setDeletePassword] = useState('');

  useEffect(() => {
    if (user) {
      setProfileData({
        first_name: user.first_name || '',
        last_name: user.last_name || '',
        email: user.email || '',
      });
      setLoading(false);
    } else {
      const fetchProfile = async () => {
        try {
          const data = await authService.getProfile();
          updateProfileLocal(data);
          setProfileData({
            first_name: data.first_name || '',
            last_name: data.last_name || '',
            email: data.email || '',
          });
        } catch {
          toast.error("No se pudo cargar el perfil.");
        } finally {
          setLoading(false);
        }
      };
      fetchProfile();
    }
  }, [user, updateProfileLocal]);

  useEffect(() => {
    if (activeTab === 'orders' && orders.length === 0) {
        setLoadingOrders(true);
        authService.getMyOrders()
            .then(setOrders)
            .catch(() => toast.error("Error al cargar pedidos"))
            .finally(() => setLoadingOrders(false));
    }
  }, [activeTab, orders.length]);

  const handleChange = (e: ChangeEvent<HTMLInputElement>) => {
    setProfileData({ ...profileData, [e.target.name]: e.target.value });
  };

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setSaving(true);
    try {
      const emailChanged = profileData.email !== (user?.email || '');
      const updatedUser = await authService.updateProfile(
        emailChanged ? { ...profileData, current_password: currentPassword } : profileData
      );
      updateProfileLocal(updatedUser);
      setCurrentPassword('');
      toast.success('¡Perfil actualizado correctamente!');
    } catch (err) {
      toast.error(isWrongCurrentPassword(err) ? "Contraseña actual incorrecta." : "Error al actualizar.");
    } finally {
      setSaving(false);
    }
  };

  const toggleOrder = (id: number) => {
      setExpandedOrderId(expandedOrderId === id ? null : id);
  };

  const handleDeleteAccount = async () => {
      try {
          await authService.deleteAccount(deletePassword);
          toast.success("Tu cuenta ha sido eliminada.");
          logout();
          navigate('/');
      } catch (err) {
          toast.error(isWrongCurrentPassword(err) ? "Contraseña actual incorrecta." : "Error al eliminar cuenta.");
          setDeletePassword('');
      }
  };

  if (loading) return <div className="flex min-h-[60vh] items-center justify-center"><LoadingSpinner /></div>;
  if (!user) return null;

  const fullName = [user.first_name, user.last_name].filter(Boolean).join(' ');
  const roleLabel = user.is_superuser ? 'Superusuario' : user.is_staff ? 'Staff' : user.is_vip ? 'Cliente VIP' : 'Cliente';
  const tabClass = (selected: boolean) =>
    `-mb-px border-b-2 px-4 py-2.5 text-sm font-semibold transition-colors duration-200 ${
      selected ? 'border-brand text-brand-ink' : 'border-transparent text-ink-soft hover:text-ink'
    }`;

  return (
    <div className="mx-auto w-full max-w-3xl px-4 py-10 sm:px-6">
      <Helmet>
        <title>Mi Perfil | VetShop</title>
      </Helmet>

      <header className="flex items-center gap-4">
        <div
          aria-hidden="true"
          className="flex h-14 w-14 shrink-0 items-center justify-center rounded-full bg-brand-wash text-xl font-extrabold uppercase text-brand-ink"
        >
          {user.username?.charAt(0) || 'U'}
        </div>
        <div className="min-w-0">
          <h1 className="truncate font-display text-3xl font-extrabold tracking-tight text-ink sm:text-4xl">
            {fullName || user.username}
          </h1>
          <p className="mt-1 truncate text-ink-soft">
            {user.email} <span aria-hidden="true">·</span> {roleLabel}
          </p>
        </div>
      </header>

      <div role="tablist" aria-label="Secciones del perfil" className="mt-8 flex border-b border-line">
        <button
          type="button"
          role="tab"
          id="tab-profile"
          aria-selected={activeTab === 'profile'}
          aria-controls="panel-profile"
          onClick={() => setActiveTab('profile')}
          className={tabClass(activeTab === 'profile')}
        >
          Mis datos
        </button>
        <button
          type="button"
          role="tab"
          id="tab-orders"
          aria-selected={activeTab === 'orders'}
          aria-controls="panel-orders"
          onClick={() => setActiveTab('orders')}
          className={tabClass(activeTab === 'orders')}
        >
          Mis pedidos
        </button>
      </div>

      {activeTab === 'profile' && (
        <div role="tabpanel" id="panel-profile" aria-labelledby="tab-profile" className="pt-8">
          <form onSubmit={handleSubmit} className="max-w-xl space-y-5">
            <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
              <div>
                <label htmlFor="first_name" className={labelClass}>Nombre</label>
                <input
                  id="first_name"
                  type="text"
                  name="first_name"
                  autoComplete="given-name"
                  value={profileData.first_name}
                  onChange={handleChange}
                  className={inputClass}
                />
              </div>
              <div>
                <label htmlFor="last_name" className={labelClass}>Apellido</label>
                <input
                  id="last_name"
                  type="text"
                  name="last_name"
                  autoComplete="family-name"
                  value={profileData.last_name}
                  onChange={handleChange}
                  className={inputClass}
                />
              </div>
            </div>

            <div>
              <label htmlFor="email" className={labelClass}>Correo electrónico</label>
              <input
                id="email"
                type="email"
                name="email"
                autoComplete="email"
                value={profileData.email}
                onChange={handleChange}
                className={inputClass}
                placeholder="tucorreo@ejemplo.com"
              />
            </div>

            {profileData.email !== (user.email || '') && (
              <div>
                <label htmlFor="current_password" className={labelClass}>
                  Contraseña actual (necesaria para cambiar el email)
                </label>
                <input
                  id="current_password"
                  type="password"
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  required
                  autoComplete="current-password"
                  className={inputClass}
                />
              </div>
            )}

            <div className="flex flex-col gap-3 pt-2 sm:flex-row">
              <button
                type="submit"
                disabled={saving}
                className="inline-flex h-11 items-center justify-center gap-2 rounded-sm bg-brand px-5 text-sm font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover disabled:cursor-not-allowed disabled:bg-sunken disabled:text-ink-faint"
              >
                {saving ? 'Guardando…' : 'Guardar cambios'}
              </button>
              <Link
                to="/change-password"
                className="inline-flex h-11 items-center justify-center rounded-sm border border-line-strong px-5 text-sm font-semibold text-ink transition-colors duration-200 hover:bg-sunken"
              >
                Cambiar contraseña
              </Link>
            </div>
          </form>

          <section aria-labelledby="danger-title" className="mt-12 border-t border-line pt-8">
            <h2 id="danger-title" className="text-lg font-bold text-ink">Eliminar cuenta</h2>
            <p className="mt-1 max-w-xl text-sm text-ink-soft">
              Se borran tus datos personales, tu carrito y tus reseñas, y no podrás volver a entrar. Los pedidos ya pagados
              se conservan sin tu nombre de usuario, como registro de la venta.
            </p>
            <button
              type="button"
              onClick={() => setIsDeleteModalOpen(true)}
              className="mt-4 inline-flex h-10 items-center justify-center rounded-sm bg-danger px-4 text-sm font-semibold text-white transition-opacity duration-200 hover:opacity-90"
            >
              Eliminar cuenta
            </button>
          </section>
        </div>
      )}

      {activeTab === 'orders' && (
        <div role="tabpanel" id="panel-orders" aria-labelledby="tab-orders" className="pt-8">
          {loadingOrders ? (
            <LoadingSpinner />
          ) : orders.length === 0 ? (
            <div className="py-10">
              <p className="text-lg font-bold text-ink">Aún no tienes pedidos</p>
              <p className="mt-1 text-ink-soft">Cuando hagas una compra, aparecerá aquí.</p>
              <Link
                to="/products"
                className="mt-5 inline-flex h-10 items-center justify-center rounded-sm bg-brand px-4 text-sm font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover"
              >
                Ir a la tienda
              </Link>
            </div>
          ) : (
            <ul className="divide-y divide-line rounded-md border border-line bg-sheet">
              {orders.map((order, index) => {
                const orderNumber = orders.length - index;
                const isExpanded = expandedOrderId === order.id;
                const panelId = `order-detail-${order.id}`;

                return (
                  <li key={order.id}>
                    <button
                      type="button"
                      onClick={() => toggleOrder(order.id)}
                      aria-expanded={isExpanded}
                      aria-controls={panelId}
                      className="flex w-full flex-wrap items-center gap-x-6 gap-y-2 px-4 py-4 text-left transition-colors duration-200 hover:bg-sunken sm:px-5"
                    >
                      <span className="tabular w-20 font-bold text-ink">
                        Nº {String(orderNumber).padStart(3, '0')}
                      </span>
                      <span className="tabular text-sm text-ink-soft">
                        {new Date(order.created_at).toLocaleDateString()}
                      </span>
                      <span className={`rounded-sm px-2 py-0.5 text-xs font-semibold ${orderStatusClass(order.status)}`}>
                        {orderStatusLabel(order.status)}
                      </span>
                      <span className="tabular ml-auto font-bold text-ink">{formatPrice(order.total)}</span>
                      <ChevronDown
                        aria-hidden="true"
                        className={`h-4 w-4 text-ink-faint transition-transform duration-200 ${isExpanded ? 'rotate-180' : ''}`}
                      />
                    </button>

                    {isExpanded && (
                      <div id={panelId} className="border-t border-line bg-paper px-4 py-4 sm:px-5">
                        <h3 className="text-sm font-semibold text-ink">
                          Detalle del pedido
                          <span className="tabular ml-2 font-normal text-ink-soft">
                            {order.items?.length || 0} artículos
                          </span>
                        </h3>
                        <ul className="mt-3 space-y-2">
                          {order.items && order.items.map((item) => (
                            <li key={item.id} className="flex items-baseline justify-between gap-4 text-sm">
                              <span className="text-ink">
                                <span className="tabular mr-2 text-ink-soft">{item.quantity}×</span>
                                {item.product_name}
                              </span>
                              <span className="tabular shrink-0 text-ink">{formatPrice(item.price)}</span>
                            </li>
                          ))}
                        </ul>
                        <div className="mt-4 flex items-baseline justify-between border-t border-line pt-3">
                          <span className="text-sm text-ink-soft">Total pagado</span>
                          <span className="tabular font-bold text-ink">{formatPrice(order.total)}</span>
                        </div>
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
          {orders.length > 0 && (
            <WhatsAppHelp
              className="mt-4"
              question="¿Algún problema con un pedido?"
              message="Hola, tengo un problema con un pedido de VetShop."
            />
          )}
        </div>
      )}

      <ConfirmModal
        isOpen={isDeleteModalOpen}
        onClose={() => { setIsDeleteModalOpen(false); setDeletePassword(''); }}
        onConfirm={handleDeleteAccount}
        title="Eliminar cuenta"
        message="No se puede deshacer: no podrás volver a iniciar sesión con esta cuenta. Escribe tu contraseña para confirmarlo."
        confirmLabel="Eliminar cuenta"
        tone="danger"
      >
        <label htmlFor="delete_password" className="sr-only">Tu contraseña actual</label>
        <input
          id="delete_password"
          type="password"
          value={deletePassword}
          onChange={(e) => setDeletePassword(e.target.value)}
          placeholder="Tu contraseña actual"
          autoComplete="current-password"
          className={`${inputClass} mt-4`}
        />
      </ConfirmModal>
    </div>
  );
}
