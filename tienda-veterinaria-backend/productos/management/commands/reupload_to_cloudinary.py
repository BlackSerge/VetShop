from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from operaciones.exceptions import OperationsFrozenError
from operaciones.freeze import State, assert_writes_allowed, read_state
from cloudinary.uploader import upload
from productos.models import ImagenProducto
import os

class Command(BaseCommand):
    help = "Sube todas las imágenes de productos a Cloudinary y actualiza sus URLs"

    def handle(self, *args, **kwargs):
        if read_state() != State.OFF:
            raise CommandError("Operaciones congeladas: no se modifican imágenes (estado %s)" % read_state())
        imagenes = ImagenProducto.objects.all()
        total = imagenes.count()
        self.stdout.write(f"Encontradas {total} imágenes. Iniciando migración...")

        for img in imagenes:
            if not img.imagen:
                continue

            try:
                local_path = img.imagen.path

                if not os.path.exists(local_path):
                    self.stdout.write(f"Archivo no encontrado: {local_path}")
                    continue

                result = upload(local_path, folder="productos")
                
                img.imagen = result["secure_url"]
                with transaction.atomic():
                    assert_writes_allowed()
                    img.save(update_fields=['imagen'])

                self.stdout.write(f"[{img.id}] Subido y actualizado: {img.imagen}")

            except OperationsFrozenError as e:
                raise CommandError(f"Operaciones congeladas durante el proceso ({e.state}): detenido en la imagen {img.id}")
            except Exception as e:
                self.stdout.write(f"[{img.id}] Error: {e}")

