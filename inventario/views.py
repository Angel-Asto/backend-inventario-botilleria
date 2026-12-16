from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from datetime import date

from django.db.models import Q, Sum
from django.urls import reverse_lazy
from django.views.generic import FormView, ListView

from productos.models import Producto
from usuarios.views import AdminRequeridoMixin

from .forms import AjusteStockForm
from .models import MovimientoStock
from .servicios import registrar_movimiento


def _fecha(texto):
    """Convierte 'AAAA-MM-DD' en fecha; devuelve None si viene vacío o mal escrito."""
    try:
        return date.fromisoformat(texto or '')
    except ValueError:
        return None


class StockActualView(LoginRequiredMixin, ListView):
    """HU-10 y HU-11: stock actual con alerta de stock bajo."""
    template_name = 'inventario/stock_actual.html'
    paginate_by = 15

    def get_queryset(self):
        qs = Producto.objects.filter(activo=True).select_related('categoria').order_by('stock', 'nombre')
        if self.request.GET.get('solo_bajo'):
            qs = qs.filter(Producto.FILTRO_STOCK_BAJO)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['cantidad_bajo'] = Producto.objects.filter(Producto.FILTRO_STOCK_BAJO, activo=True).count()
        ctx['solo_bajo'] = bool(self.request.GET.get('solo_bajo'))
        return ctx


class MovimientoListaView(AdminRequeridoMixin, ListView):
    """HU-12: historial de movimientos, con filtros para saber cuánto se perdió por tipo de ajuste y período."""
    model = MovimientoStock
    template_name = 'inventario/movimiento_lista.html'
    paginate_by = 15

    def get_queryset(self):
        qs = MovimientoStock.objects.select_related('producto', 'usuario', 'venta', 'compra')
        g = self.request.GET
        tipo, ajuste, q = g.get('tipo', ''), g.get('ajuste', ''), g.get('q', '').strip()
        if tipo in MovimientoStock.Tipo.values:
            qs = qs.filter(tipo=tipo)
        if ajuste in MovimientoStock.TipoAjuste.values:
            qs = qs.filter(tipo_ajuste=ajuste)
        if q:
            qs = qs.filter(Q(producto__nombre__icontains=q) | Q(motivo__icontains=q))
        desde, hasta = _fecha(g.get('desde')), _fecha(g.get('hasta'))
        if desde:
            qs = qs.filter(fecha__date__gte=desde)
        if hasta:
            qs = qs.filter(fecha__date__lte=hasta)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        params = self.request.GET.copy()
        params.pop('page', None)
        ctx['qs'] = params.urlencode()
        ctx['tipos'] = MovimientoStock.Tipo.choices
        ctx['ajustes'] = MovimientoStock.TipoAjuste.choices
        # Unidades de todo el resultado filtrado (no solo de la página): "cuánto se perdió por rotura este mes".
        ctx['total_unidades'] = self.object_list.aggregate(n=Sum('cantidad'))['n'] or 0
        ctx['filtrado'] = any(self.request.GET.get(k) for k in ('tipo', 'ajuste', 'q', 'desde', 'hasta'))
        return ctx


class AjusteStockView(AdminRequeridoMixin, FormView):
    """Ajuste manual de inventario (rotura, vencido, robo, conteo físico). Pasa por registrar_movimiento."""
    form_class = AjusteStockForm
    template_name = 'inventario/ajuste_form.html'
    success_url = reverse_lazy('inventario:movimientos')

    def form_valid(self, form):
        d = form.cleaned_data
        try:
            registrar_movimiento(d['producto'], d['tipo'], d['cantidad'], form.motivo(), self.request.user,
                                 tipo_ajuste=d['tipo_ajuste'])
        except ValueError as e:  # por ejemplo, una salida mayor al stock
            form.add_error(None, str(e))
            return self.form_invalid(form)
        messages.success(self.request, f"Ajuste registrado: {d['producto']} ({d['cantidad']} u.).")
        return super().form_valid(form)
