import React from 'react';
import { ChevronDown } from 'lucide-react';
import { errorClass, fieldClass, labelClass } from './fieldStyles';

interface SelectOption {
  value: string | number;
  label: string;
}

interface AdminFormSelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
  options: SelectOption[];
  error?: string;
  className?: string;
}

const AdminFormSelect = ({ label, options, error, className = '', ...props }: AdminFormSelectProps) => {
  const id = props.id || props.name;
  return (
    <div className="w-full">
      {label && (
        <label htmlFor={id} className={labelClass}>
          {label}
        </label>
      )}
      <div className="relative">
        <select
          id={id}
          aria-invalid={error ? true : undefined}
          className={`${fieldClass} h-10 appearance-none pr-9 ${className}`}
          {...props}
        >
          {options.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
        <ChevronDown className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-faint" aria-hidden="true" />
      </div>
      {error && <p className={errorClass}>{error}</p>}
    </div>
  );
};

export default AdminFormSelect;
