import { useState, type FormEvent } from 'react';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import { toast } from 'react-toastify';
import { useAuthStore } from '../store/useAuthStore';
import { getErrorMessage } from '@/utils/errorHandler';
import { Helmet } from 'react-helmet-async';

const inputClass =
  'h-11 w-full rounded-sm border border-line-strong bg-sheet px-3 text-base text-ink placeholder:text-ink-faint focus:border-brand focus:outline-none';
const labelClass = 'mb-1.5 block text-sm font-medium text-ink';

export default function RegisterPage() {
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [password2, setPassword2] = useState('');
  const [loading, setLoading] = useState(false);
  const { register } = useAuthStore();
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);
  const navigate = useNavigate();

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
      e.preventDefault();
      setLoading(true);
      if (password !== password2) {
          toast.error('Las contraseñas no coinciden.');
          setLoading(false);
          return;
      }
      try {
          await register(username, email, password, password2);
          navigate('/');
          toast.success('¡Registro exitoso! Bienvenido.');
      } catch (err) {
          console.error(err);

          const msg = getErrorMessage(err);
          toast.error(msg);
      } finally {
          setLoading(false);
      }
  };

  if (isAuthenticated) return <Navigate to="/" replace />;

  return (
    <div className="mx-auto w-full max-w-md px-4 py-12 sm:py-16">
      <Helmet>
        <title>Crear Cuenta | VetShop</title>
      </Helmet>

      <h1 className="font-display text-3xl font-extrabold tracking-tight text-ink sm:text-4xl">
        Crear cuenta
      </h1>
      <p className="mt-2 text-ink-soft">Regístrate para comprar y seguir tus pedidos.</p>

      <form className="mt-8 space-y-5" onSubmit={handleSubmit}>
        <div>
          <label htmlFor="username" className={labelClass}>Nombre de usuario</label>
          <input
            id="username" name="username" type="text" required autoComplete="username"
            className={inputClass}
            value={username} onChange={(e) => setUsername(e.target.value)}
          />
        </div>

        <div>
          <label htmlFor="email" className={labelClass}>Correo electrónico</label>
          <input
            id="email" name="email" type="email" required autoComplete="email"
            className={inputClass}
            value={email} onChange={(e) => setEmail(e.target.value)}
          />
        </div>

        <div>
          <label htmlFor="password" className={labelClass}>Contraseña</label>
          <input
            id="password" name="password" type="password" required autoComplete="new-password"
            className={inputClass}
            value={password} onChange={(e) => setPassword(e.target.value)}
          />
        </div>

        <div>
          <label htmlFor="password2" className={labelClass}>Confirmar contraseña</label>
          <input
            id="password2" name="password2" type="password" required autoComplete="new-password"
            className={inputClass}
            value={password2} onChange={(e) => setPassword2(e.target.value)}
          />
        </div>

        <button
          type="submit"
          disabled={loading}
          className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-sm bg-brand px-4 text-sm font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover disabled:cursor-not-allowed disabled:bg-sunken disabled:text-ink-faint"
        >
          {loading ? 'Creando cuenta…' : 'Registrarse'}
        </button>
      </form>

      <p className="mt-8 text-sm text-ink-soft">
        ¿Ya tienes cuenta?{' '}
        <Link to="/login" className="font-semibold text-brand-ink hover:underline">
          Inicia sesión
        </Link>
      </p>
    </div>
  );
}
