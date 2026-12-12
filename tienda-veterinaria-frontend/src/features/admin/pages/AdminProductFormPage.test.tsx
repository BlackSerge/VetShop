import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import adminService from '../services/adminService';
import AdminProductFormPage from './AdminProductFormPage';

vi.mock('react-toastify', () => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock('../services/adminService', () => ({
  default: { getCategories: vi.fn(), getProduct: vi.fn(), updateProduct: vi.fn(), createProduct: vi.fn() },
}));

const renderAt = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/editar/:slug" element={<AdminProductFormPage />} />
        <Route path="/nuevo" element={<AdminProductFormPage />} />
        <Route path="/admin-panel/productos" element={<p>listado</p>} />
      </Routes>
    </MemoryRouter>,
  );

const submit = async (container: HTMLElement) => {
  await waitFor(() => expect(container.querySelector('form')).not.toBeNull());
  fireEvent.submit(container.querySelector('form')!);
};

describe('formulario de producto del admin', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(adminService.getCategories).mockResolvedValue({ results: [] } as never);
  });

  it('al editar envía el stock con el que se cargó el producto como expected_stock', async () => {
    vi.mocked(adminService.getProduct).mockResolvedValue({ nombre: 'Pienso', precio: '10.00', stock: 7 } as never);
    vi.mocked(adminService.updateProduct).mockResolvedValue({} as never);
    const { container } = renderAt('/editar/pienso');

    await submit(container);

    await waitFor(() => expect(adminService.updateProduct).toHaveBeenCalled());
    const [slug, data] = vi.mocked(adminService.updateProduct).mock.calls[0];
    expect(slug).toBe('pienso');
    expect(data).toMatchObject({ stock: 7, expected_stock: 7 });
  });

  it('al crear no envía expected_stock', async () => {
    vi.mocked(adminService.createProduct).mockResolvedValue({} as never);
    const { container } = renderAt('/nuevo');

    await submit(container);

    await waitFor(() => expect(adminService.createProduct).toHaveBeenCalled());
    expect(vi.mocked(adminService.createProduct).mock.calls[0][0]).not.toHaveProperty('expected_stock');
  });
});
