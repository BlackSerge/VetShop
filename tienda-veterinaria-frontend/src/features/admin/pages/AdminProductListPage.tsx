import { useState, useEffect, useCallback } from 'react';
import { Link } from 'react-router-dom';
import { Edit, Trash2, Plus, Image as ImageIcon, Search } from 'lucide-react';
import { toast } from 'react-toastify';
import adminService from '../services/adminService';
import AdminTable from '../components/AdminTable';
import AdminPageHeader from '../components/AdminPageHeader';
import AdminPagination from '../components/AdminPagination';
import RowAction from '../components/RowAction';
import { fieldClass } from '../components/fieldStyles';
import { formatPrice } from '@/utils/format';
import { getErrorMessage } from '@/utils/errorHandler';
import { plateFor } from '@/features/products/plates';
import { ConfirmModal } from '@/shared';
import type { ProductoCreateUpdate, SelectOption, Categoria } from '../types';

interface ProductWithDisplay extends ProductoCreateUpdate {
  categoria_display_name?: string;
  precio_formateado?: string;
  nombre_text?: string; 
}

export default function AdminProductListPage(): React.JSX.Element {
  const [products, setProducts] = useState<ProductWithDisplay[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [productToDelete, setProductToDelete] = useState<ProductWithDisplay | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [filterCategory, setFilterCategory] = useState('');
  const [categoriesOptions, setCategoriesOptions] = useState<SelectOption[]>([]);
  const [currentPage, setCurrentPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [productsCount, setProductsCount] = useState(0);
  
  const PAGE_SIZE = 12;

  const fetchProducts = useCallback(async (): Promise<void> => {
    setLoading(true);
    try {
      const params = {
        page: currentPage,
        page_size: PAGE_SIZE,
        search: searchQuery || undefined,
        categoria: filterCategory === '' ? undefined : filterCategory,
      };

      const data = await adminService.getProducts(params);
      
      let productsArray: ProductWithDisplay[] = [];
      let totalCount = 0;

      if (data.results && Array.isArray(data.results)) {
        productsArray = data.results;
        totalCount = data.count || 0;
        setTotalPages(Math.ceil((data.count || 0) / PAGE_SIZE));
      } else if (Array.isArray(data)) {
        productsArray = data;
        totalCount = data.length;
        setTotalPages(1);
      }

      setProducts(productsArray);
      setProductsCount(totalCount);

    } catch (err) {
      console.error("Error fetching products:", err);
      setError("No se pudieron cargar los productos.");
      toast.error("Error al cargar productos.");
    } finally {
      setLoading(false);
    }
  }, [currentPage, searchQuery, filterCategory, PAGE_SIZE]);

  useEffect(() => {
    fetchProducts();
  }, [fetchProducts]);

  useEffect(() => {
    const fetchCategoriesOptions = async (): Promise<void> => {
      try {
        const response = await adminService.getCategories();
        const categoriesData = response.results || [];
        const options: SelectOption[] = [
          { value: '', label: 'Todas las categorías' },
          ...categoriesData.map((cat: Categoria) => ({ value: cat.slug || '', label: cat.nombre }))
        ];
        setCategoriesOptions(options);
      } catch (err) {
        console.error("Error fetching categories:", err);
      }
    };
    fetchCategoriesOptions();
  }, []);

  const handleDeleteClick = (product: ProductWithDisplay): void => {
    setProductToDelete(product);
    setIsModalOpen(true);
  };

  const confirmDelete = async (): Promise<void> => {
    if (!productToDelete?.slug) return;
    try {
      await adminService.deleteProduct(productToDelete.slug);
      toast.success(`Producto eliminado correctamente.`);
      fetchProducts();
    } catch (err) {
      console.error("Error deleting product:", err);
      toast.error(getErrorMessage(err));
    } finally {
      setIsModalOpen(false);
      setProductToDelete(null);
    }
  };

  const handlePageChange = (newPage: number): void => {
    if (newPage >= 1 && newPage <= totalPages) {
      setCurrentPage(newPage);
    }
  };

  const productHeaders = [
    { field: 'id', label: 'Nº' },
    { field: 'nombre', label: 'Producto' },
    { field: 'categoria_display_name', label: 'Categoría' },
    { field: 'precio_formateado', label: 'Precio' },
    { field: 'stock', label: 'Stock' },
    { field: 'is_active', label: 'Activo' },
  ];

  const renderProductActions = (row: Record<string, unknown>): React.JSX.Element | null => {
    const product = products.find(p => p.id === row.id);
    if (!product) return null;
    return (
      <>
        <RowAction label={`Editar ${product.nombre}`} icon={Edit} to={`/admin-panel/productos/edit/${product.slug}`} />
        <RowAction label={`Imágenes de ${product.nombre}`} icon={ImageIcon} to={`/admin-panel/productos/${product.slug}/imagenes`} />
        <RowAction label={`Eliminar ${product.nombre}`} icon={Trash2} tone="danger" onClick={() => handleDeleteClick(product)} />
      </>
    );
  };

  return (
    <div className="w-full">
      <AdminPageHeader
        title="Productos"
        description="Catálogo, precios y stock de la tienda."
        actions={
          <Link
            to="/admin-panel/productos/new"
            className="inline-flex h-10 items-center justify-center gap-2 rounded-sm bg-brand px-4 text-sm font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover"
          >
            <Plus className="h-4 w-4" aria-hidden="true" /> Nuevo producto
          </Link>
        }
      />

      {error && <div role="alert" className="mb-6 rounded-sm bg-danger-wash p-3 text-sm text-danger">{error}</div>}

      <div className="mb-5 flex flex-col gap-3 md:flex-row">
        <div className="relative flex-1">
          <label htmlFor="admin-product-search" className="sr-only">Buscar productos</label>
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-faint" aria-hidden="true" />
          <input
            id="admin-product-search"
            type="search"
            placeholder="Buscar por nombre, SKU o marca…"
            value={searchQuery}
            onChange={(e) => { setSearchQuery(e.target.value); setCurrentPage(1); }}
            className={`${fieldClass} h-10 pl-9`}
          />
        </div>
        <label htmlFor="admin-product-category" className="sr-only">Filtrar por categoría</label>
        <select
          id="admin-product-category"
          value={filterCategory}
          onChange={(e) => { setFilterCategory(e.target.value); setCurrentPage(1); }}
          className={`${fieldClass} h-10 md:w-64`}
        >
          {categoriesOptions.map(option => (
            <option key={option.value} value={option.value}>{option.label}</option>
          ))}
        </select>
      </div>

      <AdminTable
        headers={productHeaders}
        data={products.map(prod => {
          const stock = prod.stock || 0;
          const plate = plateFor(prod.categoria_info?.slug);
          const onSale = !!prod.precio_oferta && Number(prod.precio_oferta) < Number(prod.precio);
          return {
            id: prod.id,
            nombre: <span className="font-medium">{prod.nombre}</span>,
            nombre_text: prod.nombre,
            categoria_display_name: prod.categoria_info ? (
              <span className="inline-flex items-center gap-2 text-ink-soft">
                <span className={`h-2.5 w-2.5 rounded-[2px] ${plate.bgClass}`} aria-hidden="true" />
                {prod.categoria_info.nombre}
              </span>
            ) : null,
            precio_formateado: (
              <span className="tabular">
                {formatPrice(onSale ? prod.precio_oferta : prod.precio)}
                {onSale && <span className="ml-2 text-xs text-ink-faint line-through">{formatPrice(prod.precio)}</span>}
              </span>
            ),
            stock: <span className={`tabular font-semibold ${stock <= 0 ? 'text-danger' : stock < 5 ? 'text-warn' : 'text-ink'}`}>{stock}</span>,
            is_active: prod.is_active,
            is_featured: prod.is_featured,
            slug: prod.slug
          };
        })}
        renderRowActions={renderProductActions}
        isLoading={loading}
      />

      <AdminPagination
        page={currentPage}
        totalPages={totalPages}
        onChange={handlePageChange}
        summary={productsCount > 0 ? `${products.length} de ${productsCount} productos` : undefined}
      />

      <ConfirmModal
        isOpen={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        onConfirm={confirmDelete}
        title="Eliminar producto"
        confirmLabel="Eliminar"
        message={`¿Eliminar «${productToDelete?.nombre_text ?? productToDelete?.nombre}»? Esta acción no se puede deshacer.`}
      />
    </div>
  );
}
