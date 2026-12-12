import api from '../../../shared/api/axios';
import { LoginRequest, RegisterRequest, AuthResponse, User, Order } from '../types';

const authService = {
    login: async (credentials: LoginRequest): Promise<AuthResponse> => {
        const response = await api.post('/cuentas/token/', credentials);
        return response.data; 
    },

    register: async (userData: RegisterRequest): Promise<AuthResponse> => {
        const response = await api.post('/cuentas/registro/', userData);
        return response.data;
    },

    logout: async (): Promise<void> => {
        // El backend invalida el refresh: sin esto, un refresh robado seguiría sirviendo hasta caducar.
        const refresh = localStorage.getItem('refresh_token');
        if (refresh) {
            await api.post('/cuentas/logout/', { refresh });
        }
    },

    getProfile: async (): Promise<User> => {
        const response = await api.get('/cuentas/perfil/');
        return response.data;
    },

    updateProfile: async (userData: Partial<User> & { current_password?: string }): Promise<User> => {
        const response = await api.patch('/cuentas/perfil/', userData);
        return response.data;
    },

    changePassword: async (old_password: string, new_password: string, new_password_confirm: string): Promise<unknown> => {
        const response = await api.post('/cuentas/cambiar-contrasena/', { old_password, new_password, new_password_confirm });
        return response.data;
    },

    requestPasswordReset: async (email: string): Promise<unknown> => {
        const response = await api.post('/cuentas/restablecer-contrasena/solicitar/', { email });
        return response.data;
    },

    confirmPasswordReset: async (uidb64: string, token: string, new_password: string, new_password_confirm: string): Promise<unknown> => {
        const response = await api.post('/cuentas/restablecer-contrasena/confirmar/', { uidb64, token, new_password, new_password_confirm });
        return response.data;
    },

    getMyOrders: async (): Promise<Order[]> => {
        const response = await api.get('/pedidos/my-orders/');
        return response.data; 
    },

    deleteAccount: async (currentPassword: string): Promise<boolean> => {
        await api.delete('/cuentas/perfil/', { data: { current_password: currentPassword } });
        return true;
    }
};

export default authService;

