
from django.contrib import admin
from .models import Categoria, Producto, ImagenProducto
from operaciones.guards import FreezeGuardedAdminMixin, FreezeGuardedInlineMixin

@admin.register(Categoria)
class CategoriaAdmin(FreezeGuardedAdminMixin, admin.ModelAdmin):
    list_display = ('nombre', 'slug',  'is_active')
    list_filter = ('is_active',)
    search_fields = ('nombre', 'descripcion',)
    prepopulated_fields = {'slug': ('nombre',)}

class ImagenProductoInline(FreezeGuardedInlineMixin, admin.TabularInline):
    model = ImagenProducto
    extra = 1
    fields = ['imagen', 'alt_text', 'is_feature', 'order']

class StockSafeSaveMixin:
    """Al editar, nunca se escribe la columna `stock`: el valor leído al cargar el formulario pisaría una venta."""

    def get_readonly_fields(self, request, obj=None):
        fields = tuple(super().get_readonly_fields(request, obj))
        return fields + ('stock',) if obj is not None else fields

    def save_model(self, request, obj, form, change):
        if not change:
            return super().save_model(request, obj, form, change)
        concrete = [f.name for f in obj._meta.concrete_fields if f.name not in ('id', 'stock')]
        changed = [name for name in form.changed_data if name in concrete] if form is not None else concrete
        obj.save(update_fields=[*changed, 'updated_at'])


@admin.register(Producto)
class ProductoAdmin(FreezeGuardedAdminMixin, StockSafeSaveMixin, admin.ModelAdmin):
    list_display = ('nombre', 'categoria', 'precio', 'precio_oferta', 'stock', 'is_active', 'is_featured', 'created_at')
    list_filter = ('is_active', 'is_featured', 'categoria','marca', 'tipo_mascota')
    search_fields = ('nombre', 'descripcion_corta', 'descripcion_larga', 'sku','marca', 'tipo_mascota')
    prepopulated_fields = {'slug': ('nombre',)}
    inlines = [ImagenProductoInline] # El administrador puede subir imágenes aquí
    fieldsets = (
        (None, {
            'fields': ('nombre', 'slug', 'descripcion_corta', 'descripcion_larga')
        }),
        ('Detalles de Precio y Categoría', {
            'fields': ('precio', 'precio_oferta', 'categoria','marca', 'tipo_mascota')
        }),
        ('Inventario y Estado', {
            'fields': ('sku', 'stock', 'is_active', 'is_featured')
        }),
        ('Fechas', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',),
        })
    )
    readonly_fields = ('created_at', 'updated_at')