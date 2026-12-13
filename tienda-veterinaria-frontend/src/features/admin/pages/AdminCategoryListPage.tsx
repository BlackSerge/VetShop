import { useState, useEffect } from 'react';
import { Plus, Pencil, Trash2 } from 'lucide-react';
import { toast } from 'react-toastify';
import adminService from '../services/adminService';
import AdminTable from '../components/AdminTable';
import AdminPageHeader from '../components/AdminPageHeader';
import RowAction from '../components/RowAction';
import { ConfirmModal } from '@/shared';
import { Link } from 'react-router-dom';
import { plateFor } from '@/features/products/plates';
import type { Categoria } from '../types';

export default function AdminCategoriesPage(): React.JSX.Element {
  const [categories, setCategories] = useState<Categoria[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [categoryToDelete, setCategoryToDelete] = useState<Categoria | null>(null);

  useEffect(() => {
    fetchCategories();
  }, []);

  const fetchCategories = async (): Promise<void> => {
    setIsLoading(true);
    try {
      const response = await adminService.getCategories();
      const data = response.results || [];
      setCategories(data);
    } catch (error) {
      console.error("Error fetching categories", error);
      toast.error("No se pudieron cargar las categorías.");
    } finally {
      setIsLoading(false);
    }
  };

  const handleDeleteClick = (category: Categoria): void => {
    setCategoryToDelete(category);
    setIsModalOpen(true);
  };

  const confirmDelete = async (): Promise<void> => {
    if (!categoryToDelete?.slug) return;
    try {
      await adminService.deleteCategory(categoryToDelete.slug);
      toast.success("Categoría eliminada correctamente.");
      fetchCategories();
    } catch (error) {
      console.error("Error deleting category", error);
      toast.error("No se pudo eliminar la categoría.");
    } finally {
      setIsModalOpen(false);
      setCategoryToDelete(null);
    }
  };

  const headers = [
    { label: "Nombre", field: "nombre" },
    { label: "Slug", field: "slug" },
    { label: "Activa", field: "is_active" },
  ];

  const tableData = categories.map((category) => {
    const plate = plateFor(category.slug);
    return {
      ...category,
      nombre: (
        <span className="inline-flex items-center gap-3">
          <span className={`h-3 w-3 shrink-0 rounded-[3px] ${plate.bgClass}`} aria-hidden="true" />
          <span className="tabular text-xs text-ink-faint">{String(plate.number).padStart(2, '0')}</span>
          <span className="font-medium">{category.nombre}</span>
        </span>
      ),
    };
  });

  const renderActions = (row: Record<string, unknown>): React.JSX.Element | null => {
    const category = categories.find(c => c.id === row.id);
    if (!category) return null;
    return (
      <>
        <RowAction label="Editar categoría" icon={Pencil} to={`/admin-panel/categorias/edit/${category.slug}`} />
        <RowAction label="Eliminar categoría" icon={Trash2} tone="danger" onClick={() => handleDeleteClick(category)} />
      </>
    );
  };

  return (
    <div className="w-full">
      <AdminPageHeader
        title="Categorías"
        description="Organiza los departamentos de la tienda"
        actions={
          <Link
            to="/admin-panel/categorias/new"
            className="inline-flex h-10 items-center justify-center gap-2 rounded-sm bg-brand px-4 text-sm font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover"
          >
            <Plus className="h-4 w-4" aria-hidden="true" /> Nueva categoría
          </Link>
        }
      />

      <AdminTable
        headers={headers}
        data={tableData}
        renderRowActions={renderActions}
        isLoading={isLoading}
      />

      <ConfirmModal
        isOpen={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        onConfirm={confirmDelete}
        title="Eliminar Categoría"
        message={`¿Estás seguro de que deseas eliminar la categoría "${categoryToDelete?.nombre}"? Esta acción no se puede deshacer.`}
      />
    </div>
  );
}
