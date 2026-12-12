import { beforeEach, describe, expect, it, vi } from 'vitest';
import { toast } from 'react-toastify';
import { AxiosError, AxiosHeaders } from 'axios';
import cartService from '../services/cartService';
import { useCartStore } from './useCartStore';
import type { Cart } from '../types';
import type { Product } from '../../products/types';

vi.mock('react-toastify', () => ({
  toast: { success: vi.fn(), error: vi.fn(), warn: vi.fn(), info: vi.fn() },
}));
vi.mock('../services/cartService', () => ({
  default: { getCart: vi.fn(), addItem: vi.fn(), updateQuantity: vi.fn(), removeItem: vi.fn(), clearCart: vi.fn() },
}));

const cart = (items: Array<{ id: number; quantity: number }>, total = '0.00'): Cart =>
  ({ id: 9, items, total_price: total }) as unknown as Cart;

const product = { id: 3, nombre: 'Pienso' } as Product;

const apiError = (status: number, detail: string) =>
  new AxiosError('fallo', String(status), undefined, null, {
    status, statusText: '', headers: {}, config: { headers: new AxiosHeaders() }, data: { detail },
  });

describe('store del carrito', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useCartStore.getState().clearLocalCart();
  });

  it('calcula el número de unidades y convierte el total decimal que envía la API', () => {
    useCartStore.getState().setCart(cart([{ id: 1, quantity: 2 }, { id: 2, quantity: 3 }], '45.50'));
    const state = useCartStore.getState();
    expect(state.count).toBe(5);
    expect(state.totalPrice).toBe(45.5);
    expect(state.cartId).toBe(9);
  });

  it('muestra el mensaje del backend cuando no se puede añadir (p. ej. sin stock)', async () => {
    vi.mocked(cartService.addItem).mockRejectedValue(apiError(409, 'Stock insuficiente'));
    await useCartStore.getState().addItem(product, 99);
    expect(toast.error).toHaveBeenCalledWith('Stock insuficiente');
    expect(useCartStore.getState().count).toBe(0);
  });

  it('una cantidad de 0 elimina la línea en vez de actualizarla', async () => {
    vi.mocked(cartService.removeItem).mockResolvedValue(cart([]));
    await useCartStore.getState().updateQuantity(1, 0);
    expect(cartService.removeItem).toHaveBeenCalledWith(1);
    expect(cartService.updateQuantity).not.toHaveBeenCalled();
  });

  it('vaciar en modo silencioso (tras el pago) no muestra aviso', async () => {
    useCartStore.getState().setCart(cart([{ id: 1, quantity: 2 }], '10.00'));
    vi.mocked(cartService.clearCart).mockResolvedValue(cart([]));
    await useCartStore.getState().clearCart(true);
    expect(useCartStore.getState().count).toBe(0);
    expect(toast.info).not.toHaveBeenCalled();
  });
});
