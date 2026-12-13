import { ChangeEvent, InputHTMLAttributes, TextareaHTMLAttributes } from 'react';
import { errorClass, fieldClass, labelClass } from './fieldStyles';

type InputType = 'text' | 'email' | 'password' | 'number' | 'date' | 'time';

interface AdminFormInputProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'onChange'> {
  label?: string;
  name: string;
  type?: InputType;
  value: string | number;
  onChange: (e: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => void;
  error?: string | null;
  placeholder?: string;
  disabled?: boolean;
  readOnly?: boolean;
  textarea?: boolean;
  step?: string;
}

export default function AdminFormInput({
  label,
  name,
  type = 'text',
  value,
  onChange,
  error,
  placeholder,
  disabled = false,
  readOnly = false,
  textarea = false,
  className = '',
  ...props
}: AdminFormInputProps): React.JSX.Element {
  const errorId = error ? `${name}-error` : undefined;
  const shared = {
    id: name,
    name,
    value,
    placeholder,
    disabled,
    readOnly,
    'aria-invalid': error ? true : undefined,
    'aria-describedby': errorId,
  };

  return (
    <div>
      {label && (
        <label htmlFor={name} className={labelClass}>
          {label}
        </label>
      )}
      {textarea ? (
        <textarea
          {...shared}
          onChange={onChange}
          className={`${fieldClass} min-h-28 py-2.5 leading-relaxed ${className}`}
          {...(props as TextareaHTMLAttributes<HTMLTextAreaElement>)}
        />
      ) : (
        <input
          {...shared}
          type={type}
          onChange={onChange}
          className={`${fieldClass} h-10 ${type === 'number' ? 'tabular' : ''} ${className}`}
          {...props}
        />
      )}
      {error && (
        <p id={errorId} className={errorClass}>
          {error}
        </p>
      )}
    </div>
  );
}
