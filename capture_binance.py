#!/usr/bin/env python3
"""Ventas de Binance: el capture que el trader deja en el chat le llega al cliente por WhatsApp (30/12, pedido de john).

No se corre a mano: lo maneja telefono/escuchar_ntfy.py. Cómo va una venta (30/12, como la pidió john):
  1. binance_orden.py deja la orden lista y la anota acá (comprobante, Bs, trader). Vos tocás Realizar Orden.
  2. Se miran tus órdenes por la API (la misma lista en vivo de alerta_compras.py, solo lectura). Cuando aparece la
     venta con esos Bs avisa "Orden realizada"; si a los SIN_REALIZAR_S no aparece, te pregunta si la realizaste.
  3. Marcaron pagado: va al chat (la orden está en "En curso", se llega sin vueltas), baja la imagen y la planilla la lee
     (¿es un comprobante por esos Bs?). Te deja en el chat, donde está "Pago recibido". Al cliente todavía NO le manda
     nada. Si a los PEDIR_A_LOS_S no hay imagen, la pide una vez.
  4. Liberaste con tu huella (la API dice COMPLETADA): se la manda al cliente, sin tocar la pantalla. Si no la tenía,
     recién ahí la busca. Si se cancela, no le manda nada.
  5. Venta en VES que hiciste a mano: cuando la marcan pagada te pregunta de qué cliente es (botones con los
     comprobantes de Bs más parecidos) y sigue igual. Si no tocás nada, no hace nada.
Binance no da el chat ni sus imágenes por API (documentación de su "Agent SAPI", vista el 30/12): por eso la pantalla.

La pantalla: solo actúa si Binance está al frente (o el teléfono en la pantalla de inicio). Si estás en otra app no te
la saca: avisa con un botón, y con ese toque vuelve. Esté donde esté Binance, llega solo al chat (ir_al_chat): por la
lista de Órdenes o por la pestaña Chat y el nombre del trader. Si no llega, deja en Descargas grabacion_chat_*.tgz con
las pantallas que vio. Lo que toca está en MIS_BOTONES. NUNCA "Pago recibido" ni "Confirmar liberación": con esa hoja o
la huella no toca nada.
Pantallas grabadas el 30/12 (telefono/grabar_venta.py).
"""
import fcntl
import json
import os
import re
import subprocess
import shutil
import sys
import tarfile
import time
import unicodedata
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bexo_ntfy  # noqa: E402
import binance_orden as b  # noqa: E402
import capture_cliente  # noqa: E402

VENTAS = os.path.expanduser('~/.binance_ventas.json')
MANUALES = os.path.expanduser('~/.binance_manuales.json')
CADA_S = 15                   # con una venta en curso
CADA_SIN_VENTAS_S = 30        # sin ninguna: por si hacés una a mano
VIAJES = 2                    # veces que va solo hasta el chat en cada etapa (con el botón, siempre)
SIN_REALIZAR_S = 3 * 60       # armada y no aparece en Binance: "¿realizaste la orden?"
PEDIR_A_LOS_S = 5 * 60
SIN_ORDEN_S = 45 * 60         # la armaste y no la colocaste: se olvida
INSISTIR_S = 45 * 60          # el envío no se confirma: hasta cuándo se insiste
ESPERAS = (20, 30, 60, 120, 300, 600)   # entre intento e intento, cada vez más: con el VPS caído no hay que cargarlo
SIN_ARREGLO = 'no deja mandar fotos|sin comprobante|no encontré el comprobante|no tiene teléfono|vacía|no autorizado|captura'
SIN_LEER = 'no pude leerlo ('  # no contestó la planilla (no es que la foto esté mal)
FIN_S = 3 * 3600              # tope de una venta anotada
DESPUES_DE_LIBERAR_S = 20 * 60   # liberada y sin imagen: hasta cuándo se sigue mirando
MENSAJE = 'Hola, me pasas por favor el capture del pago? Muchas gracias'   # sin acentos: adb no los escribe
VACIO = ('', 'ingresa un mensaje')
MIS_BOTONES = ('Chat', 'la imagen del chat', 'descargar la imagen', 'el campo del mensaje', 'enviar el mensaje',
               'P2P', 'Órdenes (abajo)', 'Chat (abajo)', 'la pestaña de la lista', 'la orden en la lista', 'el trader en la lista')
SEGURIDAD = ('huella', 'biometr', 'contrasena', 'codigo de verificacion', 'verificacion de seguridad', 'clave de acceso', 'passkey')
PESTANAS = {'en curso': ('en curso', 'en proceso', 'pendiente', 'activa'),
            'completadas': ('completad', 'finalizad', 'historial')}
# Cómo se recorre la lista de Órdenes. A veces Completadas no trae la última hasta refrescar En curso (john, 30/12).
PASOS_PAGADA = ('en curso', 'refrescar', 'completadas')
PASOS_LIBERADA = ('completadas', 'en curso', 'refrescar', 'completadas', 'refrescar', 'en curso', 'refrescar', 'completadas')
ENCABEZADO = r'vend\w+ \w+ con [\d.,]+ ves$'    # el del chat: "Vender USDT con 47,600 VES"
PROHIBIDO = re.compile(r'pago recibido|confirmar|liberar|liberacion|apelar|cancelar')


# ---------- las ventas anotadas ----------
def con_ventas(cambiar, ruta=None):
    """Lee el archivo, deja que `cambiar(ventas)` lo modifique y guarda, todo con candado (escriben dos procesos)."""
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
    print('%s %s %s' % (time.strftime('%d/%m %H:%M:%S'), v['mov'], titulo), flush=True)
    bexo_ntfy.publicar(titulo, texto, prioridad, acciones=acciones, secuencia=b.secuencia_de(v['link']))


def boton(v, etiqueta, que):
    return {'action': 'http', 'label': etiqueta, 'url': '%s/%s-cmd' % (bexo_ntfy.NTFY_URL, bexo_ntfy.tema()),
            'method': 'POST', 'body': 'capture-binance %s %s' % (v['mov'], que), 'clear': False}


def bs(monto):
    return '{:,.0f}'.format(monto).replace(',', '.')


# ---------- lo que dice la API ----------
def ordenes_de_binance(cfg):
    """La lista en vivo; si falla, tus ventas del historial (tarda un poco más en actualizarse, pero sirve)."""
    import alerta_compras as a
    try:
        return a.binance_vivo(cfg)
    except (Exception, SystemExit) as e:  # noqa: BLE001
        print('%s lista en vivo: %s. Uso el historial' % (time.strftime('%d/%m %H:%M:%S'), str(e)[:150]), flush=True)
        return [dict(o, orderNumber=str(o.get('orderNumber')), createTime=int(o.get('createTime') or 0),
                     comprador=o.get('counterPartNickName') or '') for o in a.ordenes_binance(cfg, 'SELL', a.VENTANA_VENTAS_H)]


def en_curso(ordenes):
    return any(o['tradeType'] == 'SELL' and o.get('fiat') == 'VES' and o['orderStatus'] in ('PENDING', 'TRADING', 'BUYER_PAYED')
               for o in ordenes)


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
            v.update(orden=o['orderNumber'], creada=creada, apodo=o.get('comprador') or v['apodo'])
            usadas.add(o['orderNumber'])


def _numero(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return -1.0


def mirar(ordenes, ahora=None):
    """Una vuelta con la lista en vivo de la API: avisa cómo va cada venta, manda lo que ya está liberado y devuelve los
    comprobantes a los que hay que mirarles el chat."""
    ahora = ahora or time.time()
    con_ventas(lambda v: emparejar(v, ordenes, ahora))
    por_n, pantalla = {o['orderNumber']: o for o in ordenes}, []
    for mov, v in leer_ventas().items():
        if ahora - v['armada'] > (FIN_S if v['orden'] else SIN_ORDEN_S) and not (v.get('liberada') and v.get('mandar')):
            olvidar(mov)
            continue
        if not v['orden']:
            if ahora - v['armada'] > SIN_REALIZAR_S and not v.get('pregunte'):
                guardar(mov, pregunte=True)
                avisar(v, '❓ ¿Realizaste la orden? · Bs %s' % bs(v['monto']), 'Todavía no la veo en Binance. Si ya la '
                       'realizaste, aparece sola. Si no, tocá Realizar Orden o Rearmar.', extra=rearmar(v))
            continue
        o = por_n.get(v['orden'])
        if not o:
            continue
        iguales = sum(1 for x in ordenes if x['tradeType'] == 'SELL' and abs(_numero(x['totalPrice']) - v['monto']) <= 1)
        if iguales != v.get('iguales'):
            guardar(mov, iguales=iguales)
        estado = o['orderStatus']
        if estado in ('PENDING', 'TRADING') and not v.get('vista'):
            guardar(mov, vista=True)
            avisar(v, '👀 Orden realizada · Bs %s' % bs(v['monto']), 'Con %s. Espero que la marque pagada.'
                   % (v['apodo'] or 'el trader'), 3)
        elif estado in ('CANCELLED', 'CANCELLED_BY_SYSTEM'):
            olvidar(mov)
            avisar(v, '❌ Se canceló la venta de Bs %s' % bs(v['monto']),
                   'Al cliente no le mandé nada. Hay que rehacerla: tocá Rearmar.', extra=rearmar(v))
        elif estado == 'BUYER_PAYED':
            if not v.get('pagada'):
                guardar(mov, pagada=ahora)
                avisar(v, '💰 Marcaron pagado · Bs %s' % bs(v['monto']), 'Bajo el capture del chat y te aviso para que '
                       'liberes. Al cliente se lo mando recién cuando liberes. Si estás en otra app, tocá el botón.',
                       extra=[boton(v, '📷 Traer capture', 'ya')])
            if v.get('porleer'):
                releer(v, ahora)
            elif not v.get('foto'):
                pantalla.append(mov)
        elif estado == 'COMPLETED':
            if not v.get('liberada'):
                v['liberada'] = ahora
                guardar(mov, liberada=ahora, pagada=v.get('pagada') or ahora)
                if not v.get('foto'):
                    avisar(v, '🔓 Liberada · busco el capture', 'Bs %s. Dejá Binance abierto unos segundos y no toques la '
                           'pantalla.' % bs(v['monto']))
                elif v.get('mandar'):
                    avisar(v, '📤 Liberada · le mando el capture', 'Bs %s. Te confirmo cuando salga.' % bs(v['monto']), 3)
            if v.get('porleer'):
                releer(v, ahora)
            elif v.get('foto'):
                if v.get('mandar'):                   # si no, la lectura no coincidió: espera tu "📤 Mandar igual"
                    enviar(v, ahora)
            elif ahora - v['liberada'] <= DESPUES_DE_LIBERAR_S:
                if not ya_se_lo_mando(v, ahora):
                    pantalla.append(mov)
            elif not v.get('rendida') and not ya_se_lo_mando(v, ahora, seguro=True):
                guardar(mov, rendida=True)
                avisar(v, '⚠️ Venta liberada sin capture', 'No encontré la imagen: al cliente no le mandé nada. Abrí el '
                       'chat de la orden y tocá Buscar capture, o mandásela vos.',
                       extra=[boton(v, '📷 Buscar capture', 'ya'), boton(v, '✅ Ya lo mandé', 'listo')], fin=True)
    return pantalla


def rearmar(v):
    return [x for x in bexo_ntfy.botones_orden(v['link']) if 'Rearmar' in x['label']]


# ---------- ventas hechas a mano ----------
def manuales(ordenes, ahora=None, pedir=None, mia=None):
    """Las ventas en VES que te pagaron (o ya liberaste) y no salieron de una tarjeta: pregunta una vez de qué cliente es cada una.
    pedir(monto): los comprobantes posibles, de la planilla. mia(orden): el anuncio es tuyo (esas no se preguntan)."""
    ahora = ahora or time.time()
    armadas = {v['orden'] for v in leer_ventas().values() if v['orden']}

    def cambiar(m):
        m.setdefault('desde', ahora)                 # las de antes de instalar esto no se preguntan
        m['hechas'] = (m.get('hechas', []) + [n for n in armadas if n not in m.get('hechas', [])])[-300:]
        return dict(m)
    m = con_ventas(cambiar, MANUALES)
    if ahora < m.get('esperar', 0):
        return
    for o in ordenes:
        n = o['orderNumber']
        if (o['tradeType'] != 'SELL' or o['orderStatus'] not in ('BUYER_PAYED', 'COMPLETED') or o.get('fiat') != 'VES' or n in m['hechas']
                or o['createTime'] / 1000 < m['desde'] - 60 or (mia and mia(o))):
            continue
        monto = _numero(o['totalPrice'])
        if any(not v['orden'] and abs(v['monto'] - monto) <= 1 for v in leer_ventas().values()):
            continue                                  # la está por tomar una armada desde la tarjeta
        clientes = (pedir or capture_cliente.candidatos)(monto)
        if clientes is None:
            con_ventas(lambda x: x.update(esperar=ahora + 120), MANUALES)   # planilla lenta: no insistirle cada 15 s
            return
        clave = 'manual-' + n[-8:]

        def anotada(x, n=n, clave=clave, o=o, clientes=clientes, monto=monto):
            x['hechas'].append(n)
            x[clave] = {'orden': n, 'monto': monto, 'creada': o['createTime'] / 1000, 'liberada': ahora,
                        'sin_liberar': o['orderStatus'] != 'COMPLETED', 'apodo': o.get('comprador') or '', 'clientes': clientes}
            for k in [k for k in x if k.startswith('manual-') and ahora - x[k]['liberada'] > FIN_S]:
                del x[k]
        con_ventas(anotada, MANUALES)
        if clientes:
            bexo_ntfy.publicar('%s · Bs %s' % ('💰 Venta a mano pagada' if o['orderStatus'] != 'COMPLETED' else '🔓 Venta a mano liberada',
                                                      bs(monto)), '¿De qué cliente es? Tocá el nombre: busco el capture y se lo '
                               'mando cuando esté liberada:\n%s\nSi no es de un cliente, no toques nada.' % '\n'.join(
                                   '%s · %s Bs · %s' % (c['nombre'], bs(c['bs']), c['hora']) for c in clientes[:3]),
                               4, acciones=[boton({'mov': clave}, '📤 ' + c['nombre'], 'c%d' % (i + 1))
                                            for i, c in enumerate(clientes[:3])], secuencia=clave)


def elegir_cliente(clave, k, ahora=None):
    """Tocaste el nombre: la venta a mano pasa a ser de ese comprobante. Devuelve el comprobante o ''."""
    m = con_ventas(lambda x: dict(x), MANUALES).get(clave)
    if not m or not 1 <= k <= len(m['clientes']):
        return ''
    import urllib.parse
    c, ahora = m['clientes'][k - 1], ahora or time.time()
    con_ventas(lambda x: x.pop(clave, None), MANUALES)
    link = 'https://c2c.binance.com/es-LA/adv?' + urllib.parse.urlencode({'mov': c['id'], 'fin': c['fin'], 'seq': clave})
    con_ventas(lambda v: v.update({c['id']: {
        'mov': c['id'], 'link': link, 'monto': m['monto'], 'apodo': m['apodo'], 'armada': ahora, 'orden': m['orden'],
        'creada': m['creada'], 'vistas': [], 'vista': True, 'pagada': ahora, 'liberada': 0 if m.get('sin_liberar') else ahora,
        'iguales': 2 if m['apodo'] else 1}}))
    return c['id']


def enviar(v, ahora=None):
    """La orden ya está liberada: la foto va al cliente. Si la planilla no contesta, no se da por perdida ni se manda a
    ciegas: pregunta en qué quedó y solo la repite si no había salido. Insiste hasta INSISTIR_S."""
    mov, ahora = v['mov'], ahora or time.time()
    if ahora < v.get('proximo', 0):
        return False
    botones = [boton(v, '📤 Mandar de nuevo', 'denuevo'), boton(v, '✅ Ya lo mandé', 'listo')]
    try:
        with open(v['foto'], 'rb') as f:
            foto = f.read()
    except OSError:
        foto = b''
    desde = v.get('primero') or ahora
    n = v.get('intentos', 0)
    guardar(mov, primero=desde, intentos=n + 1, proximo=ahora + ESPERAS[min(n, len(ESPERAS) - 1)])
    datos = {'monto': v['monto'], 'desde': v.get('creada', 0)}
    ok, motivo = None, ''
    if v.get('sin_saber'):
        motivo = capture_cliente.estado(mov, **datos) or 'la planilla no contesta'
        ok = True if motivo in ('enviado', 'a mano') else None
    if not v.get('sin_saber') or motivo == 'nada':
        if v.get('denuevo'):
            datos['denuevo'] = True
        guardar(mov, denuevo=False, sin_saber=True)     # si esto se corta en el medio, pregunta antes de repetir
        ok, motivo = capture_cliente.mandar(mov, foto, 'binance', **datos)
    if mov not in leer_ventas():
        return False                               # la cerraste vos mientras tanto
    if ok:
        cerrar(v, motivo)
        return True
    guardar(mov, sin_saber=ok is None)
    if motivo in ('duda', 'quiza'):
        guardar(mov, mandar=False)
        if motivo == 'quiza':
            avisar(v, '❓ ¿Ya le mandaste el capture?', 'Vi una foto tuya en su chat y no pude leer si es la de Bs %s. No le '
                   'mando nada hasta que me digas.' % bs(v['monto']), extra=[botones[1], boton(v, '📤 Mandarlo', 'denuevo')], fin=True)
        else:
            avisar(v, '❓ No sé si le llegó el capture', 'WhatsApp no me confirmó. Mirá el chat del cliente: si no está, tocá '
                   'Mandar de nuevo.', extra=botones, fin=True)
    elif ok is False and re.search(SIN_ARREGLO, motivo) or ahora - desde > INSISTIR_S:
        guardar(mov, mandar=False)
        if ok is None:
            avisar(v, '❓ No sé si le llegó el capture', 'La planilla no me confirmó en %d min. Mirá el chat del cliente: si no '
                   'está, tocá Mandar de nuevo.' % (INSISTIR_S // 60), extra=botones, fin=True)
        else:
            avisar(v, '⚠️ Al cliente NO le llegó el capture', '%s. Dejé de probar. La foto está en Descargas/%s.'
                   % (motivo[:1].upper() + motivo[1:], os.path.basename(v['foto'])), extra=botones, fin=True)
    elif not v.get('avise_lenta'):
        guardar(mov, avise_lenta=True)
        avisar(v, '⏳ Todavía no confirmé el capture', '%s. Sigo probando hasta las %s. Si es urgente, fijate que no esté en su '
               'chat y mandáselo vos: lo detecto y no lo repito.' % (
                   'La planilla está lenta' if ok is None else motivo[:1].upper() + motivo[1:],
                   time.strftime('%H:%M', time.localtime(desde + INSISTIR_S))), 3, extra=[botones[1]])
    return False


def cerrar(v, como):
    """La venta terminó: el capture ya está en el chat del cliente."""
    olvidar(v['mov'])
    if como == 'a mano':
        avisar(v, '✅ El capture ya se lo mandaste vos', 'Vi tu foto por Bs %s en su chat: no busco ni mando nada más. Tocá FIN '
               'para pasarla a CONTADO.' % bs(v['monto']), 3, fin=True)
    else:
        avisar(v, '✅ Capture enviado al cliente', 'Venta liberada, Bs %s. Tocá FIN para pasarla a CONTADO.'
               % bs(v['monto']), fin=True)


def ya_se_lo_mando(v, ahora, seguro=False):
    """Liberada y sin la foto: ¿se la mandó john mientras tanto? Le pregunta a la planilla (no al VPS) al liberar y cada vez
    más espaciado. Si no contesta, se sigue buscando igual. True si cerró la venta."""
    n = v.get('pregunte_mano', 0)
    if ahora < v.get('proxima_mano', 0) and not seguro:
        return False
    guardar(v['mov'], pregunte_mano=n + 1, proxima_mano=ahora + 60 * 2 ** min(n, 3))
    e = capture_cliente.estado(v['mov'], monto=v['monto'], desde=v.get('creada', 0), espera=20)
    if e not in ('a mano', 'enviado') or v['mov'] not in leer_ventas():
        return False
    cerrar(v, e)
    return True


def releer(v, ahora=None, revisar=None):
    """La foto está bajada pero la planilla no contestó al leerla: prueba de nuevo, sin tocar la pantalla."""
    ahora = ahora or time.time()
    if ahora < v.get('proximo', 0):
        return
    try:
        with open(v['foto'], 'rb') as f:
            ok, detalle = (revisar or capture_cliente.revisar)(v['mov'], f.read(), v['monto'])
    except OSError:
        guardar(v['mov'], foto='', porleer=0)      # se borró: que la busque de nuevo
        return
    if not ok and detalle.startswith(SIN_LEER) and v['porleer'] < 4:
        guardar(v['mov'], porleer=v['porleer'] + 1, proximo=ahora + 30)
        return
    lectura(v, ok, detalle)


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
    """'liberar' (la hoja ¿Recibiste el pago?: no se toca nada), 'armando', 'chat', 'exito' (recién
    liberada), 'chats' (la lista), 'p2p' (con la barra de abajo), 'detalle' (una orden), 'foto', 'inicio' u 'otra'."""
    textos = [plano(c.t) for c in cs if c.t]
    if any('recibiste el pago' in t or t == 'confirmar liberacion' for t in textos):
        return 'liberar'
    if 'realizar orden' in textos:
        return 'armando'                           # una orden a medio hacer: no se toca
    if any(c.clase == 'EditText' for c in cs) and any(re.match(ENCABEZADO, t) for t in textos):
        return 'chat'
    if any(re.match(r'vendido .* con exito', t) for t in textos):
        return 'exito'
    if abajo(cs, 'Órdenes') and abajo(cs, 'Anuncios'):
        return 'p2p'                               # las pantallas de P2P con la barra de abajo
    if 'chat' in textos and any(re.match(r'bs ?[\d.,]+$', t) for t in textos):
        return 'detalle'                           # la orden, pendiente o ya completada: solo se le toca "Chat"
    if not textos and any(c.clase == 'ImageView' and not c.clic and c.ancho * c.alto > 1000 * 1000 for c in cs):
        return 'foto'
    if any(t in ('chat', 'chats', 'mensajes') and c.y < 350 for t, c in ((plano(c.t), c) for c in cs)):
        return 'chats'                             # la lista de conversaciones, sin la barra de abajo
    if 'p2p' in textos and ('depositar' in textos or 'exchange' in textos):
        return 'inicio'
    return 'otra'


def abajo(cs, texto):
    """El botón de la barra de abajo de P2P (P2P · Órdenes · Anuncios · Chat · Perfil), o None."""
    x = [c for c in cs if plano(c.t) == plano(texto) and c.y > 2000]
    return x[0] if len(x) == 1 else None


def boton_chat(cs):
    """El "Chat" de adentro de la orden. En la app no es "clickable" él sino el recuadro que lo envuelve (grabado el
    30/12): por eso no se le exige. En la lista de arriba, no abajo (la barra de P2P también dice Chat)."""
    x = [c for c in cs if plano(c.t) == 'chat' and c.x > 600 and 300 < c.y < 2000]
    return x[0] if len(x) == 1 else None


def pestana(cs, cual):
    x = [c for c in cs if plano(c.t).startswith(PESTANAS[cual]) and c.y < 700]
    return min(x, key=lambda c: c.y) if x else None


def traders_en_lista(cs, v):
    """Las conversaciones de ese trader (puede haber una por orden). El nombre puede venir cortado con "…"."""
    apodo = b.compacto(v['apodo'])

    def es(t):
        corto = b.compacto(re.sub(r'(…|\.\.\.)$', '', t.strip()))
        return corto == apodo or t.strip().endswith(('…', '...')) and len(corto) >= 5 and apodo.startswith(corto)
    return [c for c in cs if apodo and c.t and 200 < c.y < 2130 and es(c.t)]


def orden_en_lista(cs, v):
    """El monto de ESTA orden en la lista de Órdenes. Si hay varias por los mismos Bs, la que tiene al lado el nombre del
    trader; si ninguna lo tiene, None."""
    m = [c for c in cs if re.match(r'^\D{0,20}\d[\d.,]*\D{0,6}$', plano(c.t)) and numero(c.t) is not None
         and abs(numero(c.t) - v['monto']) <= 1 and 300 < c.y < 2130]
    cerca = [c for c in m if any(abs(o.y - c.y) < 260 for o in traders_en_lista(cs, v))]
    return cerca[0] if cerca else m[0] if len(m) == 1 and v.get('iguales', 2) <= 1 else None


def monto_en_pantalla(cs, p):
    for c in cs:
        t = plano(c.t)
        if p == 'chat' and re.match(ENCABEZADO, t):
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
        # el inicio es animado y la lectura se cuelga: 3 s y listo (como en binance_orden.py)
        self.xml = b.volcar(3, 1) if self.en_inicio() else b.volcar(10, 2)
        return cajas(self.xml, b.PAQ)

    def en_inicio(self):
        return b.INICIO_ACT in b.al_frente()

    def tocar_p2p_sin_ver(self):
        b.paso('no leo el inicio: toco P2P por posición')
        ancho, alto = b.tamano_pantalla()
        b.adb('shell', 'input', 'tap', str(int(ancho * b.BOTON_P2P[0])), str(int(alto * b.BOTON_P2P[1])))
        time.sleep(2.5)

    def reiniciar(self):
        b.reiniciar_binance()

    def anotar(self, que):
        """Guarda lo que ve en el viaje: si no llega al chat, sirve para enseñarle esa pantalla."""
        if not getattr(self, 'viaje', ''):
            self.viaje = os.path.join(b.LOG_DIR, 'grabacion_chat_' + time.strftime('%H%M%S'))
            os.makedirs(self.viaje, exist_ok=True)
            self.vistas = 0
        self.vistas += 1
        base = os.path.join(self.viaje, '%02d_%s' % (self.vistas, que))
        with open(base + '.xml', 'w') as f:
            f.write(getattr(self, 'xml', ''))
        with open(base + '.png', 'wb') as f:
            f.write(b.adb_bytes('exec-out', 'screencap', '-p', espera=20))

    def cerrar_viaje(self, llego):
        """Llegó: borra lo guardado. No llegó: arma el paquete y devuelve su nombre."""
        carpeta, self.viaje = getattr(self, 'viaje', ''), ''
        if not carpeta:
            return ''
        nombre = os.path.basename(carpeta) + '.tgz'
        if not llego:
            with tarfile.open(carpeta + '.tgz', 'w:gz') as t:
                t.add(carpeta, arcname=os.path.basename(carpeta))
        shutil.rmtree(carpeta, ignore_errors=True)
        return '' if llego else nombre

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

    def refrescar(self):
        b.paso('refresco la lista')
        b.adb('shell', 'input', 'swipe', '540', '900', '540', '1900', '500')
        time.sleep(1.5)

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


def ir_al_chat(P, v, iguales, ya):
    """Desde donde esté Binance hasta el chat de esta orden. Devuelve ('chat', pantalla), ('ocupada', None) si estás en
    algo que no hay que interrumpir (liberando, armando otra orden, escribiendo), o ('no llegué', None).
    Hay dos caminos: 'ordenes' (la lista de Órdenes) y 'chats' (la pestaña Chat, por el nombre del trader). Sin liberar
    va primero por Órdenes (está arriba en "En curso"); ya liberada, por Chats, que no depende de que cargue Completadas.
    Entre donde entre, el encabezado del chat tiene que decir los Bs de esta orden."""
    liberada = bool(v.get('liberada'))
    caminos = ['chats', 'ordenes'] if liberada and v['apodo'] else ['ordenes', 'chats']
    pasos = list(PASOS_LIBERADA if liberada else PASOS_PAGADA)
    en, n, probados = '', {}, 0

    def van(que, tope):
        n[que] = n.get(que, 0) + 1
        return n[que] <= tope

    def otro_camino():
        if caminos:
            caminos.pop(0)
        for k in ('entrar', 'barra', 'chat', 'cargando'):
            n.pop(k, None)

    tope = time.time() + (200 if ya else 90)       # solo, no le ocupa el teléfono a una orden que esté esperando
    while time.time() < tope and van('pasos', 45):
        if v['mov'] not in leer_ventas():
            return 'terminada', None               # la cerraste vos: no sigue moviendo la pantalla
        cs = P.leer()
        p = que_pantalla(cs)
        if p == 'otra' and not cs and P.en_inicio():
            p = 'inicio'
        P.anotar(p)
        if p in ('liberar', 'armando') or any(x in plano(c.t) for c in cs for x in SEGURIDAD):
            return 'ocupada', None
        if p == 'otra' and not liberada and not cs:
            return 'ocupada', None                 # puede ser la huella, que no se deja leer
        if p == 'otra' and not ya and (not cs or not liberada or
                                       any(c.clase == 'EditText' and plano(c.t) not in VACIO for c in cs)):
            return 'ocupada', None
        if p != 'otra':
            n.pop('otra', None)
        if p == 'chat':
            if es_la_orden(cs, p, v, iguales):
                return 'chat', cs
            campo = [c for c in cs if c.clase == 'EditText']
            if not ya and campo and plano(campo[0].t) not in VACIO:
                return 'ocupada', None
            if not van('salir', 6):
                break
            P.atras()
        elif p == 'detalle':
            if es_la_orden(cs, p, v, iguales):
                c = boton_chat(cs)
                if c and van('chat', 3):
                    P.tocar('Chat', c)
                    continue
                otro_camino()                      # no hay botón o no abre: por el otro lado
            elif not ya and any('pendiente de tu liberacion' in plano(c.t) for c in cs):
                return 'ocupada', None             # estás por liberar otra
            if not van('salir', 6):
                break
            P.atras()
        elif p in ('exito', 'foto'):
            if not van('salir', 6):
                break
            P.atras()
        elif p == 'inicio':
            if not van('inicio', 3):
                break
            boton_p2p = [c for c in cs if plano(c.t) == 'p2p']
            if boton_p2p:
                P.tocar('P2P', boton_p2p[0])
            else:
                P.tocar_p2p_sin_ver()
        elif p == 'chats' or p == 'p2p' and caminos and caminos[0] == en == 'chats' and not es_de_anuncios(cs):
            filas = traders_en_lista(cs, v)
            if caminos and caminos[0] == 'chats' or p == 'chats':
                if probados < min(len(filas), 3):
                    probados += 1
                    P.tocar('el trader en la lista', filas[probados - 1])
                    continue
                if not filas and van('cargando', 2):
                    P.esperar(1.5)
                    continue
                if caminos and caminos[0] == 'chats':
                    otro_camino()
            if p == 'chats':
                if not van('salir', 6):
                    break
                P.atras()
        elif p == 'p2p':
            if not caminos:
                break
            if en != caminos[0] or es_de_anuncios(cs):
                que = 'Órdenes' if caminos[0] == 'ordenes' else 'Chat'
                c = abajo(cs, que)
                if not c or not van('barra', 3):
                    otro_camino()
                    continue
                en = caminos[0]
                P.tocar(que + ' (abajo)', c)
                continue
            x = orden_en_lista(cs, v)
            if x:
                if van('entrar', 2):
                    P.tocar('la orden en la lista', x)
                else:
                    otro_camino()
                continue
            if not pasos:
                otro_camino()
                continue
            paso = pasos.pop(0)
            if paso == 'refrescar':
                P.refrescar()
            elif pestana(cs, paso):
                P.tocar('la pestaña de la lista', pestana(cs, paso))
            P.esperar(1.5)                         # la lista tarda en cargar
        else:
            van('otra', 99)
            if n['otra'] == 1:
                P.esperar(1.5)                     # puede estar cargando
            elif n['otra'] <= 3:
                if n['otra'] == 2 and n.get('entrar'):
                    otro_camino()                  # la orden se abrió en una pantalla que no conozco: por el otro lado
                P.atras()
            elif van('reiniciar', 1):
                P.reiniciar()                      # vuelve al inicio, desde donde se sabe llegar
                en, n['otra'] = '', 0
            else:
                break
    return 'no llegué', None


def es_de_anuncios(cs):
    return any(plano(c.t) == 'comercio por bloques' or plano(c.t).startswith('limite') for c in cs)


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
    toca_pedir = bool(v.get('pagada')) and not v.get('pedida') \
        and ahora - v['pagada'] >= PEDIR_A_LOS_S
    etapa = 'liberada' if v.get('liberada') else 'pedir' if toca_pedir else 'pagada'
    frente = P.al_frente()
    if b.PAQ not in frente:
        en_inicio = 'launcher' in frente.lower() and etapa not in v.get('traida', [])
        if not ya and not en_inicio:
            if etapa != 'pagada' and etapa not in v.get('avisada', []):   # el de "pagado" ya trae el botón
                guardar(mov, avisada=v.get('avisada', []) + [etapa])
                lib = etapa == 'liberada'
                avisar(v, ('🔓 Liberada · falta el capture · Bs %s' if lib else '⏱️ 5 min desde el pagado · Bs %s')
                       % bs(v['monto']), 'Tocá el botón o abrí el chat de la orden y %s. No te saco de donde estás.'
                       % ('lo busco' if lib else 'miro si está el capture; si no está, lo pido'),
                       extra=[boton(v, '📷 Buscar capture' if lib else '💬 Pedir capture', 'ya')])
            return 'en otra app'
        guardar(mov, traida=v.get('traida', []) + [etapa])
        if not P.traer():
            return 'no se abrió Binance'
    cs = P.leer()
    p = que_pantalla(cs)
    if p != 'chat' or not es_la_orden(cs, p, v, iguales):
        viajes = v.get('viajes', {}).get(etapa, 0)
        if not ya and viajes >= VIAJES:
            return 'otra pantalla'
        r, cs = ir_al_chat(P, v, iguales, ya)
        if r == 'terminada':
            P.cerrar_viaje(True)
            return r
        if r == 'ocupada':
            P.cerrar_viaje(True)
            if ya:
                avisar(v, '✋ Estás en medio de otra orden', 'No toqué nada. Cuando termines, tocá el botón de nuevo.',
                       extra=[boton(v, '📷 Buscar capture', 'ya')])
            return 'ocupada'
        paquete = P.cerrar_viaje(r == 'chat')
        guardar(mov, viajes=dict(v.get('viajes', {}), **{etapa: viajes + 1}))
        if r != 'chat':
            if ya or viajes + 1 >= VIAJES:
                avisar(v, '⚠️ No pude llegar al chat · Bs %s' % bs(v['monto']), 'Abrilo vos y sigo solo, o tocá el botón '
                       'para que pruebe de nuevo. Mandale a Claude Descargas/%s.' % paquete,
                       extra=[boton(v, '📷 Buscar capture', 'ya')])
            return 'no llegué al chat'
    campo = [c for c in cs if c.clase == 'EditText']
    if campo and plano(campo[0].t) not in VACIO:
        return 'estás escribiendo'
    a_fondo = ya or toca_pedir or not v.get('a_fondo')
    guardar(mov, a_fondo=True)
    fotos = buscar(P, cs, v, ahora, a_fondo)
    if fotos:
        return traer_capture(P, v, fotos[0], revisar or capture_cliente.revisar, carpeta or b.LOG_DIR, ahora)
    if toca_pedir:
        r = pedir(P, P.leer())
        if r is None:
            return 'estás escribiendo'
        guardar(mov, pedida=True)
        if r:
            avisar(v, '💬 Le pedí el capture al trader', 'Pasaron 5 min sin imagen (Bs %s). %s' % (bs(v['monto']),
                   'Sigo mirando el chat.' if v.get('liberada') else 'Cuando liberes lo busco de nuevo.'), 3)
            return 'pedida'
        avisar(v, '⚠️ No pude pedir el capture', 'Pasaron 5 min sin imagen: pedíselo vos en el chat.')
        return 'no pude pedirla'
    return 'sin imagen todavía'


def traer_capture(P, v, foto, revisar, carpeta, ahora):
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
    guardar(mov, foto=ruta, mandar=False, clave_foto=[clave], porleer=1, proximo=ahora + 120)   # por si se corta acá
    v = dict(v, foto=ruta, clave_foto=[clave])
    ok, detalle = revisar(mov, datos, v['monto'])
    if not ok and detalle.startswith(SIN_LEER):
        guardar(mov, porleer=1, proximo=ahora + 30)
        avisar(v, '📷 Capture bajado · falta leerlo', 'La planilla está lenta. Sigo probando y te aviso si coincide.', 3)
        return 'falta leerla'
    return lectura(v, ok, detalle)


def lectura(v, ok, detalle):
    """Qué se hace con la foto bajada, según lo que leyó la planilla."""
    mov = v['mov']
    if mov not in leer_ventas():
        return 'terminada'                         # la cerraste vos mientras se leía
    if ok:
        guardar(mov, mandar=True, porleer=0, proximo=0)
        if leer_ventas().get(mov, {}).get('liberada'):
            return 'capture ok'                    # ya liberaste: lo manda la vuelta siguiente
        avisar(v, '📷 Capture bajado · falta liberar', 'Es por Bs %s ✅. Mirá que te haya llegado la plata y liberá con tu '
               'huella. Al cliente todavía no le mandé nada: sale cuando liberes.' % bs(v['monto']))
        return 'capture ok'
    if detalle == 'no es un comprobante':          # una foto de otra cosa: sigue esperando el capture
        guardar(mov, foto='', porleer=0, vistas=v['vistas'] + v.get('clave_foto', []))
        return 'no es un comprobante'
    guardar(mov, mandar=False, porleer=0)
    avisar(v, '⚠️ Revisá el capture de Bs %s' % bs(v['monto']), '%s. No se lo mando solo al cliente: miralo en el chat y, '
           'si está bien, tocá Mandar igual%s.' % (detalle.capitalize(), '' if v.get('liberada') else ' (sale cuando liberes)'),
           extra=[boton(v, '📤 Mandar igual', 'enviar'), boton(v, '📷 Buscar otra', 'otra')])
    return 'no coincide'


def comando(mov, que):
    """Los botones de los avisos. Devuelve el resultado."""
    if re.match(r'^c[1-3]$', que):
        mov = elegir_cliente(mov, int(que[1])) or mov
        que = 'ya'
    v = leer_ventas().get(mov)
    if not v:
        bexo_ntfy.publicar('Esa venta ya terminó', 'No quedó nada pendiente de ese comprobante.', 2,
                           secuencia=bexo_ntfy.secuencia(mov))
        return 'terminada'
    if que == 'listo':
        olvidar(mov)
        avisar(v, '👍 Listo, ya se lo mandaste vos', 'No busco ni mando nada más por esos Bs %s.' % bs(v['monto']), 3, fin=True)
        return 'cerrada'
    if que == 'denuevo':                           # no se sabía si le llegó y vos viste que no
        guardar(mov, mandar=True, denuevo=True, sin_saber=False, primero=0, intentos=0, proximo=0, avise_lenta=False)
        return 'mandar de nuevo'
    if que == 'enviar':
        guardar(mov, mandar=True, porleer=0, proximo=0)
        if v.get('foto') and not v.get('liberada'):
            avisar(v, '👍 Se lo mando cuando liberes', 'Bs %s. Poné tu huella en Binance y sale solo.' % bs(v['monto']), 3)
        return 'mandar'
    if que == 'otra' and v.get('foto'):
        # la que se bajó no sirve: se sigue buscando una más nueva
        cs = v['vistas'] + v.get('clave_foto', [])
        guardar(mov, foto='', mandar=False, porleer=0, vistas=cs)
    return mirar_chat(mov, ya=True)


def estado():
    """--estado: qué viene pasando, para mandarle a Claude (sin nombres ni cuentas)."""
    print('versión:', subprocess.run(['git', '-C', os.path.dirname(os.path.abspath(__file__)), 'log', '-1', '--format=%h %cd %s'],
                                     capture_output=True, text=True).stdout.strip())
    print('ahora:', time.strftime('%d/%m %H:%M:%S'))
    for v in leer_ventas().values():
        print('venta', v['mov'], 'Bs', bs(v['monto']), 'armada', time.strftime('%H:%M:%S', time.localtime(v['armada'])),
              {k: v.get(k) for k in ('orden', 'vista', 'pagada', 'liberada', 'pedida', 'foto', 'mandar', 'rendida', 'viajes')})
    for ruta, busco in (('~/escuchar_ntfy.log', 'escuchando|armo la orden|terminó|ventas de Binance|lista en vivo|MOV-'),
                        ('~/binance_orden.log', r'^---|anoté|FRENADO|casilla'), ('~/capture_binance.log', '.')):
        print('==', ruta)
        try:
            with open(os.path.expanduser(ruta), errors='replace') as f:
                lineas = [x.rstrip()[:200] for x in f if re.search(busco, x)]
        except OSError:
            lineas = ['(no está)']
        print('\n'.join(re.sub(r'https?://\S+', '(link)', x) for x in lineas[-25:]))


if __name__ == '__main__':
    if sys.argv[1:] == ['--estado']:
        estado()
        sys.exit(0)
    if sys.argv[1:] == ['--ultima']:       # busca el capture de la última venta que quedó pendiente
        pendientes_ = sorted((v for v in leer_ventas().values() if v['orden']), key=lambda v: v['armada'])
        if not pendientes_:
            sys.exit('No hay ninguna venta pendiente de capture.')
        sys.argv[1:] = [pendientes_[-1]['mov'], 'ya']
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    mov_, que_ = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else ''
    try:
        candado_ = b.un_solo_recorrido()   # si se está armando otra orden, no se pisa: la próxima vuelta
        r_ = comando(mov_, que_) if que_ in ('ya', 'enviar', 'denuevo', 'listo', 'otra', 'c1', 'c2', 'c3') else mirar_chat(mov_)
        print(time.strftime('%d/%m %H:%M:%S'), mov_, r_, flush=True)
    except (b.Frenado, OSError, ValueError, ET.ParseError, subprocess.SubprocessError) as e:
        print(time.strftime('%d/%m %H:%M:%S'), mov_, 'no pude:', e, flush=True)
        sys.exit(1)
