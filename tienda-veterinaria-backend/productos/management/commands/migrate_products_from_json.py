from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from operaciones.exceptions import OperationsFrozenError
from operaciones.freeze import State, assert_writes_allowed, read_state
import json
import shutil
from pathlib import Path
from django.utils.text import slugify
from productos.models import Producto, Categoria, ImagenProducto
from django.conf import settings

class Command(BaseCommand):
    help = 'Migra productos desde archivos JSON locales'

    def add_arguments(self, parser):
        parser.add_argument(
            '--overwrite-stock', action='store_true',
            help='Sobrescribe también el stock de los productos que ya existen (por defecto solo se fija al crearlos)',
        )
        parser.add_argument(
            '--media-base-url', default='http://localhost:8000',
            help='URL desde la que se sirven los archivos de MEDIA_ROOT en local (por defecto http://localhost:8000)',
        )

    def handle(self, *args, **options):
        self.overwrite_stock = options['overwrite_stock']
        self.media_base_url = options['media_base_url'].rstrip('/')
        if read_state() != State.OFF:
            raise CommandError("Operaciones congeladas: no se importan productos (estado %s)" % read_state())

        data_dir = Path(settings.BASE_DIR) / 'backend' / 'data' / 'products_db'
        
        if not data_dir.exists():
            self.stdout.write(self.style.ERROR(f'Directorio no encontrado: {data_dir}'))
            return

        json_files = list(data_dir.glob('*.json'))
        if not json_files:
            self.stdout.write(self.style.ERROR('No se encontraron archivos JSON en data/products_db'))
            return

        self.copy_seed_images(data_dir / 'images')

        todos_file = data_dir / 'productos_todos.json'
        files_to_process = [todos_file] if todos_file.exists() else json_files

        for json_file in files_to_process:
            self.stdout.write(f'Procesando {json_file.name}...')
            try:
                with open(json_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    
                    products_list = []
                    if isinstance(data, dict) and 'results' in data:
                        products_list = data['results']
                    elif isinstance(data, list):
                        products_list = data
                    else:
                        self.stdout.write(self.style.WARNING(f'Formato inesperado en {json_file.name}'))
                        continue

                    for item in products_list:
                        self.process_product(item)
            except CommandError:
                raise
            except Exception as e:
                self.stdout.write(self.style.ERROR(f'Error procesando {json_file.name}: {e}'))

        self.stdout.write(self.style.SUCCESS('✅ Migración completada con éxito'))

    # Las imágenes de ejemplo solo existen en desarrollo: se copian a MEDIA_ROOT y se enlazan por URL absoluta
    # (ImagenProducto.imagen es un CloudinaryField, que en producción guarda el public_id de Cloudinary).
    # Con DEBUG desactivado no se toca ninguna imagen, para no mezclar URLs locales con las de Cloudinary.
    def copy_seed_images(self, images_dir):
        if not settings.DEBUG or not images_dir.is_dir():
            return
        target = Path(settings.MEDIA_ROOT) / 'seed'
        target.mkdir(parents=True, exist_ok=True)
        for source in images_dir.iterdir():
            if source.is_file():
                shutil.copyfile(source, target / source.name)

    def attach_images(self, producto, images):
        if not settings.DEBUG or not images or producto.imagenes.exists():
            return
        for position, image in enumerate(images, start=1):
            name = Path(image.get('imagen') or '').name
            if not name:
                continue
            ImagenProducto.objects.create(
                producto=producto,
                imagen=f"{self.media_base_url}{settings.MEDIA_URL}seed/{name}",
                alt_text=image.get('alt_text', ''),
                is_feature=image.get('is_feature', False),
                order=image.get('order', position),
            )

    def process_product(self, item):
        try:
            sku = item.get('sku')
            if not sku:
                sku = f"GEN-{slugify(item.get('nombre'))[:10].upper()}"

            # Toda escritura debe ir dentro de este bloque, después de la comprobación con FOR SHARE.
            with transaction.atomic():
                assert_writes_allowed()

                cat_data = item.get('categoria_info')
                categoria = None
                if cat_data:
                    categoria, _ = Categoria.objects.get_or_create(
                        slug=cat_data.get('slug') or slugify(cat_data.get('nombre')),
                        defaults={
                            'nombre': cat_data.get('nombre'),
                            'is_active': cat_data.get('is_active', True),
                            'descripcion': cat_data.get('descripcion', '')
                        }
                    )

                defaults = {
                    'nombre': item.get('nombre'),
                    'slug': item.get('slug') or slugify(item.get('nombre')),
                    'descripcion_corta': item.get('descripcion_corta', ''),
                    'descripcion_larga': item.get('descripcion_larga', ''),
                    'precio': item.get('precio', '0.00'),
                    'precio_oferta': item.get('precio_oferta'),
                    'is_active': item.get('is_active', True),
                    'is_featured': item.get('is_featured', False),
                    'marca': item.get('marca'),
                    'tipo_mascota': item.get('tipo_mascota', 'otros'),
                    'categoria': categoria
                }
                stock = {'stock': item.get('stock', 0)}
                # Sin --overwrite-stock, el stock de un producto existente no se toca: reflejaría ventas ya hechas.
                producto, created = Producto.objects.update_or_create(
                    sku=sku,
                    defaults={**defaults, **stock} if self.overwrite_stock else defaults,
                    create_defaults={**defaults, **stock},
                )
                self.attach_images(producto, item.get('imagenes'))

            status = "Creado" if created else "Actualizado"
            self.stdout.write(f'  - [{status}] Product: {producto.nombre} (SKU: {sku})')

        except OperationsFrozenError as e:
            raise CommandError(f"Operaciones congeladas durante la importación ({e.state}): importación detenida")
        except Exception as e:
            self.stdout.write(self.style.ERROR(f'Error al procesar producto {item.get("nombre")}: {e}'))
