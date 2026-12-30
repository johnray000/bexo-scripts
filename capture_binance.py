#!/usr/bin/env python3
"""Ventas de Binance: el capture que el trader deja en el chat le llega al cliente por WhatsApp (30/12, pedido de john).

No se corre a mano: lo maneja telefono/escuchar_ntfy.py. Cómo va una venta:
  1. binance_orden.py deja la orden lista y la anota acá (comprobante, Bs, trader). Vos tocás Realizar Orden.
  2. Cada CADA_S segundos se miran tus órdenes por la API (la misma lista en vivo de alerta_compras.py, solo lectura):
     la venta en VES con esos Bs, creada después de armarla, es la de ese comprobante.
  3. Cuando el trader marca "pagado", mira el chat: si está la imagen la abre, la baja (botón de descargar del visor) y
     la planilla la lee (¿es un comprobante? ¿por esos Bs?). Te avisa: "tengo el capture, revisá y liberá".
  4. Si pasaron PEDIR_A_LOS_S desde que marcó pagado y no hay imagen, la pide en el chat, una sola vez.
  5. Recién cuando la orden figura COMPLETADA (vos liberaste con tu huella) se la manda al cliente. Si se cancela, no
     le manda nada y te avisa para rehacerla.

La pantalla: solo actúa si Binance está al frente en ESA orden o en su chat (o si el teléfono está en la pantalla de
inicio). Si estás en otra app no te la saca: avisa con el botón "📷 Buscar capture". Lo único que toca es "Chat", la
imagen, descargar, el campo del mensaje y enviar. NUNCA "Pago recibido" ni "Confirmar liberación": eso es tuyo, y con
esa hoja o la huella en pantalla no toca nada. Pantallas grabadas el 30/12 (telefono/grabar_venta.py).
"""
import fcntl
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bexo_ntfy  # noqa: E402
import binance_orden as b  # noqa: E402
import capture_cliente  # noqa: E402

VENTAS = os.path.expanduser('~/.binance_ventas.json')
CADA_S = 30
PEDIR_A_LOS_S = 5 * 60
SIN_ORDEN_S = 45 * 60         # la armaste y no la colocaste: se olvida
FIN_S = 3 * 3600              # tope de una venta anotada
DESPUES_DE_LIBERAR_S = 10 * 60   # liberada y sin imagen: hasta cuándo se sigue mirando
MENSAJE = 'Hola, me pasas por favor el capture del pago? Muchas gracias'   # sin acentos: adb no los escribe
VACIO = ('', 'ingresa un mensaje')
MIS_BOTONES = ('Chat', 'la imagen del chat', 'descargar la imagen', 'el campo del mensaje', 'enviar el mensaje')
PROHIBIDO = re.compile(r'pago recibido|confirmar|liberar|liberacion|apelar|cancelar')


# ---------- las ventas anotadas ----------
def con_ventas(cambiar, ruta=None):
    """Lee, deja que `cambiar(ventas)` las modifique y guarda, todo con candado (escriben dos procesos)."""
    ruta = ruta or VENTAS
    with open(ruta + '.lock', 'a') as candado:
        fcntl.flock(candado, fcntl.LOCK_EX)
        try:
            with open(ruta) as f:
                ventas = json.load(f)
        except (OSError, ValueError):
            ventas = {}
        r = cambiar(ventas)
        with open(ruta + '.tmp', 'w') as f:
            json.dump(ventas, f)
        os.chmod(ruta + '.tmp', 0o600)
        os.replace(ruta + '.tmp', ruta)
        return r


def leer_ventas():
    try:
        with open(VENTAS) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def guardar(mov, **datos):
    con_ventas(lambda v: v[mov].update(datos) if mov in v else None)


def olvidar(mov):
    con_ventas(lambda v: v.pop(mov, None))


def anotar(link, monto, apodo, ahora=None):
    """La llama binance_orden.py con la orden lista. Rearmar el mismo comprobante reemplaza lo anotado."""
    import urllib.parse
    q = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
    mov, parte = (q.get('mov') or [''])[0], (q.get('parte') or [''])[0]
    if not mov:
        return False
    clave = mov + ('#' + parte if parte.isdigit() else '')
    nueva = {'mov': clave, 'link': link, 'monto': float(monto), 'apodo': apodo or '', 'armada': ahora or time.time(),
             'orden': '', 'vistas': []}
    con_ventas(lambda v: v.update({clave: nueva}))
    return True


# ---------- avisos: siempre en la notificación de esa operación ----------
def avisar(v, titulo, texto, prioridad=4, extra=(), fin=False):
    acciones = list(extra)
    if fin:
        acciones += [x for x in bexo_ntfy.botones_orden(v['link']) if 'FIN' in x['label']]
    bexo_ntfy.publicar(titulo, texto, prioridad, acciones=acciones, secuencia=b.secuencia_de(v['link']))


def boton(v, etiqueta, que):
    return {'action': 'http', 'label': etiqueta, 'url': '%s/%s-cmd' % (bexo_ntfy.NTFY_URL, bexo_ntfy.tema()),
            'method': 'POST', 'body': 'capture-binance %s %s' % (v['mov'], que), 'clear': False}


def bs(monto):
    return '{:,.0f}'.format(monto).replace(',', '.')


# ---------- lo que dice la API ----------
def emparejar(ventas, ordenes, ahora):
    """Le pone el número de orden a cada venta anotada. Con dos ventas por los mismos Bs, la orden es de la última que
    se armó antes de crearla."""
    usadas = {v['orden'] for v in ventas.values() if v['orden']}
    for o in sorted(ordenes, key=lambda o: o['createTime']):
        if o['tradeType'] != 'SELL' or o['orderNumber'] in usadas or (o.get('fiat') or 'VES') != 'VES':
            continue
        try:
            total = float(o['totalPrice'])
        except (TypeError, ValueError):
            continue
        creada = o['createTime'] / 1000
        posibles = [v for v in ventas.values() if not v['orden'] and abs(v['monto'] - total) <= 1
                    and v['armada'] - 60 <= creada <= v['armada'] + SIN_ORDEN_S]
        if posibles:
            v = max(posibles, key=lambda v: v['armada'])
            v.update(orden=o['orderNumber'], creada=creada)
            usadas.add(o['orderNumber'])


def _numero(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return -1.0


def mirar(ordenes, ahora=None):
    """Una vuelta con la lista en vivo de la API. Manda lo que ya está liberado, avisa lo cancelado y devuelve los
    comprobantes a los que hay que mirarles el chat."""
    ahora = ahora or time.time()
    con_ventas(lambda v: emparejar(v, ordenes, ahora))
    por_n, pantalla = {o['orderNumber']: o for o in ordenes}, []
    for mov, v in leer_ventas().items():
        if ahora - v['armada'] > (FIN_S if v['orden'] else SIN_ORDEN_S):
            olvidar(mov)
            continue
        o = por_n.get(v['orden'])
        if not o:
            continue
        iguales = sum(1 for x in ordenes if x['tradeType'] == 'SELL' and abs(_numero(x['totalPrice']) - v['monto']) <= 1)
        if iguales != v.get('iguales'):
            guardar(mov, iguales=iguales)
        estado = o['orderStatus']
        if estado in ('CANCELLED', 'CANCELLED_BY_SYSTEM'):
            olvidar(mov)
            avisar(v, '❌ Se canceló la venta de Bs %s' % bs(v['monto']),
                   'Al cliente no le mandé nada. Hay que rehacerla: tocá Rearmar.',
                   extra=[x for x in bexo_ntfy.botones_orden(v['link']) if 'Rearmar' in x['label']])
        elif estado == 'COMPLETED':
            if not v.get('liberada'):
                v['liberada'] = ahora
                guardar(mov, liberada=ahora)
            if v.get('foto') and v.get('mandar'):
                enviar(v)
            elif v.get('foto'):
                pass                                  # la lectura no coincidió: espera tu "📤 Mandar igual"
            elif ahora - v['liberada'] > DESPUES_DE_LIBERAR_S:
                olvidar(mov)
                avisar(v, '⚠️ Venta liberada sin capture', 'No encontré la imagen en el chat: al cliente no le mandé '
                       'nada. Si la tenés, mandásela vos.', fin=True)
            else:
                pantalla.append(mov)
        elif estado == 'BUYER_PAYED':
            if not v.get('pagada'):
                guardar(mov, pagada=ahora)
            if not v.get('foto'):
                pantalla.append(mov)
    return pantalla


def enviar(v):
    """La orden ya está liberada: la foto va al cliente. Si falla, se reintenta en las dos vueltas siguientes."""
    try:
        with open(v['foto'], 'rb') as f:
            foto = f.read()
    except OSError:
        foto = b''
    ok, motivo = capture_cliente.mandar(v['mov'], foto, 'binance')
    if ok:
        olvidar(v['mov'])
        avisar(v, '✅ Venta liberada · 📤 capture enviado al cliente', 'Bs %s. Tocá FIN para pasarla a CONTADO.'
               % bs(v['monto']), fin=True)
        return True
    fallos = v.get('fallos', 0) + 1
    if fallos >= 3:
        olvidar(v['mov'])
        avisar(v, '⚠️ No le mandé el capture al cliente', '%s. Está en Descargas/%s: mandáselo vos.'
               % (motivo, os.path.basename(v['foto'])), fin=True)
    else:
        guardar(v['mov'], fallos=fallos)
    return False


# ---------- la pantalla ----------
def plano(t):
    """Minúsculas, sin acentos y con espacios simples (los signos quedan: hacen falta para los montos y las horas)."""
    t = unicodedata.normalize('NFD', (t or '').lower())
    return re.sub(r'\s+', ' ', ''.join(c for c in t if unicodedata.category(c) != 'Mn')).strip()


class Caja:
    def __init__(self, n, padres):
        self.t = (n.get('text') or n.get('content-desc') or '').strip()
        self.clase = (n.get('class') or '').split('.')[-1]
        self.id = (n.get('resource-id') or '').split('/')[-1]
        self.clic = n.get('clickable') == 'true'
        c = [int(x) for x in re.findall(r'-?\d+', n.get('bounds') or '')]
        self.x1, self.y1, self.x2, self.y2 = c if len(c) == 4 else (0, 0, 0, 0)
        self.x, self.y = (self.x1 + self.x2) // 2, (self.y1 + self.y2) // 2
        self.ancho, self.alto = self.x2 - self.x1, self.y2 - self.y1
        self.padres = padres


def cajas(xml, paquete):
    """Los elementos de Binance con sus bordes y de qué están adentro (leer_nodos solo da el centro)."""
    salida = []

    def bajar(n, padres):
        if n.tag == 'node' and n.get('package') == paquete:
            c = Caja(n, padres)
            salida.append(c)
            padres = padres + [c]
        for h in n:
            bajar(h, padres)
    if xml:
        bajar(ET.fromstring(xml.encode()), [])
    return salida


def numero(t):
    """'47,600' / '47,600.50' / '47.600,50' → número (None si no hay)."""
    m = re.search(r'\d[\d.,]*', t or '')
    if not m:
        return None
    s = m.group(0).strip('.,')
    if re.match(r'^\d{1,3}(\.\d{3})+(,\d+)?$', s):
        s = s.replace('.', '').replace(',', '.')
    else:
        s = s.replace(',', '')
    try:
        return float(s)
    except ValueError:
        return None


def que_pantalla(cs):
    """'liberar' (la hoja ¿Recibiste el pago?: no se toca nada), 'chat', 'detalle', 'foto' u 'otra'."""
    textos = [plano(c.t) for c in cs if c.t]
    if any('recibiste el pago' in t or t == 'confirmar liberacion' for t in textos):
        return 'liberar'
    if any(c.clase == 'EditText' for c in cs) and any(re.match(r'vender \w+ con [\d.,]+ ves$', t) for t in textos):
        return 'chat'
    if 'chat' in textos and any('pendiente de tu liberacion' in t or t.startswith('detalles de la orden') for t in textos):
        return 'detalle'
    if not textos and any(c.clase == 'ImageView' and not c.clic and c.ancho * c.alto > 1000 * 1000 for c in cs):
        return 'foto'
    return 'otra'


def monto_en_pantalla(cs, p):
    for c in cs:
        t = plano(c.t)
        if p == 'chat' and re.match(r'vender \w+ con [\d.,]+ ves$', t):
            return numero(t.split(' con ')[1])
        if p == 'detalle' and re.match(r'bs ?[\d.,]+$', t):
            return numero(t)
    return None


def es_la_orden(cs, p, v, iguales):
    """¿La pantalla es de ESTA venta? Los Bs tienen que ser los mismos; y el trader también, salvo que en estas horas
    no haya otra venta tuya por esos Bs (iguales = cuántas hay)."""
    monto = monto_en_pantalla(cs, p)
    if monto is None or abs(monto - v['monto']) > 1:
        return False
    apodo = b.compacto(v['apodo'])
    return iguales <= 1 or bool(apodo) and any(b.compacto(c.t) == apodo for c in cs)


def hora_en_rango(t, desde, ahora):
    """La hora debajo de la imagen ('17:55') cae entre que se creó la orden y ahora: no es de otra venta vieja."""
    m = re.match(r'^(\d{1,2}):(\d{2})\s*([ap])?', plano(t))
    if not m:
        return False
    h, mi = int(m.group(1)), int(m.group(2))
    if m.group(3):
        h = h % 12 + (12 if m.group(3) == 'p' else 0)
    d = time.localtime(desde - 60)
    pasados = (h * 60 + mi - d.tm_hour * 60 - d.tm_min) % 1440
    return pasados <= (ahora - desde) / 60 + 3


def imagenes(cs, v, ahora, ancho=1080):
    """Las imágenes que mandó el trader (burbujas de la izquierda) en esta orden, la más nueva primero: [(caja, clave)]"""
    salida = []
    for c in cs:
        if not c.clic or c.x1 > ancho * .15 or c.x2 > ancho * .85 or c.alto < 150 or c.ancho < 150:
            continue
        if not any(p.clase == 'RecyclerView' for p in c.padres):
            continue
        adentro = [h for h in cs if c in h.padres]
        if not any(h.clase == 'ImageView' and h.ancho >= 150 and h.alto >= 100 for h in adentro):
            continue
        hora = next((h.t for h in adentro if re.match(r'^\d{1,2}:\d{2}', h.t)), '')
        if hora_en_rango(hora, v['creada'], ahora):
            salida.append((c, '%s/%d' % (hora, c.ancho)))
    return sorted(salida, key=lambda x: -x[0].y1)


class Pantalla:
    """Lo que toca el teléfono (las pruebas lo reemplazan)."""

    def preparar(self):
        if not b.conectar() or b.bloqueado():
            return False
        b.paquete_binance()
        return True

    def al_frente(self):
        return b.al_frente()

    def traer(self):
        b.cerrar_cortina()
        b.adb('shell', 'monkey', '-p', b.PAQ, '-c', 'android.intent.category.LAUNCHER', '1')   # sigue donde quedó
        time.sleep(3)
        return b.PAQ in b.al_frente()

    def leer(self):
        return cajas(b.volcar(10, 2), b.PAQ)

    def tocar(self, que, c):
        if que not in MIS_BOTONES or PROHIBIDO.search(plano(c.t)):
            raise b.Frenado('Por seguridad no toqué "%s"' % (c.t or que))
        b.paso('toco %s' % que)
        b.adb('shell', 'input', 'tap', str(c.x), str(c.y))
        time.sleep(1.5)

    def atras(self):
        b.adb('shell', 'input', 'keyevent', 'KEYCODE_BACK')
        time.sleep(1)

    def teclado(self):
        return b.teclado_visible()

    def escribir(self, texto):
        b.adb('shell', 'input', 'text', "'" + texto.replace(' ', '%s') + "'")
        time.sleep(1.2)

    def borrar(self, n):
        b.adb('shell', 'input', 'keyevent', 'KEYCODE_MOVE_END', *(['KEYCODE_DEL'] * n))

    def deslizar(self, hacia_arriba_en_el_chat):
        a, z = (900, 1700) if hacia_arriba_en_el_chat else (1700, 900)
        b.adb('shell', 'input', 'swipe', '540', str(a), '540', str(z), '400')
        time.sleep(1)

    def fotos(self):
        return {x.strip() for x in b.adb('shell', 'ls /sdcard/Pictures/*.jpg /sdcard/Pictures/*.jpeg '
                                         '/sdcard/Pictures/*.png 2>/dev/null').splitlines() if x.strip()}

    def traer_foto(self, ruta):
        return b.adb_bytes('exec-out', "cat '%s'" % ruta.replace("'", ''), espera=30)

    def guardar(self, nombre):
        return b.guardar(nombre)

    def esperar(self, s):
        time.sleep(s)


def es_imagen(d):
    return bool(d) and (d.startswith(b'\xff\xd8') and b'\xff\xd9' in d[-64:] or
                        d.startswith(b'\x89PNG') and b'IEND' in d[-16:])


def bajar(P, caja):
    """Abre la imagen, toca descargar y devuelve los bytes del archivo nuevo de la galería (None si no se pudo).
    Siempre vuelve al chat."""
    antes = P.fotos()
    P.tocar('la imagen del chat', caja)
    datos = None
    for _ in range(4):
        cs = P.leer()
        if que_pantalla(cs) == 'foto':
            break
        P.esperar(1)
    else:
        return None                                # no se abrió el visor: no se toca nada más
    d = [c for c in cs if c.clic and c.clase == 'ImageView' and c.x > 1080 * .75 and c.y > 1500 and c.ancho < 250]
    if len(d) == 1:
        P.tocar('descargar la imagen', d[0])
        for _ in range(10):
            nuevas = P.fotos() - antes
            if nuevas:
                x = P.traer_foto(max(nuevas))
                if es_imagen(x):                   # entera: si todavía se está escribiendo, espera
                    datos = x
                    break
            P.esperar(1)
    if que_pantalla(P.leer()) == 'foto':
        P.atras()
    return datos


def pedir(P, cs):
    """Escribe MENSAJE en el chat y lo manda. El botón de enviar no está grabado: se toca el de la derecha del campo y
    se comprueba que el campo quedó vacío y el mensaje aparece. Si no, borra lo escrito. True si salió."""
    campo = [c for c in cs if c.clase == 'EditText']
    if len(campo) != 1 or plano(campo[0].t) not in VACIO:
        return None                                # estás escribiendo vos: después
    P.tocar('el campo del mensaje', campo[0])
    P.escribir(MENSAJE)
    cs = P.leer()
    campo = [c for c in cs if c.clase == 'EditText']
    if que_pantalla(cs) != 'chat' or not campo or plano(campo[0].t) != plano(MENSAJE):
        if que_pantalla(cs) == 'chat':
            P.borrar(len(MENSAJE) + 10)
        return False
    e = [c for c in cs if c.clic and c.clase in ('ImageView', 'Button', 'TextView') and c.x > campo[0].x2 - 40
         and campo[0].y1 - 60 <= c.y <= campo[0].y2 + 60 and c.ancho < 260]
    if e:
        P.tocar('enviar el mensaje', max(e, key=lambda c: c.x))
    cs = P.leer()
    campo = [c for c in cs if c.clase == 'EditText']
    salio = bool(campo) and plano(campo[0].t) in VACIO and any(
        plano(c.t) == plano(MENSAJE) for c in cs if c.clase != 'EditText')
    if not salio:
        P.guardar('pedir_capture')
        if campo and plano(campo[0].t) == plano(MENSAJE):
            P.borrar(len(MENSAJE) + 10)
    if P.teclado():
        P.atras()
    return salio


def buscar(P, cs, v, ahora, a_fondo):
    """Las imágenes nuevas del chat. a_fondo: si no hay a la vista, sube hasta 2 pantallas (y vuelve abajo)."""
    fotos = [x for x in imagenes(cs, v, ahora) if x[1] not in v['vistas']]
    subi = 0
    while not fotos and a_fondo and subi < 2:
        P.deslizar(True)
        subi += 1
        cs = P.leer()
        if que_pantalla(cs) != 'chat':
            return []
        fotos = [x for x in imagenes(cs, v, ahora) if x[1] not in v['vistas']]
    if not fotos:
        for _ in range(subi):
            P.deslizar(False)
    return fotos


def mirar_chat(mov, ya=False, P=None, ahora=None, revisar=None, carpeta=None):
    """Una pasada por la pantalla, corta. ya=True: tocaste el botón, puede traer Binance al frente.
    Devuelve qué hizo (para el log y las pruebas)."""
    P, ahora = P or Pantalla(), ahora or time.time()
    v = leer_ventas().get(mov)
    if not v or not v['orden'] or v.get('foto'):
        return 'nada que mirar'
    iguales = v.get('iguales', 2)                  # sin el dato, exige que coincida el trader
    if not P.preparar():
        return 'sin ADB o bloqueado'
    toca_pedir = bool(v.get('pagada')) and not v.get('pedida') and not v.get('liberada') \
        and ahora - v['pagada'] >= PEDIR_A_LOS_S
    etapa = 'pedir' if toca_pedir else 'pagada'
    frente = P.al_frente()
    if b.PAQ not in frente:
        en_inicio = 'launcher' in frente.lower() and etapa not in v.get('traida', [])
        if not ya and not en_inicio:
            if etapa not in v.get('avisada', []):
                guardar(mov, avisada=v.get('avisada', []) + [etapa])
                avisar(v, '💬 5 min sin capture · Bs %s' % bs(v['monto']) if toca_pedir else
                       '✅ Te pagaron Bs %s' % bs(v['monto']),
                       'Tocá el botón%s o abrí el chat de la orden. No te saco de donde estás.'
                       % (' y lo pido en el chat' if toca_pedir else ' y busco el capture'),
                       extra=[boton(v, '💬 Pedir capture' if toca_pedir else '📷 Buscar capture', 'ya')])
            return 'en otra app'
        guardar(mov, traida=v.get('traida', []) + [etapa])
        if not P.traer():
            return 'no se abrió Binance'
    cs = P.leer()
    p = que_pantalla(cs)
    if p == 'detalle' and es_la_orden(cs, p, v, iguales):
        # entra solo una vez por etapa: si volviste al detalle para liberar, no te manda de nuevo al chat
        if not ya and etapa in v.get('entro', []):
            return 'en el detalle'
        chat = [c for c in cs if plano(c.t) == 'chat' and c.clic]
        if len(chat) != 1:
            return 'sin botón Chat'
        guardar(mov, entro=v.get('entro', []) + [etapa])
        P.tocar('Chat', chat[0])
        cs = P.leer()
        p = que_pantalla(cs)
    if p != 'chat' or not es_la_orden(cs, p, v, iguales):
        if ya:
            avisar(v, '📷 Abrí el chat de la orden', 'Binance no está en la orden de Bs %s. Entrá a su chat y sigo solo.'
                   % bs(v['monto']))
        return 'otra pantalla'
    campo = [c for c in cs if c.clase == 'EditText']
    if campo and plano(campo[0].t) not in VACIO:
        return 'estás escribiendo'
    a_fondo = ya or toca_pedir or not v.get('a_fondo')
    guardar(mov, a_fondo=True)
    fotos = buscar(P, cs, v, ahora, a_fondo)
    if fotos:
        return traer_capture(P, v, fotos[0], revisar or capture_cliente.revisar, carpeta or b.LOG_DIR)
    if toca_pedir:
        r = pedir(P, P.leer())
        if r is None:
            return 'estás escribiendo'
        guardar(mov, pedida=True)
        if r:
            avisar(v, '💬 Le pedí el capture al trader', 'Pasaron 5 min sin imagen (Bs %s). Sigo mirando el chat.'
                   % bs(v['monto']), 3)
            return 'pedida'
        avisar(v, '⚠️ No pude pedir el capture', 'Pasaron 5 min sin imagen: pedíselo vos en el chat. Sigo mirando.')
        return 'no pude pedirla'
    return 'sin imagen todavía'


def traer_capture(P, v, foto, revisar, carpeta):
    caja, clave = foto
    mov = v['mov']
    datos = bajar(P, caja)
    if not datos:
        fallos = v.get('fallos_bajar', 0) + 1
        guardar(mov, fallos_bajar=fallos, vistas=v['vistas'] + ([clave] if fallos >= 3 else []))
        if fallos == 3:
            P.guardar('bajar_capture')
            avisar(v, '⚠️ Hay imagen pero no la pude bajar', 'Mandásela vos al cliente cuando liberes.')
        return 'no la pude bajar'
    ruta = os.path.join(carpeta, 'binance_capture_%s%s' % (time.strftime('%H%M%S'),
                                                           '.png' if datos.startswith(b'\x89') else '.jpg'))
    with open(ruta, 'wb') as f:
        f.write(datos)
    ok, detalle = revisar(mov, datos, v['monto'])
    if ok:
        guardar(mov, foto=ruta, mandar=True)
        if v.get('liberada'):
            return 'capture ok'                    # ya liberaste: lo manda la vuelta siguiente
        avisar(v, '📷 Tengo el capture · Bs %s ✅' % bs(v['monto']), 'Coincide el monto. Revisá y liberá con tu huella: '
               'después se lo mando al cliente.')
        return 'capture ok'
    if detalle == 'no es un comprobante':
        guardar(mov, vistas=v['vistas'] + [clave])   # una foto de otra cosa: sigue esperando el capture
        return 'no es un comprobante'
    guardar(mov, foto=ruta, mandar=False, clave_foto=[clave])
    avisar(v, '⚠️ Revisá el capture de Bs %s' % bs(v['monto']), '%s. No se lo mando solo al cliente: miralo en el chat y, '
           'si está bien, tocá Mandar igual (sale cuando liberes).' % detalle.capitalize(),
           extra=[boton(v, '📤 Mandar igual', 'enviar'), boton(v, '📷 Buscar otra', 'otra')])
    return 'no coincide'


def comando(mov, que):
    """Los botones de los avisos. Devuelve el resultado."""
    v = leer_ventas().get(mov)
    if not v:
        bexo_ntfy.publicar('Esa venta ya terminó', 'No quedó nada pendiente de ese comprobante.', 2,
                           secuencia=bexo_ntfy.secuencia(mov))
        return 'terminada'
    if que == 'enviar':
        guardar(mov, mandar=True)
        if v.get('foto') and not v.get('liberada'):
            avisar(v, '👍 Se lo mando cuando liberes', 'Bs %s. Poné tu huella en Binance y sale solo.' % bs(v['monto']), 3)
        return 'mandar'
    if que == 'otra' and v.get('foto'):
        # la que se bajó no sirve: se sigue buscando una más nueva
        cs = v['vistas'] + v.get('clave_foto', [])
        guardar(mov, foto='', mandar=False, vistas=cs)
    return mirar_chat(mov, ya=True)


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    mov_, que_ = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else ''
    try:
        candado_ = b.un_solo_recorrido()   # si se está armando otra orden, no se pisa: la próxima vuelta
        r_ = comando(mov_, que_) if que_ in ('ya', 'enviar', 'otra') else mirar_chat(mov_)
        print(time.strftime('%d/%m %H:%M:%S'), mov_, r_, flush=True)
    except (b.Frenado, OSError, ValueError, ET.ParseError, subprocess.SubprocessError) as e:
        print(time.strftime('%d/%m %H:%M:%S'), mov_, 'no pude:', e, flush=True)
        sys.exit(1)
