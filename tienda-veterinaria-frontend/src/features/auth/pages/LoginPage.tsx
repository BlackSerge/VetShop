import { useState, useEffect, type FormEvent } from 'react';
import { isAxiosError } from 'axios';
import { Link, useNavigate } from 'react-router-dom';
import { toast } from 'react-toastify';
import { Helmet } from 'react-helmet-async';
import { useAuthStore } from '../store/useAuthStore';

export default function LoginPage() {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);

  const login = useAuthStore((state) => state.login);
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);
  const navigate = useNavigate();

  useEffect(() => {
    const savedError = sessionStorage.getItem('pendingToastMessage');
    if (savedError) {
      setTimeout(() => {
        toast.error(savedError, { position: "top-right", autoClose: 5000 });
      }, 100);
      sessionStorage.removeItem('pendingToastMessage');
    }
  }, []);

  useEffect(() => {
    if (isAuthenticated) {
      navigate('/');
    }
  }, [isAuthenticated, navigate]);

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!username.trim() || !password.trim()) {
      toast.warning(' Por favor completa todos los campos.');
      return;
    }
    setLoading(true);
    try {
      await login(username, password);
      toast.success(`¡Hola de nuevo, ${username}! `);
    } catch (err) {
      console.error("Login error object:", err);
      let msg = ' Error inesperado. Intenta de nuevo.';
      if (isAxiosError(err) && err.response) {
        const status = err.response.status;
        if (status === 401 || status === 400) msg = ' Credenciales incorrectas.';
        else if (status === 404) msg = ' El usuario no existe.';
        else if (status === 429) msg = ' Demasiados intentos.';
        else msg = ` Error del servidor (${status}).`;
      } else if (isAxiosError(err) && err.request) {
        msg = ' No se pudo conectar con el servidor.';
      }
      // Sin recargar la página: se conserva el usuario escrito y solo se vacía la contraseña.
      toast.error(msg.trim());
      setPassword('');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="mx-auto w-full max-w-md px-4 py-12 sm:py-16">
      <Helmet>
        <title>Iniciar Sesión | VetShop</title>
      </Helmet>

      <h1 className="font-display text-3xl font-extrabold tracking-tight text-ink sm:text-4xl">
        Iniciar sesión
      </h1>
      <p className="mt-2 text-ink-soft">Accede a tu cuenta para ver tus pedidos y comprar más rápido.</p>

      <form className="mt-8 space-y-5" onSubmit={handleSubmit}>
        <div>
          <label htmlFor="username" className="mb-1.5 block text-sm font-medium text-ink">Usuario</label>
          <input
            id="username"
            name="username"
            type="text"
            required
            autoComplete="username"
            className="h-11 w-full rounded-sm border border-line-strong bg-sheet px-3 text-base text-ink placeholder:text-ink-faint focus:border-brand focus:outline-none"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            disabled={loading}
          />
        </div>

        <div>
          <div className="mb-1.5 flex items-baseline justify-between gap-4">
            <label htmlFor="password" className="block text-sm font-medium text-ink">Contraseña</label>
            <Link to="/request-password-reset" className="text-sm font-medium text-brand-ink hover:underline">
              ¿Olvidaste tu contraseña?
            </Link>
          </div>
          <input
            id="password"
            name="password"
            type="password"
            required
            autoComplete="current-password"
            className="h-11 w-full rounded-sm border border-line-strong bg-sheet px-3 text-base text-ink placeholder:text-ink-faint focus:border-brand focus:outline-none"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            disabled={loading}
          />
        </div>

        <button
          type="submit"
          disabled={loading}
          className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-sm bg-brand px-4 text-sm font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover disabled:cursor-not-allowed disabled:bg-sunken disabled:text-ink-faint"
        >
          {loading ? 'Ingresando…' : 'Ingresar'}
        </button>
      </form>

      <p className="mt-8 text-sm text-ink-soft">
        ¿Aún no tienes cuenta?{' '}
        <Link to="/register" className="font-semibold text-brand-ink hover:underline">
          Regístrate
        </Link>
      </p>
    </div>
  );
}
