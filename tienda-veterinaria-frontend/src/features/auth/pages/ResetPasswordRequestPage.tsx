import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { toast } from 'react-toastify';
import authService from '../services/authService';
import { Helmet } from 'react-helmet-async';

export default function ResetPasswordRequestPage() {
  const [email, setEmail] = useState('');
  const [loading, setLoading] = useState(false);
  const [isSent, setIsSent] = useState(false);

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setLoading(true);
    try {
      await authService.requestPasswordReset(email);
      setIsSent(true);
      toast.success('Si el email existe, recibirás un enlace.');
      setEmail('');
    } catch {
      toast.success('Si el email existe, recibirás un enlace.');
      setIsSent(true);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="mx-auto w-full max-w-md px-4 py-12 sm:py-16">
      <Helmet>
        <title>Recuperar Contraseña | VetShop</title>
      </Helmet>

      <h1 className="font-display text-3xl font-extrabold tracking-tight text-ink sm:text-4xl">
        Recuperar contraseña
      </h1>
      <p className="mt-2 text-ink-soft">Indica tu email y te enviaremos un enlace para restablecerla.</p>

      {!isSent ? (
        <form className="mt-8 space-y-5" onSubmit={handleSubmit}>
          <div>
            <label htmlFor="email" className="mb-1.5 block text-sm font-medium text-ink">Correo electrónico</label>
            <input
              id="email"
              type="email"
              required
              autoComplete="email"
              className="h-11 w-full rounded-sm border border-line-strong bg-sheet px-3 text-base text-ink placeholder:text-ink-faint focus:border-brand focus:outline-none"
              placeholder="tucorreo@ejemplo.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>

          <button
            type="submit"
            disabled={loading}
            className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-sm bg-brand px-4 text-sm font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover disabled:cursor-not-allowed disabled:bg-sunken disabled:text-ink-faint"
          >
            {loading ? 'Enviando…' : 'Enviar enlace'}
          </button>
        </form>
      ) : (
        <div role="status" className="mt-8 rounded-md border border-line bg-sheet p-6">
          <h2 className="text-lg font-bold text-ink">Revisa tu correo</h2>
          <p className="mt-2 text-sm text-ink-soft">
            Si la cuenta existe, hemos enviado un enlace para restablecer tu contraseña.
          </p>
          <button
            type="button"
            onClick={() => setIsSent(false)}
            className="mt-4 text-sm font-semibold text-brand-ink hover:underline"
          >
            Intentar con otro correo
          </button>
        </div>
      )}

      <p className="mt-8 text-sm">
        <Link to="/login" className="font-semibold text-brand-ink hover:underline">
          Volver al inicio de sesión
        </Link>
      </p>
    </div>
  );
}
