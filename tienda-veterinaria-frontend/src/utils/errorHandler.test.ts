import { describe, expect, it } from 'vitest';
import { AxiosError, AxiosHeaders } from 'axios';
import { getErrorMessage } from './errorHandler';

const apiError = (data: unknown, status = 400) =>
  new AxiosError('fail', 'ERR', undefined, undefined, {
    data,
    status,
    statusText: '',
    headers: {},
    config: { headers: new AxiosHeaders() },
  });

describe('getErrorMessage', () => {
  it('names API fields in Spanish', () => {
    expect(getErrorMessage(apiError({ password: ['Es demasiado corta.'] }))).toBe('Contraseña: Es demasiado corta.');
    expect(getErrorMessage(apiError({ precio_oferta: ['Debe ser menor.'] }))).toBe('Precio de oferta: Debe ser menor.');
  });

  it('shows general errors without a field name', () => {
    expect(getErrorMessage(apiError({ non_field_errors: ['Credenciales incorrectas.'] }))).toBe('Credenciales incorrectas.');
    expect(getErrorMessage(apiError({ detail: 'No encontrado.' }, 404))).toBe('No encontrado.');
  });

  it('reports a connection problem when there is no response', () => {
    expect(getErrorMessage(new Error('network'))).toBe('Error de conexión. Intente más tarde.');
  });
});
