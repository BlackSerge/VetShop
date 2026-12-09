import axios from 'axios';
import { toast } from 'react-toastify';

const getBaseUrl = () => {
    let url = '';
    
    if (import.meta.env.VITE_API_BASE_URL) {
        url = import.meta.env.VITE_API_BASE_URL;
    } 

    else if (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1') {
        url = 'http://127.0.0.1:8000/api';
    } 
   
    else if (/^(\d{1,3}\.){3}\d{1,3}$/.test(window.location.hostname)) {
        url = `http://${window.location.hostname}:8000/api`;
    } 
  
    else {
        url = '/api';
    }

    return url.endsWith('/') ? url.slice(0, -1) : url;
};

const BASE_URL = getBaseUrl();
const TOAST_ID_NETWORK = "network-error";
const TOAST_ID_AUTH = "auth-error";

// El backend rota el refresh y pone el anterior en la blacklist: un único refresco en vuelo para todas las
// peticiones que caduquen a la vez (si no, la segunda usaría un refresh ya invalidado y cerraría la sesión).
let refreshInFlight: Promise<string> | null = null;

const refreshAccessToken = (refreshToken: string): Promise<string> => {
  if (!refreshInFlight) {
    refreshInFlight = axios
      .post(`${BASE_URL}/cuentas/token/refresh/`, { refresh: refreshToken })
      .then(({ data }) => {
        localStorage.setItem('access_token', data.access);
        if (data.refresh) {
          localStorage.setItem('refresh_token', data.refresh);
        }
        return data.access as string;
      })
      .finally(() => {
        refreshInFlight = null;
      });
  }
  return refreshInFlight;
};

const api = axios.create({
  baseURL: BASE_URL,
});

api.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('access_token');
    if (token && config.headers) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    const cartSessionKey = localStorage.getItem('cart_session_key');
    if (cartSessionKey && config.headers) {
      config.headers['X-Cart-Session'] = cartSessionKey;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

api.interceptors.response.use(
  (response) => {
    const incomingSessionKey = response.headers['x-cart-session'];
    if (incomingSessionKey) {
      const currentKey = localStorage.getItem('cart_session_key');
      if (currentKey !== incomingSessionKey) {
        localStorage.setItem('cart_session_key', incomingSessionKey);
      }
    }
    return response;
  },
  async (error) => {
    const originalRequest = error.config;

    if (!error.response && error.code !== "ERR_CANCELED") {
        
        const url = originalRequest.url || "";

        if (!toast.isActive(TOAST_ID_NETWORK)) {
            let msg = "No se puede conectar con el servidor.";
            if (url?.includes('create-payment-intent')) {
                msg = "Fallo al conectar con la pasarela de pagos.";
            }
            toast.error(msg, { toastId: TOAST_ID_NETWORK });
        }
        return Promise.reject(error);
    }


    // Un 401 del propio login (credenciales incorrectas) no se arregla refrescando: solo gastaría intentos del límite.
    const isLoginRequest = (originalRequest.url || '').includes('/cuentas/token/');
    if (error.response?.status === 401 && !originalRequest._retry && !isLoginRequest) {
      originalRequest._retry = true;
      const refreshToken = localStorage.getItem('refresh_token');

      if (refreshToken) {
        try {
          const access = await refreshAccessToken(refreshToken);
          originalRequest.headers.Authorization = `Bearer ${access}`;
          return api(originalRequest);

        } catch (refreshError) {
          localStorage.removeItem('access_token');
          localStorage.removeItem('refresh_token');
          localStorage.removeItem('user');
          
          if (!toast.isActive(TOAST_ID_AUTH)) {
             toast.info("Sesión caducada.", { toastId: TOAST_ID_AUTH });
             if (!window.location.hash.includes('login')) {
                 window.location.href = '/#/login';
             }
          }
          return Promise.reject(refreshError);
        }
      } else {
        localStorage.removeItem('access_token');
        localStorage.removeItem('user');
      }
    }

    return Promise.reject(error);
  }
);

export default api;
