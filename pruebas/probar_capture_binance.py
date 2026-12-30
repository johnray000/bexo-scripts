#!/usr/bin/env python3
"""Prueba capture_binance.py sin teléfono, con pantallas armadas como las grabadas el 30/12 (datos inventados).

  python3 pruebas/probar_capture_binance.py
"""
import os
import sys
import tempfile
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
import binance_orden as b  # noqa: E402
import bexo_ntfy  # noqa: E402
import capture_binance as cb  # noqa: E402

PAQ = 'com.binance.dev'
tmp = tempfile.mkdtemp()
b.PAQ, cb.VENTAS = PAQ, os.path.join(tmp, 'ventas.json')
JPG = b'\xff\xd8' + b'x' * 300 + b'\xff\xd9'
avisos, mandados = [], []
bexo_ntfy.tema = lambda: 'tema'
bexo_ntfy.publicar = lambda t, x, p=3, acciones=(), secuencia=None, **k: avisos.append(
    (t, x, [a['label'] for a in acciones], secuencia)) or True
cb.capture_cliente.mandar = lambda mov, foto, origen: mandados.append((mov, foto)) or (True, 'enviado')
AHORA = time.mktime((2026, 12, 30, 17, 58, 0, 0, 0, -1))
LINK = 'https://c2c.binance.com/es-LA/adv?code=1&monto=47600&pago=PagoMovil&mov=%s&seq=rec-%s&fin=https://x/fin'
malas = 0


def ver(nombre, ok, detalle=''):
    global malas
    malas += not ok
    print(('BIEN ' if ok else 'MAL  ') + nombre + ('' if ok else ' → %r' % (detalle,)))


def n(clase, t, x1, y1, x2, y2, clic=False, hijos=''):
    return '<node class="android.widget.%s" text="%s" package="%s" clickable="%s" bounds="[%d,%d][%d,%d]">%s</node>' % (
        clase, t, PAQ, str(clic).lower(), x1, y1, x2, y2, hijos)


def burbuja(hora, y, der=False):
    x = 670 if der else 50
    return n('FrameLayout', '', x, y, x + 360, y + 500, True, n('ImageView', '', x, y, x + 360, y + 450) +
             n('TextView', hora, x + 277, y + 460, x + 340, y + 490))


def chat(fotos='', campo='Ingresa un mensaje', monto='47,600', apodo='Trader_1', dichos=(), enviar=True):
    lista = n('TextView', 'Buen  día espero el capturé', 206, 679, 1010, 777) + fotos + ''.join(
        n('TextView', d, 300, 1900 + i, 1010, 1950 + i) for i, d in enumerate(dichos))
    return '<hierarchy>' + n('TextView', apodo, 220, 106, 443, 155, True) + \
        n('TextView', 'Vender USDT con %s VES' % monto, 40, 236, 782, 287) + \
        n('Button', 'Pago recibido', 807, 253, 1040, 313, True) + \
        n('RecyclerView', '', 0, 350, 1080, 2150, False, lista) + \
        n('ImageView', '', 40, 2155, 130, 2245, True) + n('EditText', campo, 150, 2172, 930, 2229, True) + \
        (n('ImageView', '', 930, 2160, 1010, 2240, True) if enviar else '') + '</hierarchy>'


DETALLE = '<hierarchy>' + n('TextView', 'Pendiente de tu liberación', 40, 225, 1040, 312) + \
    n('TextView', 'Trader_1', 141, 527, 341, 568) + n('Button', 'Chat', 893, 527, 1005, 587, True) + \
    n('TextView', 'Bs 47,600', 120, 806, 990, 863) + n('Button', 'Pago recibido', 120, 1709, 1040, 1809, True) + '</hierarchy>'
LIBERAR = '<hierarchy>' + n('TextView', '¿Recibiste el pago?', 40, 1723, 990, 1789) + \
    n('Button', 'Confirmar liberación', 38, 2140, 1042, 2240, True) + '</hierarchy>'
VISOR = '<hierarchy>' + n('ImageView', '', 0, 0, 1080, 2360) + n('ImageView', '', 940, 2067, 1040, 2167, True) + '</hierarchy>'


class Falsa:
    """El teléfono: en qué pantalla está y qué se tocó."""

    def __init__(self, donde='chat', fotos='', frente=PAQ, campo='Ingresa un mensaje', envia=True, baja=JPG, **kw):
        self.donde, self.burbujas, self.frente, self.campo = donde, fotos, frente, campo
        self.envia, self.baja, self.kw = envia, baja, kw
        self.tocados, self.dichos, self.galeria, self.traida = [], [], {'/sdcard/Pictures/vieja.jpg'}, 0

    def preparar(self):
        return True

    def al_frente(self):
        return 'mCurrentFocus=' + self.frente

    def traer(self):
        self.traida += 1
        self.frente = PAQ
        return True

    def leer(self):
        xml = {'detalle': DETALLE, 'liberar': LIBERAR, 'foto': VISOR}.get(self.donde) or chat(
            self.burbujas, self.campo, dichos=self.dichos, **self.kw)
        return cb.cajas(xml, PAQ)

    def tocar(self, que, c):
        if que not in cb.MIS_BOTONES or cb.PROHIBIDO.search(cb.plano(c.t)):
            raise b.Frenado('prohibido ' + c.t)
        self.tocados.append(que)
        if que == 'Chat':
            self.donde = 'chat'
        elif que == 'la imagen del chat':
            self.donde = 'foto'
        elif que == 'descargar la imagen' and self.baja:
            self.galeria.add('/sdcard/Pictures/Pic_%d.jpg' % len(self.galeria))
        elif que == 'enviar el mensaje' and self.envia:
            self.dichos.append(self.campo)
            self.campo = 'Ingresa un mensaje'

    def atras(self):
        self.donde = 'chat'

    def teclado(self):
        return False

    def escribir(self, t):
        self.campo = t

    def borrar(self, k):
        self.campo = 'Ingresa un mensaje'

    def deslizar(self, arriba):
        pass

    def fotos(self):
        return set(self.galeria)

    def traer_foto(self, r):
        return self.baja

    def guardar(self, x):
        return x

    def esperar(self, s):
        pass


def orden(estado, num='1', total='47600', creada=AHORA - 240):
    return {'orderNumber': num, 'tradeType': 'SELL', 'orderStatus': estado, 'fiat': 'VES', 'totalPrice': total,
            'createTime': int(creada * 1000)}


def nueva(mov='MOV-1', pagada=None, ahora=AHORA):
    """Una venta armada hace 5 min, ya con orden y pagada."""
    for m in list(cb.leer_ventas()):
        cb.olvidar(m)
    avisos.clear(), mandados.clear()
    cb.anotar(LINK % (mov, mov), 47600, 'Trader_1', ahora=ahora - 300)
    r = cb.mirar([orden('BUYER_PAYED')], ahora)
    if pagada:
        cb.guardar(mov, pagada=pagada)
    return r


bien = lambda *a: (True, '')  # noqa: E731
mirar = lambda P, rev=bien, ahora=AHORA, **k: cb.mirar_chat('MOV-1', P=P, ahora=ahora, revisar=rev, carpeta=tmp, **k)  # noqa: E731
FOTO = burbuja('17:55', 1247)

ver('marcaron pagado: hay que mirar el chat', nueva() == ['MOV-1'])
P = Falsa(fotos=FOTO)
r = mirar(P)
v = cb.leer_ventas()['MOV-1']
ver('la imagen está: la baja y te avisa que liberes', r == 'capture ok' and v['mandar'] and 'liberá con tu huella' in avisos[-1][1]
    and P.tocados == ['la imagen del chat', 'descargar la imagen'] and P.donde == 'chat', (r, P.tocados, avisos))
ver('antes de que liberes no le manda nada al cliente', cb.mirar([orden('BUYER_PAYED')], AHORA + 30) == [] and not mandados)
cb.mirar([orden('IN_APPEAL')], AHORA + 60)
ver('en apelación tampoco', not mandados)
cb.mirar([orden('COMPLETED')], AHORA + 90)
ver('liberaste: se la manda, una vez, con el botón FIN', mandados == [('MOV-1', JPG)] and avisos[-1][2] == ['✅ FIN']
    and not cb.leer_ventas(), (mandados, avisos[-1:]))
cb.mirar([orden('COMPLETED')], AHORA + 120)
ver('la vuelta siguiente no la repite', len(mandados) == 1)

nueva()
mirar(Falsa(fotos=FOTO))
cb.mirar([orden('CANCELLED')], AHORA + 60)
ver('se canceló con la imagen ya bajada: nada al cliente y Rearmar', not mandados and avisos[-1][2] == ['🔁 Rearmar']
    and not cb.leer_ventas(), avisos[-1:])

nueva()
P = Falsa()
ver('sin imagen y recién pagada: espera, no toca nada', mirar(P) == 'sin imagen todavía' and not P.tocados, P.tocados)
ver('a los 4 min 50 todavía no la pide', mirar(P, ahora=AHORA + 290) == 'sin imagen todavía')
r = mirar(P, ahora=AHORA + 301)
ver('a los 5 min la pide', r == 'pedida' and P.dichos == [cb.MENSAJE], (r, P.dichos))
ver('una sola vez', mirar(P, ahora=AHORA + 700) == 'sin imagen todavía' and len(P.dichos) == 1)
P.burbujas = burbuja('18:03', 1247)
ver('si después la manda, la toma', mirar(P, ahora=AHORA + 400) == 'capture ok')

nueva(pagada=AHORA - 400)
P = Falsa(envia=False)
r = mirar(P)
ver('si el mensaje no sale, lo borra y te avisa', r == 'no pude pedirla' and P.campo == 'Ingresa un mensaje' and
    'pedíselo vos' in avisos[-1][1], (r, P.campo))
nueva(pagada=AHORA - 400)
P = Falsa(campo='estoy escribiendo')
ver('si estás escribiendo no toca nada', mirar(P) == 'estás escribiendo' and not P.tocados)
nueva(pagada=AHORA - 400)
P = Falsa(donde='liberar', fotos=FOTO)
ver('con la hoja de liberar en pantalla no toca nada', mirar(P) == 'otra pantalla' and not P.tocados, P.tocados)

nueva()
P = Falsa(donde='detalle', fotos=FOTO)
ver('desde el detalle entra al chat', mirar(P) == 'capture ok' and P.tocados[0] == 'Chat', P.tocados)
nueva()
P = Falsa(donde='detalle')
mirar(P)
P.donde = 'detalle'
ver('si volvés al detalle para liberar, no te manda de nuevo al chat', mirar(P) == 'en el detalle' and P.tocados == ['Chat'])

nueva()
P = Falsa(fotos=FOTO, frente='com.whatsapp')
r = mirar(P)
ver('en otra app no te saca: avisa con botón, una vez', r == 'en otra app' and not P.traida and avisos[-1][2] == ['📷 Buscar capture'], avisos)
k = len(avisos)
mirar(P)
ver('el aviso no se repite', len(avisos) == k)
ver('con el botón trae Binance y lo busca', mirar(P, ya=True) == 'capture ok' and P.traida == 1)
nueva()
P = Falsa(fotos=FOTO, frente='com.google.android.apps.nexuslauncher')
ver('en la pantalla de inicio va solo', mirar(P) == 'capture ok' and P.traida == 1)

nueva()
P = Falsa(fotos=FOTO)
r = mirar(P, rev=lambda *a: (False, 'el capture dice Bs 40000 y la orden es de Bs 47600'))
cb.mirar([orden('COMPLETED')], AHORA + 60)
ver('otro monto: no la manda sola, te deja Mandar igual', r == 'no coincide' and not mandados and '📤 Mandar igual' in avisos[-1][2], avisos[-1:])
cb.comando('MOV-1', 'enviar')
cb.mirar([orden('COMPLETED')], AHORA + 90)
ver('Mandar igual: sale', len(mandados) == 1)
nueva()
P = Falsa(fotos=FOTO)
r = mirar(P, rev=lambda *a: (False, 'no es un comprobante'))
ver('una foto que no es comprobante se saltea y sigue esperando', r == 'no es un comprobante' and
    mirar(P) == 'sin imagen todavía' and P.tocados.count('la imagen del chat') == 1)

nueva()
ver('imagen de una venta vieja (otra hora): no', mirar(Falsa(fotos=burbuja('14:10', 1247))) == 'sin imagen todavía')
ver('imagen que mandaste vos (a la derecha): no', mirar(Falsa(fotos=burbuja('17:55', 1247, der=True))) == 'sin imagen todavía')
ver('chat de otra orden (otros Bs): no', mirar(Falsa(fotos=FOTO, monto='5,000')) == 'otra pantalla')
cb.guardar('MOV-1', iguales=2)
ver('dos ventas iguales y otro trader: no', mirar(Falsa(fotos=FOTO, apodo='Otro')) == 'otra pantalla')
P = Falsa(fotos=FOTO, baja=None)
for _ in range(3):
    r = mirar(P)
ver('si no la puede bajar, avisa a la tercera y no sigue insistiendo', r == 'no la pude bajar' and
    'no la pude bajar' in avisos[-1][0] and mirar(P) == 'sin imagen todavía', avisos[-1:])

nueva()
cb.anotar(LINK % ('MOV-2', 'MOV-2'), 47600, 'Trader_2', ahora=AHORA - 100)
cb.mirar([orden('BUYER_PAYED'), orden('TRADING', '2', creada=AHORA - 90)], AHORA)
v = cb.leer_ventas()
ver('dos ventas por los mismos Bs: cada orden con la suya', v['MOV-1']['orden'] == '1' and v['MOV-2']['orden'] == '2' and
    v['MOV-1']['iguales'] == 2, v)
nueva()
for m in list(cb.leer_ventas()):
    cb.olvidar(m)
cb.anotar(LINK % ('MOV-3', 'MOV-3'), 5000, 'T', ahora=AHORA)
cb.mirar([orden('COMPLETED', '9', '5000', creada=AHORA - 3000)], AHORA)
ver('una venta de antes de armar no se confunde', cb.leer_ventas()['MOV-3']['orden'] == '')
cb.mirar([], AHORA + 3000)
ver('armada y nunca colocada: se olvida', not cb.leer_ventas())
nueva()
cb.mirar([orden('COMPLETED')], AHORA + 10)
cb.mirar([orden('COMPLETED')], AHORA + 700)
ver('liberada y sin imagen 10 min: te avisa', 'sin capture' in avisos[-1][0] and not mandados and not cb.leer_ventas())
try:
    cb.Pantalla().tocar('Chat', cb.cajas('<h>' + n('Button', 'Pago recibido', 0, 0, 9, 9, True) + '</h>', PAQ)[0])
    ver('nunca toca Pago recibido', False)
except b.Frenado:
    ver('nunca toca Pago recibido', True)
print('todo bien' if not malas else '%d mal' % malas)
sys.exit(1 if malas else 0)
