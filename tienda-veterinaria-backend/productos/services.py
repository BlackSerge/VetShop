
from __future__ import annotations
from typing import Optional
from decimal import Decimal
from django.db import transaction
from django.contrib.auth import get_user_model
from django.utils.text import slugify
from django.db.models import F, Max
from django.utils import timezone
import logging
import uuid

from .models import Categoria, Producto, ImagenProducto, Review
from .exceptions import (
    ProductNotFoundError,
    CategoryNotFoundError,
    InvalidPriceError,
    InvalidStockError,
    InsufficientStockError,
    DuplicateReviewError,
    InvalidRatingError,
    ImageUploadError,
    DuplicateCategoryError,
    StockBaseRequiredError,
    StockConflictError,
)
from . import selectors

logger = logging.getLogger(__name__)

CustomUser = get_user_model()


class CategoryService:

    @staticmethod
    @transaction.atomic
    def create_category(
        nombre: str,
        descripcion: str = "",
        slug: Optional[str] = None,
        parent_id: Optional[int] = None,
    ) -> Categoria:
       
        if selectors.category_exists(nombre=nombre):
            raise DuplicateCategoryError("nombre", nombre)

      
        if not slug:
            slug = slugify(nombre)
        else:
            slug = slugify(slug)

        if selectors.category_exists(slug=slug):
            raise DuplicateCategoryError("slug", slug)

       
        parent = None
        if parent_id:
            parent = selectors.get_category_by_id(parent_id)
            if not parent:
                raise CategoryNotFoundError(f"parent_id={parent_id}")

        category = Categoria.objects.create(
            nombre=nombre,
            slug=slug,
            descripcion=descripcion,
            parent=parent,
            is_active=True,
        )

        return category

    @staticmethod
    @transaction.atomic
    def update_category(
        category_id: int,
        nombre: Optional[str] = None,
        descripcion: Optional[str] = None,
        slug: Optional[str] = None,
        is_active: Optional[bool] = None,
    ) -> Categoria:
        
        category = selectors.get_category_by_id(category_id)
        if not category:
            raise CategoryNotFoundError(f"id={category_id}")

        if nombre and nombre != category.nombre:
            if selectors.category_exists(nombre=nombre):
                raise DuplicateCategoryError("nombre", nombre)
            category.nombre = nombre

        if slug:
            slug = slugify(slug)
            if slug != category.slug and selectors.category_exists(slug=slug):
                raise DuplicateCategoryError("slug", slug)
            category.slug = slug

        if descripcion is not None:
            category.descripcion = descripcion

        if is_active is not None:
            category.is_active = is_active

        category.save()
        return category


class ProductService:

    @staticmethod
    def validate_price(price: Decimal | float) -> None:
        
        try:
            price_val = Decimal(str(price))
            if price_val <= 0:
                raise InvalidPriceError(price)
        except (ValueError, TypeError):
            raise InvalidPriceError(price)

    @staticmethod
    def validate_stock(stock: int) -> None:
       
        if not isinstance(stock, int) or stock < 0:
            raise InvalidStockError(stock)

    @staticmethod
    @transaction.atomic
    def create_product(
        nombre: str,
        precio: Decimal | float,
        categoria_id: Optional[int] = None,
        descripcion_corta: str = "",
        descripcion_larga: str = "",
        precio_oferta: Optional[Decimal | float] = None,
        stock: int = 0,
        marca: Optional[str] = None,
        tipo_mascota: Optional[str] = None,
        is_featured: bool = False,
    ) -> Producto:
      
        ProductService.validate_price(precio)
        ProductService.validate_stock(stock)

        if precio_oferta:
            ProductService.validate_price(precio_oferta)

        categoria = None
        if categoria_id:
            categoria = selectors.get_category_by_id(categoria_id)
            if not categoria:
                raise CategoryNotFoundError(f"id={categoria_id}")

        slug = slugify(nombre)
        if selectors.product_exists(slug=slug):
        
            slug = f"{slug}-{str(uuid.uuid4().hex)[:6]}"

        product = Producto.objects.create(
            nombre=nombre,
            slug=slug,
            descripcion_corta=descripcion_corta,
            descripcion_larga=descripcion_larga,
            precio=Decimal(str(precio)),
            precio_oferta=Decimal(str(precio_oferta)) if precio_oferta else None,
            categoria=categoria,
            stock=stock,
            marca=marca,
            tipo_mascota=tipo_mascota,
            is_featured=is_featured,
            is_active=True,
        )

        return product

    @staticmethod
    @transaction.atomic
    def update_product(
        product_id: int,
        nombre: Optional[str] = None,
        precio: Optional[Decimal | float] = None,
        precio_oferta: Optional[Decimal | float] = None,
        descripcion_corta: Optional[str] = None,
        descripcion_larga: Optional[str] = None,
        stock: Optional[int] = None,
        marca: Optional[str] = None,
        tipo_mascota: Optional[str] = None,
        categoria_id: Optional[int] = None,
        is_featured: Optional[bool] = None,
        is_active: Optional[bool] = None,
        expected_stock: Optional[int] = None,
    ) -> Producto:
        
        product = selectors.get_product_by_id(product_id)
        if not product:
            raise ProductNotFoundError(f"id={product_id}")
        # Primero el stock: si hay conflicto, no se guarda nada de la petición.
        ProductService.change_stock(product_id, stock, expected_stock)

        if precio is not None:
            ProductService.validate_price(precio)
            product.precio = Decimal(str(precio))

        if precio_oferta is not None:
            if precio_oferta:
                ProductService.validate_price(precio_oferta)
                product.precio_oferta = Decimal(str(precio_oferta))
            else:
                product.precio_oferta = None

        if categoria_id is not None:
            if categoria_id:
                categoria = selectors.get_category_by_id(categoria_id)
                if not categoria:
                    raise CategoryNotFoundError(f"id={categoria_id}")
                product.categoria = categoria
            else:
                product.categoria = None

        if nombre is not None:
            product.nombre = nombre
        if descripcion_corta is not None:
            product.descripcion_corta = descripcion_corta
        if descripcion_larga is not None:
            product.descripcion_larga = descripcion_larga
        if marca is not None:
            product.marca = marca
        if tipo_mascota is not None:
            product.tipo_mascota = tipo_mascota
        if is_featured is not None:
            product.is_featured = is_featured
        if is_active is not None:
            product.is_active = is_active

        # Nunca la columna `stock`: el valor leído al cargar el producto pisaría una venta concurrente.
        product.save(update_fields=[f.name for f in product._meta.concrete_fields if f.name not in ("id", "stock")])
        product.refresh_from_db(fields=["stock"])
        return product

    @staticmethod
    def change_stock(product_id: int, stock: Optional[int], expected_stock: Optional[int]) -> None:
        """Ajuste absoluto del stock con concurrencia optimista: solo si sigue valiendo lo que se cargó.

        `stock == expected_stock` significa que no se quiso cambiar. Sin `expected_stock` solo se admite el valor actual
        (un panel antiguo que reenvía el stock sin tocarlo); cualquier cambio sin base se rechaza.
        """
        if stock is None:
            return
        ProductService.validate_stock(stock)
        if expected_stock is None:
            if not Producto.objects.filter(pk=product_id, stock=stock).exists():
                raise StockBaseRequiredError()
            return
        if stock == expected_stock:
            return
        if not Producto.objects.filter(pk=product_id, stock=expected_stock).update(stock=stock, updated_at=timezone.now()):
            raise StockConflictError()

    @staticmethod
    def decrease_stock(product_id: int, quantity: int) -> Producto:
        """Descuento atómico: la fila se bloquea en el UPDATE y el stock nunca queda negativo."""
        if quantity <= 0:
            raise InvalidStockError(quantity)
        updated = Producto.objects.filter(pk=product_id, stock__gte=quantity).update(
            stock=F("stock") - quantity, updated_at=timezone.now()
        )
        product = Producto.objects.filter(pk=product_id).first()
        if product is None:
            raise ProductNotFoundError(f"id={product_id}")
        if not updated:
            raise InsufficientStockError(product.nombre, available=product.stock, requested=quantity)
        return product

    @staticmethod
    def increase_stock(product_id: int, quantity: int) -> Producto:
        if quantity <= 0:
            raise InvalidStockError(quantity)
        updated = Producto.objects.filter(pk=product_id).update(
            stock=F("stock") + quantity, updated_at=timezone.now()
        )
        if not updated:
            raise ProductNotFoundError(f"id={product_id}")
        return Producto.objects.get(pk=product_id)

    @staticmethod
    def _require_ascending(lines) -> None:
        ids = [product_id for product_id, _ in lines]
        if ids != sorted(set(ids)):
            raise ValueError("Las líneas de stock deben ir ordenadas por id de producto ascendente y sin repetir")

    @staticmethod
    def decrease_stock_ordered(lines) -> None:
        """`lines`: [(product_id, cantidad)] por id ascendente: cada UPDATE bloquea su fila, así que el orden evita interbloqueos."""
        ProductService._require_ascending(lines)
        for product_id, quantity in lines:
            ProductService.decrease_stock(product_id, quantity)

    @staticmethod
    def increase_stock_ordered(lines) -> None:
        ProductService._require_ascending(lines)
        for product_id, quantity in lines:
            ProductService.increase_stock(product_id, quantity)


class ReviewService:
  
    @staticmethod
    def validate_rating(rating: int) -> None:
        
        if not isinstance(rating, int) or rating < 1 or rating > 5:
            raise InvalidRatingError(rating)

    @staticmethod
    @transaction.atomic
    def create_review(
        user_id: int,
        product_id: int,
        rating: int,
        comment: str = "",
    ) -> Review:
      
        ReviewService.validate_rating(rating)

        product = selectors.get_product_by_id(product_id)
        if not product:
            raise ProductNotFoundError(f"id={product_id}")

        if selectors.user_has_reviewed_product(user_id, product_id):
            raise DuplicateReviewError(product.nombre)

        user = CustomUser.objects.get(id=user_id)
        review = Review.objects.create(
            user=user,
            product=product,
            rating=rating,
            comment=comment,
        )

        return review

    @staticmethod
    @transaction.atomic
    def update_review(
        review_id: int,
        rating: Optional[int] = None,
        comment: Optional[str] = None,
    ) -> Review:
      
        review = Review.objects.filter(id=review_id).first()
        if not review:
            raise ProductNotFoundError(f"review_id={review_id}")

        if rating is not None:
            ReviewService.validate_rating(rating)
            review.rating = rating

        if comment is not None:
            review.comment = comment

        review.save()
        return review


class ImageService:
  
    @staticmethod
    def get_next_image_order(product_id: int) -> int:
        max_order = ImagenProducto.objects.filter(
            producto_id=product_id
        ).aggregate(Max('order'))['order__max']

        return 0 if max_order is None else max_order + 1

    @staticmethod
    @transaction.atomic
    def upload_image(
        product_id: int,
        imagen,
        alt_text: str = "",
        is_feature: bool = False,
    ) -> ImagenProducto:
       
        try:
            product = selectors.get_product_by_id(product_id)
            if not product:
                raise ProductNotFoundError(f"id={product_id}")

            if is_feature:
                ImagenProducto.objects.filter(
                    producto=product,
                    is_feature=True
                ).update(is_feature=False)

            order = ImageService.get_next_image_order(product_id)

            image = ImagenProducto.objects.create(
                producto=product,
                imagen=imagen,
                alt_text=alt_text,
                is_feature=is_feature,
                order=order,
            )

            return image

        except ProductNotFoundError:
            raise
        except Exception as e:
            logger.exception("No se pudo guardar la imagen del producto %s", product_id)
            raise ImageUploadError("No se pudo subir la imagen") from e

    @staticmethod
    @transaction.atomic
    def update_image(
        image_id: int,
        alt_text: Optional[str] = None,
        is_feature: Optional[bool] = None,
        order: Optional[int] = None,
    ) -> ImagenProducto:
        
        image = ImagenProducto.objects.filter(id=image_id).first()
        if not image:
            raise ImageUploadError(f"Imagen {image_id} no encontrada")

        if alt_text is not None:
            image.alt_text = alt_text

        if is_feature and is_feature != image.is_feature:
      
            ImagenProducto.objects.filter(
                producto=image.producto,
                is_feature=True,
            ).exclude(pk=image.pk).update(is_feature=False)
            image.is_feature = is_feature

        if order is not None:
            image.order = order

        image.save()
        return image
