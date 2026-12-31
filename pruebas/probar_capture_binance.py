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
b.PAQ, cb.VENTAS, cb.MANUALES = PAQ, os.path.join(tmp, 'ventas.json'), os.path.join(tmp, 'manuales.json')
JPG = b'\xff\xd8' + b'x' * 300 + b'\xff\xd9'
avisos, mandados = [], []
bexo_ntfy.tema = lambda: 'tema'
bexo_ntfy.publicar = lambda t, x, p=3, acciones=(), secuencia=None, **k: avisos.append(
    (t, x, [a['label'] for a in acciones], secuencia)) or True
cb.capture_cliente.estado = lambda mov, **k: 'nada'
cb.capture_cliente.mandar = lambda mov, foto, origen, **k: mandados.append((mov, foto)) or (True, 'enviado')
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
    n('TextView', 'Trader_1', 141, 527, 341, 568) + n('ViewGroup', '', 893, 517, 1005, 587, True, n('Button', 'Chat', 893, 527, 1005, 587)) + \
    n('TextView', 'Bs 47,600', 120, 806, 990, 863) + n('Button', 'Pago recibido', 120, 1709, 1040, 1809, True) + '</hierarchy>'
LIBERAR = '<hierarchy>' + n('TextView', '¿Recibiste el pago?', 40, 1723, 990, 1789) + \
    n('Button', 'Confirmar liberación', 38, 2140, 1042, 2240, True) + '</hierarchy>'
BARRA = ''.join(n('TextView', t, 100 + i * 215, 2240, 150 + i * 215, 2276) for i, t in enumerate(
    ('P2P', 'Órdenes', 'Anuncios', 'Chat', 'Perfil')))
ANUNCIOS = '<hierarchy>' + n('TextView', 'Comercio por bloques', 431, 134, 827, 192) + n('TextView', '47,600', 250, 390, 400, 430) + \
    n('Button', 'Vender', 842, 820, 1042, 880, True) + BARRA + '</hierarchy>'
INICIO = '<hierarchy>' + n('TextView', 'P2P', 100, 700, 220, 760) + n('TextView', 'Depositar', 300, 700, 420, 760) + '</hierarchy>'
RARA = '<hierarchy>' + n('TextView', 'Mercados', 100, 700, 220, 760) + '</hierarchy>'
HUELLA = '<hierarchy>' + n('TextView', 'Verificación de seguridad', 100, 700, 620, 760) + '</hierarchy>'
ARMANDO = '<hierarchy>' + n('TextView', 'Vendes', 100, 700, 220, 760) + n('Button', 'Realizar Orden', 100, 2000, 900, 2100, True) + '</hierarchy>'


def lista(items):
    return '<hierarchy>' + n('TextView', 'En curso (1)', 40, 250, 250, 300, True) + n('TextView', 'Completadas', 300, 250, 550, 300, True) + ''.join(
        n('TextView', 'Vender USDT', 40, 500 + i * 400, 300, 540 + i * 400) + n('TextView', m, 700, 560 + i * 400, 1000, 600 + i * 400) +
        n('TextView', a, 40, 640 + i * 400, 300, 680 + i * 400) for i, (m, a) in enumerate(items)) + BARRA + '</hierarchy>'


EXITO = '<hierarchy>' + n('TextView', 'Vendido 42.72 USDT con éxito', 302, 722, 777, 772) + '</hierarchy>'
VISOR = '<hierarchy>' + n('ImageView', '', 0, 0, 1080, 2360) + n('ImageView', '', 940, 2067, 1040, 2167, True) + '</hierarchy>'


class Falsa:
    """El teléfono: en qué pantalla está y qué se tocó."""

    def __init__(self, donde='chat', fotos='', frente=PAQ, campo='Ingresa un mensaje', envia=True, baja=JPG, **kw):
        self.donde, self.burbujas, self.frente, self.campo = donde, fotos, frente, campo
        self.items = kw.pop('items', [('5,000 VES', 'Otro'), ('47,600 VES', 'Trader_1')])
        self.detalle_raro = kw.pop('detalle_raro', False)
        self.vieja, self.barra_chats, self.pagada = kw.pop('vieja', False), kw.pop('barra_chats', True), kw.pop('pagada', False)
        self.apodo_lista, self.sin_chats = kw.pop('apodo_lista', 'Trader_1'), kw.pop('sin_chats', False)
        self.envia, self.baja, self.kw = envia, baja, kw
        self.kw_exito = 'inicio'
        self.atras_n, self.reinicios, self.paquetes = 0, 0, 0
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
        xml = {'detalle': DETALLE, 'liberar': LIBERAR, 'foto': VISOR, 'exito': EXITO, 'anuncios': ANUNCIOS, 'inicio': INICIO,
               'rara': RARA, 'armando': ARMANDO, 'huella': HUELLA, 'nada': '', 'ordenes': lista(self.items if self.pagada else []),
               'completadas': lista([] if self.vieja or self.pagada else self.items),
               'chats': '<hierarchy>' + n('TextView', 'Chats', 40, 130, 300, 190) + ('' if self.sin_chats else n(
                   'TextView', self.apodo_lista, 200, 500, 500, 540)) + (BARRA if self.barra_chats else '') + '</hierarchy>',
               'ajeno': chat('', self.campo, monto='5,000', apodo='Otro'), 'sin leer': ''}.get(self.donde)
        if xml is None:
            xml = chat(
            self.burbujas, self.campo, dichos=self.dichos, **self.kw)
        return cb.cajas(xml, PAQ)

    def tocar(self, que, c):
        if que not in cb.MIS_BOTONES or cb.PROHIBIDO.search(cb.plano(c.t)):
            raise b.Frenado('prohibido ' + c.t)
        self.tocados.append(que)
        if que in ('Chat', 'el trader en la lista'):
            self.donde = 'chat'
        elif que == 'P2P':
            self.donde = 'anuncios'
        elif que == 'Órdenes (abajo)':
            self.donde = 'ordenes'
        elif que == 'Chat (abajo)':
            self.donde = 'chats'
        elif que == 'la pestaña de la lista':
            self.donde = 'ordenes' if 'curso' in c.t else 'completadas'
        elif que == 'la orden en la lista':
            self.eligio = c.y
            self.donde = 'rara' if self.detalle_raro else 'detalle'
        elif que == 'la imagen del chat':
            self.donde = 'foto'
        elif que == 'descargar la imagen' and self.baja:
            self.galeria.add('/sdcard/Pictures/Pic_%d.jpg' % len(self.galeria))
        elif que == 'enviar el mensaje' and self.envia:
            self.dichos.append(self.campo)
            self.campo = 'Ingresa un mensaje'

    def atras(self):
        self.atras_n += 1
        self.donde = {'foto': 'chat', 'exito': self.kw_exito, 'rara': 'completadas' if self.detalle_raro else 'rara'}.get(self.donde, 'inicio')

    def en_inicio(self):
        return self.donde == 'sin leer'

    def tocar_p2p_sin_ver(self):
        self.donde = 'anuncios'

    def reiniciar(self):
        self.reinicios += 1
        self.donde = 'sin leer'

    def anotar(self, que):
        pass

    def cerrar_viaje(self, llego):
        self.paquetes += not llego
        return 'x.tgz'

    def teclado(self):
        return False

    def escribir(self, t):
        self.campo = t

    def borrar(self, k):
        self.campo = 'Ingresa un mensaje'

    def deslizar(self, arriba):
        pass

    def refrescar(self):
        self.vieja = self.vieja and self.donde != 'ordenes'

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

ver('marcaron pagado: avisa con botón y va a buscar la imagen', nueva() == ['MOV-1'] and avisos[-1][2] == ['📷 Traer capture'], avisos)
for donde in ('inicio', 'sin leer', 'anuncios', 'ordenes', 'completadas', 'chats', 'detalle', 'ajeno'):
    nueva()
    P = Falsa(donde=donde, fotos=FOTO, pagada=True)
    r = mirar(P)
    ver('pagada y Binance en "%s": la baja y te deja en el chat' % donde, r == 'capture ok' and P.donde == 'chat' and not mandados, (r, P.tocados))
nueva()
P = Falsa(donde='nada', fotos=FOTO, pagada=True)
ver('pagada y pantalla que no se deja leer (la huella): ni con el botón toca', mirar(P, ya=True) == 'ocupada' and not P.tocados and not P.atras_n)
nueva()
ver('liberaste: recién ahí busca la imagen', cb.mirar([orden('COMPLETED')], AHORA + 60) == ['MOV-1'] and '🔓' in avisos[-1][0])
P = Falsa(donde='exito', fotos=FOTO)
ver('"Vendido con éxito" y Atrás cae en el inicio: llega por Chats', mirar(P) == 'capture ok' and P.tocados[:3] ==
    ['P2P', 'Chat (abajo)', 'el trader en la lista'], P.tocados)
cb.mirar([orden('COMPLETED')], AHORA + 80)
ver('y se la manda', len(mandados) == 1)
for donde in ('inicio', 'sin leer', 'anuncios', 'ordenes', 'completadas', 'chats', 'rara', 'ajeno', 'detalle'):
    nueva()
    cb.mirar([orden('COMPLETED')], AHORA + 60)
    P = Falsa(donde=donde, fotos=FOTO)
    r = mirar(P)
    ver('Binance en "%s": llega y la baja' % donde, r == 'capture ok', (r, P.tocados))
for barra in (True, False):
    nueva()
    cb.mirar([orden('COMPLETED')], AHORA + 60)
    P = Falsa(donde='exito', fotos=FOTO, barra_chats=barra)
    P.kw_exito = 'chats'
    ver('Atrás cae en Chats (%s barra): entra por el nombre del trader' % ('con' if barra else 'sin'), mirar(P) == 'capture ok' and
        'el trader en la lista' in P.tocados, P.tocados)
nueva()
cb.mirar([orden('COMPLETED')], AHORA + 60)
P = Falsa(donde='exito', fotos=FOTO, sin_chats=True, vieja=True)
P.kw_exito = 'chats'
r = mirar(P)
ver('no está en Chats y Completadas sin cargar: refresca En curso, vuelve y entra', r == 'capture ok' and
    P.tocados.count('la pestaña de la lista') >= 3, (r, P.tocados))
nueva()
cb.mirar([orden('COMPLETED')], AHORA + 60)
P = Falsa(donde='chats', fotos=FOTO, apodo_lista='Trade…')
ver('nombre cortado en Chats: lo reconoce', mirar(P) == 'capture ok' and 'la orden en la lista' not in P.tocados, P.tocados)
nueva()
P = Falsa(donde='anuncios', fotos=FOTO, detalle_raro=True, pagada=True)
r = mirar(P)
ver('sin liberar, una pantalla que no conoce: no insiste solo', r == 'ocupada', (r, P.tocados))
nueva()
cb.mirar([orden('COMPLETED')], AHORA + 60)
cb.guardar('MOV-1', iguales=2)
P = Falsa(donde='completadas', sin_chats=True, fotos=FOTO, items=[('47,600 VES', 'Otro'), ('47,600 VES', 'Trader_1')])
ver('dos por los mismos Bs: entra en la del trader', mirar(P) == 'capture ok' and P.eligio > 900, P.tocados)
for donde in ('liberar', 'armando', 'huella', 'nada'):
    nueva()
    cb.mirar([orden('COMPLETED')], AHORA + 60)
    P = Falsa(donde=donde)
    ver('en medio de otra orden (%s) no interrumpe' % donde, mirar(P) == 'ocupada' and not P.tocados and not P.atras_n)
nueva()
cb.mirar([orden('COMPLETED')], AHORA + 60)
P = Falsa(donde='ajeno', campo='escribiendo a otro')
ver('escribiendo en otro chat: no interrumpe', mirar(P) == 'ocupada' and not P.atras_n)
nueva()
cb.mirar([orden('COMPLETED')], AHORA + 60)
P = Falsa(donde='anuncios', items=[], apodo='Otro', monto='1')
r = [mirar(P), mirar(P), mirar(P)]
ver('si no llega: prueba dos veces, avisa con el paquete y no insiste', r == ['no llegué al chat'] * 2 + ['otra pantalla'] and
    P.paquetes == 2 and 'x.tgz' in avisos[-1][1], (r, avisos[-1:]))
nueva()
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
ver('con la hoja de liberar en pantalla no toca nada', mirar(P) == 'ocupada' and not P.tocados, P.tocados)

nueva()
P = Falsa(donde='detalle', fotos=FOTO)
ver('desde el detalle entra al chat', mirar(P) == 'capture ok' and P.tocados[0] == 'Chat', P.tocados)

nueva()
P = Falsa(fotos=FOTO, frente='com.whatsapp')
k = len(avisos)
ver('en otra app recién pagada: no te saca ni repite el aviso', mirar(P) == 'en otra app' and not P.traida and len(avisos) == k)
r = mirar(P, ahora=AHORA + 301)
ver('en otra app no te saca: avisa con botón, una vez', r == 'en otra app' and not P.traida and avisos[-1][2] == ['💬 Pedir capture'], avisos)
k = len(avisos)
mirar(P, ahora=AHORA + 320)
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
ver('chat de otra orden (otros Bs): no', mirar(Falsa(fotos=FOTO, monto='5,000', items=[])) == 'no llegué al chat')
cb.guardar('MOV-1', iguales=2)
ver('dos ventas iguales y otro trader: no', mirar(Falsa(fotos=FOTO, apodo='Otro', items=[])) == 'no llegué al chat')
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
r = cb.mirar([orden('COMPLETED')], AHORA + 1300)
ver('liberada y sin imagen 20 min: te avisa y deja el botón', 'sin capture' in avisos[-1][0] and not mandados and r == []
    and avisos[-1][2] == ['📷 Buscar capture', '✅ Ya lo mandé', '✅ FIN'], avisos[-1:])

for m in list(cb.leer_ventas()):
    cb.olvidar(m)
avisos.clear(), mandados.clear()
cb.anotar(LINK % ('MOV-1', 'MOV-1'), 47600, 'Trader_1', ahora=AHORA - 300)
cb.mirar([], AHORA - 200)
ver('armada hace poco: no pregunta', not avisos)
cb.mirar([], AHORA - 100)
cb.mirar([], AHORA - 80)
ver('3 min y no aparece: pregunta una vez si la realizaste', len(avisos) == 1 and '¿Realizaste la orden?' in avisos[0][0], avisos)
cb.mirar([dict(orden('TRADING', creada=AHORA - 60), comprador='Otro_9')], AHORA - 50)
ver('aparece: "Orden realizada", con el trader que dice Binance', 'Orden realizada' in avisos[-1][0] and
    cb.leer_ventas()['MOV-1']['apodo'] == 'Otro_9', avisos[-1:])

for m in list(cb.leer_ventas()):
    cb.olvidar(m)
avisos.clear(), mandados.clear()
CL = [{'id': 'MOV-7', 'nombre': 'Ana', 'bs': 47600, 'hora': '17:40', 'fin': 'https://x/fin7'},
      {'id': 'MOV-8', 'nombre': 'Luis', 'bs': 52000, 'hora': '17:10', 'fin': 'https://x/fin8'}]
mano = dict(orden('COMPLETED', '20991234567890', creada=AHORA - 200), comprador='Trader_1')
os.path.exists(cb.MANUALES) and os.remove(cb.MANUALES)
cb.manuales([dict(mano, orderNumber='1', createTime=int((AHORA - 9000) * 1000))], AHORA - 300, pedir=lambda m: CL)
ver('las ventas de antes de instalarlo no se preguntan', not avisos)
cb.manuales([dict(mano, orderStatus='TRADING')], AHORA - 30, pedir=lambda m: CL)
ver('a mano y sin pagar: nada', not avisos)
cb.manuales([mano], AHORA, pedir=lambda m: None)
ver('sin red: queda para la vuelta siguiente', not avisos)
cb.manuales([mano], AHORA + 15, pedir=lambda m: 1 / 0)
ver('y no le insiste a la planilla enseguida', not avisos)
cb.manuales([mano], AHORA + 121, pedir=lambda m: CL)
cb.manuales([mano], AHORA + 135, pedir=lambda m: CL)
ver('a mano y liberada: pregunta el cliente, una vez', len(avisos) == 1 and avisos[0][2] == ['📤 Ana', '📤 Luis'], avisos)
ver('sin elegir no manda nada', cb.mirar([mano], AHORA + 20) == [] and not mandados)
mov = cb.elegir_cliente('manual-34567890', 1, ahora=AHORA + 30)
ver('elegís: busca la imagen de esa orden', mov == 'MOV-7' and cb.mirar([mano], AHORA + 40) == ['MOV-7'])
r = cb.mirar_chat('MOV-7', P=Falsa(fotos=FOTO), ahora=AHORA + 45, revisar=bien, carpeta=tmp)
cb.mirar([mano], AHORA + 60)
ver('y se la manda a ese cliente, con FIN', r == 'capture ok' and mandados == [('MOV-7', JPG)] and avisos[-1][2] == ['✅ FIN'], (r, mandados))
avisos.clear()
cb.manuales([mano], AHORA + 80, pedir=lambda m: CL)
ver('no vuelve a preguntar por esa', not avisos)
cb.manuales([dict(mano, orderNumber='77')], AHORA, pedir=lambda m: CL, mia=lambda o: True)
cb.manuales([dict(mano, orderNumber='78', fiat='ARS')], AHORA, pedir=lambda m: CL)
ver('las de tus anuncios o en otra moneda no se preguntan', not avisos)
nueva()
cb.manuales([orden('BUYER_PAYED')], AHORA, pedir=lambda m: CL)
cb.olvidar('MOV-1')
k = len(avisos)
cb.manuales([orden('COMPLETED')], AHORA + 90, pedir=lambda m: CL)
ver('la armada desde la tarjeta no se pregunta después', len(avisos) == k)
# 30/12, Anderson: la foto estaba bajada y la planilla no contestó al mandarla
bueno = cb.capture_cliente.mandar


def lista_para_mandar():
    nueva()
    mirar(Falsa(fotos=FOTO))
    avisos.clear()


def planilla(respuestas, estados=()):
    respuestas, estados, k = list(respuestas), list(estados), []
    cb.capture_cliente.mandar = lambda mov, foto, origen, **kw: k.append(kw) or respuestas.pop(0)
    cb.capture_cliente.estado = lambda mov, **kw: estados.pop(0)
    return k


lista_para_mandar()
k = planilla([(None, 'la planilla no contestó')], [None, 'enviando', 'enviado'])
for s in (60, 61, 90, 125, 190):
    cb.mirar([orden('COMPLETED')], AHORA + s)
ver('planilla lenta: la manda una vez, pregunta y confirma', len(k) == 1 and [a[0][:1] for a in avisos] == ['📤', '⏳', '✅'] and
    not cb.leer_ventas(), (k, avisos))
lista_para_mandar()
k = planilla([(None, 'x'), (True, 'enviado')], ['nada'])
for s in (60, 90):
    cb.mirar([orden('COMPLETED')], AHORA + s)
ver('si no había salido, la repite sola', len(k) == 2 and avisos[-1][0][:1] == '✅', (k, avisos))
lista_para_mandar()
k = planilla([(None, 'x'), (True, 'enviado')], ['duda'])
for s in (60, 90, 120, 150):
    cb.mirar([orden('COMPLETED')], AHORA + s)
ver('en duda: no la repite, te pregunta con botón', len(k) == 1 and avisos[-1][2] == ['📤 Mandar de nuevo', '✅ Ya lo mandé', '✅ FIN'], (k, avisos))
cb.comando('MOV-1', 'denuevo')
cb.mirar([orden('COMPLETED')], AHORA + 180)
ver('y con el botón sale', k[-1].get('denuevo') and not k[0].get('denuevo') and avisos[-1][0][:1] == '✅', (k, avisos[-1:]))
lista_para_mandar()
k = planilla([(None, 'x')], [None] * 99)
for s in range(60, 4000, 30):
    cb.mirar([orden('COMPLETED')], AHORA + s)
ver('si no contesta en 45 min, avisa una vez y para', len(k) == 1 and [a[0][:1] for a in avisos] == ['📤', '⏳', '❓'], avisos)
lista_para_mandar()
k = planilla([(False, 'WhatsApp no contesta')] * 4 + [(True, 'enviado')])
for s in range(60, 700, 15):
    cb.mirar([orden('COMPLETED')], AHORA + s)
ver('VPS caído 5 min: reintenta espaciado y al volver sale', len(k) == 5 and [a[0][:1] for a in avisos] == ['📤', '⏳', '✅'], (len(k), avisos))
lista_para_mandar()
k = planilla([(False, 'WhatsApp no contesta')] * 99)
for s in range(60, 9000, 15):
    cb.mirar([orden('COMPLETED')], AHORA + s)
ver('VPS caído una hora: pocos intentos, y lo dice', len(k) <= 12 and 'NO le llegó' in avisos[-1][0] and
    avisos[-1][2] == ['📤 Mandar de nuevo', '✅ Ya lo mandé', '✅ FIN'], (len(k), avisos))
lista_para_mandar()
k = planilla([(False, 'el comprobante no tiene teléfono')])
cb.mirar([orden('COMPLETED')], AHORA + 60)
ver('error que no se arregla solo: lo dice enseguida', 'NO le llegó' in avisos[-1][0], avisos)
lista_para_mandar()
k = planilla([(True, 'a mano')])
cb.mirar([orden('COMPLETED')], AHORA + 60)
ver('ya se lo mandó john: cierra sin repetir', 'mandaste vos' in avisos[-1][0] and not cb.leer_ventas() and k[0]['monto'] == 47600 and
    k[0]['desde'] == AHORA - 240, (k, avisos))
lista_para_mandar()
k = planilla([(None, 'quiza')])
for s in (60, 100, 200):
    cb.mirar([orden('COMPLETED')], AHORA + s)
ver('una foto de john que no se lee: pregunta y espera', len(k) == 1 and avisos[-1][2] == ['✅ Ya lo mandé', '📤 Mandarlo', '✅ FIN'], avisos)
cb.comando('MOV-1', 'listo')
ver('con "Ya lo mandé" termina', not cb.leer_ventas() and 'Listo' in avisos[-1][0], avisos[-1:])
nueva()
consultas = []
cb.capture_cliente.estado = lambda mov, **kw: consultas.append(kw) or ('a mano' if len(consultas) > 2 else None)
r = [cb.mirar([orden('COMPLETED')], AHORA + s) for s in range(60, 300, 15)]
ver('liberó a mano y sin foto: sigue buscando y, cuando john la manda, deja de buscar', r[0] == ['MOV-1'] and r[-1] == [] and
    len(consultas) == 3 and not cb.leer_ventas(), (r, consultas))
cb.capture_cliente.estado = lambda mov, **k: 'nada'
nueva()
cb.mirar([orden('COMPLETED')], AHORA + 5)


class Cierra(Falsa):
    def tocar(self, que, c):
        super().tocar(que, c)
        cb.olvidar('MOV-1')


P = Cierra(donde='anuncios', fotos=FOTO)
ver('si la cierra en medio de la búsqueda, suelta la pantalla', mirar(P) == 'terminada' and len(P.tocados) == 1, P.tocados)
cb.capture_cliente.mandar = bueno
nueva()
r = mirar(Falsa(fotos=FOTO), rev=lambda *a: (False, 'no pude leerlo (timed out)'))
cb.capture_cliente.revisar = bien
sigue = cb.leer_ventas()['MOV-1']['porleer'] == 1
r2 = cb.mirar([orden('BUYER_PAYED')], AHORA + 40)
ver('planilla lenta al leerla: no dice que está mal, prueba de nuevo sin tocar la pantalla', r == 'falta leerla' and sigue and r2 == []
    and cb.leer_ventas().get('MOV-1', {}).get('mandar'), (r, r2, avisos))

for m in list(cb.leer_ventas()):
    cb.olvidar(m)
avisos.clear(), mandados.clear()
paga = dict(mano, orderNumber='30000000000001', orderStatus='BUYER_PAYED')
cb.manuales([paga], AHORA + 200, pedir=lambda m: CL)
mov = cb.elegir_cliente('manual-00000001', 1, ahora=AHORA)
r = cb.mirar_chat(mov, ya=True, P=Falsa(donde='detalle', fotos=FOTO, pagada=True), ahora=AHORA, revisar=bien, carpeta=tmp)
cb.mirar([paga], AHORA + 10)
antes = list(mandados)
cb.mirar([dict(paga, orderStatus='COMPLETED')], AHORA + 30)
ver('a mano y pagada: pregunta, la baja y la manda recién al liberar', '💰' in avisos[0][0] and r == 'capture ok' and not antes
    and mandados == [('MOV-7', JPG)], (r, antes, mandados))
try:
    cb.Pantalla().tocar('Chat', cb.cajas('<h>' + n('Button', 'Pago recibido', 0, 0, 9, 9, True) + '</h>', PAQ)[0])
    ver('nunca toca Pago recibido', False)
except b.Frenado:
    ver('nunca toca Pago recibido', True)
print('todo bien' if not malas else '%d mal' % malas)
sys.exit(1 if malas else 0)
