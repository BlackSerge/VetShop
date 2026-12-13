import { useState, useEffect, ChangeEvent, FormEvent } from 'react';
import { isAxiosError } from 'axios';
import { useParams, useNavigate, Link } from 'react-router-dom';
import { toast } from 'react-toastify';
import adminService from '../services/adminService';
import { ArrowLeft } from 'lucide-react';
import AdminPageHeader from '../components/AdminPageHeader';
import { errorClass } from '../components/fieldStyles';
import AdminFormInput from '../components/AdminFormInput';
import AdminFormSelect from '../components/AdminFormSelect';
import AdminFormCheckbox from '../components/AdminFormCheckbox';
import { LoadingSpinner } from '@/shared';
import type { ProductFormState, ProductSubmitData, SelectOption, FormError, Categoria } from '../types';

const PET_TYPE_OPTIONS: SelectOption[] = [
  { value: '', label: '— Seleccionar —' },
  { value: 'perro', label: 'Perro' },
  { value: 'gato', label: 'Gato' },
  { value: 'ave', label: 'Ave' },
  { value: 'roedor', label: 'Roedor' },
  { value: 'reptil', label: 'Reptil' },
  { value: 'otros', label: 'Otros' },
];

export default function AdminProductFormPage(): React.JSX.Element {
  const { slug } = useParams<{ slug?: string }>();
  const navigate = useNavigate();

  const [productData, setProductData] = useState<ProductFormState>({
    nombre: '',
    descripcion_corta: '',
    descripcion_larga: '',
    precio: '',
    precio_oferta: '',
    categoria: '',
    sku: '',
    stock: '',
    is_active: true,
    is_featured: false,
    marca: '',
    tipo_mascota: '',
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  // Stock con el que se cargó el producto: el backend solo aplica un cambio si el stock sigue valiendo eso.
  const [originalStock, setOriginalStock] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [categoriesOptions, setCategoriesOptions] = useState<SelectOption[]>([]);

  const isEditing = !!slug;

  const btnPrimary =
    'inline-flex h-10 items-center justify-center gap-2 rounded-sm bg-brand px-4 text-sm font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover disabled:cursor-not-allowed disabled:bg-sunken disabled:text-ink-faint';
  const btnSecondary =
    'inline-flex h-10 items-center justify-center gap-2 rounded-sm border border-line-strong px-4 text-sm font-semibold text-ink transition-colors duration-200 hover:bg-sunken disabled:cursor-not-allowed disabled:opacity-60';

  useEffect(() => {
    const fetchData = async (): Promise<void> => {
      try {
        const allCategoriesResponse = await adminService.getCategories();
        const categoriesData = allCategoriesResponse.results || [];
        const options: SelectOption[] = [
          { value: '', label: '— Seleccionar —' },
          ...categoriesData.map((cat: Categoria) => ({ value: cat.id, label: cat.nombre }))
        ];
        setCategoriesOptions(options);

        if (isEditing && slug) {
          const data = await adminService.getProduct(slug);
          setOriginalStock(Number(data.stock ?? 0));
          setProductData({
            nombre: data.nombre,
            descripcion_corta: data.descripcion_corta || '',
            descripcion_larga: data.descripcion_larga || '',
            precio: data.precio || '',
            precio_oferta: data.precio_oferta || '',
            categoria: data.categoria || '',
            sku: data.sku || '',
            stock: data.stock || '',
            is_active: data.is_active ?? true,
            is_featured: data.is_featured ?? false,
            marca: data.marca || '',
            tipo_mascota: data.tipo_mascota || '',
          });
        }
      } catch (err) {
        console.error("Error fetching product data:", err);
        setError("No se pudo cargar el producto o las opciones.");
        toast.error("Error al cargar datos.");
      } finally {
        setLoading(false);
      }
    };

    fetchData();
  }, [slug, isEditing]);

  const handleChange = (e: ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>): void => {
    const { name, type } = e.target;
    const value = type === 'checkbox' ? (e.target as HTMLInputElement).checked : e.target.value;

    setProductData(prev => ({
      ...prev,
      [name]: value,
    }));
  };

  const handleSubmit = async (e: FormEvent<HTMLFormElement>): Promise<void> => {
    e.preventDefault();
    setSaving(true);
    setError(null);

    const dataToSend: ProductSubmitData = {
      nombre: productData.nombre,
      descripcion_corta: productData.descripcion_corta,
      descripcion_larga: productData.descripcion_larga,
      precio: String(productData.precio), 
      precio_oferta: productData.precio_oferta ? String(productData.precio_oferta) : null,
      categoria: 
        productData.categoria === '' || productData.categoria === '0' || productData.categoria === null
          ? null
          : Number(productData.categoria),
      sku: productData.sku,
      stock: Number(productData.stock), 
      ...(isEditing && originalStock !== null ? { expected_stock: originalStock } : {}),
      is_active: productData.is_active,
      is_featured: productData.is_featured,
      marca: productData.marca,
      tipo_mascota: productData.tipo_mascota,
    };

    try {
      if (isEditing && slug) {
        await adminService.updateProduct(slug, dataToSend);
        toast.success("Producto actualizado con éxito!");
      } else {
        await adminService.createProduct(dataToSend);
        toast.success("Producto creado con éxito!");
      }
      navigate('/admin-panel/productos');
    } catch (err) {
      const errMessages = isAxiosError<FormError>(err) ? err.response?.data : undefined;
      console.error("Error saving product:", errMessages || (err instanceof Error ? err.message : err));
      let displayError = "Error al guardar el producto.";
      
      if (errMessages) {
        if (Array.isArray(errMessages.nombre)) {
          displayError = `Nombre: ${errMessages.nombre[0]}`;
        } else if (Array.isArray(errMessages.precio)) {
          displayError = `Precio: ${errMessages.precio[0]}`;
        } else if (Array.isArray(errMessages.stock)) {
          displayError = `Stock: ${errMessages.stock[0]}`;
        } else if (Array.isArray(errMessages.sku)) {
          displayError = `SKU: ${errMessages.sku[0]}`;
        } else if (errMessages.detail) {
          displayError = errMessages.detail;
        }
      }
      setError(displayError);
      toast.error(`Error: ${displayError}`);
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
        title={isEditing ? `Editar producto: ${productData.nombre}` : 'Nuevo producto'}
        back={
          <Link to="/admin-panel/productos" className="inline-flex items-center gap-1.5 text-sm font-medium text-ink-soft hover:text-ink">
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            Volver a productos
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
          <div className="space-y-5">
            <AdminFormInput
              label="Nombre del Producto"
              name="nombre"
              value={productData.nombre}
              onChange={handleChange}
              placeholder="Ej: Alimento para cachorros"
              required
            />
            <AdminFormInput
              label="Descripción Corta"
              name="descripcion_corta"
              value={productData.descripcion_corta}
              onChange={handleChange}
              textarea
              placeholder="Breve resumen del producto"
            />
            <AdminFormInput
              label="Descripción Larga"
              name="descripcion_larga"
              value={productData.descripcion_larga}
              onChange={handleChange}
              textarea
              placeholder="Descripción completa del producto"
            />
          </div>
        </section>

        <section className="border-t border-line p-6">
          <h2 className="mb-5 text-base font-bold text-ink">Precio y stock</h2>
          <div className="grid gap-5 sm:grid-cols-2">
            <AdminFormInput
              label="Precio"
              name="precio"
              type="number"
              value={productData.precio}
              onChange={handleChange}
              placeholder="0.00"
              step="0.01"
              required
            />
            <AdminFormInput
              label="Precio de Oferta (opcional)"
              name="precio_oferta"
              type="number"
              value={productData.precio_oferta ?? ''}
              onChange={handleChange}
              placeholder="0.00"
              step="0.01"
            />
            <AdminFormInput
              label="Stock"
              name="stock"
              type="number"
              value={productData.stock}
              onChange={handleChange}
              placeholder="0"
              required
            />
            <AdminFormInput
              label="SKU (código de stock, opcional)"
              name="sku"
              value={productData.sku}
              onChange={handleChange}
              placeholder="SKU-12345"
            />
          </div>
        </section>

        <section className="border-t border-line p-6">
          <h2 className="mb-5 text-base font-bold text-ink">Clasificación</h2>
          <div className="grid gap-5 sm:grid-cols-2">
            <AdminFormSelect
              label="Categoría"
              name="categoria"
              options={categoriesOptions}
              value={productData.categoria ?? ''}
              onChange={handleChange}
            />
            <AdminFormSelect
              label="Tipo de Mascota"
              name="tipo_mascota"
              options={PET_TYPE_OPTIONS}
              value={productData.tipo_mascota}
              onChange={handleChange}
            />
            <AdminFormInput
              label="Marca (opcional)"
              name="marca"
              value={productData.marca}
              onChange={handleChange}
              placeholder="Ej: Purina, Royal Canin"
            />
          </div>
        </section>

        <section className="border-t border-line p-6">
          <h2 className="mb-5 text-base font-bold text-ink">Visibilidad</h2>
          <div className="grid gap-5 sm:grid-cols-2">
            <AdminFormCheckbox
              label="Producto Activo"
              name="is_active"
              checked={productData.is_active}
              onChange={handleChange}
            />
            <AdminFormCheckbox
              label="Producto Destacado"
              name="is_featured"
              checked={productData.is_featured}
              onChange={handleChange}
            />
          </div>
        </section>

        <div className="flex justify-end gap-2 border-t border-line p-6">
          <button
            type="button"
            onClick={() => navigate('/admin-panel/productos')}
            className={btnSecondary}
            disabled={saving}
          >
            Cancelar
          </button>
          <button type="submit" className={btnPrimary} disabled={saving}>
            {saving ? <LoadingSpinner /> : (isEditing ? 'Guardar Cambios' : 'Crear Producto')}
          </button>
        </div>
      </form>
    </div>
  );
}
