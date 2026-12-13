import { useEffect } from 'react';
import { Link, useSearchParams, useNavigate } from 'react-router-dom';
import { CheckCircle, Package, Home, Copy } from 'lucide-react';
import { useCartStore } from '../store/useCartStore';
import { Helmet } from 'react-helmet-async';
import { toast } from 'react-toastify';
import { WhatsAppHelp } from '@/shared';

export default function SuccessPage() {
  const [searchParams] = useSearchParams();
  const paymentIntent = searchParams.get('payment_intent');

  const { clearCart } = useCartStore();
  const navigate = useNavigate();

  useEffect(() => {
    if (!paymentIntent) {
      toast.error("No se detectó un pago válido.");
      navigate('/');
      return;
    }

    clearCart(true);
  }, [paymentIntent, navigate, clearCart]);

  const copyToClipboard = () => {
    if (paymentIntent) {
      navigator.clipboard.writeText(paymentIntent);
      toast.success("ID copiado al portapapeles");
    }
  };

  if (!paymentIntent) return null;

  return (
    <div className="mx-auto w-full max-w-md px-4 py-16 sm:px-6">
      <Helmet>
        <title>Pago confirmado | VetShop</title>
      </Helmet>

      <CheckCircle className="h-10 w-10 text-ok" aria-hidden="true" />
      <h1 className="mt-4 font-display text-3xl font-extrabold tracking-tight text-ink sm:text-4xl">Pago confirmado</h1>
      <p className="mt-2 text-ink-soft">Gracias por tu compra. Estamos preparando tu pedido.</p>

      <div className="mt-8 rounded-md border border-line bg-sheet p-5">
        <p className="text-sm font-medium text-ink-soft">Referencia de pago</p>
        <div className="mt-1.5 flex items-center justify-between gap-3">
          <p className="tabular break-all font-mono text-sm text-ink">{paymentIntent}</p>
          <button
            type="button"
            onClick={copyToClipboard}
            aria-label="Copiar referencia de pago"
            title="Copiar"
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-sm text-ink-soft transition-colors duration-200 hover:bg-sunken hover:text-ink"
          >
            <Copy className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      </div>

      <div className="mt-6 space-y-3">
        <Link
          to="/profile"
          className="inline-flex h-12 w-full items-center justify-center gap-2 rounded-sm bg-brand px-4 text-sm font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover"
        >
          <Package className="h-5 w-5" aria-hidden="true" /> Ver mis pedidos
        </Link>
        <Link
          to="/"
          className="inline-flex h-10 w-full items-center justify-center gap-2 rounded-sm border border-line-strong px-4 text-sm font-semibold text-ink transition-colors duration-200 hover:bg-sunken"
        >
          <Home className="h-4 w-4" aria-hidden="true" /> Volver al inicio
        </Link>
      </div>

      <WhatsAppHelp
        className="mt-8 text-center"
        question="¿Algún problema con tu pedido?"
        message={`Hola, tengo un problema con mi pedido de VetShop (referencia de pago ${paymentIntent}).`}
      />
    </div>
  );
}
