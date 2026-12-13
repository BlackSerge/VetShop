import { useState, useRef, useEffect, type ChangeEvent, type DragEvent } from 'react';
import { UploadCloud, X } from 'lucide-react';
import { errorClass, labelClass } from './fieldStyles';

interface ImageUploaderProps {
  onImageSelect: (file: File | null) => void;
  onImageRemove: () => void;
  /** Imagen ya guardada: la página la muestra aparte, aquí solo se previsualiza el archivo nuevo. */
  currentImageUrl?: string | null;
  label?: string;
  error?: string | null;
}

const formatFileSize = (bytes: number): string => {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
};

export default function ImageUploader({
  onImageSelect,
  onImageRemove,
  label = 'Subir Imagen',
  error,
}: ImageUploaderProps) {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [dropError, setDropError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // La URL de vista previa se libera al cambiar de archivo y al desmontar.
  useEffect(() => {
    if (!file) {
      setPreview(null);
      return;
    }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  const selectFile = (selected: File | null) => {
    setDropError(null);
    setFile(selected);
    onImageSelect(selected);
  };

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    selectFile(e.target.files?.[0] ?? null);
  };

  const handleRemove = () => {
    setFile(null);
    setDropError(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
    onImageRemove();
  };

  const handleDrop = (e: DragEvent<HTMLButtonElement>) => {
    e.preventDefault();
    setIsDragging(false);
    const dropped = e.dataTransfer.files?.[0];
    if (!dropped) return;
    if (!dropped.type.startsWith('image/')) {
      setDropError('El archivo debe ser una imagen (PNG, JPG o WEBP).');
      return;
    }
    selectFile(dropped);
  };

  const shownError = error || dropError;
  const zoneState = shownError
    ? 'border-danger bg-danger-wash'
    : isDragging
      ? 'border-brand bg-brand-wash'
      : 'border-line-strong bg-sheet hover:bg-sunken';

  return (
    <div className="w-full">
      {label && <p className={labelClass}>{label}</p>}

      <input
        type="file"
        ref={fileInputRef}
        onChange={handleFileChange}
        accept="image/*"
        className="sr-only"
        tabIndex={-1}
        aria-label={label || 'Seleccionar imagen'}
      />

      <button
        type="button"
        onClick={() => fileInputRef.current?.click()}
        onDragEnter={(e) => { e.preventDefault(); setIsDragging(true); }}
        onDragOver={(e) => { e.preventDefault(); setIsDragging(true); }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
        aria-describedby={shownError ? 'image-uploader-error' : undefined}
        className={`flex w-full flex-col items-center justify-center gap-2 rounded-md border border-dashed px-6 py-8 text-center transition-colors duration-200 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand ${zoneState}`}
      >
        <UploadCloud className="h-5 w-5 text-ink-soft" aria-hidden="true" />
        <span className="text-sm font-semibold text-ink">
          {isDragging ? 'Suelta la imagen aquí' : 'Arrastra una imagen o haz clic para elegirla'}
        </span>
        <span className="text-sm text-ink-faint">PNG, JPG o WEBP, hasta 5 MB</span>
      </button>

      {file && preview && (
        <div className="mt-3 flex items-center gap-3 rounded-sm border border-line bg-sunken p-2">
          <img src={preview} alt="Vista previa del archivo seleccionado" className="h-14 w-14 shrink-0 rounded-sm object-cover" />
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium text-ink">{file.name}</p>
            <p className="tabular text-sm text-ink-soft">{formatFileSize(file.size)}</p>
          </div>
          <button
            type="button"
            onClick={handleRemove}
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-sm text-ink-soft transition-colors duration-200 hover:bg-danger-wash hover:text-danger"
            aria-label="Quitar imagen seleccionada"
            title="Quitar imagen seleccionada"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      )}

      {shownError && (
        <p id="image-uploader-error" role="alert" className={errorClass}>
          {shownError}
        </p>
      )}
    </div>
  );
}
