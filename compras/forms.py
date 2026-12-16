from django import forms
from django.utils import timezone

from productos.models import Producto
from usuarios.forms import EstiloBootstrapMixin

from .models import Compra, DetalleCompra, Proveedor
from .rut import normalizar_rut

COSTO_MAXIMO = 10_000_000  # tope por unidad para atajar errores de digitación


class ProveedorForm(EstiloBootstrapMixin, forms.ModelForm):
    class Meta:
        model = Proveedor
        fields = ('nombre', 'rut', 'contacto', 'correo')
        labels = {'contacto': 'Teléfono o contacto'}
        help_texts = {'rut': 'Ejemplo: 76.123.456-7', 'correo': 'Opcional. Ejemplo: ventas@proveedor.cl'}
        error_messages = {'correo': {'invalid': 'Ingresa un correo válido, por ejemplo ventas@proveedor.cl.'}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['rut'].required = True  # obligatorio para asociar las facturas de compra

    def clean_nombre(self):
        """No permite dos proveedores con el mismo nombre (sin importar mayúsculas ni espacios extra)."""
        nombre = ' '.join(self.cleaned_data['nombre'].split())
        repetido = Proveedor.objects.filter(nombre__iexact=nombre).exclude(pk=self.instance.pk)
        if repetido.exists():
            raise forms.ValidationError('Ya existe un proveedor con ese nombre.')
        return nombre

    def clean_rut(self):
        return normalizar_rut(self.cleaned_data['rut'])

    def clean_correo(self):
        return self.cleaned_data['correo'].strip().lower()


class CompraForm(EstiloBootstrapMixin, forms.ModelForm):
    class Meta:
        model = Compra
        fields = ('proveedor', 'fecha', 'tipo_documento', 'numero_documento')
        widgets = {'fecha': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')}
        error_messages = {'fecha': {'invalid': 'Ingresa una fecha válida (día, mes y año).'}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Ayuda en el navegador; la regla real se valida en el servidor (clean_fecha).
        self.fields['fecha'].widget.attrs['max'] = timezone.localdate().isoformat()
        self.fields['tipo_documento'].required = True
        self.fields['numero_documento'].required = True

    def clean_fecha(self):
        """Regla de negocio: una compra ya recibida no puede tener fecha futura."""
        fecha = self.cleaned_data['fecha']
        if fecha > timezone.localdate():
            raise forms.ValidationError('La fecha de la compra no puede ser futura.')
        return fecha

    def clean_numero_documento(self):
        return self.cleaned_data['numero_documento'].strip().upper()

    def clean(self):
        """El mismo documento de un proveedor no se registra dos veces (salvo que la compra anterior esté anulada)."""
        datos = super().clean()
        proveedor, tipo, numero = datos.get('proveedor'), datos.get('tipo_documento'), datos.get('numero_documento')
        if proveedor and tipo and numero and Compra.objects.filter(
                proveedor=proveedor, tipo_documento=tipo, numero_documento=numero,
                estado=Compra.Estado.VIGENTE).exists():
            self.add_error('numero_documento', f'Ya registraste la {tipo} N° {numero} de {proveedor}.')
        return datos


class DetalleCompraForm(EstiloBootstrapMixin, forms.ModelForm):
    class Meta:
        model = DetalleCompra
        fields = ('producto', 'cantidad', 'costo_unitario', 'fecha_vencimiento')
        widgets = {'fecha_vencimiento': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')}
        error_messages = {'fecha_vencimiento': {'invalid': 'Ingresa una fecha válida.'}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['producto'].queryset = Producto.objects.filter(activo=True).order_by('nombre')
        self.fields['costo_unitario'].max_value = COSTO_MAXIMO
        self.fields['costo_unitario'].widget.attrs.update({'min': 1, 'max': COSTO_MAXIMO})
        self.fields['fecha_vencimiento'].widget.attrs['min'] = timezone.localdate().isoformat()

    def clean_costo_unitario(self):
        costo = self.cleaned_data['costo_unitario']
        if costo is not None and costo > COSTO_MAXIMO:
            raise forms.ValidationError('El costo parece un error de digitación. Revísalo.')
        return costo

    def clean_fecha_vencimiento(self):
        vence = self.cleaned_data['fecha_vencimiento']
        if vence and vence < timezone.localdate():
            raise forms.ValidationError('Ese lote ya está vencido.')
        return vence


class DetalleCompraBaseFormSet(forms.BaseInlineFormSet):
    def clean(self):
        """Cada producto va en una sola línea: si se repite, se suma la cantidad en esa línea."""
        super().clean()
        vistos = set()
        for form in self.forms:
            if not form.has_changed() or not hasattr(form, 'cleaned_data'):
                continue
            producto = form.cleaned_data.get('producto')
            if producto is None:
                continue
            if producto.pk in vistos:
                raise forms.ValidationError(
                    f'"{producto}" está en más de una línea. Déjalo en una sola con la cantidad total.')
            vistos.add(producto.pk)


DetalleCompraFormSet = forms.inlineformset_factory(
    Compra, DetalleCompra, form=DetalleCompraForm, formset=DetalleCompraBaseFormSet,
    extra=2, min_num=1, validate_min=True, can_delete=False,
)
