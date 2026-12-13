import { useState, useEffect, type FormEvent } from 'react';
import { isAxiosError } from 'axios';
import { useNavigate, Link } from 'react-router-dom';
import authService from '../services/authService';
import { Helmet } from 'react-helmet-async';

interface ResetPasswordErrors {
  new_password?: string[];
  detail?: string;
}

const inputClass =
  'h-11 w-full rounded-sm border border-line-strong bg-sheet px-3 text-base text-ink placeholder:text-ink-faint focus:border-brand focus:outline-none';
const labelClass = 'mb-1.5 block text-sm font-medium text-ink';

export default function ResetPasswordConfirmPage() {
  const [newPassword, setNewPassword] = useState('');
  const [newPasswordConfirm, setNewPasswordConfirm] = useState('');
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const navigate = useNavigate();
  const queryParams = new URLSearchParams(window.location.search);
  const uidb64 = queryParams.get('uidb64');
  const token = queryParams.get('token');

  useEffect(() => {
    if (!uidb64 || !token) {
      setError('Enlace de restablecimiento inválido o incompleto.');
    }
  }, [uidb64, token]);

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setMessage('');
    setError('');
    setLoading(true);

    if (newPassword !== newPasswordConfirm) {
      setError('Las nuevas contraseñas no coinciden.');
      setLoading(false);
      return;
    }

    if (!uidb64 || !token) {
        setError('Enlace de restablecimiento inválido.');
        setLoading(false);
        return;
    }

    try {
      await authService.confirmPasswordReset(uidb64, token, newPassword, newPasswordConfirm);
      setMessage('¡Contraseña restablecida con éxito! Redirigiendo...');
      setTimeout(() => {
        navigate('/login');
      }, 3000);
    } catch (err) {
      const data = isAxiosError<ResetPasswordErrors>(err) ? err.response?.data : undefined;
      console.error("Error confirming password reset:", data || (err instanceof Error ? err.message : err));
      const errorMessage = data?.new_password?.[0] || data?.detail || 'Error al restablecer. El enlace puede haber caducado.';
      setError(errorMessage);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="mx-auto w-full max-w-md px-4 py-12 sm:py-16">
      <Helmet>
        <title>Restablecer Contraseña | VetShop</title>
      </Helmet>

      <h1 className="font-display text-3xl font-extrabold tracking-tight text-ink sm:text-4xl">
        Nueva contraseña
      </h1>
      <p className="mt-2 text-ink-soft">Elige una contraseña nueva para tu cuenta.</p>

      <form className="mt-8 space-y-5" onSubmit={handleSubmit}>
        <div>
          <label htmlFor="new_password" className={labelClass}>Nueva contraseña</label>
          <input
            id="new_password"
            type="password"
            required
            autoComplete="new-password"
            className={inputClass}
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
          />
        </div>

        <div>
          <label htmlFor="new_password_confirm" className={labelClass}>Confirmar contraseña</label>
          <input
            id="new_password_confirm"
            type="password"
            required
            autoComplete="new-password"
            className={inputClass}
            value={newPasswordConfirm}
            onChange={(e) => setNewPasswordConfirm(e.target.value)}
          />
        </div>

        {error && (
          <div role="alert" className="rounded-sm bg-danger-wash p-3 text-sm text-danger">
            {error}
          </div>
        )}
        {message && (
          <div role="status" className="rounded-sm bg-ok-wash p-3 text-sm text-ok">
            {message}
          </div>
        )}

        <button
          type="submit"
          disabled={loading || (!!error && !message)}
          className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-sm bg-brand px-4 text-sm font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover disabled:cursor-not-allowed disabled:bg-sunken disabled:text-ink-faint"
        >
          {loading ? 'Restableciendo…' : 'Restablecer contraseña'}
        </button>
      </form>

      <p className="mt-8 text-sm">
        <Link to="/login" className="font-semibold text-brand-ink hover:underline">
          Volver al inicio de sesión
        </Link>
      </p>
    </div>
  );
}
