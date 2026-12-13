import { isAxiosError } from 'axios';

// Nombres de campo de la API tal como los ve la persona: el mensaje no debe empezar por «Password:».
const FIELD_LABELS: Record<string, string> = {
  username: 'Usuario',
  email: 'Correo electrónico',
  password: 'Contraseña',
  password2: 'Confirmación de contraseña',
  new_password: 'Contraseña nueva',
  current_password: 'Contraseña actual',
  first_name: 'Nombre',
  last_name: 'Apellidos',
  nombre: 'Nombre',
  slug: 'Slug',
  precio: 'Precio',
  precio_oferta: 'Precio de oferta',
  stock: 'Stock',
  imagen: 'Imagen',
};

export const getErrorMessage = (error: unknown): string => {
 
  const response = isAxiosError<Record<string, unknown>>(error) ? error.response : undefined;
  if (!response) {
    return "Error de conexión. Intente más tarde.";
  }

  const data = response.data ?? {};

  if (data.detail) {
    return String(data.detail);
  }

  if (typeof data === 'object') {
    const firstKey = Object.keys(data)[0]; 
    const firstError = data[firstKey];    
    
    if (Array.isArray(firstError)) {
      if (firstKey === 'non_field_errors') return String(firstError[0]);
      const fieldName = FIELD_LABELS[firstKey] ?? firstKey.charAt(0).toUpperCase() + firstKey.slice(1);
      return `${fieldName}: ${firstError[0]}`;
    }
    
    if (typeof firstError === 'string') {
        return firstError;
    }
  }

  return "Ocurrió un error inesperado.";
};