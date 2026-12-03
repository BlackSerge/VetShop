from rest_framework import serializers
from rest_framework.exceptions import APIException
from .models import Categoria, Producto, ImagenProducto, Review
from django.utils.text import slugify

class CategoriaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Categoria
        fields = ['id', 'nombre', 'slug', 'descripcion', 'is_active']
        read_only_fields = [ 'created_at', 'updated_at']

def validate_slug(self, value):
       
        if value:
            return slugify(value)
        return value 

def create(self, validated_data):
       
        if not validated_data.get('slug') and validated_data.get('nombre'):
            validated_data['slug'] = slugify(validated_data['nombre'])
        elif not validated_data.get('slug'): 
            raise serializers.ValidationError({"slug": "El slug o el nombre son requeridos."})
        
        if Categoria.objects.filter(slug=validated_data['slug']).exists():
            raise serializers.ValidationError({"slug": "Ya existe una categoría con este slug."})

        return super().create(validated_data)

def update(self, instance, validated_data):
  
        if 'nombre' in validated_data and not validated_data.get('slug'):
            validated_data['slug'] = slugify(validated_data['nombre'])
        elif 'slug' in validated_data and not validated_data.get('slug'):

            if validated_data.get('nombre'): 
                validated_data['slug'] = slugify(validated_data['nombre'])
            else: 
                raise serializers.ValidationError({"slug": "El slug no puede estar vacío si el nombre no se proporciona."})

        
        if 'slug' in validated_data:
            if Categoria.objects.filter(slug=validated_data['slug']).exclude(pk=instance.pk).exists():
                raise serializers.ValidationError({"slug": "Ya existe otra categoría con este slug."})

        return super().update(instance, validated_data)        


class SimpleCategoriaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Categoria
        fields = ['id', 'nombre', 'slug'] 
        read_only_fields = ['id', 'nombre', 'slug'] 


class ImagenProductoSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImagenProducto
        fields = ['id', 'imagen', 'alt_text', 'is_feature', 'order']

    def to_representation(self, instance):
        representation = super().to_representation(instance)
        
        if instance.imagen:
            url = str(instance.imagen)
            
            if url.startswith('https://') or url.startswith('http://'):
                # CloudinaryField separa la extensión al leer de la base de datos y str() no la devuelve.
                extension = getattr(instance.imagen, 'format', None)
                representation['imagen'] = f'{url}.{extension}' if extension else url
            else:
           
                request = self.context.get('request')
                if request:
                    representation['imagen'] = request.build_absolute_uri(instance.imagen.url)
                else:
                    representation['imagen'] = instance.imagen.url

        return representation

    
class ReviewSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source='user.username', read_only=True)
    
    class Meta:
        model = Review
        fields = ('id', 'user_name', 'rating', 'comment', 'created_at')



class ProductoSerializer(serializers.ModelSerializer):
    categoria_info = SimpleCategoriaSerializer(source='categoria', read_only=True) # <--- USAR SimpleCategoriaSerializer
    imagenes = ImagenProductoSerializer(many=True, read_only=True)
    reviews = ReviewSerializer(many=True, read_only=True)
    rating_average = serializers.FloatField(read_only=True)
    review_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Producto
        fields = [
            'id', 'nombre', 'slug', 'descripcion_corta', 'descripcion_larga',
            'precio', 'precio_oferta', 'get_precio_actual', 'categoria',
            'categoria_info', 'sku', 'stock', 'is_active', 'is_featured',
            'created_at', 'updated_at', 'imagenes','marca', 'tipo_mascota',
            'rating_average', 'review_count', 'reviews' 
        ]
        read_only_fields = ['slug', 'created_at', 'updated_at', 'get_precio_actual']


class StockConflict(APIException):
    status_code = 409
    default_code = "stock_conflict"


class ProductoCreateUpdateSerializer(serializers.ModelSerializer):
    
    categoria_info = SimpleCategoriaSerializer(source='categoria', read_only=True)
    # Stock con el que se cargó el formulario: un cambio solo se aplica si el stock sigue valiendo eso.
    expected_stock = serializers.IntegerField(write_only=True, required=False, min_value=0)
   

    class Meta:
        model = Producto
        fields = [
            'id',
            'nombre', 'descripcion_corta', 'descripcion_larga',
            'precio', 'precio_oferta', 'categoria',
            'categoria_info',
            'sku', 'stock',
            'is_active', 'is_featured','marca','tipo_mascota', 'slug', 'expected_stock'
        ]
        read_only_fields = ['id', 'slug']

    def create(self, validated_data):
        validated_data.pop('expected_stock', None)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        from .exceptions import StockBaseRequiredError, StockConflictError
        from .services import ProductService

        stock = validated_data.pop('stock', None)
        expected_stock = validated_data.pop('expected_stock', None)
        try:
            # Primero el stock: si hay conflicto, no se guarda nada de la petición.
            ProductService.change_stock(instance.pk, stock, expected_stock)
        except StockConflictError as exc:
            raise StockConflict(exc.message)
        except StockBaseRequiredError as exc:
            raise serializers.ValidationError({'stock': [exc.message]})
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        # Nunca la columna `stock`: el valor leído al cargar el producto pisaría una venta concurrente.
        instance.save(update_fields=[*validated_data, 'updated_at'])
        instance.refresh_from_db(fields=['stock'])
        return instance
    
    def validate_stock(self, value):
        if value < 0:
            raise serializers.ValidationError("El stock no puede ser negativo.")
        return value
    
    def validate_precio(self, value):
        if value <= 0:
            raise serializers.ValidationError("El precio debe ser un valor positivo.")
        return value

MAX_IMAGE_BYTES = 5 * 1024 * 1024
ALLOWED_IMAGE_EXTENSIONS = ('.jpg', '.jpeg', '.png', '.webp', '.gif')
ALLOWED_IMAGE_TYPES = ('image/jpeg', 'image/png', 'image/webp', 'image/gif')


class ImagenProductoAdminSerializer(serializers.ModelSerializer):
    def validate_imagen(self, value):
        # Un texto (identificador o URL ya subida) no es un archivo: solo se valida lo que se sube ahora.
        if not hasattr(value, 'size'):
            return value
        if not (value.name or '').lower().endswith(ALLOWED_IMAGE_EXTENSIONS):
            raise serializers.ValidationError("Formato no permitido. Usa JPG, PNG, WebP o GIF.")
        if getattr(value, 'content_type', None) not in ALLOWED_IMAGE_TYPES:
            raise serializers.ValidationError("El archivo no es una imagen válida.")
        if value.size > MAX_IMAGE_BYTES:
            raise serializers.ValidationError("La imagen no puede superar los 5 MB.")
        return value

    class Meta:
        model = ImagenProducto
        fields = ['id', 'producto', 'imagen', 'alt_text', 'is_feature', 'order']
        read_only_fields = ['order'] 
        validators = [] 

    def to_representation(self, instance):
        representation = super().to_representation(instance)
        request = self.context.get('request')
        if representation['imagen'] and request:
            representation['imagen'] = request.build_absolute_uri(instance.imagen.url)
        return representation
    
