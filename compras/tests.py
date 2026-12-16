from django.test import TestCase
from django.urls import reverse

from datetime import timedelta

from django.utils import timezone

from compras.models import Compra, DetalleCompra, Proveedor
from compras.rut import normalizar_rut
from inventario.models import MovimientoStock
from productos.models import Categoria, Producto
from usuarios.models import Usuario


class BaseCompra(TestCase):
    @classmethod
    def setUpTestData(cls):
        cat = Categoria.objects.create(nombre='Vinos')
        cls.p1 = Producto.objects.create(categoria=cat, codigo_barras='1', nombre='Tinto', precio=3000, stock=2)
        cls.p2 = Producto.objects.create(categoria=cat, codigo_barras='2', nombre='Blanco', precio=3500, stock=0)
        cls.prov = Proveedor.objects.create(nombre='Viña', rut='76123456-0', contacto='x')
        cls.admin = Usuario.objects.create_user('adm', password='x12345678', rol='admin')
        cls.trab = Usuario.objects.create_user('trab', password='x12345678', rol='trabajador')
        cls.url = reverse('compras:compra_crear')

    def datos(self, **extra):
        d = {
            'proveedor': self.prov.pk, 'fecha': '2026-11-18', 'tipo_documento': 'factura', 'numero_documento': '1001',
            'detalles-TOTAL_FORMS': 2, 'detalles-INITIAL_FORMS': 0,
            'detalles-MIN_NUM_FORMS': 1, 'detalles-MAX_NUM_FORMS': 1000,
            'detalles-0-producto': self.p1.pk, 'detalles-0-cantidad': 10, 'detalles-0-costo_unitario': 1800,
            'detalles-1-producto': self.p2.pk, 'detalles-1-cantidad': 5, 'detalles-1-costo_unitario': 2000,
        }
        d.update(extra)
        return d


class CompraTests(BaseCompra):
    def test_trabajador_no_puede_registrar(self):
        self.client.login(username='trab', password='x12345678')
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, self.datos()).status_code, 403)
        self.assertEqual(Compra.objects.count(), 0)

    def test_admin_ve_formulario(self):
        self.client.login(username='adm', password='x12345678')
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_compra_suma_stock_y_registra_movimientos(self):
        self.client.login(username='adm', password='x12345678')
        r = self.client.post(self.url, self.datos())
        compra = Compra.objects.get()
        self.assertRedirects(r, reverse('compras:compra_detalle', args=[compra.pk]))
        self.p1.refresh_from_db(); self.p2.refresh_from_db()
        self.assertEqual((self.p1.stock, self.p2.stock), (12, 5))
        self.assertEqual(MovimientoStock.objects.filter(tipo='entrada', motivo=f'Compra {compra.pk}').count(), 2)
        self.assertEqual(compra.total_unidades, 15)
        self.assertEqual(compra.registrada_por, self.admin)
        self.assertTrue(all(m.usuario == self.admin for m in MovimientoStock.objects.filter(motivo=f'Compra {compra.pk}')))

    def test_compra_sin_productos_se_rechaza(self):
        self.client.login(username='adm', password='x12345678')
        d = self.datos(**{'detalles-0-producto': '', 'detalles-0-cantidad': '',
                          'detalles-1-producto': '', 'detalles-1-cantidad': ''})
        r = self.client.post(self.url, d)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Compra.objects.count(), 0)

    def test_cantidad_cero_se_rechaza(self):
        self.client.login(username='adm', password='x12345678')
        r = self.client.post(self.url, self.datos(**{'detalles-0-cantidad': 0}))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Compra.objects.count(), 0)
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock, 2)

    def test_fecha_futura_se_rechaza_sin_tocar_el_stock(self):
        from datetime import timedelta

        from django.utils import timezone
        self.client.login(username='adm', password='x12345678')
        manana = (timezone.localdate() + timedelta(days=1)).isoformat()
        r = self.client.post(self.url, self.datos(fecha=manana))
        self.assertContains(r, 'La fecha de la compra no puede ser futura.')
        self.assertEqual(Compra.objects.count(), 0)
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock, 2)

    def test_fecha_invalida_o_vacia_se_rechaza(self):
        self.client.login(username='adm', password='x12345678')
        r = self.client.post(self.url, self.datos(fecha='2026-02-31'))
        self.assertContains(r, 'Ingresa una fecha válida')
        r = self.client.post(self.url, self.datos(fecha=''))
        self.assertContains(r, 'obligatorio')
        self.assertEqual(Compra.objects.count(), 0)

    def test_fecha_de_hoy_se_acepta(self):
        from django.utils import timezone
        self.client.login(username='adm', password='x12345678')
        self.client.post(self.url, self.datos(fecha=timezone.localdate().isoformat()))
        self.assertEqual(Compra.objects.count(), 1)

    def test_historial_lista_la_compra(self):
        self.client.login(username='adm', password='x12345678')
        self.client.post(self.url, self.datos())
        r = self.client.get(reverse('compras:compra_lista'))
        self.assertContains(r, 'Viña')


class ProveedorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = Usuario.objects.create_user('adm2', password='x12345678', rol='admin')
        cls.trab = Usuario.objects.create_user('trab2', password='x12345678', rol='trabajador')

    def test_trabajador_no_accede(self):
        self.client.login(username='trab2', password='x12345678')
        self.assertEqual(self.client.get(reverse('compras:proveedor_lista')).status_code, 403)

    def test_anonimo_va_al_login(self):
        self.assertEqual(self.client.get(reverse('compras:proveedor_lista')).status_code, 302)

    def test_crear_editar_buscar_y_eliminar(self):
        self.client.login(username='adm2', password='x12345678')
        self.client.post(reverse('compras:proveedor_crear'), {'nombre': 'Viña Sur', 'rut': '76.123.456-0', 'contacto': '+56911111111'})
        p = Proveedor.objects.get()
        self.client.post(reverse('compras:proveedor_editar', args=[p.pk]), {'nombre': 'Viña Norte', 'rut': p.rut, 'contacto': 'x'})
        p.refresh_from_db()
        self.assertEqual(p.nombre, 'Viña Norte')
        r = self.client.get(reverse('compras:proveedor_lista'), {'q': 'Norte'})
        self.assertContains(r, 'Viña Norte')
        self.client.post(reverse('compras:proveedor_eliminar', args=[p.pk]))
        self.assertEqual(Proveedor.objects.count(), 0)

    def test_no_elimina_proveedor_con_compras(self):
        self.client.login(username='adm2', password='x12345678')
        p = Proveedor.objects.create(nombre='A', contacto='b')
        Compra.objects.create(proveedor=p)
        self.client.post(reverse('compras:proveedor_eliminar', args=[p.pk]))
        self.assertTrue(Proveedor.objects.filter(pk=p.pk).exists())

    def test_correo_con_formato_invalido_se_rechaza(self):
        self.client.login(username='adm2', password='x12345678')
        for correo in ('ventas', 'ventas@', '@proveedor.cl', 'ventas proveedor.cl', 'ventas@@proveedor.cl'):
            r = self.client.post(reverse('compras:proveedor_crear'),
                                 {'nombre': 'Viña Sur', 'rut': '76123456-0', 'contacto': '+56911111111', 'correo': correo})
            self.assertContains(r, 'Ingresa un correo válido', msg_prefix=correo)
        self.assertEqual(Proveedor.objects.count(), 0)

    def test_correo_valido_se_guarda_en_minusculas_y_es_opcional(self):
        self.client.login(username='adm2', password='x12345678')
        self.client.post(reverse('compras:proveedor_crear'),
                         {'nombre': 'Viña Sur', 'rut': '76123456-0', 'contacto': '+56911111111', 'correo': '  Ventas@VinaSur.CL '})
        self.client.post(reverse('compras:proveedor_crear'),
                         {'nombre': 'Sin correo', 'rut': '77654321-7', 'contacto': '+56922222222', 'correo': ''})
        self.assertEqual(Proveedor.objects.get(nombre='Viña Sur').correo, 'ventas@vinasur.cl')
        self.assertEqual(Proveedor.objects.get(nombre='Sin correo').correo, '')
        r = self.client.get(reverse('compras:proveedor_lista'), {'q': 'vinasur'})
        self.assertContains(r, 'Viña Sur')

    def test_nombre_y_contacto_con_solo_espacios_se_rechazan(self):
        self.client.login(username='adm2', password='x12345678')
        r = self.client.post(reverse('compras:proveedor_crear'), {'nombre': '   ', 'contacto': '   ', 'correo': ''})
        self.assertContains(r, 'obligatorio')
        self.assertEqual(Proveedor.objects.count(), 0)


class CompraCostoYDocumentoTests(BaseCompra):
    """Costo, total y documento del proveedor; productos repetidos; vencimientos."""

    def setUp(self):
        self.client.login(username='adm', password='x12345678')

    def test_guarda_costo_total_y_documento(self):
        self.client.post(self.url, self.datos())
        c = Compra.objects.get()
        self.assertEqual((c.tipo_documento, c.numero_documento), ('factura', '1001'))
        self.assertEqual(c.total, 10 * 1800 + 5 * 2000)
        r = self.client.get(reverse('compras:compra_detalle', args=[c.pk]))
        self.assertContains(r, '$28.000')

    def test_costo_y_documento_son_obligatorios(self):
        r = self.client.post(self.url, self.datos(numero_documento='', **{'detalles-0-costo_unitario': ''}))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Compra.objects.count(), 0)

    def test_costo_cero_o_exagerado_se_rechaza(self):
        for costo in (0, 50_000_000):
            self.client.post(self.url, self.datos(**{'detalles-0-costo_unitario': costo}))
        self.assertEqual(Compra.objects.count(), 0)

    def test_mismo_documento_del_mismo_proveedor_no_se_registra_dos_veces(self):
        self.client.post(self.url, self.datos())
        r = self.client.post(self.url, self.datos(numero_documento=' 1001 '))
        self.assertContains(r, 'Ya registraste la factura N° 1001')
        self.assertEqual(Compra.objects.count(), 1)

    def test_mismo_producto_en_dos_lineas_se_rechaza_sin_tocar_el_stock(self):
        r = self.client.post(self.url, self.datos(**{'detalles-1-producto': self.p1.pk}))
        self.assertContains(r, 'está en más de una línea')
        self.assertEqual(Compra.objects.count(), 0)
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock, 2)

    def test_vencimiento_opcional_pero_no_en_el_pasado(self):
        ayer = (timezone.localdate() - timedelta(days=1)).isoformat()
        r = self.client.post(self.url, self.datos(**{'detalles-0-fecha_vencimiento': ayer}))
        self.assertContains(r, 'Ese lote ya está vencido.')
        en_10 = (timezone.localdate() + timedelta(days=10)).isoformat()
        self.client.post(self.url, self.datos(**{'detalles-0-fecha_vencimiento': en_10}))
        self.assertEqual(DetalleCompra.objects.filter(fecha_vencimiento__isnull=False).count(), 1)

    def test_movimientos_quedan_enlazados_a_la_compra(self):
        self.client.post(self.url, self.datos())
        c = Compra.objects.get()
        self.assertEqual(c.movimientos.count(), 2)
        r = self.client.get(reverse('inventario:movimientos'))
        self.assertContains(r, reverse('compras:compra_detalle', args=[c.pk]))


class AnularCompraTests(BaseCompra):
    def setUp(self):
        self.client.login(username='adm', password='x12345678')
        self.client.post(self.url, self.datos())
        self.compra = Compra.objects.get()
        self.anular = reverse('compras:compra_anular', args=[self.compra.pk])

    def test_anular_resta_el_stock_y_guarda_quien_y_por_que(self):
        self.client.post(self.anular, {'motivo': 'Se digitó 100 en vez de 10'})
        self.compra.refresh_from_db(); self.p1.refresh_from_db(); self.p2.refresh_from_db()
        self.assertEqual((self.p1.stock, self.p2.stock), (2, 0))
        self.assertEqual((self.compra.estado, self.compra.anulada_por), ('anulada', self.admin))
        self.assertEqual(self.compra.motivo_anulacion, 'Se digitó 100 en vez de 10')
        self.assertEqual(self.compra.movimientos.filter(tipo='salida').count(), 2)

    def test_anular_exige_motivo_y_no_se_anula_dos_veces(self):
        self.client.post(self.anular, {'motivo': '  '})
        self.compra.refresh_from_db()
        self.assertEqual(self.compra.estado, 'vigente')
        self.client.post(self.anular, {'motivo': 'Error'})
        self.client.post(self.anular, {'motivo': 'Error'})
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock, 2)

    def test_no_anula_si_parte_ya_se_vendio(self):
        from inventario.servicios import registrar_movimiento
        registrar_movimiento(self.p2, MovimientoStock.Tipo.SALIDA, 3, 'Venta 1')
        r = self.client.post(self.anular, {'motivo': 'Error'}, follow=True)
        self.assertContains(r, 'No se puede anular')
        self.compra.refresh_from_db(); self.p1.refresh_from_db()
        self.assertEqual((self.compra.estado, self.p1.stock), ('vigente', 12))

    def test_trabajador_no_puede_anular(self):
        self.client.login(username='trab', password='x12345678')
        self.assertEqual(self.client.post(self.anular, {'motivo': 'x'}).status_code, 403)

    def test_documento_de_compra_anulada_se_puede_volver_a_registrar(self):
        self.client.post(self.anular, {'motivo': 'Error'})
        self.client.post(self.url, self.datos())
        self.assertEqual(Compra.objects.filter(numero_documento='1001').count(), 2)


class VencimientosTests(BaseCompra):
    def test_lista_lo_que_vence_pronto_o_ya_vencio(self):
        hoy = timezone.localdate()
        c = Compra.objects.create(proveedor=self.prov)
        DetalleCompra.objects.create(compra=c, producto=self.p1, cantidad=1, costo_unitario=1, fecha_vencimiento=hoy - timedelta(days=1))
        DetalleCompra.objects.create(compra=c, producto=self.p1, cantidad=1, costo_unitario=1, fecha_vencimiento=hoy + timedelta(days=90))
        DetalleCompra.objects.create(compra=c, producto=self.p2, cantidad=1, costo_unitario=1, fecha_vencimiento=hoy)  # p2 sin stock
        self.client.login(username='adm', password='x12345678')
        r = self.client.get(reverse('compras:vencimientos'))
        self.assertEqual(len(r.context['object_list']), 1)
        self.assertContains(r, 'Vencido')


class ProveedorRutYNombreTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = Usuario.objects.create_user('adm3', password='x12345678', rol='admin')

    def setUp(self):
        self.client.login(username='adm3', password='x12345678')

    def crear(self, **datos):
        return self.client.post(reverse('compras:proveedor_crear'), {'contacto': '+56911111111', **datos})

    def test_normaliza_rut(self):
        self.assertEqual(normalizar_rut('76.123.456-0'), '76123456-0')
        self.assertEqual(normalizar_rut('12.345.678-5'), '12345678-5')
        self.assertEqual(normalizar_rut('7654321-6'), '7654321-6')
        self.assertEqual(normalizar_rut(' 10.000.013-k '), '10000013-K')

    def test_rut_obligatorio_y_con_digito_verificador(self):
        self.assertContains(self.crear(nombre='A'), 'obligatorio')
        self.assertContains(self.crear(nombre='A', rut='76.123.456-1'), 'dígito verificador')
        self.assertContains(self.crear(nombre='A', rut='abc'), 'Ingresa un RUT válido')
        self.assertEqual(Proveedor.objects.count(), 0)

    def test_rut_repetido_se_rechaza_aunque_cambie_el_formato(self):
        self.crear(nombre='A', rut='76123456-0')
        self.assertContains(self.crear(nombre='B', rut='76.123.456-0'), 'Ya existe un proveedor con ese RUT.')
        self.assertEqual(Proveedor.objects.count(), 1)

    def test_nombre_repetido_se_rechaza_sin_importar_mayusculas_ni_espacios(self):
        self.crear(nombre='Distribuidora Central', rut='76123456-0')
        r = self.crear(nombre='  distribuidora   CENTRAL ', rut='77654321-7')
        self.assertContains(r, 'Ya existe un proveedor con ese nombre.')
        self.assertEqual(Proveedor.objects.count(), 1)

    def test_editar_sin_cambiar_el_nombre_se_permite(self):
        self.crear(nombre='A', rut='76123456-0')
        p = Proveedor.objects.get()
        self.client.post(reverse('compras:proveedor_editar', args=[p.pk]), {'nombre': 'A', 'rut': '76123456-0', 'contacto': 'nuevo'})
        p.refresh_from_db()
        self.assertEqual(p.contacto, 'nuevo')
