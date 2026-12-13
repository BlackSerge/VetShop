import { loadStripe, type Appearance } from "@stripe/stripe-js";
import { Elements } from "@stripe/react-stripe-js";
import { Link, useNavigate } from "react-router-dom";
import { Helmet } from 'react-helmet-async';
import { ArrowLeft, Lock, Package, WifiOff, RefreshCw } from 'lucide-react';
import { usePaymentIntent } from "../hooks/usePaymentIntent";
import CheckoutForm from "../components/CheckoutForm";
import SkeletonLoader from "../../products/components/ProductCardSkeleton";
import { useCartStore } from "../store/useCartStore";
import { useThemeStore } from "@/shared/store/useThemeStore";
import { formatPrice } from '@/utils/format';

const stripePromise = loadStripe(import.meta.env.VITE_STRIPE_PUBLIC_KEY);

const primaryButton =
  'inline-flex h-12 items-center justify-center gap-2 rounded-sm bg-brand px-4 text-sm font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover';

// Stripe no lee variables CSS: los colores son los de los tokens de src/index.css, fijos para cada tema.
const stripeAppearance = (isDark: boolean): Appearance => ({
  theme: isDark ? 'night' : 'stripe',
  variables: {
    colorPrimary: isDark ? '#7c4ddb' : '#5b21b6',
    colorBackground: isDark ? '#1d1824' : '#ffffff',
    colorText: isDark ? '#eee9f5' : '#1b1525',
    colorTextSecondary: isDark ? '#a79eb6' : '#5d5470',
    colorTextPlaceholder: isDark ? '#7d748c' : '#8a8199',
    colorDanger: isDark ? '#f97066' : '#b42318',
    fontFamily: 'ui-sans-serif, system-ui, "Segoe UI", Roboto, "Noto Sans", sans-serif',
    borderRadius: '6px',
    spacingUnit: '4px',
  },
  rules: {
    '.Input': {
      border: isDark ? '1px solid #4a4357' : '1px solid #c9c4d1',
      backgroundColor: isDark ? '#1d1824' : '#ffffff',
      color: isDark ? '#eee9f5' : '#1b1525',
      paddingTop: '12px',
      paddingBottom: '12px',
    },
    '.Label': {
      color: isDark ? '#eee9f5' : '#1b1525',
      fontWeight: '500',
      fontSize: '14px',
      marginBottom: '6px',
    },
  },
});

export default function CheckoutPage() {
  const cartItems = useCartStore((state) => state.items || []);
  const storeTotal = useCartStore((state) => state.totalPrice);
  const cartId = useCartStore((state) => state.cartId);
  const theme = useThemeStore((state) => state.theme);
  const navigate = useNavigate();

  const cartTotal = storeTotal || cartItems.reduce((acc, item) => acc + (Number(item.price) * (item.quantity || 1)), 0);

  const { clientSecret, error, fetchPaymentIntent } = usePaymentIntent(cartId, cartItems.length);

  const options = { clientSecret, appearance: stripeAppearance(theme === 'dark') };

  if (cartItems.length === 0) {
    return (
      <div className="mx-auto w-full max-w-md px-4 py-16 sm:px-6">
        <Helmet>
          <title>Finalizar compra | VetShop</title>
        </Helmet>
        <h1 className="font-display text-3xl font-extrabold tracking-tight text-ink">Carrito vacío</h1>
        <p className="mt-2 text-ink-soft">No hay productos que pagar. Añade alguno desde la tienda.</p>
        <Link to="/products" className={`${primaryButton} mt-6 w-full`}>
          <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Volver a la tienda
        </Link>
      </div>
    );
  }

  return (
    <div className="mx-auto w-full max-w-7xl px-4 py-10 sm:px-6 lg:px-8">
      <Helmet>
        <title>Finalizar compra | VetShop</title>
      </Helmet>

      <button
        type="button"
        onClick={() => navigate(-1)}
        className="mb-6 inline-flex items-center gap-2 rounded-sm text-sm font-medium text-ink-soft transition-colors duration-200 hover:text-ink"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Volver
      </button>

      <div className="mb-8">
        <h1 className="font-display text-3xl font-extrabold tracking-tight text-ink sm:text-4xl">Pago seguro</h1>
        <p className="mt-2 text-ink-soft">Revisa tu pedido y completa el pago.</p>
      </div>

      <div className="grid grid-cols-1 items-start gap-8 lg:grid-cols-12">
        <aside aria-labelledby="order-title" className="order-2 rounded-md border border-line bg-sheet lg:order-1 lg:col-span-5">
          <h2 id="order-title" className="flex items-center gap-2 border-b border-line p-5 font-display text-lg font-bold text-ink">
            <Package className="h-5 w-5" aria-hidden="true" /> Resumen del pedido
          </h2>

          <ul className="max-h-[480px] divide-y divide-line overflow-y-auto px-5">
            {cartItems.map((item) => (
              <li key={item.id} className="flex items-center gap-4 py-4">
                <div className="flex h-16 w-16 shrink-0 items-center justify-center overflow-hidden rounded-sm border border-line bg-sunken">
                  {item.product_main_image ? (
                    <img src={item.product_main_image} alt="" className="h-full w-full object-cover" />
                  ) : (
                    <Package className="h-6 w-6 text-ink-faint" aria-hidden="true" />
                  )}
                </div>
                <div className="min-w-0 flex-1">
                  <h3 className="line-clamp-2 text-sm font-semibold leading-snug text-ink">{item.product_name}</h3>
                  <p className="tabular mt-0.5 text-sm text-ink-soft">Cant: {item.quantity}</p>
                </div>
                <p className="tabular text-sm font-semibold text-ink">
                  {formatPrice(Number(item.price) * (item.quantity || 1))}
                </p>
              </li>
            ))}
          </ul>

          <div className="border-t border-line p-5">
            <dl className="space-y-3 text-sm">
              <div className="flex items-center justify-between">
                <dt className="text-ink-soft">Subtotal</dt>
                <dd className="tabular font-semibold text-ink">{formatPrice(cartTotal)}</dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-ink-soft">Envío</dt>
                <dd className="font-semibold text-ok">Gratis</dd>
              </div>
            </dl>
            <div className="mt-4 flex items-end justify-between border-t border-line pt-4">
              <span className="font-semibold text-ink">Total</span>
              <span className="tabular font-display text-3xl font-extrabold text-ink">{formatPrice(cartTotal)}</span>
            </div>
          </div>
        </aside>

        <section aria-labelledby="payment-title" className="order-1 rounded-md border border-line bg-sheet p-5 sm:p-8 lg:order-2 lg:col-span-7">
          <h2 id="payment-title" className="font-display text-xl font-bold text-ink">Método de pago</h2>
          <p className="mb-6 mt-1 text-sm text-ink-soft">Tarjetas de crédito o débito</p>

          {clientSecret ? (
            <Elements options={options} stripe={stripePromise}>
              <CheckoutForm />
            </Elements>
          ) : error ? (
            <div role="alert" className="flex flex-col items-start py-6">
              <WifiOff className="h-8 w-8 text-danger" aria-hidden="true" />
              <h3 className="mt-3 font-display text-lg font-bold text-ink">Error de conexión</h3>
              <p className="mt-1 max-w-sm text-sm text-ink-soft">{error}</p>
              <button type="button" onClick={fetchPaymentIntent} className={`${primaryButton} mt-5 px-5`}>
                <RefreshCw className="h-4 w-4" aria-hidden="true" /> Reintentar
              </button>
            </div>
          ) : (
            <div className="flex flex-col gap-6 py-2" aria-hidden="true">
              <SkeletonLoader type="text" className="h-12 w-full" />
              <SkeletonLoader type="text" className="h-24 w-full" />
              <div className="grid grid-cols-2 gap-4">
                <SkeletonLoader type="text" className="h-12 w-full" />
                <SkeletonLoader type="text" className="h-12 w-full" />
              </div>
              <SkeletonLoader type="text" className="mt-4 h-12 w-full" />
            </div>
          )}

          <p className="mt-8 flex items-center justify-center gap-2 border-t border-line pt-6 text-xs text-ink-faint">
            <Lock className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Procesado por <strong className="font-semibold">Stripe</strong>. No almacenamos tus datos de tarjeta.</span>
          </p>
        </section>
      </div>
    </div>
  );
}
