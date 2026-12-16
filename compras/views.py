from datetime import timedelta

from django.contrib import messages
from django.db.models import ProtectedError, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from usuarios.views import AdminRequeridoMixin

from .forms import CompraForm, DetalleCompraFormSet, ProveedorForm
from .models import Compra, DetalleCompra, Proveedor
from .servicios import CompraInvalida, anular_compra, registrar_compra

DIAS_AVISO_VENCIMIENTO = 30


# ---------------------------------------------------------------- Proveedores
class ProveedorListaView(AdminRequeridoMixin, ListView):
    model = Proveedor
    template_name = 'compras/proveedor_lista.html'
    paginate_by = 10

    def get_queryset(self):
        qs = Proveedor.objects.all()
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(Q(nombre__icontains=q) | Q(rut__icontains=q) | Q(contacto__icontains=q) | Q(correo__icontains=q))
        return qs


class ProveedorCrearView(AdminRequeridoMixin, CreateView):
    model = Proveedor
    form_class = ProveedorForm
    template_name = 'compras/proveedor_form.html'
    success_url = reverse_lazy('compras:proveedor_lista')

    def form_valid(self, form):
        messages.success(self.request, 'Proveedor creado.')
        return super().form_valid(form)


class ProveedorEditarView(AdminRequeridoMixin, UpdateView):
    model = Proveedor
    form_class = ProveedorForm
    template_name = 'compras/proveedor_form.html'
    success_url = reverse_lazy('compras:proveedor_lista')

    def form_valid(self, form):
        messages.success(self.request, 'Proveedor actualizado.')
        return super().form_valid(form)


class ProveedorEliminarView(AdminRequeridoMixin, DeleteView):
    model = Proveedor
    template_name = 'compras/proveedor_confirmar_eliminar.html'
    success_url = reverse_lazy('compras:proveedor_lista')

    def form_valid(self, form):
        try:
            resp = super().form_valid(form)
        except ProtectedError:
            messages.error(self.request, 'No se puede eliminar: el proveedor tiene compras registradas.')
            return redirect(self.success_url)
        messages.success(self.request, 'Proveedor eliminado.')
        return resp


# -------------------------------------------------------------------- Compras
class CompraListaView(AdminRequeridoMixin, ListView):
    model = Compra
    template_name = 'compras/compra_lista.html'
    paginate_by = 10

    def get_queryset(self):
        return Compra.objects.select_related('proveedor', 'registrada_por').prefetch_related('detalles')


class CompraCrearView(AdminRequeridoMixin, View):
    """HU-20 y HU-21: registra la compra y suma las cantidades al stock."""
    template_name = 'compras/compra_form.html'

    def get(self, request):
        return render(request, self.template_name, {'form': CompraForm(), 'formset': DetalleCompraFormSet(instance=Compra())})

    def post(self, request):
        form = CompraForm(request.POST)
        formset = DetalleCompraFormSet(request.POST, instance=Compra())
        if form.is_valid() and formset.is_valid():
            compra = registrar_compra(form.save(commit=False), formset, request.user)
            messages.success(request, 'Compra registrada y stock actualizado.')
            return redirect('compras:compra_detalle', pk=compra.pk)
        return render(request, self.template_name, {'form': form, 'formset': formset})


class CompraDetalleView(AdminRequeridoMixin, DetailView):
    model = Compra
    template_name = 'compras/compra_detalle.html'

    def get_queryset(self):
        return (Compra.objects.select_related('proveedor', 'registrada_por', 'anulada_por')
                .prefetch_related('detalles__producto'))


class CompraAnularView(AdminRequeridoMixin, View):
    """Anula una compra digitada por error y resta del stock lo que había sumado."""

    def post(self, request, pk):
        get_object_or_404(Compra, pk=pk)
        try:
            anulada = anular_compra(pk, request.user, request.POST.get('motivo'))
        except CompraInvalida as e:
            messages.error(request, str(e))
            return redirect('compras:compra_detalle', pk=pk)
        if anulada:
            messages.success(request, 'Compra anulada y stock corregido.')
        else:
            messages.info(request, 'La compra ya estaba anulada.')
        return redirect('compras:compra_detalle', pk=pk)


class VencimientosView(AdminRequeridoMixin, ListView):
    """Lotes comprados que vencen pronto (o ya vencieron) de productos que aún tienen stock."""
    template_name = 'compras/vencimientos.html'
    paginate_by = 20

    def get_queryset(self):
        hoy = timezone.localdate()
        self.dias = DIAS_AVISO_VENCIMIENTO
        return (DetalleCompra.objects
                .filter(fecha_vencimiento__isnull=False, fecha_vencimiento__lte=hoy + timedelta(days=self.dias),
                        compra__estado=Compra.Estado.VIGENTE, producto__activo=True, producto__stock__gt=0)
                .select_related('producto', 'compra__proveedor')
                .order_by('fecha_vencimiento', 'producto__nombre'))

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['hoy'] = timezone.localdate()
        ctx['dias'] = self.dias
        return ctx
