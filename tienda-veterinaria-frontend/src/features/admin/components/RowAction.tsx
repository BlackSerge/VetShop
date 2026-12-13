import type { ComponentType, ReactNode } from 'react';
import { Link } from 'react-router-dom';

interface RowActionProps {
  label: string;
  icon: ComponentType<{ className?: string }>;
  to?: string;
  onClick?: () => void;
  tone?: 'default' | 'danger';
  disabled?: boolean;
  children?: ReactNode;
}

/** Botón de acción de una fila de tabla: icono con nombre accesible y tooltip nativo. */
export default function RowAction({ label, icon: Icon, to, onClick, tone = 'default', disabled = false }: RowActionProps) {
  const className = `inline-flex h-8 w-8 items-center justify-center rounded-sm transition-colors duration-200 disabled:pointer-events-none disabled:opacity-35 ${
    tone === 'danger' ? 'text-ink-soft hover:bg-danger-wash hover:text-danger' : 'text-ink-soft hover:bg-sunken hover:text-ink'
  }`;
  const icon = <Icon className="h-4 w-4" aria-hidden="true" />;
  if (to) {
    return (
      <Link to={to} className={className} aria-label={label} title={label}>
        {icon}
      </Link>
    );
  }
  // aria-disabled en vez de disabled: el botón sigue recibiendo el ratón y el foco, así se ve el motivo en el tooltip.
  return (
    <button
      type="button"
      onClick={disabled ? undefined : onClick}
      aria-disabled={disabled || undefined}
      className={`${className} aria-disabled:cursor-not-allowed aria-disabled:opacity-35 aria-disabled:hover:bg-transparent`}
      aria-label={label}
      title={label}
    >
      {icon}
    </button>
  );
}
