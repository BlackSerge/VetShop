import { useState, type FormEvent } from 'react';
import { isAxiosError } from 'axios';
import { Link } from 'react-router-dom';
import { toast } from 'react-toastify';
import authService from '../services/authService';
import { Helmet } from 'react-helmet-async';
import { useAuthStore } from '../store/useAuthStore';

interface ChangePasswordErrors {
  old_password?: string[];
  new_password?: string[];
  new_password_confirm?: string[];
  detail?: string;
}

const inputClass =
  'h-11 w-full rounded-sm border border-line-strong bg-sheet px-3 text-base text-ink placeholder:text-ink-faint focus:border-brand focus:outline-none';
const labelClass = 'mb-1.5 block text-sm font-medium text-ink';

export default function ChangePasswordPage() {
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);

  const [oldPassword, setOldPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [newPasswordConfirm, setNewPasswordConfirm] = useState('');
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setLoading(true);

    if (newPassword !== newPasswordConfirm) {
      toast.error('Las nuevas contraseñas no coinciden.');
      setLoading(false);
      return;
    }

    try {
      await authService.changePassword(oldPassword, newPassword, newPasswordConfirm);
      toast.success('¡Contraseña actualizada con éxito!');
      setOldPassword('');
      setNewPassword('');
      setNewPasswordConfirm('');
    } catch (err) {
      console.error("Error changing password:", err);
      let msg = 'Error al cambiar la contraseña.';
      if (isAxiosError<ChangePasswordErrors>(err) && err.response && err.response.data) {
          const data = err.response.data;
          if (data.old_password) msg = `Contraseña actual: ${data.old_password[0]}`;
          else if (data.new_password) msg = `Nueva contraseña: ${data.new_password[0]}`;
          else if (data.new_password_confirm) msg = `Confirmación: ${data.new_password_confirm[0]}`;
          else if (data.detail) msg = data.detail;
      }
      toast.error(msg);
    } finally {
      setLoading(false);
    }
  }

  if (!isAuthenticated) {
    return (
      <div className="mx-auto w-full max-w-md px-4 py-12 sm:py-16">
        <h1 className="font-display text-3xl font-extrabold tracking-tight text-ink sm:text-4xl">
          Acceso denegado
        </h1>
        <p className="mt-2 text-ink-soft">Debes iniciar sesión para ver esta página.</p>
        <Link
          to="/login"
          className="mt-6 inline-flex h-11 w-full items-center justify-center rounded-sm bg-brand px-4 text-sm font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover"
        >
          Ir a iniciar sesión
        </Link>
      </div>
    );
  }

  return (
    <div className="mx-auto w-full max-w-md px-4 py-12 sm:py-16">
      <Helmet>
        <title>Cambiar Contraseña | VetShop</title>
      </Helmet>

      <h1 className="font-display text-3xl font-extrabold tracking-tight text-ink sm:text-4xl">
        Cambiar contraseña
      </h1>
      <p className="mt-2 text-ink-soft">Actualiza tu contraseña periódicamente.</p>

      <form onSubmit={handleSubmit} className="mt-8 space-y-5">
        <div>
          <label htmlFor="old_password" className={labelClass}>Contraseña actual</label>
          <input
            id="old_password"
            type="password"
            required
            autoComplete="current-password"
            value={oldPassword}
            onChange={(e) => setOldPassword(e.target.value)}
            className={inputClass}
          />
        </div>

        <div className="border-t border-line pt-5">
          <label htmlFor="new_password" className={labelClass}>Nueva contraseña</label>
          <input
            id="new_password"
            type="password"
            required
            autoComplete="new-password"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            className={inputClass}
          />
        </div>

        <div>
          <label htmlFor="new_password_confirm" className={labelClass}>Confirmar nueva contraseña</label>
          <input
            id="new_password_confirm"
            type="password"
            required
            autoComplete="new-password"
            value={newPasswordConfirm}
            onChange={(e) => setNewPasswordConfirm(e.target.value)}
            className={inputClass}
          />
        </div>

        <button
          type="submit"
          disabled={loading}
          className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-sm bg-brand px-4 text-sm font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover disabled:cursor-not-allowed disabled:bg-sunken disabled:text-ink-faint"
        >
          {loading ? 'Actualizando…' : 'Actualizar contraseña'}
        </button>
      </form>

      <p className="mt-8 text-sm">
        <Link to="/profile" className="font-semibold text-brand-ink hover:underline">
          Volver a mi perfil
        </Link>
      </p>
    </div>
  );
}
