from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from inventario.models import MovimientoStock
from productos.models import Categoria, Producto
from usuarios.models import Usuario

from .models import CierreCaja, Venta
from .servicios import registrar_venta


class BaseVenta(TestCase):
    @classmethod
    def setUpTestData(cls):
        cerv = Categoria.objects.create(nombre='Cervezas', es_alcoholica=True)
        beb = Categoria.objects.create(nombre='Bebidas')
        cls.cerveza = Producto.objects.create(categoria=cerv, codigo_barras='111', nombre='Cristal', precio=1000, stock=10)
        cls.cola = Producto.objects.create(categoria=beb, codigo_barras='222', nombre='Cola', precio=1500, stock=3)
        cls.baja = Producto.objects.create(categoria=beb, codigo_barras='333', nombre='Vieja', precio=500, stock=5, activo=False)
        cls.admin = Usuario.objects.create_user('adm', password='x12345678', rol='admin')
        cls.trab = Usuario.objects.create_user('trab', password='x12345678', rol='trabajador')
        cls.otro = Usuario.objects.create_user('otro', password='x12345678', rol='trabajador')
        cls.url = reverse('ventas:caja')

    def token(self):
        return self.client.get(self.url).context['token']

    def vender(self, codigos, cantidades, **extra):
        d = {'codigo': codigos, 'cantidad': cantidades, 'medio_pago': 'efectivo', 'monto_recibido': '50000',
             'token': self.token()}
        d.update(extra)
        return self.client.post(self.url, d)


class VentaTests(BaseVenta):
    # --- acceso
    def test_caja_requiere_login(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_caja_ofrece_escaner_con_camara(self):
        self.client.login(username='trab', password='x12345678')
        r = self.client.get(self.url)
        self.assertContains(r, 'id="btn-camara"')
        self.assertContains(r, 'html5-qrcode@2.3.8')

    # --- buscador por código
    def test_buscar_producto_por_codigo(self):
        self.client.login(username='trab', password='x12345678')
        r = self.client.get(reverse('ventas:buscar'), {'codigo': '111'})
        self.assertEqual(r.json()['nombre'], 'Cristal')
        self.assertTrue(r.json()['alcohol'])

    def test_buscar_producto_inexistente_o_de_baja_da_404(self):
        self.client.login(username='trab', password='x12345678')
        self.assertEqual(self.client.get(reverse('ventas:buscar'), {'codigo': '999'}).status_code, 404)
        self.assertEqual(self.client.get(reverse('ventas:buscar'), {'codigo': '333'}).status_code, 404)

    # --- venta
    def test_venta_descuenta_stock_calcula_total_y_registra_movimiento(self):
        self.client.login(username='trab', password='x12345678')
        r = self.vender(['222', '111'], ['2', '3'], mayor_edad='on')
        v = Venta.objects.get()
        self.assertRedirects(r, reverse('ventas:detalle', args=[v.pk]))
        self.assertEqual(v.total, 2 * 1500 + 3 * 1000)
        self.assertEqual(v.usuario, self.trab)
        self.cola.refresh_from_db(); self.cerveza.refresh_from_db()
        self.assertEqual((self.cola.stock, self.cerveza.stock), (1, 7))
        self.assertEqual(MovimientoStock.objects.filter(tipo='salida', motivo=f'Venta {v.pk}').count(), 2)

    def test_precio_se_guarda_en_el_detalle(self):
        self.client.login(username='trab', password='x12345678')
        self.vender(['222'], ['1'])
        self.cola.precio = 9999; self.cola.save()
        d = Venta.objects.get().detalles.get()
        self.assertEqual(d.precio_unitario, 1500)

    def test_venta_vacia_se_rechaza(self):
        self.client.login(username='trab', password='x12345678')
        r = self.vender([], [])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Venta.objects.count(), 0)

    def test_alcohol_exige_confirmar_mayoria_de_edad(self):
        self.client.login(username='trab', password='x12345678')
        r = self.vender(['111'], ['1'])
        self.assertContains(r, 'mayor de 18')
        self.assertEqual(Venta.objects.count(), 0)
        self.cerveza.refresh_from_db()
        self.assertEqual(self.cerveza.stock, 10)

    def test_venta_rechazada_conserva_el_carrito(self):
        self.client.login(username='trab', password='x12345678')
        r = self.vender(['111', '222'], ['2', '1'])  # falta confirmar mayoría de edad
        self.assertEqual({p['codigo']: p['cantidad'] for p in r.context['carrito']}, {'111': 2, '222': 1})
        self.assertContains(r, 'id="carrito-inicial"')

    def test_sin_alcohol_no_pide_confirmacion(self):
        self.client.login(username='trab', password='x12345678')
        self.vender(['222'], ['1'])
        self.assertEqual(Venta.objects.count(), 1)

    def test_stock_insuficiente_no_deja_nada_a_medias(self):
        self.client.login(username='trab', password='x12345678')
        r = self.vender(['111', '222'], ['1', '4'], mayor_edad='on')  # cola solo tiene 3
        self.assertContains(r, 'Stock insuficiente')
        self.assertEqual(Venta.objects.count(), 0)
        self.cerveza.refresh_from_db()
        self.assertEqual(self.cerveza.stock, 10)
        self.assertEqual(MovimientoStock.objects.count(), 0)

    def test_medio_de_pago_invalido(self):
        self.client.login(username='trab', password='x12345678')
        r = self.vender(['222'], ['1'], medio_pago='cheque')
        self.assertEqual(Venta.objects.count(), 0)
        self.assertContains(r, 'medio de pago')

    def test_producto_de_baja_no_se_puede_vender(self):
        self.client.login(username='trab', password='x12345678')
        self.vender(['333'], ['1'])
        self.assertEqual(Venta.objects.count(), 0)

    def test_cantidad_invalida_se_ignora(self):
        self.client.login(username='trab', password='x12345678')
        self.vender(['222'], ['-5'])
        self.assertEqual(Venta.objects.count(), 0)

    def test_cantidades_raras_no_provocan_error_500(self):
        self.client.login(username='trab', password='x12345678')
        for cantidad in ('9' * 25, '1.5', '²', 'abc', ''):
            r = self.vender(['222'], [cantidad])
            self.assertEqual(r.status_code, 200, cantidad)
        self.assertEqual(Venta.objects.count(), 0)

    def test_doble_envio_no_crea_dos_ventas(self):
        self.client.login(username='trab', password='x12345678')
        d = {'codigo': ['222'], 'cantidad': ['1'], 'medio_pago': 'efectivo', 'monto_recibido': '2000',
             'token': self.token()}
        self.client.post(self.url, d)
        r = self.client.post(self.url, d)  # mismo formulario enviado otra vez
        self.assertRedirects(r, reverse('ventas:lista'))
        self.assertEqual(Venta.objects.count(), 1)
        self.cola.refresh_from_db()
        self.assertEqual(self.cola.stock, 2)

    def test_envio_sin_token_o_con_token_inventado_se_rechaza(self):
        self.client.login(username='trab', password='x12345678')
        for token in (None, 'inventado'):
            d = {'codigo': ['222'], 'cantidad': ['1'], 'medio_pago': 'efectivo'}
            if token:
                d['token'] = token
            self.client.post(self.url, d)
        self.assertEqual(Venta.objects.count(), 0)

    def test_cantidad_sobre_el_maximo_se_rechaza(self):
        self.client.login(username='trab', password='x12345678')
        r = self.vender(['222'], ['1000'])
        self.assertContains(r, 'La cantidad máxima por producto es 999')
        self.cola.refresh_from_db()
        self.assertEqual(self.cola.stock, 3)

    # --- anular
    def crear_venta(self):
        self.client.login(username='trab', password='x12345678')
        self.vender(['222'], ['2'])
        self.client.logout()
        return Venta.objects.get()

    def test_admin_anula_y_devuelve_stock(self):
        v = self.crear_venta()
        self.client.login(username='adm', password='x12345678')
        self.client.post(reverse('ventas:anular', args=[v.pk]), {'motivo': 'Prueba'})
        v.refresh_from_db(); self.cola.refresh_from_db()
        self.assertEqual(v.estado, 'anulada')
        self.assertEqual(self.cola.stock, 3)
        self.assertTrue(MovimientoStock.objects.filter(tipo='entrada', motivo=f'Anulación venta {v.pk}').exists())

    def test_movimientos_guardan_quien_vendio_y_quien_anulo(self):
        v = self.crear_venta()
        self.assertEqual(MovimientoStock.objects.get(motivo=f'Venta {v.pk}').usuario, self.trab)
        self.client.login(username='adm', password='x12345678')
        self.client.post(reverse('ventas:anular', args=[v.pk]), {'motivo': 'Error de digitación'})
        self.assertEqual(MovimientoStock.objects.get(motivo=f'Anulación venta {v.pk}').usuario, self.admin)

    def test_anulacion_exige_motivo_y_guarda_quien_y_cuando(self):
        v = self.crear_venta()
        self.client.login(username='adm', password='x12345678')
        self.client.post(reverse('ventas:anular', args=[v.pk]), {'motivo': '   '})
        v.refresh_from_db()
        self.assertEqual(v.estado, 'completada')
        self.client.post(reverse('ventas:anular', args=[v.pk]), {'motivo': 'Cliente devolvió el producto'})
        v.refresh_from_db()
        self.assertEqual((v.estado, v.anulada_por, v.motivo_anulacion), ('anulada', self.admin, 'Cliente devolvió el producto'))
        self.assertIsNotNone(v.anulada_en)
        self.assertContains(self.client.get(reverse('ventas:detalle', args=[v.pk])), 'Cliente devolvió el producto')

    def test_no_se_anula_dos_veces(self):
        v = self.crear_venta()
        self.client.login(username='adm', password='x12345678')
        self.client.post(reverse('ventas:anular', args=[v.pk]), {'motivo': 'Prueba'})
        self.client.post(reverse('ventas:anular', args=[v.pk]), {'motivo': 'Prueba'})
        self.cola.refresh_from_db()
        self.assertEqual(self.cola.stock, 3)

    def test_trabajador_no_puede_anular(self):
        v = self.crear_venta()
        self.client.login(username='trab', password='x12345678')
        self.assertEqual(self.client.post(reverse('ventas:anular', args=[v.pk]), {'motivo': 'Prueba'}).status_code, 403)
        v.refresh_from_db()
        self.assertEqual(v.estado, 'completada')

    def test_anular_por_get_no_esta_permitido(self):
        v = self.crear_venta()
        self.client.login(username='adm', password='x12345678')
        self.assertEqual(self.client.get(reverse('ventas:anular', args=[v.pk])).status_code, 405)

    # --- historial / comprobante
    def test_trabajador_solo_ve_sus_ventas(self):
        v = self.crear_venta()
        self.client.login(username='otro', password='x12345678')
        self.assertEqual(self.client.get(reverse('ventas:detalle', args=[v.pk])).status_code, 404)
        self.assertEqual(len(self.client.get(reverse('ventas:lista')).context['object_list']), 0)

    def test_admin_ve_todas_y_el_comprobante(self):
        v = self.crear_venta()
        self.client.login(username='adm', password='x12345678')
        self.assertEqual(len(self.client.get(reverse('ventas:lista')).context['object_list']), 1)
        self.assertContains(self.client.get(reverse('ventas:detalle', args=[v.pk])), 'Anular venta')

    def test_comprobante_muestra_la_hora(self):
        from django.utils import timezone
        v = self.crear_venta()
        self.assertLess((timezone.now() - v.creada_en).total_seconds(), 60)
        self.client.login(username='trab', password='x12345678')
        hora = timezone.localtime(v.creada_en).strftime('%H:%M')
        self.assertContains(self.client.get(reverse('ventas:detalle', args=[v.pk])), hora)


class VueltoTests(BaseVenta):
    """En efectivo se ingresa lo que entrega el cliente: debe alcanzar y se calcula el vuelto."""

    def setUp(self):
        self.client.login(username='trab', password='x12345678')

    def test_calcula_y_guarda_el_vuelto(self):
        r = self.vender(['222'], ['2'], monto_recibido='5000', follow=True)
        v = Venta.objects.get()
        self.assertEqual((v.total, v.monto_recibido, v.vuelto), (3000, 5000, 2000))
        self.assertContains(r, 'Vuelto: $2.000')

    def test_monto_que_no_alcanza_se_rechaza(self):
        r = self.vender(['222'], ['2'], monto_recibido='2000')
        self.assertContains(r, 'El monto recibido no alcanza: faltan $1.000.')
        self.assertEqual(Venta.objects.count(), 0)
        self.cola.refresh_from_db()
        self.assertEqual(self.cola.stock, 3)

    def test_efectivo_exige_monto_y_tarjeta_no(self):
        for monto in ('', 'abc', '-500'):
            r = self.vender(['222'], ['1'], monto_recibido=monto)
            self.assertContains(r, 'Ingresa el monto que entregó el cliente', msg_prefix=monto)
        self.vender(['222'], ['1'], medio_pago='tarjeta', monto_recibido='')
        v = Venta.objects.get()
        self.assertEqual((v.medio_pago, v.monto_recibido, v.vuelto), ('tarjeta', None, None))

    def test_monto_exagerado_se_rechaza(self):
        r = self.vender(['222'], ['1'], monto_recibido='99999999')
        self.assertContains(r, 'error de digitación')
        self.assertEqual(Venta.objects.count(), 0)

    def vender(self, codigos, cantidades, follow=False, **extra):
        d = {'codigo': codigos, 'cantidad': cantidades, 'medio_pago': 'efectivo', 'token': self.token()}
        d.update(extra)
        return self.client.post(self.url, d, follow=follow)


class AnulacionDelDiaTests(BaseVenta):
    def setUp(self):
        self.venta = registrar_venta(self.trab, {'222': 1}, 'tarjeta')
        self.url_anular = reverse('ventas:anular', args=[self.venta.pk])
        self.client.login(username='adm', password='x12345678')

    def test_no_se_anula_una_venta_de_otro_dia(self):
        Venta.objects.filter(pk=self.venta.pk).update(fecha=timezone.localdate() - timedelta(days=30))
        r = self.client.post(self.url_anular, {'motivo': 'Error'}, follow=True)
        self.assertContains(r, 'Solo se pueden anular ventas del día')
        self.venta.refresh_from_db()
        self.assertEqual(self.venta.estado, 'completada')

    def test_venta_de_hoy_si_se_anula(self):
        self.client.post(self.url_anular, {'motivo': 'Error'})
        self.venta.refresh_from_db()
        self.assertEqual(self.venta.estado, 'anulada')

    def test_comprobante_no_ofrece_anular_ventas_antiguas(self):
        Venta.objects.filter(pk=self.venta.pk).update(fecha=timezone.localdate() - timedelta(days=1))
        r = self.client.get(reverse('ventas:detalle', args=[self.venta.pk]))
        self.assertNotContains(r, 'Anular venta')
        self.assertContains(r, 'Solo se anulan ventas del día')


class CierreCajaTests(BaseVenta):
    def setUp(self):
        registrar_venta(self.trab, {'222': 2}, 'efectivo', monto_recibido=5000)  # 3.000 en efectivo
        registrar_venta(self.trab, {'111': 1}, 'tarjeta', mayor_edad=True)      # 1.000 con tarjeta
        anulada = registrar_venta(self.trab, {'222': 1}, 'efectivo', monto_recibido=1500)
        Venta.objects.filter(pk=anulada.pk).update(estado='anulada')            # no cuenta
        self.url_cierre = reverse('ventas:cierre')

    def test_solo_admin(self):
        self.client.login(username='trab', password='x12345678')
        self.assertEqual(self.client.get(self.url_cierre).status_code, 403)

    def test_cierre_que_cuadra(self):
        self.client.login(username='adm', password='x12345678')
        r = self.client.get(self.url_cierre)
        self.assertEqual(r.context['resumen'], {'efectivo': 3000, 'tarjeta': 1000, 'cantidad': 2})
        r = self.client.post(self.url_cierre, {'fondo_inicial': 10000, 'efectivo_contado': 13000}, follow=True)
        self.assertContains(r, 'el efectivo cuadra')
        c = CierreCaja.objects.get()
        self.assertEqual((c.efectivo_esperado, c.diferencia, c.cerrada_por), (13000, 0, self.admin))

    def test_diferencia_exige_observacion(self):
        self.client.login(username='adm', password='x12345678')
        r = self.client.post(self.url_cierre, {'fondo_inicial': 10000, 'efectivo_contado': 12000})
        self.assertContains(r, 'explica la diferencia')
        self.assertFalse(CierreCaja.objects.exists())
        r = self.client.post(self.url_cierre, {'fondo_inicial': 10000, 'efectivo_contado': 12000,
                                               'observacion': 'Vuelto mal dado'}, follow=True)
        self.assertContains(r, 'faltan $1.000')
        self.assertEqual(CierreCaja.objects.get().diferencia, -1000)

    def test_despues_del_cierre_no_se_vende_ni_se_anula_ni_se_cierra_otra_vez(self):
        self.client.login(username='adm', password='x12345678')
        self.client.post(self.url_cierre, {'fondo_inicial': 0, 'efectivo_contado': 3000})
        r = self.vender(['222'], ['1'])
        self.assertContains(r, 'La caja de hoy ya está cerrada')
        self.assertEqual(Venta.objects.count(), 3)
        v = Venta.objects.filter(estado='completada').first()
        r = self.client.post(reverse('ventas:anular', args=[v.pk]), {'motivo': 'x'}, follow=True)
        self.assertContains(r, 'La caja de hoy ya está cerrada')
        self.client.post(self.url_cierre, {'fondo_inicial': 0, 'efectivo_contado': 3000})
        self.assertEqual(CierreCaja.objects.count(), 1)
