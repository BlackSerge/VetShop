import { useState, useEffect, ChangeEvent, FormEvent } from 'react';
import { isAxiosError } from 'axios';
import { useParams, useNavigate, Link } from 'react-router-dom';
import { toast } from 'react-toastify';
import adminService from '../services/adminService';
import AdminFormInput from '../components/AdminFormInput';
import AdminFormCheckbox from '../components/AdminFormCheckbox';
import { ArrowLeft } from 'lucide-react';
import { LoadingSpinner } from '@/shared';
import AdminPageHeader from '../components/AdminPageHeader';
import { errorClass } from '../components/fieldStyles';
import type { CategoryFormState, FormError } from '../types';

export default function AdminCategoryFormPage(): React.JSX.Element {
  const { slug } = useParams<{ slug?: string }>();
  const navigate = useNavigate();

  const [categoryData, setCategoryData] = useState<CategoryFormState>({
    nombre: '',
    slug: '',
    descripcion: '',
    is_active: true,
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isEditing = !!slug;

  const btnPrimary =
    'inline-flex h-10 items-center justify-center gap-2 rounded-sm bg-brand px-4 text-sm font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover disabled:cursor-not-allowed disabled:bg-sunken disabled:text-ink-faint';
  const btnSecondary =
    'inline-flex h-10 items-center justify-center gap-2 rounded-sm border border-line-strong px-4 text-sm font-semibold text-ink transition-colors duration-200 hover:bg-sunken disabled:cursor-not-allowed disabled:opacity-60';

  useEffect(() => {
    const fetchCategoryData = async (): Promise<void> => {
      try {
        if (isEditing && slug) {
          const data = await adminService.getCategory(slug);
          setCategoryData({
            nombre: data.nombre,
            slug: data.slug || '',
            descripcion: data.descripcion || '',
            is_active: data.is_active ?? true,
          });
        }
      } catch (err) {
        console.error("Error fetching category data:", err);
        setError("No se pudo cargar la categoría.");
        toast.error("Error al cargar datos.");
      } finally {
        setLoading(false);
      }
    };

    fetchCategoryData();
  }, [slug, isEditing]);

  const handleChange = (e: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>): void => {
    const { name, type } = e.target;
    const value = type === 'checkbox' ? (e.target as HTMLInputElement).checked : e.target.value;

    setCategoryData(prev => ({
      ...prev,
      [name]: value,
    }));
  };

  const handleSubmit = async (e: FormEvent<HTMLFormElement>): Promise<void> => {
    e.preventDefault();
    setSaving(true);
    setError(null);

    const dataToSend = { ...categoryData };

    try {
      if (isEditing && slug) {
        await adminService.updateCategory(slug, dataToSend);
        toast.success("Categoría actualizada con éxito!");
      } else {
        await adminService.createCategory(dataToSend);
        toast.success("Categoría creada con éxito!");
      }
      navigate('/admin-panel/categorias');
    } catch (err) {
      const errData = isAxiosError<FormError>(err) ? err.response?.data : undefined;
      console.error("Error saving category:", errData || (err instanceof Error ? err.message : err));
      let errMessage = "Error al guardar la categoría.";
      
      if (errData) {
        if (Array.isArray(errData.nombre)) {
          errMessage = errData.nombre[0];
        } else if (Array.isArray(errData.slug)) {
          errMessage = errData.slug[0];
        } else if (typeof errData.detail === 'string') {
          errMessage = errData.detail;
        }
      }
      
      setError(errMessage);
      toast.error(`Error: ${errMessage}`);
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <div className="flex min-h-[500px] items-center justify-center p-6">
        <LoadingSpinner />
      </div>
    );
  }

  return (
    <div className="mx-auto w-full max-w-3xl">
      <AdminPageHeader
        title={isEditing ? `Editar categoría: ${categoryData.nombre}` : 'Nueva categoría'}
        back={
          <Link to="/admin-panel/categorias" className="inline-flex items-center gap-1.5 text-sm font-medium text-ink-soft hover:text-ink">
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            Volver a categorías
          </Link>
        }
      />

      {error && (
        <p role="alert" className={`${errorClass} mb-4 rounded-sm bg-danger-wash px-3 py-2`}>
          {error}
        </p>
      )}

      <form onSubmit={handleSubmit} className="rounded-md border border-line bg-sheet">
        <section className="p-6">
          <h2 className="mb-5 text-base font-bold text-ink">Información</h2>
          <div className="grid gap-5 sm:grid-cols-2">
            <AdminFormInput
              label="Nombre de la Categoría"
              name="nombre"
              value={categoryData.nombre}
              onChange={handleChange}
              error={null}
              placeholder="Ej: Alimentos, Juguetes"
              required
            />
            <AdminFormInput
              label="Slug de la Categoría (URL amigable)"
              name="slug"
              value={categoryData.slug}
              onChange={handleChange}
              error={null}
              placeholder="Ej: alimentos-perro"
            />
            <div className="sm:col-span-2">
              <AdminFormInput
                label="Descripción"
                name="descripcion"
                value={categoryData.descripcion}
                onChange={handleChange}
                textarea
                error={null}
                placeholder="Breve descripción de la categoría"
              />
            </div>
          </div>
        </section>

        <section className="border-t border-line p-6">
          <h2 className="mb-5 text-base font-bold text-ink">Visibilidad</h2>
          <AdminFormCheckbox
            label="Categoría Activa"
            name="is_active"
            checked={categoryData.is_active}
            onChange={handleChange}
          />
        </section>

        <div className="flex justify-end gap-2 border-t border-line p-6">
          <button
            type="button"
            onClick={() => navigate('/admin-panel/categorias')}
            className={btnSecondary}
            disabled={saving}
          >
            Cancelar
          </button>
          <button type="submit" className={btnPrimary} disabled={saving}>
            {saving ? <LoadingSpinner /> : (isEditing ? 'Guardar Cambios' : 'Crear Categoría')}
          </button>
        </div>
      </form>
    </div>
  );
}
