import { ChangeEvent, InputHTMLAttributes } from 'react';

interface AdminFormCheckboxProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'onChange' | 'type'> {
  label: string;
  name: string;
  checked: boolean;
  onChange: (e: ChangeEvent<HTMLInputElement>) => void;
  disabled?: boolean;
}

export default function AdminFormCheckbox({ label, name, checked, onChange, disabled = false, ...props }: AdminFormCheckboxProps): React.JSX.Element {
  return (
    <label
      htmlFor={name}
      className={`flex items-center gap-2.5 text-sm font-medium text-ink ${disabled ? 'cursor-not-allowed opacity-60' : 'cursor-pointer'}`}
    >
      <input
        id={name}
        name={name}
        type="checkbox"
        checked={checked}
        onChange={onChange}
        disabled={disabled}
        className="h-4 w-4 rounded-[4px] border-line-strong accent-[var(--brand)]"
        {...props}
      />
      {label}
    </label>
  );
}
