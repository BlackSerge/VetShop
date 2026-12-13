import { MessageCircle } from 'lucide-react';
import { whatsappHelpUrl } from '../../contact';

interface WhatsAppHelpProps {
  /** Pregunta que encabeza la ayuda, p. ej. «¿Algún problema con tu pedido?». */
  question: string;
  /** Mensaje que se precarga en WhatsApp, con el contexto de la incidencia. */
  message: string;
  className?: string;
}

/** Enlace de ayuda por WhatsApp para cuando algo falla. No se pinta si el número no está configurado. */
export default function WhatsAppHelp({ question, message, className = '' }: WhatsAppHelpProps) {
  const url = whatsappHelpUrl(message);
  if (!url) return null;
  return (
    <p className={`text-sm text-ink-soft ${className}`}>
      {question}{' '}
      <a
        href={url}
        target="_blank"
        rel="noopener noreferrer"
        className="inline-flex items-center gap-1 font-semibold text-brand-ink hover:underline"
      >
        <MessageCircle className="h-4 w-4" aria-hidden="true" /> Escríbenos por WhatsApp
      </a>
    </p>
  );
}
