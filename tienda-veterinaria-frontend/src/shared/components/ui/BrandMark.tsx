interface BrandMarkProps {
  className?: string;
}

/** Marca de VetShop: una lámina violeta con la «V» calada y la pestaña de archivo de las láminas de consulta. */
export default function BrandMark({ className = "h-8 w-8" }: BrandMarkProps) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden="true" focusable="false">
      <rect x="2" y="4" width="28" height="26" rx="5" className="fill-brand" />
      <rect x="20" y="1" width="8" height="5" rx="1.5" className="fill-brand" opacity="0.55" />
      <path d="M9.5 11.5 16 23l6.5-11.5" fill="none" stroke="white" strokeWidth="3.2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
