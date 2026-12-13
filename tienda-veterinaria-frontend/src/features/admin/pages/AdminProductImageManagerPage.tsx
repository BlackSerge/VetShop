import { useState, useEffect, useCallback, ChangeEvent, FormEvent } from 'react';
import { useParams, Link } from 'react-router-dom';
import { toast } from 'react-toastify';
import { ArrowLeft, Trash2 } from 'lucide-react';
import adminService from '../services/adminService';
import { getErrorMessage } from '@/utils/errorHandler';
import { LoadingSpinner } from '@/shared';
import ImageUploader from '../components/ImageUploader';
import AdminFormInput from '../components/AdminFormInput';
import AdminPageHeader from '../components/AdminPageHeader';
import { plateFor, isSampleImage } from '@/features/products/plates';
import { ConfirmModal } from '@/shared';
import type { ProductoCreateUpdate, ImagenProductoAdmin } from '../types';

interface ProductWithImages extends ProductoCreateUpdate {
  imagenes?: ImagenProductoAdmin[];
}

export default function AdminProductImageManagerPage(): React.JSX.Element {
  const { slug } = useParams<{ slug?: string }>();

  const [product, setProduct] = useState<ProductWithImages | null>(null);
  const [featuredImage, setFeaturedImage] = useState<ImagenProductoAdmin | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const [newImageFile, setNewImageFile] = useState<File | null>(null);
  const [newImageAltText, setNewImageAltText] = useState<string>('');
  const [isUploading, setIsUploading] = useState<boolean>(false);
  const [isModalOpen, setIsModalOpen] = useState<boolean>(false);
  const [imageToDelete, setImageToDelete] = useState<ImagenProductoAdmin | null>(null);

  const btnPrimary =
    'inline-flex h-10 items-center justify-center gap-2 rounded-sm bg-brand px-4 text-sm font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover disabled:cursor-not-allowed disabled:bg-sunken disabled:text-ink-faint';
  const btnDangerOutline =
    'inline-flex h-9 items-center justify-center gap-2 rounded-sm border border-line-strong px-3 text-sm font-semibold text-danger transition-colors duration-200 hover:bg-danger-wash';

  const fetchProductAndImage = useCallback(async (): Promise<void> => {
    if (!slug) return;
    setLoading(true);
    try {
      // Fetch product and images in parallel
      const [productData, imagesResponse] = await Promise.all([
        adminService.getProduct(slug),
        adminService.getProductImages(slug)
      ]);
      
      // Combine product data with images
      const productWithImages: ProductWithImages = {
        ...productData,
        imagenes: imagesResponse.results || []
      };
      
      setProduct(productWithImages);
      
      const images = productWithImages.imagenes || [];
      let mainImg = images.find((img: ImagenProductoAdmin) => img.is_feature);
      if (!mainImg && images.length > 0) {
          mainImg = images.sort((a: ImagenProductoAdmin, b: ImagenProductoAdmin) => b.id - a.id)[0];
      }
      setFeaturedImage(mainImg || null);

    } catch (err) {
      console.error("Error fetching product:", err);
      setError("No se pudo cargar el producto.");
    } finally {
      setLoading(false);
    }
  }, [slug]);

  useEffect(() => {
    fetchProductAndImage();
  }, [fetchProductAndImage]);

  const handleUploadImage = async (e: FormEvent<HTMLFormElement>): Promise<void> => {
    e.preventDefault();
    
    if (!newImageFile) {
      toast.error("Selecciona una imagen.");
      return;
    }
    
    if (!product?.id) {
      toast.error("Error de ID.");
      return;
    }

    setIsUploading(true);
    try {
      const formData = new FormData();
      formData.append('imagen', newImageFile);
      formData.append('producto', String(product.id));
      formData.append('is_feature', 'true');
      
      if (newImageAltText) formData.append('alt_text', newImageAltText);

      await adminService.uploadProductImage(formData);
      toast.success("Imagen actualizada correctamente");
      
      setNewImageFile(null);
      setNewImageAltText('');
      await fetchProductAndImage(); 
      
    } catch (err) {
      console.error(err);
      toast.error(getErrorMessage(err));
    } finally {
      setIsUploading(false);
    }
  };

  const handleDeleteClick = (image: ImagenProductoAdmin | null): void => {
    if (!image) return;
    setImageToDelete(image);
    setIsModalOpen(true);
  };

  const confirmDeleteImage = async () => {
    if (imageToDelete) {
      try {
        await adminService.deleteProductImage(imageToDelete.id);
        toast.success("Imagen eliminada.");
        setFeaturedImage(null); 
        await fetchProductAndImage(); 
      } catch {
        toast.error("Error al eliminar imagen.");
      } finally {
        setIsModalOpen(false);
        setImageToDelete(null);
      }
    }
  };

  if (loading) return <div className="flex justify-center p-12"><LoadingSpinner /></div>;
  if (error) return <p role="alert" className="p-6 text-danger">{error}</p>;
  if (!product) return <p className="p-6 text-ink-soft">Producto no encontrado.</p>;

  const currentUrl = featuredImage?.imagen || null;
  const sample = isSampleImage(currentUrl);
  const plate = plateFor(product.categoria_info?.slug ?? product.slug);

  return (
    <div className="mx-auto w-full max-w-3xl">
      <AdminPageHeader
        title="Imagen del producto"
        description={product.nombre}
        back={
          <Link to="/admin-panel/productos" className="inline-flex items-center gap-1.5 text-sm font-medium text-ink-soft hover:text-ink">
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            Volver a productos
          </Link>
        }
      />

      <div className="rounded-md border border-line bg-sheet">
        <section className="p-6">
          <h2 className="mb-5 text-base font-bold text-ink">Imagen principal actual</h2>

          <div
            className={`flex aspect-[4/3] w-full items-center justify-center overflow-hidden rounded-sm border border-line ${
              currentUrl ? (sample ? plate.bgClass : 'bg-sunken') : 'border-dashed bg-sunken'
            }`}
          >
            {currentUrl ? (
              <img
                src={currentUrl}
                alt={featuredImage?.alt_text || 'Imagen del producto'}
                className={`h-full w-full ${sample ? 'object-cover' : 'object-contain'}`}
              />
            ) : (
              <p className="px-6 text-center text-sm text-ink-soft">Este producto no tiene imagen. Sube una desde el formulario de abajo.</p>
            )}
          </div>

          {currentUrl && (
            <div className="mt-3 flex items-center justify-between gap-3">
              <div className="min-w-0">
                <p className="truncate text-sm font-medium text-ink">{currentUrl.split('/').pop()}</p>
                <p className="truncate text-sm text-ink-soft">
                  {sample ? 'Imagen de ejemplo del catálogo de demostración' : featuredImage?.alt_text || 'Sin descripción'}
                </p>
              </div>
              <button type="button" onClick={() => handleDeleteClick(featuredImage)} className={btnDangerOutline}>
                <Trash2 className="h-4 w-4" aria-hidden="true" />
                Eliminar
              </button>
            </div>
          )}
        </section>

        <form onSubmit={handleUploadImage} className="border-t border-line p-6">
          <h2 className="mb-5 text-base font-bold text-ink">Cambiar imagen</h2>
          <div className="space-y-5">
            <ImageUploader
              onImageSelect={setNewImageFile}
              onImageRemove={() => setNewImageFile(null)}
              currentImageUrl={currentUrl}
              label="Seleccionar nuevo archivo"
              error={null}
            />

            <AdminFormInput
              label="Texto Alternativo (SEO)"
              name="alt_text"
              value={newImageAltText}
              onChange={(e: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setNewImageAltText(e.target.value)}
              placeholder="Descripción de la imagen..."
            />
          </div>

          <div className="mt-6 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-sm text-ink-soft">Al subir una nueva imagen, esta reemplazará a la actual.</p>
            <button type="submit" className={btnPrimary} disabled={isUploading || !newImageFile}>
              {isUploading ? <LoadingSpinner /> : 'Subir imagen'}
            </button>
          </div>
        </form>
      </div>

      <ConfirmModal
        isOpen={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        onConfirm={confirmDeleteImage}
        message="¿Estás seguro de que quieres eliminar la imagen actual? El producto se quedará sin foto."
      />
    </div>
  );
}
