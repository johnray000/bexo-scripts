#!/usr/bin/env python3
"""Prueba telefono/video_mercadopago.py con un teléfono simulado (pantallas inventadas, sin datos reales).
   python3 pruebas/probar_video_mercadopago.py"""
import os
import sys
import tempfile
from datetime import date, timedelta
from xml.sax.saxutils import quoteattr

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, 'telefono'))
import video_mercadopago as vm  # noqa: E402
import okx_ordenes  # noqa: E402
import prex  # noqa: E402

HOY, CUENTA, ALTO = date.today(), '1234567890123', 2400
MESES = list(__import__('itau').MESES)
ORDEN = HOY - timedelta(days=4)


class Tel:
    def __init__(self, cuenta_visible=True):
        self.pant, self.scroll, self.pasos, self.cuenta_visible, self.t = 'termux', 0, [], cuenta_visible, 0

    def filas(self):
        y, out = 700, []
        for d in range(12):
            f = HOY - timedelta(days=d)
            out.append(('%02d de %s' % (f.day, MESES[f.month - 1]), y))
            y += 120
            for i in range(4):
                nombre, monto = 'Persona %d-%d' % (d, i), '+500'
                if d == 4 and i in (1, 3):
                    nombre, monto = 'Maria Ejemplo %d' % i, '+1000'
                if d == 2 and i == 0:
                    nombre, monto = 'Otro Dia', '+1000'
                for t in (nombre, monto + ' pesos uruguayos', 'Transferencia recibida', '1%d:0%d' % (i, i)):
                    out.append((t, y))
                y += 200
        return [(t, yy - self.scroll) for t, yy in out]

    def nodos(self):
        return {'termux': [('$', 100)], 'google': [('18:25', 500)], 'play': [('Cerrar', 100), ('Abrir', 600)],
                'huella': [('Usar PIN', 1500)],
                'inicio': [('Saldo, 10 pesos', 500), ('Ingresar dinero ya', 1900), ('Ingresar', 700),
                           ('Transferir', 701)],
                'cuenta': [('Tus datos', 300), ('Titular Ejemplo', 400)]
                + ([('1234 5678 90123', 500)] if self.cuenta_visible else []),
                'lista': [('Movimientos de tu dinero', 150)] + self.filas(),
                'detalle': [('Transferencia recibida', 300), ('De Maria', 500)]}[self.pant]

    def adb(self, *a, **k):
        c = ' '.join(a)
        if 'uiautomator dump' in c:
            if self.pant == 'huella':
                self.t += 1
                self.pant = 'inicio' if self.t > 3 else 'huella'
            paq = {'play': 'com.android.vending', 'termux': 'termux', 'google': 'chrome'}.get(self.pant, vm.mp.PAQUETE)
            return '<?xml version="1.0"?><hierarchy>%s</hierarchy>' % ''.join(
                '<node package="%s" text=%s bounds="[500,%d][580,%d]"/>' % (paq, quoteattr(t), max(y, 0), max(y, 0))
                for t, y in self.nodos())
        if 'google.com' in c:
            self.pant = 'google'
        elif 'market:' in c:
            self.pant = 'play'
        elif 'input tap' in c:
            y = int(a[-1])
            t = next(t for t, yy in self.nodos() if max(yy, 0) == y)
            self.pasos.append(t)
            if self.pant == 'inicio' and t != 'Ingresar' and not t.startswith('Saldo,'):
                raise AssertionError('tocó ' + t)
            if self.pant == 'lista':
                self.pasos[-1] = [n for n, yy in self.nodos() if yy == y][0]
            self.pant = {'play': 'huella', 'lista': 'detalle'}.get(self.pant,
                                                                   'cuenta' if t == 'Ingresar' else 'lista')
        elif 'KEYCODE_BACK' in c:
            self.pant = {'detalle': 'lista', 'cuenta': 'inicio'}[self.pant]
        elif 'swipe' in c:
            self.scroll = max(0, self.scroll + int(a[4]) - int(a[6]))
        return ''


class Proc:
    def poll(self):
        return None


def correr(tel):
    reloj = [0.0]
    tiempo = type('T', (), {'time': staticmethod(lambda: reloj[0]), 'strftime': staticmethod(lambda f: '0'),
                            'sleep': staticmethod(lambda s: reloj.__setitem__(0, reloj[0] + s))})
    for m in (vm, vm.v, vm.mp, prex, okx_ordenes):
        m.time, m.adb = tiempo, tel.adb
    tmp = tempfile.mkdtemp()
    vm.mp.DESCARGAS = prex.DESCARGAS = tmp
    vm.conectar, vm.bloqueado, vm.tamano_pantalla = (lambda: True), (lambda: False), (lambda: (1080, ALTO))
    vm.mp.vibrar, vm.mp.avisar = (lambda *a: None), (lambda *a: None)
    vm.v.grabar, vm.v.cortar = (lambda *a: Proc()), (lambda p: None)
    sys.argv = ['x', '--fecha', ORDEN.strftime('%d/%m/%Y'), '--monto', '1000', '--cuenta', CUENTA]
    vm.main()
    return reloj[0]


def comprobar(que, ok):
    print('%s: %s' % ('BIEN' if ok else 'MAL', que))
    return ok


tel = Tel()
seg = correr(tel)
res = [comprobar('recorrido y detalles solo del día y monto de la orden: %s' % tel.pasos,
                 tel.pasos == ['Abrir', 'Ingresar', 'Saldo, 10 pesos', 'Maria Ejemplo 1', 'Maria Ejemplo 3']),
       comprobar('termina en la lista (%d s de pausas)' % seg, tel.pant == 'lista')]
try:
    correr(Tel(cuenta_visible=False))
    res.append(comprobar('sin N° de cuenta se frena', False))
except SystemExit as e:
    res.append(comprobar('sin N° de cuenta se frena: %s' % e, 'cuenta' in str(e)))
sys.exit(0 if all(res) else 1)
