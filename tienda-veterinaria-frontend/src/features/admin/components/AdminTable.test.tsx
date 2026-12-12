import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import AdminTable from './AdminTable';

describe('AdminTable', () => {
  it('shows each boolean value as it is', () => {
    render(
      <AdminTable
        headers={[{ label: 'Nombre', field: 'nombre' }, { label: 'Activa', field: 'is_active' }]}
        data={[
          { id: 1, nombre: 'Alimentos', is_active: true },
          { id: 2, nombre: 'Archivo', is_active: false },
        ]}
      />,
    );
    const cells = screen.getAllByRole('row').slice(1).map((row) => row.textContent);
    expect(cells).toEqual(['AlimentosSí', 'ArchivoNo']);
  });
});
