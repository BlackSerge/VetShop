from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from operaciones.views import MaintenanceView, OpsStatusView

urlpatterns = [
    path(settings.ADMIN_URL, admin.site.urls),
    path('api/cuentas/', include('usuarios.urls', namespace='usuarios_api')),
    path('api/productos/', include('productos.urls', namespace='productos_api')),
    path('api/carrito/', include('carrito.urls', namespace='carrito_api')),
    path('api/pedidos/', include('pedidos.urls')),
    path('api/ops/status/', OpsStatusView.as_view(), name='ops_status'),
    path('api/ops/maintenance/', MaintenanceView.as_view(), name='ops_maintenance'),
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
