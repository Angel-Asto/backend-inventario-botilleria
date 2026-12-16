from django.urls import path

from . import views

app_name = 'compras'

urlpatterns = [
    # Compras
    path('', views.CompraListaView.as_view(), name='compra_lista'),
    path('nueva/', views.CompraCrearView.as_view(), name='compra_crear'),
    path('<int:pk>/', views.CompraDetalleView.as_view(), name='compra_detalle'),
    path('<int:pk>/anular/', views.CompraAnularView.as_view(), name='compra_anular'),
    path('vencimientos/', views.VencimientosView.as_view(), name='vencimientos'),
    # Proveedores
    path('proveedores/', views.ProveedorListaView.as_view(), name='proveedor_lista'),
    path('proveedores/nuevo/', views.ProveedorCrearView.as_view(), name='proveedor_crear'),
    path('proveedores/<int:pk>/editar/', views.ProveedorEditarView.as_view(), name='proveedor_editar'),
    path('proveedores/<int:pk>/eliminar/', views.ProveedorEliminarView.as_view(), name='proveedor_eliminar'),
]
