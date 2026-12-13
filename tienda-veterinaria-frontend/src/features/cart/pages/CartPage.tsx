import { useState } from 'react';
import { useNavigate, Link } from 'react-router-dom';
import { Plus, Minus, Trash2, ArrowLeft, CreditCard, Package } from 'lucide-react';
import { Helmet } from 'react-helmet-async';
import { useCartStore } from '../store/useCartStore';
import { LoadingSpinner } from '@/shared';
import { ConfirmModal } from '@/shared';
import { formatPrice } from '@/utils/format';

const primaryButton =
  'inline-flex h-12 w-full items-center justify-center gap-2 rounded-sm bg-brand px-4 text-sm font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover disabled:cursor-not-allowed disabled:bg-sunken disabled:text-ink-faint';
const secondaryButton =
  'inline-flex h-10 w-full items-center justify-center gap-2 rounded-sm border border-line-strong px-4 text-sm font-semibold text-ink transition-colors duration-200 hover:bg-sunken';
const stepperButton =
  'flex h-9 w-9 items-center justify-center rounded-sm text-ink transition-colors duration-200 hover:bg-sunken';

export default function CartPage() {
  const navigate = useNavigate();
  const cartItems = useCartStore((state) => state.items);
  const cartTotalPrice = useCartStore((state) => state.totalPrice);
  const loadingCart = useCartStore((state) => state.isLoading);
  const updateItemQuantity = useCartStore((state) => state.updateQuantity);
  const removeItem = useCartStore((state) => state.removeItem);
  const clearCart = useCartStore((state) => state.clearCart);

  const [isDeleteModalOpen, setIsDeleteModalOpen] = useState(false);
  const [itemToDelete, setItemToDelete] = useState<number | null>(null);
  const [isClearModalOpen, setIsClearModalOpen] = useState(false);

  const sortedItems = [...cartItems].sort((a, b) => a.id - b.id);
  const units = cartItems.reduce((sum, item) => sum + item.quantity, 0);

  const handleUpdateQuantity = async (itemId: number, currentQuantity: number, change: number) => {
    const newQuantity = currentQuantity + change;
    if (newQuantity <= 0) {
      openDeleteModal(itemId);
    } else {
      await updateItemQuantity(itemId, newQuantity);
    }
  };

  const openDeleteModal = (itemId: number) => {
    setItemToDelete(itemId);
    setIsDeleteModalOpen(true);
  };

  const confirmRemoveItem = async () => {
    if (itemToDelete) {
      await removeItem(itemToDelete);
      setIsDeleteModalOpen(false);
      setItemToDelete(null);
    }
  };

  const confirmClearCart = async () => {
    await clearCart();
    setIsClearModalOpen(false);
  };

  const handleCheckout = () => {
    navigate('/checkout');
  };

  if (loadingCart && cartItems.length === 0) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center">
        <LoadingSpinner />
      </div>
    );
  }

  if (cartItems.length === 0) {
    return (
      <div className="mx-auto w-full max-w-md px-4 py-16 sm:px-6">
        <Helmet>
          <title>Mi Carrito | VetShop</title>
        </Helmet>
        <h1 className="font-display text-3xl font-extrabold tracking-tight text-ink">Tu carrito está vacío</h1>
        <p className="mt-2 text-ink-soft">Aún no has añadido productos. Explora el catálogo para empezar tu pedido.</p>
        <Link to="/products" className={`${primaryButton} mt-6`}>
          <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Ir a la tienda
        </Link>
      </div>
    );
  }

  return (
    <div className="mx-auto w-full max-w-7xl px-4 py-10 sm:px-6 lg:px-8">
      <Helmet>
        <title>Mi Carrito | VetShop</title>
      </Helmet>

      <div className="mb-8 flex flex-wrap items-baseline justify-between gap-2">
        <h1 className="font-display text-3xl font-extrabold tracking-tight text-ink sm:text-4xl">Tu carrito</h1>
        <p className="tabular text-ink-soft">
          {cartItems.length} {cartItems.length === 1 ? 'producto' : 'productos'}
          {units !== cartItems.length && ` · ${units} unidades`}
        </p>
      </div>

      <div className="grid grid-cols-1 items-start gap-8 lg:grid-cols-12">
        <ul className="divide-y divide-line rounded-md border border-line bg-sheet lg:col-span-8">
          {sortedItems.map((item) => (
            <li key={item.id} className="flex gap-4 p-4 sm:p-5">
              <div className="flex h-24 w-24 shrink-0 items-center justify-center overflow-hidden rounded-sm border border-line bg-sunken sm:h-28 sm:w-28">
                {item.product_main_image ? (
                  <img src={item.product_main_image} alt="" className="h-full w-full object-cover" />
                ) : (
                  <Package className="h-8 w-8 text-ink-faint" aria-hidden="true" />
                )}
              </div>

              <div className="flex min-w-0 flex-1 flex-col justify-between gap-3">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h2 className="line-clamp-2 font-display text-base font-bold leading-snug text-ink sm:text-lg">
                      {item.product_name}
                    </h2>
                    <p className="tabular mt-1 text-sm text-ink-soft">Precio unitario: {formatPrice(item.price)}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => openDeleteModal(item.id)}
                    aria-label={`Eliminar «${item.product_name}» del carrito`}
                    title="Eliminar producto"
                    className="flex h-9 w-9 shrink-0 items-center justify-center rounded-sm text-ink-soft transition-colors duration-200 hover:bg-danger-wash hover:text-danger"
                  >
                    <Trash2 className="h-4 w-4" aria-hidden="true" />
                  </button>
                </div>

                <div className="flex flex-wrap items-end justify-between gap-3">
                  <div className="flex items-center rounded-sm border border-line-strong">
                    <button
                      type="button"
                      onClick={() => handleUpdateQuantity(item.id, item.quantity, -1)}
                      aria-label="Reducir cantidad"
                      className={stepperButton}
                    >
                      <Minus className="h-4 w-4" aria-hidden="true" />
                    </button>
                    <span className="tabular w-9 text-center font-semibold text-ink" aria-label={`Cantidad: ${item.quantity}`}>
                      {item.quantity}
                    </span>
                    <button
                      type="button"
                      onClick={() => handleUpdateQuantity(item.id, item.quantity, 1)}
                      aria-label="Aumentar cantidad"
                      className={stepperButton}
                    >
                      <Plus className="h-4 w-4" aria-hidden="true" />
                    </button>
                  </div>

                  <p className="text-right">
                    <span className="block text-xs text-ink-faint">Subtotal</span>
                    <span className="tabular font-display text-xl font-extrabold text-ink">{formatPrice(item.subtotal)}</span>
                  </p>
                </div>
              </div>
            </li>
          ))}
        </ul>

        <aside aria-labelledby="summary-title" className="rounded-md border border-line bg-sheet p-6 lg:sticky lg:top-24 lg:col-span-4">
          <h2 id="summary-title" className="font-display text-xl font-extrabold tracking-tight text-ink">Resumen de compra</h2>

          <dl className="mt-5 space-y-3 text-sm">
            <div className="flex items-center justify-between">
              <dt className="text-ink-soft">Subtotal</dt>
              <dd className="tabular font-semibold text-ink">{formatPrice(cartTotalPrice)}</dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="text-ink-soft">Envío</dt>
              <dd className="font-semibold text-ok">Gratis</dd>
            </div>
          </dl>

          <div className="mt-5 flex items-end justify-between border-t border-line pt-5">
            <span className="font-semibold text-ink">Total a pagar</span>
            <span className="tabular font-display text-3xl font-extrabold text-ink">{formatPrice(cartTotalPrice)}</span>
          </div>

          <button type="button" onClick={handleCheckout} className={`${primaryButton} mt-6`}>
            <CreditCard className="h-5 w-5" aria-hidden="true" />
            Proceder al pago
          </button>

          <button type="button" onClick={() => setIsClearModalOpen(true)} className={`${secondaryButton} mt-3`}>
            <Trash2 className="h-4 w-4" aria-hidden="true" /> Vaciar carrito
          </button>

          <p className="mt-5 text-center text-xs text-ink-faint">Pagos seguros y encriptados.</p>
        </aside>
      </div>

      <ConfirmModal
        isOpen={isDeleteModalOpen}
        onClose={() => setIsDeleteModalOpen(false)}
        onConfirm={confirmRemoveItem}
        title="Quitar del carrito"
        message="¿Quitar este producto del carrito?"
        confirmLabel="Quitar"
      />

      <ConfirmModal
        isOpen={isClearModalOpen}
        onClose={() => setIsClearModalOpen(false)}
        onConfirm={confirmClearCart}
        title="Vaciar carrito"
        message="Se quitarán todos los productos del carrito."
        confirmLabel="Vaciar"
      />
    </div>
  );
}
