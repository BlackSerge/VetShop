/**
 * Contacto por WhatsApp para incidencias. El número solo viene de VITE_WHATSAPP_PHONE (Vercel / .env.local):
 * sin la variable no se muestra ningún enlace. Al ser un enlace del navegador, el número acaba en el JS publicado.
 */
const phone = (import.meta.env.VITE_WHATSAPP_PHONE || '').replace(/\D/g, '');

export const whatsappHelpUrl = (message: string): string | null =>
  phone ? `https://wa.me/${phone}?text=${encodeURIComponent(message)}` : null;
