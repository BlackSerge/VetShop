import { useState, type FormEvent } from "react";
import {
  PaymentElement,
  LinkAuthenticationElement,
  AddressElement,
  useStripe,
  useElements
} from "@stripe/react-stripe-js";
import { Lock, AlertCircle } from "lucide-react";
import { useNavigate } from "react-router-dom"; 
import SkeletonLoader from "../../products/components/ProductCardSkeleton";
import { toast } from "react-toastify";
import { WhatsAppHelp } from '@/shared';
import { useAuthStore } from '@/features/auth';

export default function CheckoutForm() {
  const stripe = useStripe();
  const elements = useElements();
  const navigate = useNavigate(); 
  const accountEmail = useAuthStore((state) => state.user?.email);
  const [message, setMessage] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [readyStates, setReadyStates] = useState({
    payment: false,
    address: false,
    auth: false
  });
  type ElementName = keyof typeof readyStates;

  const isFullyReady = readyStates.payment && readyStates.address && readyStates.auth;

  const handleElementReady = (elementName: ElementName) => {
    setReadyStates(prev => ({ ...prev, [elementName]: true }));
  };

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();

    if (!stripe || !elements) return;

    setIsLoading(true);
    setMessage(null);

    try {
        const { error, paymentIntent } = await stripe.confirmPayment({
          elements,
          confirmParams: {
            return_url: `${window.location.origin}/success`, 
          },
          redirect: "if_required",
        });

        if (error) {
          if (error.type === "card_error" || error.type === "validation_error") {
            setMessage(error.message ?? null);
            toast.error(error.message);
          } else {
            setMessage("Ocurrió un error inesperado en el pago.");
            toast.error("Error inesperado.");
          }
        } else if (paymentIntent && paymentIntent.status === "succeeded") {
          navigate(`/success?payment_intent=${paymentIntent.id}&redirect_status=succeeded`);
        }
    } catch (err) {
        console.error(err);
        setMessage("Error de conexión con la pasarela de pago.");
        toast.error("Error de conexión.");
    }

    setIsLoading(false);
  };

  return (
    <form id="payment-form" onSubmit={handleSubmit} className="relative min-h-[400px] w-full">

      {!isFullyReady && (
        <div className="absolute inset-0 z-20 space-y-6" aria-hidden="true">
            <SkeletonLoader type="text" className="h-12 w-full" />
            <SkeletonLoader type="text" className="h-24 w-full" />
            <div className="space-y-3 pt-2">
                <SkeletonLoader type="text" className="h-12 w-full" />
                <div className="grid grid-cols-2 gap-4">
                    <SkeletonLoader type="text" className="h-12 w-full" />
                    <SkeletonLoader type="text" className="h-12 w-full" />
                </div>
            </div>
            <SkeletonLoader type="text" className="mt-8 h-12 w-full" />
        </div>
      )}

      <div className={`transition-opacity duration-300 ${isFullyReady ? 'relative z-10 opacity-100' : 'pointer-events-none absolute left-0 top-0 w-full opacity-0'}`}>

        <div className="space-y-6">
            <div className="space-y-2">
                <LinkAuthenticationElement
                    id="link-authentication-element"
                    onReady={() => handleElementReady('auth')}
                    options={accountEmail ? { defaultValues: { email: accountEmail } } : {}}
                />
            </div>

            <div className="space-y-2">
                <AddressElement
                    options={{ mode: 'shipping' }}
                    onReady={() => handleElementReady('address')}
                />
            </div>

            <div className="space-y-2 pt-2">
                <PaymentElement
                    id="payment-element"
                    options={{ layout: "tabs" }}
                    onReady={() => handleElementReady('payment')}
                />
            </div>
        </div>

        {message && (
            <div
                role="alert"
                className="mt-6 flex items-start gap-3 rounded-sm border border-danger bg-danger-wash p-4 text-sm font-medium text-danger"
            >
                <AlertCircle className="h-5 w-5 shrink-0" aria-hidden="true" />
                <div className="space-y-2">
                    <span className="block">{message}</span>
                    <WhatsAppHelp
                        question="¿No consigues completar el pago?"
                        message={`Hola, tengo un problema al pagar en VetShop: ${message}`}
                    />
                </div>
            </div>
        )}

        <button
            disabled={isLoading || !stripe || !elements || !isFullyReady}
            id="submit"
            className="mt-6 inline-flex h-12 w-full items-center justify-center gap-2 rounded-sm bg-brand px-4 text-sm font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover disabled:cursor-not-allowed disabled:bg-sunken disabled:text-ink-faint"
        >
            <span id="button-text">
            {isLoading ? (
                <span className="flex items-center gap-2">
                    <span className="h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent motion-reduce:animate-none" aria-hidden="true"></span>
                    Procesando...
                </span>
            ) : (
                <span className="flex items-center gap-2">
                    <Lock className="h-4 w-4" aria-hidden="true" /> Pagar ahora
                </span>
            )}
            </span>
        </button>
      </div>
    </form>
  );
}
