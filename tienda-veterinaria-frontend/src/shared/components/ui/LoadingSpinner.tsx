interface LoadingSpinnerProps {
  label?: string;
}

const LoadingSpinner = ({ label = "Cargando…" }: LoadingSpinnerProps) => (
  <div className="flex items-center justify-center py-10" role="status">
    <span className="h-7 w-7 animate-spin rounded-full border-[3px] border-line-strong border-t-brand motion-reduce:animate-[spin_1.6s_linear_infinite]" />
    <span className="sr-only">{label}</span>
  </div>
);

export default LoadingSpinner;
