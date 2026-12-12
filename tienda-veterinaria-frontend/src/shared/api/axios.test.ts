import axios, { type AxiosAdapter, type AxiosError, type InternalAxiosRequestConfig } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import api from './axios';

vi.mock('react-toastify', () => ({
  toast: { isActive: vi.fn(() => false), error: vi.fn(), info: vi.fn() },
}));

type Handler = (config: InternalAxiosRequestConfig) => { status: number; data?: unknown; headers?: Record<string, string> };

// Adaptador en memoria: responde según la URL y el token, sin red.
const useAdapter = (handler: Handler) => {
  const adapter: AxiosAdapter = async (config) => {
    const { status, data = {}, headers = {} } = handler(config);
    const response = { data, status, statusText: String(status), headers, config };
    if (status >= 400) {
      const error = new axios.AxiosError('fallo', String(status), config, null, response) as AxiosError;
      throw error;
    }
    return response;
  };
  api.defaults.adapter = adapter;
};

const authHeader = (config: InternalAxiosRequestConfig) => String(config.headers?.Authorization ?? '');

describe('cliente de la API', () => {
  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem('access_token', 'acceso-caducado');
    localStorage.setItem('refresh_token', 'refresh-1');
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('hace un único refresco para varias peticiones que caducan a la vez y guarda el refresh rotado', async () => {
    const refresh = vi.spyOn(axios, 'post').mockResolvedValue({ data: { access: 'acceso-nuevo', refresh: 'refresh-2' } });
    useAdapter((config) => (authHeader(config) === 'Bearer acceso-nuevo' ? { status: 200, data: { ok: config.url } } : { status: 401 }));

    const results = await Promise.all([api.get('/a/'), api.get('/b/'), api.get('/c/')]);

    expect(refresh).toHaveBeenCalledTimes(1);
    expect(refresh.mock.calls[0][1]).toEqual({ refresh: 'refresh-1' });
    expect(results.map((r) => r.data.ok)).toEqual(['/a/', '/b/', '/c/']);
    expect(localStorage.getItem('access_token')).toBe('acceso-nuevo');
    expect(localStorage.getItem('refresh_token')).toBe('refresh-2');
  });

  it('cierra la sesión local si el refresco falla', async () => {
    vi.spyOn(axios, 'post').mockRejectedValue(new Error('refresh en la blacklist'));
    useAdapter(() => ({ status: 401 }));
    localStorage.setItem('user', '{"id":1}');

    await expect(api.get('/perfil/')).rejects.toThrow('refresh en la blacklist');

    expect(localStorage.getItem('access_token')).toBeNull();
    expect(localStorage.getItem('refresh_token')).toBeNull();
    expect(localStorage.getItem('user')).toBeNull();
  });

  it('no intenta refrescar cuando falla el propio login', async () => {
    const refresh = vi.spyOn(axios, 'post');
    useAdapter(() => ({ status: 401 }));

    await expect(api.post('/cuentas/token/', {})).rejects.toMatchObject({ response: { status: 401 } });

    expect(refresh).not.toHaveBeenCalled();
    expect(localStorage.getItem('refresh_token')).toBe('refresh-1');
  });

  it('reintenta una sola vez: un segundo 401 tras refrescar no vuelve a refrescar', async () => {
    const refresh = vi.spyOn(axios, 'post').mockResolvedValue({ data: { access: 'acceso-nuevo' } });
    useAdapter(() => ({ status: 401 }));

    await expect(api.get('/a/')).rejects.toMatchObject({ response: { status: 401 } });

    expect(refresh).toHaveBeenCalledTimes(1);
  });

  it('envía el token y la sesión del carrito, y guarda la sesión nueva que devuelve el backend', async () => {
    localStorage.setItem('access_token', 'acceso-valido');
    localStorage.setItem('cart_session_key', 'sesion-vieja');
    let seen: InternalAxiosRequestConfig | undefined;
    useAdapter((config) => {
      seen = config;
      return { status: 200, headers: { 'x-cart-session': 'sesion-nueva' } };
    });

    await api.get('/carrito/cart/');

    expect(authHeader(seen!)).toBe('Bearer acceso-valido');
    expect(seen!.headers['X-Cart-Session']).toBe('sesion-vieja');
    expect(localStorage.getItem('cart_session_key')).toBe('sesion-nueva');
  });
});
