#!/usr/bin/env python3
"""Arma la orden P2P de la pre-orden en la app de Binance y se frena UN PASO ANTES de colocarla.

  python binance_orden.py "LINK"            # el recorrido completo (lo corre telefono/binance_orden.sh)
  python binance_orden.py --buscar [MONTO] [MÉTODO]          # lista los anuncios como la pre-orden (5000 PagoMovil)
  python binance_orden.py --prueba [MONTO] [MÉTODO] [PUESTO] # elige uno (1 = el primero) y corre el recorrido
  python binance_orden.py --grabar [SEG]    # (60 s) guarda cada pantalla mientras hacés el camino a mano
  python binance_orden.py --pantalla NOMBRE # en 8 s guarda la pantalla en Descargas

LINK es el del anuncio que eligió la pre-orden (Apps Script, 9_P2P.gs):
  https://c2c.binance.com/es-LA/adv?code=<adNo>&monto=<Bs>&pago=<método>

Cómo trabaja: en cada vuelta lee la pantalla, decide CUÁL es (solo conoce las grabadas, ver PANTALLAS) y hace la
única acción que corresponde. Si la pantalla no es ninguna conocida, o repite la misma acción 3 veces sin avanzar,
se frena y guarda captura + xml en Descargas (binance_*). No adivina: lo que no está grabado no se toca.

En la pantalla "Vender USDT" solo toca "En VES", el campo del monto y la casilla de términos (si monto y método
están bien). NUNCA "Realizar Orden": eso lo tocás vos.
Los links directos a anuncios/perfiles/P2P no sirven (probados 25 el 15/11/2026): se va siempre por la lista.
"""
import collections
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from okx_ordenes import adb, adb_bytes, bloqueado, conectar, tamano_pantalla  # noqa: E402
import bexo_ntfy  # noqa: E402

DESCARGAS = os.path.expanduser('~/storage/downloads')
LOG_DIR = DESCARGAS if os.path.isdir(DESCARGAS) else '.'
DETALLE = 'https://p2p.binance.com/bapi/c2c/v2/public/c2c/adv/selected-adv/'
BUSCAR = 'https://p2p.binance.com/bapi/c2c/v2/friendly/c2c/adv/search'   # la misma que usa el relay del VPS
LINK = 'https://c2c.binance.com/es-LA/adv?code=%s&monto=%s&pago=%s'      # el mismo formato que 9_P2P.gs
PAQUETES = ('com.binance.dev', 'com.binance.android', 'com.binance.app')
INICIO_ACT = 'com.eaas.launcher.activities.main.MainActivity'
BOTON_P2P = (0.152, 0.305)   # ícono P2P del inicio (captura del 15/11): el inicio es animado y no se deja leer
CERRAR = ('cerrar', 'omitir', 'ahora no', 'mas tarde', 'entendido', 'saltar', 'no gracias', 'ok')
# Segunda barrera: dentro de la orden, aunque el toque esté permitido, nada que diga esto.
PROHIBIDO = re.compile(r'vender|sell|confirm|colocar|realizar|crear|pagar|enviar|continuar|siguiente|aceptar|'
                       r'haz clic|place|todo')
MAX_VUELTAS = 40
# Espera después de cada toque/tecla. Cada paso igual se comprueba releyendo la pantalla, así que no hace falta más
# (antes 1,5 s: el recorrido tardaba ~75 s y los anuncios se iban; 15/11 18:04).
ESPERA = 0.8
# Panel "Filtrar" (embudo): cómo tienen que quedar los interruptores (john, 15/11: los tres apagados, para que la
# lista muestre los mismos anuncios que la API de la pre-orden).
INTERRUPTORES = {'Solo anuncios comerciables': False, 'Solo comerciantes Pro': False,
                 'Solo comerciantes Verificados': False}
# La primera vez que se confirma el filtro la app lo descarta: en esa primera apertura solo se apaga este y se
# confirma (así lo hace john); en la segunda se pone todo.
PRIMERA_VUELTA = 'Solo anuncios comerciables'
# Cuántas veces se puede repetir una acción sin avanzar. El embudo a veces no abre al primer toque.
LIMITE = {'embudo': 6, 'subir la lista': 8}


class Frenado(Exception):
    """El recorrido se frenó: motivo para la notificación."""


# ---------- utilidades ----------

def norm(s):
    s = unicodedata.normalize('NFD', str(s or '')).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9 ]', ' ', s)).strip()


def compacto(s):
    """Para comparar textos: sin acentos, espacios ni signos. Si no queda nada (apodo en chino), el texto tal cual."""
    return norm(s).replace(' ', '') or str(s or '').strip()


def numero(s):
    """'5,000' -> 5000.0, '5000' -> 5000.0, 'Monto' -> None (Binance usa coma de miles y punto decimal)."""
    s = re.sub(r'[^\d.,]', '', str(s or '')).replace(',', '')
    try:
        return float(s)
    except ValueError:
        return None


def fmt_monto(m):
    return ('%.2f' % m).rstrip('0').rstrip('.')


def paso(texto):
    print(time.strftime('%H:%M:%S ') + texto, flush=True)


LINK_EN_CURSO = None   # el link de la orden en curso (lo pone recorrido): botones Rearmar y FIN del aviso final


def avisar(titulo, texto, prioridad=3, ntfy=True, botones=False):
    """Notificación de Termux y, si ~/.bexo-ntfy está, también a la app ntfy (ver bexo_ntfy.py).
    botones=True: con "🔁 Rearmar" y "✅ FIN" (bexo_ntfy.botones_orden) si hay una orden en curso."""
    # 21/12: con ntfy configurado va SOLO a ntfy (una notificación por recorrido, ver bexo_ntfy.SECUENCIA);
    # la de Termux queda para cuando no hay ntfy o para lo que no va a ntfy (grabación)
    if ntfy and bexo_ntfy.publicar(titulo, texto, prioridad,
                                   acciones=bexo_ntfy.botones_orden(LINK_EN_CURSO) if botones else ()):
        return
    subprocess.run(['termux-notification', '--id', 'binance-orden', '--title', titulo, '--content', texto],
                   check=False)


# ---------- 1. El anuncio ----------

def leer_link(link):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(link.strip()).query)
    ad = (q.get('code') or q.get('advNo') or [''])[0]
    if not ad.isdigit():
        raise Frenado('El link no trae el número de anuncio (code=...)')
    alts = [x for x in (q.get('alt') or [''])[0].split(',') if x.isdigit() and x != ad]   # reservas (Apps Script)
    return ad, float((q.get('monto') or ['0'])[0] or 0), (q.get('pago') or [''])[0], alts


NO_USAR = set()   # apodos (compacto) que no se toman nunca: &no= del link (hoja Filtro "NO USAR" y los salteados)


def no_usar(link):
    """24/12 (john): los traders que no hay que elegir (alex_p2p_2007 no aceptó terceros aunque su anuncio no lo dice).
    Vienen en &no=apodo,apodo (9_P2P.gs, linkAlternativas_)."""
    q = urllib.parse.parse_qs(urllib.parse.urlparse(link.strip()).query)
    return {compacto(x) for x in (q.get('no') or [''])[0].split(',') if x.strip()}


def de_confianza(link):
    """21/12: los anuncios de traders con órdenes con vos (conf=adNo,… del Apps Script): no se frenan por su
    descripción, john les sigue confiando."""
    q = urllib.parse.parse_qs(urllib.parse.urlparse(link.strip()).query)
    return {x for x in (q.get('conf') or [''])[0].split(',') if x.isdigit()}


ENV_PLANILLA = os.path.expanduser('~/.subir-ordenes.env')   # WEBAPP_URL y ORDENES_TOKEN (como subir_ordenes.py)


def copiar_datos(link, env=ENV_PLANILLA, abrir=None, correr=None):
    """23/12 (john): los datos de la cuenta destino quedan en el portapapeles, listos para pegar en el chat de la orden.
    Se piden al Apps Script (doPost {datosCuenta}, con el token), nunca viajan por ntfy. True si los copió; si algo
    falla, sigue sin copiar (no frena la orden)."""
    q = urllib.parse.parse_qs(urllib.parse.urlparse(link.strip()).query)
    mov, parte = (q.get('mov') or [''])[0], (q.get('parte') or [''])[0]
    if not mov:
        return False
    try:
        cfg = {}
        with open(env) as f:
            for linea in f:
                if '=' in linea and not linea.startswith('#'):
                    k, v = linea.split('=', 1)
                    cfg[k.strip()] = v.strip().strip('"').strip("'")
        cuerpo = json.dumps({'datosCuenta': mov + ('#' + parte if parte.isdigit() else ''),
                             'token': cfg['ORDENES_TOKEN']}).encode()
        req = urllib.request.Request(cfg['WEBAPP_URL'], data=cuerpo, headers={'Content-Type': 'application/json'})
        with (abrir or urllib.request.urlopen)(req, timeout=30) as resp:
            d = json.loads(resp.read().decode())
        if not d.get('ok') or not d.get('texto'):
            paso('no copié los datos: %s' % (d.get('error') or 'sin texto'))
            return False
        (correr or subprocess.run)(['termux-clipboard-set'], input=d['texto'], text=True, timeout=10, check=False)
        paso('datos de la cuenta en el portapapeles')
        return True
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
        paso('no copié los datos: %s' % e)
        return False


def secuencia_de(link):
    """El id de la notificación de este recorrido: seq= del Apps Script, o mov=, o el anuncio."""
    q = urllib.parse.parse_qs(urllib.parse.urlparse(link.strip()).query)
    seq = (q.get('seq') or [''])[0]
    if seq:
        return seq
    return bexo_ntfy.secuencia((q.get('mov') or [''])[0] or (q.get('code') or q.get('advNo') or [''])[0])


def buscar(o, claves):
    """Primer valor de alguna de las claves, buscando en todo el JSON."""
    if isinstance(o, dict):
        for k in claves:
            if o.get(k) not in (None, '', []):
                return o[k]
        o = list(o.values())
    if isinstance(o, list):
        for v in o:
            r = buscar(v, claves) if isinstance(v, (dict, list)) else None
            if r not in (None, '', []):
                return r
    return None


def detalle_anuncio(ad):
    req = urllib.request.Request(DETALLE + ad, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=15) as r:
        datos = json.load(r).get('data')
    if not datos:
        raise Frenado('Binance no devolvió el anuncio %s: puede que ya no exista' % ad)
    return {
        'apodo': buscar(datos, ['nickName']) or '',
        'precio': float(buscar(datos, ['price']) or 0),
        'min': float(buscar(datos, ['minSingleTransAmount']) or 0),
        'max': float(buscar(datos, ['dynamicMaxSingleTransAmount', 'maxSingleTransAmount']) or 0),
        'metodos': [{'id': m.get('identifier') or '', 'nombre': m.get('tradeMethodName') or m.get('identifier') or ''}
                    for m in buscar(datos, ['tradeMethods']) or [] if isinstance(m, dict)],
        'descripcion': str(buscar(datos, ['remarks']) or ''),
    }


def elegir_metodo(det, pago):
    """El método de pago es obligatorio: tiene que estar en el anuncio. Sin pago en el link, solo si hay uno."""
    ids = [m['id'] for m in det['metodos']]
    if pago:
        for m in det['metodos']:
            if compacto(m['id']) == compacto(pago) or compacto(m['nombre']) == compacto(pago):
                return m
        raise Frenado('El anuncio ya no acepta %s (acepta %s)' % (pago, ', '.join(ids) or 'nada'))
    if len(det['metodos']) == 1:
        return det['metodos'][0]
    raise Frenado('El link no dice el método y el anuncio tiene varios (%s): subí el Apps Script nuevo' % ', '.join(ids))


def es_metodo(texto, metodo):
    t = compacto(texto)
    return bool(t) and t in (compacto(metodo['nombre']), compacto(metodo['id']))


# ---------- Filtro de terceros (el mismo de apps-script/9_P2P.gs, reglasFijas_) ----------
# 21/12: el VPS a veces recibe la descripción vacía y el Apps Script deja pasar anuncios "SOLO TITULARES" (PEDOSPRO).
# El teléfono la vuelve a mirar: en el detalle del anuncio (antes de abrir la app) y en la pantalla de la orden.

CONCEPTOS = {
    'TERCERO': (('tercer', '3ro', '3er'), ('tercero', 'terceros', 'tercera', 'terceras')),
    'TITULAR': (('titular',), ('titular', 'titulares', 'titularidad')),
    'NEG': ((), ('no', 'ni', 'sin', 'nunca', 'prohibido', 'prohibidos', 'abstenerse', 'abstente', 'evitar', 'evite',
                 'rechazo', 'rechazamos', 'jamas', 'cero')),
    'SOLO': (('exclusiv',), ('solo', 'solamente', 'unicamente', 'unico', 'unica')),
    'SI': (('acept', 'permit', 'bienvenid'), ('si', 'valido', 'validos', 'problema')),
    'AUTH': (('autoriz',), ('chat', 'captura', 'permiso', 'verificar', 'verificacion')),
}
VENTANA = 5


def distancia(a, b):
    if abs(len(a) - len(b)) > 2:
        return 9
    prev = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i]
        for j in range(1, len(b) + 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] != b[j - 1])))
        prev = cur
    return prev[len(b)]


def parecida(texto, buscada):
    if texto == buscada:
        return True
    if len(buscada) <= 3 or texto[:1] != buscada[:1]:
        return False
    return distancia(texto, buscada) <= (2 if len(buscada) >= 7 else 1)


def es_concepto(palabra, nombre):
    raices, palabras = CONCEPTOS[nombre]
    return any(palabra.startswith(r) for r in raices) or any(parecida(palabra, p) for p in palabras)


# Las frases BLOQUEAR de la hoja Filtro (21/12). Si agregás una allá, conviene sumarla acá también.
FRASES_BLOQUEAR = ('No acepto terceros', 'No acepto cuentas de terceros', 'Solo tiltular', 'Solo a titulares',
                   'No a terceros', 'Solo titulares', 'No se hacen tratos con terceros',
                   'solo pago al titular de la cuenta', 'No hago pago a terceros', 'personas que manejen cta propia')


def frase_en(pal, frase):
    """Las palabras de la frase en orden en el texto (con tipeo y hasta 2 palabras extra entre medio), o None."""
    f = norm(frase).split()
    for ini in range(len(pal)):
        if not f or not parecida(pal[ini], f[0]):
            continue
        pos, ok = ini, True
        for w in f[1:]:
            ok = False
            for q in range(pos + 1, min(pos + 4, len(pal))):
                if parecida(pal[q], w):
                    pos, ok = q, True
                    break
            if not ok:
                break
        if ok:
            return ' '.join(pal[ini:pos + 1])
    return None


def motivo_descarte(texto):
    """None si el anuncio acepta pagar a terceros (o no dice nada); si no, el tramo que lo rechaza."""
    pal = norm(texto).split()
    permite = bloquea = None
    for j, w in enumerate(pal):
        if es_concepto(w, 'TERCERO'):
            for i in range(max(0, j - VENTANA), min(len(pal) - 1, j + 3) + 1):
                if i == j:
                    continue
                negado = (i > 0 and es_concepto(pal[i - 1], 'NEG')) or (i > 1 and es_concepto(pal[i - 2], 'NEG'))
                si_no = pal[i] == 'si' and i + 1 < len(pal) and es_concepto(pal[i + 1], 'NEG')
                if es_concepto(pal[i], 'SI') and not si_no and (pal[i] == 'problema' or not negado):
                    permite = permite or ' '.join(pal[min(i, j):max(i, j) + 1])
                if es_concepto(pal[i], 'AUTH') and i > j:
                    permite = permite or ' '.join(pal[j:i + 1])
                condicional = i > j and pal[i - 1] == 'si'
                if es_concepto(pal[i], 'NEG') and not condicional and (i < j or i <= j + 2):
                    bloquea = bloquea or ' '.join(pal[min(i, j):max(i, j) + 1])
        if es_concepto(w, 'TITULAR'):
            for k in range(max(0, j - VENTANA), j):
                if es_concepto(pal[k], 'SOLO'):
                    bloquea = bloquea or ' '.join(pal[k:j + 1])
    if permite:
        return None
    return bloquea or next((t for t in (frase_en(pal, f) for f in FRASES_BLOQUEAR) if t), None)


# ---------- 2. Leer la pantalla ----------

PAQ = ''   # paquete de Binance: solo se miran sus nodos (si no, lo que imprime Termux da falsos positivos)
N = collections.namedtuple('N', 't x y clase rid clic prendido')   # prendido: True/False en interruptores


def paquete_binance():
    global PAQ
    for linea in adb('shell', 'pm', 'list', 'packages').splitlines():
        p = linea.replace('package:', '').strip()
        if p in PAQUETES:
            PAQ = p
            return p
    raise Frenado('No encuentro la app de Binance instalada')


def volcar(espera=20, intentos=3):
    """El XML de la pantalla. Con animaciones uiautomator se cuelga: se corta y se reintenta. '' si no se pudo."""
    for _ in range(intentos):
        try:
            xml = adb('exec-out', 'uiautomator', 'dump', '/dev/tty', espera=espera)
            if '<hierarchy' in xml:
                return xml[xml.find('<?xml'):xml.rfind('>') + 1]
        except subprocess.TimeoutExpired:
            adb('shell', 'pkill', '-f', 'uiautomator')
        time.sleep(1)
    return ''


def leer_nodos(xml):
    lista = []
    if not xml:
        return lista
    for n in ET.fromstring(xml.encode()).iter('node'):
        if PAQ and n.get('package') != PAQ:
            continue
        b = [int(v) for v in re.findall(r'\d+', n.get('bounds') or '')]
        if len(b) != 4:
            continue
        t = (n.get('text') or n.get('content-desc') or '').strip()
        clase = (n.get('class') or '').split('.')[-1]
        clic = n.get('clickable') == 'true'
        # con texto, campos, interruptores y botones-ícono (el embudo no tiene texto)
        if t or clase in ('EditText', 'Switch', 'CheckBox') or (clic and clase == 'ImageView'):
            lista.append(N(t, (b[0] + b[2]) // 2, (b[1] + b[3]) // 2, clase,
                           (n.get('resource-id') or '').split('/')[-1], clic,
                           n.get('checked') == 'true' if n.get('checkable') == 'true' else None))
    return lista


def nodos(espera=20, intentos=3):
    return leer_nodos(volcar(espera, intentos))


def con(ns, *textos):
    """Nodos cuyo texto es igual (sin acentos ni mayúsculas) a alguno de los textos."""
    c = [compacto(t) for t in textos]
    return [n for n in ns if compacto(n.t) in c]


def que_veo(ns):
    return ' | '.join(n.t for n in ns if n.t)[:300]


def firma(ns):
    """Lo que distingue una pantalla de otra: textos + estado de los interruptores (prender uno no cambia textos)."""
    return que_veo(ns) + ' ' + ''.join('1' if n.prendido else '0' for n in ns if n.clase == 'Switch')


def al_frente():
    for linea in adb('shell', 'dumpsys', 'window').splitlines():
        if 'mCurrentFocus' in linea:
            return linea.strip()
    return ''


def guardar(nombre):
    base = 'binance_%s_%s' % (nombre, time.strftime('%H%M%S'))
    adb('shell', 'screencap', '-p', '/sdcard/Download/%s.png' % base)
    with open(os.path.join(LOG_DIR, base + '.xml'), 'w') as f:
        f.write(volcar(15, 1))
    return base


def frenar(motivo, nombre='fallo', ns=None):
    paso('al frente: %s' % al_frente())
    if ns is not None:
        paso('veo: %s' % (que_veo(ns) or '(nada de Binance)'))
    raise Frenado('%s. Guardé la pantalla en Descargas (%s.png)' % (motivo, guardar(nombre)))


# Las pantallas que se conocen (todas grabadas). Lo demás es "desconocida" y frena.
PANTALLAS = {
    'orden':   'Vender USDT: monto, "Vendes", tu método, términos y Realizar Orden (grabación 05/06)',
    'filtrar': 'panel "Filtrar" del embudo: interruptores (Solo comerciantes Pro…), Monto, Confirmar (grabación 02/03)',
    'monto':   'hoja "Quiero vender" (la abre el chip Monto, 15/11 02:13)',
    'divisa':  'Seleccionar divisa (grabación 01)',
    'activo':  'Seleccionar activo (se abrió por error el 15/11 02:08)',
    'p2p':     'lista de P2P: Comprar / Vender arriba, barra P2P · Órdenes · Anuncios (grabación 04)',
    'p2p bajada': 'lista de P2P bajada: sin las pestañas Comprar / Vender arriba (21/12)',
    'inicio':  'inicio de Binance: animado, uiautomator no lo lee (o se lee P2P / Depositar)',
    'cartel':  'un cartel con Cerrar / Omitir / OK…',
    'precio cambiado': 'cartel sobre la orden: "El precio del anuncio se ha actualizado…" + Entendido (15/11 17:46)',
}


def que_es(ns):
    # cartel sobre la orden (15/11 17:46): "El precio del anuncio se ha actualizado, confirma el precio… [Entendido]"
    if con(ns, 'Entendido') and any(norm(n.t).startswith('el precio del anuncio se ha actualizado') for n in ns):
        return 'precio cambiado'
    if con(ns, 'Vendes') and (con(ns, 'Realizar Orden') or any(norm(n.t).startswith('info del anunciante')
                                                                 for n in ns)):
        return 'orden'
    if con(ns, 'Confirmar') and con(ns, 'Restablecer'):
        if con(ns, 'Filtrar'):              # el panel, aunque esté bajado hasta los métodos (sin el campo del monto)
            return 'filtrar'
        if any(n.clase == 'EditText' for n in ns):
            return 'monto'
    if con(ns, 'Seleccionar divisa'):
        return 'divisa'
    if con(ns, 'Seleccionar activo'):
        return 'activo'
    # la barra de abajo (Anuncios) no siempre sale en el xml (grabación 15/11 15:27, pantalla 08): se usan las de arriba
    if con(ns, 'Comprar') and con(ns, 'Vender') and con(ns, 'Rápido', 'Comercio por bloques', 'Anuncios'):
        return 'p2p'
    # 21/12: la lista de P2P bajada (Binance retoma donde quedó): las pestañas Comprar / Vender de arriba no se ven,
    # pero sí los Vender de las tarjetas y la barra de abajo (P2P · Órdenes · Anuncios). Antes se tomaba por el
    # inicio, tocaba "P2P" de la barra 3 veces y se frenaba.
    if con(ns, 'Vender') and con(ns, 'Órdenes') and con(ns, 'Anuncios') and not con(ns, 'Comprar'):
        return 'p2p bajada'
    if not ns or con(ns, 'P2P', 'Depositar', 'Exchange'):
        return 'inicio'
    if any(norm(n.t) in CERRAR for n in ns):
        return 'cartel'
    return 'desconocida'


# ---------- Toques ----------

EN_ORDEN = False   # desde que se toca el Vender del anunciante: solo toques marcados como permitidos


def tocar(que, x, y, en_orden_ok=False):
    if EN_ORDEN and (not en_orden_ok or PROHIBIDO.search(norm(que))):
        raise Frenado('Por seguridad no toqué "%s"' % que)
    paso('toco %s' % que)
    adb('shell', 'input', 'tap', str(x), str(y))
    time.sleep(ESPERA)


def tecla(nombre):
    paso('tecla %s' % nombre)
    adb('shell', 'input', 'keyevent', 'KEYCODE_' + nombre)
    time.sleep(ESPERA)


def teclado_visible():
    return 'mInputShown=true' in adb('shell', 'dumpsys', 'input_method')


def escribir(campo, valor, en_orden_ok=False):
    """Toca el campo, borra lo que tenga y escribe el valor."""
    tocar('el campo del monto (%s)' % (campo.t or 'vacío'), campo.x, campo.y, en_orden_ok)
    adb('shell', 'input', 'keyevent', 'KEYCODE_MOVE_END', *(['KEYCODE_DEL'] * 14))   # una sola llamada: más rápido
    paso('escribo %s' % valor)
    adb('shell', 'input', 'text', valor)
    time.sleep(ESPERA)


# ---------- 3. Traer Binance ----------

def cerrar_cortina():
    """Cierra la cortina de notificaciones (queda abierta al tocar un botón de ntfy: 16/11 17:27). Primero
    `cmd statusbar collapse`; si sigue abierta, Atrás, que con la cortina al frente solo la cierra. Atrás se aprieta
    únicamente si lo que está al frente es la cortina, nunca sobre Binance. True si quedó cerrada."""
    for intento in range(3):
        if 'NotificationShade' not in al_frente():
            return True
        if intento == 0:
            paso('cierro la cortina de notificaciones')
            adb('shell', 'cmd', 'statusbar', 'collapse')
        else:
            paso('la cortina sigue abierta: Atrás')
            adb('shell', 'input', 'keyevent', 'KEYCODE_BACK')
        time.sleep(0.7)
    return 'NotificationShade' not in al_frente()


def reiniciar_binance():
    """Cierra Binance y lo abre de nuevo: siempre arranca en el inicio, desde donde se sabe llegar a P2P. Para cuando
    quedó en una pantalla que no está grabada (el libro de órdenes, 16/11). Nunca con una orden a medio armar."""
    paso('Binance está en una pantalla que no conozco: lo cierro y lo abro de nuevo')
    adb('shell', 'am', 'force-stop', PAQ)
    time.sleep(1)
    adb('shell', 'am', 'start', '-n', '%s/%s' % (PAQ, INICIO_ACT))
    time.sleep(3)


def traer_binance():
    """Pone Binance al frente. Primero monkey: retoma la app DONDE QUEDÓ (si quedó en P2P, se ahorra el inicio
    animado, ~15 s). Después la actividad de inicio (vuelve al inicio) y, si nada anduvo, el link de app.binance.com
    (el 15/11 abrió la app las 25 veces, con un cartel "Este enlace no funciona" que se cierra con OK)."""
    formas = (
        ('retomar donde quedó', ('shell', 'monkey', '-p', PAQ, '-c', 'android.intent.category.LAUNCHER', '1')),
        ('actividad de inicio', ('shell', 'am', 'start', '-n', '%s/%s' % (PAQ, INICIO_ACT))),
        ('link app.binance.com', ('shell', 'am', 'start', '-a', 'android.intent.action.VIEW',
                                  '-d', 'https://app.binance.com/es-LA', PAQ)),
    )
    for nombre, cmd in formas:
        cerrar_cortina()                                   # si corrió desde la notificación, la cortina está abierta
        salida = ' '.join(adb(*cmd).split())
        paso('abro Binance (%s): %s' % (nombre, salida[-100:] or 'sin salida'))
        for _ in range(12):
            time.sleep(1)
            f = al_frente()
            if PAQ in f:
                return True
            if 'NotificationShade' in f:
                cerrar_cortina()
        paso('al frente sigue: %s' % al_frente())
    return False


# ---------- 4. Qué hacer en cada pantalla ----------

def fila_filtros(ns):
    """La pestaña Vender, la moneda (arriba a la derecha) y la fila de filtros [activo, monto, pago] de la lista."""
    tab = sorted(con(ns, 'Vender'), key=lambda n: n.y)[0]
    moneda = [n for n in ns if abs(n.y - tab.y) < 45 and n.x > 700 and re.fullmatch(r'[A-Z]{3}', n.t)]
    fila = sorted((n for n in ns if tab.y + 50 < n.y < tab.y + 180 and n.x < 1000 and n.t), key=lambda n: n.x)
    return tab, (moneda[0] if moneda else None), fila


def en_p2p(ns, metodo, monto, estado):
    """Lista de P2P: deja Vender · USDT · VES · monto · método, en ese orden, de a un toque por vuelta.
    Devuelve el nombre de lo que hizo (para contar repeticiones) o 'listo' si los filtros ya están."""
    tab, moneda, fila = fila_filtros(ns)
    if not estado.get('pestaña'):
        estado['pestaña'] = True
        if not [n for n in con(ns, 'Vender') if n.x > 700]:   # las tarjetas dicen Comprar (o no hay): pestaña Vender
            tocar('la pestaña Vender', tab.x, tab.y)
            return 'pestaña'
        paso('ya está en Vender')
    if moneda is None:
        frenar('No encontré la moneda arriba a la derecha', 'moneda', ns)
    if len(fila) < 3:
        frenar('No encontré la fila de filtros (USDT · Monto · Pago)', 'filtros', ns)
    activo, chip_monto, chip_pago = fila[:3]
    if activo.t != 'USDT':
        frenar('El activo dice %s: ponelo en USDT a mano y probá de nuevo' % activo.t, 'activo', ns)
    if moneda.t != 'VES':
        tocar('la moneda (%s)' % moneda.t, moneda.x, moneda.y)
        time.sleep(1.5)                    # el menú sube animado: antes de eso el xml todavía muestra la lista
        return 'moneda'
    # Monto y método se ponen en el embudo; los chips de la lista (Monto, Pago) son la prueba de que agarró.
    if numero(chip_monto.t) != monto or not es_metodo(chip_pago.t, metodo) or not estado.get('filtro completo'):
        # Siempre por el embudo: 1ª apertura "de cebo" (la app descarta ese Confirmar), 2ª con todo. Si después los
        # chips no muestran monto y método, se vuelve a abrir. Si no abre al tocarlo, se toca de nuevo.
        embudo = [n for n in ns if n.clase == 'ImageView' and n.clic and not n.t and abs(n.y - activo.y) < 45
                  and n.x > 900]
        if not embudo:
            frenar('No encontré el embudo (filtro general) a la derecha de los filtros', 'filtros', ns)
        estado['filtro completo'] = False
        tocar('el embudo (filtro general)', embudo[0].x, embudo[0].y)
        return 'embudo'
    paso('filtros: Vender · USDT · VES · %s · %s' % (chip_monto.t, chip_pago.t))
    return 'listo'


def interruptor(ns, texto):
    fila = con(ns, texto)
    llave = [n for n in ns if n.clase == 'Switch' and fila and abs(n.y - fila[0].y) < 40]
    return llave[0] if llave else None


def sin_interruptores(ns):
    """23/12: a veces el panel Filtrar abre sin la sección de interruptores (arriba de todo está Monto). Entonces no
    hay nada que apagar y se sigue, en vez de frenar."""
    return not any(n.clase == 'Switch' for n in ns)


def poner_interruptores(ns, quiero):
    """Deja varios interruptores como se quiere: toca los que estén mal y comprueba todo con UNA sola lectura.
    Si el panel no tiene interruptores, sigue sin tocar nada."""
    if sin_interruptores(ns):
        paso('el panel Filtrar no tiene interruptores: sigo')
        return ns
    tocados = []
    for texto, valor in quiero.items():
        llave = interruptor(ns, texto)
        if llave is None:
            paso('no veo el interruptor "%s": sigo' % texto)
            continue
        if llave.prendido != valor:
            tocar('%s "%s"' % ('prender' if valor else 'apagar', texto), llave.x, llave.y)
            tocados.append(texto)
    if not tocados:
        return ns
    ns = nodos()
    for texto in tocados:
        llave = interruptor(ns, texto)
        if llave is None or llave.prendido != quiero[texto]:
            frenar('Toqué "%s" y no cambió' % texto, 'filtrar', ns)
    return ns


def poner_interruptor(ns, texto, quiero):
    """Deja el interruptor como se quiere, comprobando el toque. Devuelve la pantalla leída de nuevo."""
    llave = interruptor(ns, texto)
    if llave is None:   # 23/12: sin la sección de interruptores no hay nada que apagar
        paso('no veo el interruptor "%s": sigo' % texto)
        return ns
    if llave.prendido == quiero:
        return ns
    tocar('%s "%s"' % ('prender' if quiero else 'apagar', texto), llave.x, llave.y)
    ns = nodos()
    llave = interruptor(ns, texto)
    if llave is None or llave.prendido != quiero:
        frenar('Toqué "%s" y no cambió' % texto, 'filtrar', ns)
    return ns


def en_filtrar(ns, monto, metodo, estado):
    """Panel "Filtrar" (embudo). 1ª apertura: solo apaga PRIMERA_VUELTA y confirma (la app descarta ese Confirmar).
    Después: deja INTERRUPTORES como deben, escribe el monto y confirma."""
    if not estado.get('cebado'):
        ns = poner_interruptor(ns, PRIMERA_VUELTA, INTERRUPTORES[PRIMERA_VUELTA])
        ok = con(ns, 'Confirmar')[0]
        tocar('Confirmar (primera vuelta: la app la descarta)', ok.x, ok.y)
        estado['cebado'] = True
        return 'filtro (primera vuelta)'
    ns = poner_interruptores(ns, INTERRUPTORES)
    ns = poner_monto(ns, monto, 'filtrar')
    ns = poner_metodo(ns, metodo)
    ok = con(ns, 'Confirmar')
    if not ok:
        frenar('No encontré Confirmar en el panel Filtrar', 'filtrar', ns)
    tocar('Confirmar (filtro completo)', ok[0].x, ok[0].y)
    estado['filtro completo'] = True
    return 'filtro (completo)'


TITULO_METODO = ('Método de Pago', 'Método(s) de pago')   # 20/12: la app pasó a decir "Método(s) de pago"


def titulo_metodo(ns):
    return con(ns, *TITULO_METODO)


def etiqueta_metodo(ns):
    """El texto chico a la derecha del título "Método de Pago" ("Todo", "(1 seleccionado/s)" o el nombre elegido).
    Grabación 17:21: con ninguno elegido dice "Todo"."""
    tit = titulo_metodo(ns)
    if not tit:
        return None
    fila = [n for n in ns if n.t and abs(n.y - tit[0].y) < 40 and n.x > tit[0].x + 300 and n not in tit]
    return fila[0].t if fila else None


def seleccionados(ns):
    """Cuántos métodos dice la app que hay elegidos, por la etiqueta junto a "Método de Pago": "(1 seleccionado/s)"
    (16:34), "Todo" (17:21) u otro texto = hay uno. None si no hay ninguno. No dice cuáles son, y a veces no avisa
    (17:21 y 23/12): para eso está marcados()."""
    tit = titulo_metodo(ns)
    for n in ns:
        m = re.search(r'\((\d+) seleccionado', n.t)
        if m and tit and abs(n.y - tit[0].y) < 40:      # la de esta sección: País/región puede tener la suya
            return int(m.group(1))
    e = etiqueta_metodo(ns)
    return 1 if e and e != 'Todo' else None


def botones_metodo(ns):
    """Los botones de la sección "Método de Pago" (entre su título y "País/región")."""
    tit = titulo_metodo(ns)
    if not tit:
        return []
    hasta = min([n.y for n in con(ns, 'País/región')] + [n.y - 30 for n in con(ns, 'Restablecer')] + [10 ** 5])
    return [n for n in ns if tit[0].y + 40 < n.y < hasta - 20 and n.clic and n.t]


def leer_pantalla():
    """La pantalla en píxeles: (ancho, alto, dónde empiezan, bytes RGBA). None si ADB no la da entera."""
    for _ in range(2):
        try:
            d = adb_bytes('exec-out', 'screencap', espera=20)
        except (OSError, subprocess.TimeoutExpired):
            d = b''
        if len(d) > 16:
            ancho, alto = int.from_bytes(d[:4], 'little'), int.from_bytes(d[4:8], 'little')
            cabecera = len(d) - ancho * alto * 4        # 12 o 16 bytes según la versión de Android
            if cabecera in (12, 16):
                return ancho, alto, cabecera, d
    return None


def boton_marcado(foto, x, y):
    """Mira el borde del botón que tiene su centro en (x, y): True si está marcado (borde blanco), False si no (borde
    apenas más claro que el fondo) y None si no se ve claro. Medido en las capturas del 23/12: el borde queda a 45 px
    del centro y se despega del fondo ~197 si está marcado y ~21 si no."""
    ancho, alto, cabecera, d = foto
    k = ancho / 1080
    votos = []
    for dx in (-150, -100, 100, 150):
        for lado in (-1, 1):
            tira = []
            for dy in range(int(30 * k), int(56 * k) + 1):
                px, py = int(x + dx * k), y + lado * dy
                if not (0 <= px < ancho and 0 <= py < alto):
                    return None
                i = cabecera + (py * ancho + px) * 4
                tira.append((d[i] + d[i + 1] + d[i + 2]) // 3)
            fondo = sorted(tira)[len(tira) // 2]
            borde = max(abs(v - fondo) for v in tira)
            votos.append(True if borde >= 120 else False if 8 <= borde <= 70 else None)
    for valor in (True, False):
        if votos.count(valor) >= 7:
            return valor
    return None


def marcados(ns):
    """Los textos de los botones de "Método de Pago" que se ven marcados en la pantalla (sin contar "Todo").
    None si algún botón no se pudo leer: ahí no se adivina."""
    foto = leer_pantalla()
    botones = botones_metodo(ns)
    if not foto or not botones:
        return None
    estados = [(n.t, boton_marcado(foto, n.x, n.y)) for n in botones]
    if any(e is None for _, e in estados):
        paso('no leo bien el borde de: %s' % ', '.join(t for t, e in estados if e is None))
        return None
    return [t for t, e in estados if e and norm(t) != 'todo']


def leer_metodos(ns):
    """(pantalla, marcados, cuántos dice la etiqueta). Si lo que se ve y la etiqueta no coinciden, espera y lee de
    nuevo (puede estar a mitad de un cambio)."""
    for vez in range(3):
        if vez:
            time.sleep(0.6)
            ns = nodos()
        marc, cuantos = marcados(ns), seleccionados(ns) or 0
        if marc is not None and len(marc) == cuantos:
            break
    paso('métodos marcados: %s · la etiqueta dice %d' %
         ('no los pude ver' if marc is None else ', '.join(marc) or 'ninguno', cuantos))
    return ns, marc, cuantos


def seccion_entera(ns):
    """Se ve la sección "Método de Pago" completa: abajo de sus botones ya aparece "País/región"."""
    abajo = [n.y for n in con(ns, 'Restablecer')] or [10 ** 5]
    return any(n.y < abajo[0] - 60 for n in con(ns, 'País/región'))


def tocar_boton_metodo(ns, texto, que):
    """Toca un botón de la sección por su texto, con la posición recién leída (la app los cambia de lugar)."""
    boton = [n for n in botones_metodo(ns) if norm(n.t) == norm(texto)]
    if not boton:
        frenar('No encontré el botón "%s" en Método de Pago' % texto, 'filtrar', ns)
    tocar(que, boton[0].x, boton[0].y)
    return nodos()


def poner_metodo(ns, metodo):
    """Baja hasta "Método de Pago" (abajo de todo en el panel) y deja elegido SOLO el método de la pre-orden.

    23/12: Mercantil había quedado de la orden anterior y se sumó a Pago Movil. El xml no dice cuáles están elegidos y
    la etiqueta a veces no avisa, así que no se supone nada: se mira en la pantalla cuáles están marcados, se corrige
    y se vuelve a mirar. Solo sigue a Confirmar cuando el único marcado es el de la pre-orden."""
    ancho, alto = tamano_pantalla()
    for _ in range(6):
        visible = any(es_metodo(n.t, metodo) for n in botones_metodo(ns))
        if visible and seccion_entera(ns):
            break
        baja = .15 if visible else .35              # si ya se ve, de a poco: falta el final de la sección
        adb('shell', 'input', 'swipe', str(ancho // 2), str(int(alto * .70)), str(ancho // 2),
            str(int(alto * (.70 - baja))), '400')
        time.sleep(1.2)
        ns = nodos()
    nombre = [n.t for n in botones_metodo(ns) if es_metodo(n.t, metodo)]
    if not nombre:
        frenar('No encontré "%s" en la sección Método de Pago del filtro' % metodo['nombre'], 'filtrar', ns)
    nombre, limpio = nombre[0], False
    for _ in range(7):
        ns, marc, cuantos = leer_metodos(ns)
        if marc is None:
            return poner_metodo_sin_ver(ns, nombre)
        otros = [t for t in marc if not es_metodo(t, metodo)]
        if marc and not otros and (cuantos == 1 or (limpio and not cuantos)):
            paso('método: solo %s está marcado' % nombre)
            return ns
        if not limpio and (otros or cuantos != len(marc)):
            # otro método de antes, o uno elegido que no está entre los botones: "Todo" borra todo
            ns = tocar_boton_metodo(ns, 'Todo', 'Todo (estaba marcado: %s)' % (', '.join(marc) or 'uno que no se ve'))
            limpio = True
        elif otros:                                 # "Todo" no lo sacó: se destilda ese
            ns = tocar_boton_metodo(ns, otros[0], '%s, para destildarlo' % otros[0])
        elif not marc:
            ns = tocar_boton_metodo(ns, nombre, 'el método %s' % nombre)
        else:                                       # el nuestro está, pero la etiqueta cuenta otro que no se ve
            break
    frenar('No pude dejar marcado solo %s (marcados: %s; la app dice %d). No confirmé el filtro: dejá solo %s, tocá '
           'Confirmar y después Rearmar' % (nombre, ', '.join(marc) or 'ninguno', cuantos, nombre), 'filtrar', ns)


def poner_metodo_sin_ver(ns, nombre):
    """Cuando no se puede mirar la pantalla: se borra con "Todo", se comprueba que la etiqueta diga que no hay ninguno
    y recién ahí se toca el nuestro, que tiene que quedar como el único. Si algo no cierra, frena."""
    paso('no puedo ver los marcados: borro con Todo y elijo %s de cero' % nombre)
    for _ in range(2):
        ns = tocar_boton_metodo(ns, 'Todo', 'Todo')
        if seleccionados(ns):
            continue
        ns = tocar_boton_metodo(ns, nombre, 'el método %s' % nombre)
        if seleccionados(ns) == 1:
            return ns
    frenar('No pude comprobar que solo %s esté elegido. No confirmé el filtro: dejá solo %s, tocá Confirmar y después '
           'Rearmar' % (nombre, nombre), 'filtrar', ns)


def en_monto(ns, monto):
    """Hoja "Quiero vender": escribe el monto y toca Confirmar."""
    ns = poner_monto(ns, monto, 'monto')
    ok = con(ns, 'Confirmar')[0]
    tocar('Confirmar (monto %s)' % fmt_monto(monto), ok.x, ok.y)


def poner_monto(ns, monto, tipo):
    """Escribe el monto en el campo del panel y baja el teclado. Devuelve la pantalla leída de nuevo."""
    campo = [n for n in ns if n.clase == 'EditText'][0]
    if numero(campo.t) != monto:
        escribir(campo, fmt_monto(monto))
        if teclado_visible():              # se baja (tapa Confirmar y no deja bajar hasta los métodos)
            tecla('BACK')
        ns = nodos()
        if que_es(ns) != tipo:
            frenar('Se cerró el panel del monto antes de confirmar', 'panel_monto', ns)
        campo = [n for n in ns if n.clase == 'EditText']
        if campo and numero(campo[0].t) != monto:
            frenar('Escribí %s pero el campo dice "%s"' % (fmt_monto(monto), campo[0].t), 'panel_monto', ns)
    return ns


PRECIO = re.compile(r'^\d{1,3}(,\d{3})*\.\d{2,3}$')   # "1,058.000": el precio grande de cada tarjeta
PANTALLAS_LISTA = 15
TOLERANCIA_PRECIO = 0.003   # el precio del anuncio puede moverse un poco entre la API y la app
# 23/12: con el precio recién pedido a Binance (al_dia, segundos antes de bajar) alcanza mucho menos margen. Con 0,3 %
# (~3 Bs, unos 35 anuncios en VES) el 23/12 17:09 bajó 15 pantallas (~75 s) mucho después de pasar los precios.
TOLERANCIA_AL_DIA = 0.0015
PAGINAS_AL_DIA = 3          # 3 × 20 anuncios: lo que entra en ~15 pantallas de la lista
# Cada pantalla de la lista: deslizar SUBIR de la pantalla, despacio (sin inercia: el 15/11 16:42 un gesto rápido se
# salteó tarjetas). La lista visible va de ~10 % a ~90 % del alto y una tarjeta (apodo → Vender) ocupa ~14 %: con 58 %
# cada tarjeta entra entera en alguna pantalla (antes 50 %: más pantallas para lo mismo).
DESLIZAR = (.82, .24)
ESPERA_LISTA = 0.6          # después de deslizar (antes 1,5 s): el gesto es lento y la lectura igual espera a que pare


ELEGIDO = None   # el candidato cuyo Vender se tocó (el anuncio de la pre-orden o una reserva)
AVISO_RESERVA = 0.01   # si la reserva tiene un precio más de 1 % peor que el elegido, se avisa con ⚠️


class NoEsta(Exception):
    """buscar_en_lista no encontró a ningún candidato (sin guardar la pantalla: decide llegar_a_la_orden)."""


def al_dia(candidatos, monto, pago, paginas=PAGINAS_AL_DIA):
    """23/12: justo antes de bajar por la lista, pregunta a Binance (la misma búsqueda que la lista de la app) dónde
    está AHORA cada candidato. Pone en cada uno 'precio' (el de ahora) y 'puesto' (1 = arriba de todo), o 'puesto'
    None si ya no aparece. Devuelve los que siguen en la lista; None si Binance no respondió (se sigue como antes)."""
    if not all(c.get('adNo') for c in candidatos):
        return None
    ads = []
    try:
        for pagina in range(1, paginas + 1):
            datos = _pagina_api(monto, pago, 20, pagina, espera=6)
            ads += _filtrar(datos, monto, pago)
            buscados = {c['adNo'] for c in candidatos} - {a['adNo'] for a in ads}
            if len(datos) < 20 or not buscados:
                break
    except Exception as e:   # noqa: BLE001  sin respuesta: no se sabe, se busca como siempre
        paso('no pude preguntar a Binance dónde están (%s): busco igual' % e)
        return None
    if not ads:
        return None
    piso_api = ads[-1]['precio']
    vivos = []
    for c in candidatos:
        puesto = next((i + 1 for i, a in enumerate(ads) if a['adNo'] == c['adNo']), None)
        if puesto:
            c['precio'], c['puesto'] = ads[puesto - 1]['precio'], puesto
            vivos.append(c)
        elif c.get('precio') and c['precio'] < piso_api and len(ads) >= 20 * paginas:
            c['puesto'] = 0            # más abajo de lo que se pidió: no se sabe, se lo sigue buscando
            vivos.append(c)
        else:
            c['puesto'] = None
    paso('Binance ahora: %s' % ' · '.join('%s %s' % (c['apodo'], 'puesto %d a %s' % (c['puesto'], c['precio'])
                                                       if c['puesto'] else 'más abajo' if c['puesto'] == 0
                                                       else 'YA NO ESTÁ') for c in candidatos))
    return vivos


MAX_FRESCOS = 4          # cuántos anuncios nuevos de arriba de la lista se suman (con la descripción revisada)
LEER_FRESCOS = 6         # cuántas descripciones se piden como máximo (a la vez)
PRIORIDAD_ELEGIDO = 0.005   # el de la pre-orden va primero si su precio está a menos de 0,5 % del mejor (9_P2P.gs)


def frescos(monto, pago, excluir=(), confianza=()):
    """23/12: los mejores anuncios de la lista DE AHORA que sirven, como los elige la pre-orden (9_P2P.gs): aceptan
    el monto y el método, y su descripción no rechaza pagos a terceros (motivo_descarte). Uno por trader.
    Devuelve (candidatos, método); ([], None) si Binance no respondió o ninguno sirve."""
    from concurrent.futures import ThreadPoolExecutor
    try:
        ads = buscar_anuncios(monto, pago, 20, 1, espera=6)
    except Exception as e:   # noqa: BLE001
        paso('no pude leer la lista de Binance (%s)' % e)
        return [], None
    vistos, elegibles = set(), []
    for i, a in enumerate(ads):
        if a['adNo'] in excluir or a['apodo'] in vistos or compacto(a['apodo']) in NO_USAR:
            continue
        vistos.add(a['apodo'])
        elegibles.append((i + 1, a))
        if len(elegibles) >= LEER_FRESCOS:
            break
    if not elegibles:
        return [], None
    with ThreadPoolExecutor(max_workers=LEER_FRESCOS) as hilos:
        pedidos = [hilos.submit(detalle_anuncio, a['adNo']) for _, a in elegibles]
    nuevos, metodo = [], None
    for (puesto, a), pedido in zip(elegibles, pedidos):
        try:
            d = pedido.result()
            m = elegir_metodo(d, pago)
        except Exception as e:   # noqa: BLE001  ya no está, no acepta el método o no respondió: se saltea
            paso('%s no sirve: %s' % (a['apodo'], e))
            continue
        motivo = '' if a['adNo'] in confianza else motivo_descarte(d.get('descripcion', ''))
        if motivo:
            paso('%s no sirve: su anuncio dice "%s"' % (a['apodo'], motivo))
            continue
        metodo = metodo or m
        nuevos.append({'adNo': a['adNo'], 'apodo': a['apodo'], 'precio': a['precio'], 'reserva': True,
                       'nuevo': True, 'confianza': a['adNo'] in confianza, 'puesto': puesto})
        if len(nuevos) >= MAX_FRESCOS:
            break
    return nuevos, metodo


def con_frescos(vivos, monto, pago):
    """Los que siguen de la pre-orden más los mejores de la lista de ahora, en el orden en que conviene tomarlos:
    primero los de la pre-orden que estén a menos de PRIORIDAD_ELEGIDO del mejor precio, después todos por precio."""
    nuevos, _ = frescos(monto, pago, {c['adNo'] for c in vivos}, {c['adNo'] for c in vivos if c.get('confianza')})
    todos = vivos + nuevos
    if not todos:
        return []
    mejor = max(c['precio'] for c in todos if c.get('precio')) if any(c.get('precio') for c in todos) else 0
    primeros = [c for c in vivos if c.get('precio') and c['precio'] >= mejor * (1 - PRIORIDAD_ELEGIDO)]
    resto = sorted((c for c in todos if c not in primeros), key=lambda c: -(c.get('precio') or 0))
    lista = primeros + resto
    paso('tomo el primero que aparezca de: %s' % ' · '.join(
        '%s%s %s' % ('🆕 ' if c.get('nuevo') else '', c['apodo'], c.get('precio')) for c in lista))
    return lista


def tarjetas(ns):
    """(apodos, precios) de las tarjetas que se ven en la lista."""
    precios = [numero(n.t) for n in ns if PRECIO.match(n.t)]
    vendedores = [n for n in con(ns, 'Vender') if n.x > 700]   # los de las tarjetas (la pestaña está a la izquierda)
    quienes = [n.t for n in ns if not n.rid and len(n.t) > 1 and n.clase == 'TextView' and n.t not in
               ('Vender', 'Comprar') and any(0 < v.y - n.y < 520 for v in vendedores)]
    return quienes, precios


def lista_quieta():
    """La primera pantalla de la lista, recién confirmado el filtro. 23/12: la app puede mostrar todavía la lista
    anterior y cambiarla un instante después; si se desliza en ese momento, las primeras tarjetas de la lista nueva
    no se miran nunca. Se lee hasta que dos lecturas seguidas muestren las mismas tarjetas (y alguna tarjeta)."""
    ns = nodos()
    for _ in range(3):
        time.sleep(0.8)
        otra = nodos()
        if tarjetas(otra)[0] and tarjetas(otra) == tarjetas(ns):
            return otra
        paso('la lista se está cargando: espero')
        ns = otra
    return ns


def buscar_en_lista(candidatos, tolerancia=TOLERANCIA_PRECIO):
    """candidatos: [{'apodo', 'precio', ...}] en orden de preferencia (el anuncio de la pre-orden primero, después las
    reservas). Baja DESPACIO (ver DESLIZAR), anota a quién vio en cada pantalla y toca el Vender del mejor candidato
    que aparezca. Si aparece una reserva pero un preferido podría estar más abajo (precio menor), sigue bajando. La
    lista va de mayor a menor precio: cuando ya pasó el precio de todos los candidatos sin verlos, NoEsta."""
    global EN_ORDEN, ELEGIDO
    ancho, alto = tamano_pantalla()
    piso = min([c['precio'] for c in candidatos if c.get('precio')] or [0])
    vista = None                       # una reserva vista mientras se esperaba a un preferido
    for i in range(PANTALLAS_LISTA):
        ns = lista_quieta() if i == 0 else nodos()
        visibles = []
        for k, c in enumerate(candidatos):
            for fila in (n for n in ns if compacto(n.t) == compacto(c['apodo'])):
                debajo = sorted((n for n in con(ns, 'Vender') if fila.y < n.y < alto * 0.9), key=lambda n: n.y)
                if debajo:
                    visibles.append((k, c, debajo[0]))
                    break
        if visibles:
            k, c, boton = min(visibles, key=lambda v: v[0])
            pendientes = [p['apodo'] for p in candidatos[:k]
                          if p.get('precio') and c.get('precio') and p['precio'] < c['precio'] * (1 - TOLERANCIA_PRECIO)]
            if not pendientes:
                tocar('Vender de %s%s' % (c['apodo'], ' (reserva)' if c.get('reserva') else ''), boton.x, boton.y)
                EN_ORDEN, ELEGIDO = True, c
                return c
            vista = vista or c['apodo']
            paso('veo a %s (reserva), pero %s puede estar más abajo: sigo' % (c['apodo'], ', '.join(pendientes)))
        quienes, precios = tarjetas(ns)
        paso('lista %d: %s · precios %s' % (i + 1, ', '.join(quienes) or '(nadie)',
                                            '%s a %s' % (fmt_monto(max(precios)), fmt_monto(min(precios)))
                                            if precios else '-'))
        if piso and precios and max(precios) < piso * (1 - tolerancia):
            raise NoEsta('Pasé el precio de %s sin verlos: la lista ya va por %s%s' %
                         (', '.join(c['apodo'] for c in candidatos), fmt_monto(max(precios)),
                          ' (vi a %s más arriba)' % vista if vista else ''))
        adb('shell', 'input', 'swipe', str(ancho // 2), str(int(alto * DESLIZAR[0])), str(ancho // 2),
            str(int(alto * DESLIZAR[1])), '1500')
        time.sleep(ESPERA_LISTA)
    raise NoEsta('No encontré a %s en %d pantallas de la lista' %
                 (', '.join(c['apodo'] for c in candidatos), PANTALLAS_LISTA))


def refrescar_lista():
    ancho, alto = tamano_pantalla()
    paso('refresco la lista (arrastre hacia abajo)')
    adb('shell', 'input', 'swipe', str(ancho // 2), str(int(alto * .30)), str(ancho // 2), str(int(alto * .75)), '800')
    time.sleep(3)


def subir_hasta_arriba():
    """Sube la lista hasta ver las pestañas Comprar / Vender de arriba. True si llegó."""
    ancho, alto = tamano_pantalla()
    for _ in range(10):
        if que_es(nodos()) == 'p2p':
            return True
        adb('shell', 'input', 'swipe', str(ancho // 2), str(int(alto * .30)), str(ancho // 2),
            str(int(alto * .85)), '250')
        time.sleep(1)
    return que_es(nodos()) == 'p2p'


def nombres(cs):
    return ', '.join(c['apodo'] for c in cs)


def buscar_con_binance(candidatos, metodo, monto, estado, ns):
    """Con los filtros puestos: pregunta a Binance dónde están los candidatos ahora (al_dia) y los busca en la lista.
    - Se suman los mejores anuncios de la lista de ahora que pasan el filtro (con_frescos): los de la pre-orden duran
      minutos y el 23/12 se frenó dos veces porque ya no estaban.
    - Si no ve a ninguno: sube, refresca y elige de nuevo UNA vez más.
    Devuelve lo hecho (para contar repeticiones); si tocó un Vender, ELEGIDO es ese candidato."""
    pago = metodo['id']
    vivos = al_dia(candidatos, monto, pago)
    if vivos is not None:
        # 23/12: los anuncios duran minutos. En vez de cazar solo a los de la pre-orden, se suman los mejores de la
        # lista de ahora (mismo filtro de descripción) y se toma el primero que aparezca arriba.
        lista = con_frescos(vivos, monto, pago)
        if not lista:
            frenar('En la lista de Binance de ahora no hay ningún anuncio que sirva para %s Bs con %s (ni los de la '
                   'pre-orden ni otros sin "solo titulares")' % (fmt_monto(monto), metodo['nombre']), 'lista', ns)
        tolerancia = TOLERANCIA_AL_DIA
    else:
        lista, tolerancia = candidatos, estado.get('tolerancia', TOLERANCIA_PRECIO)
    try:
        buscar_en_lista(lista, tolerancia)
        return 'buscar a %s' % ELEGIDO['apodo']
    except NoEsta as e:
        motivo = str(e)
    if estado.get('segunda pasada') or vivos is None:
        frenar('%s%s. Tocá Rearmar' % (motivo, ' (ya busqué dos veces)' if estado.get('segunda pasada') else ''),
               'lista')
    paso('%s: subo, refresco y elijo de nuevo con la lista de ahora' % motivo)
    estado['segunda pasada'] = True
    if not subir_hasta_arriba():
        frenar('%s y no pude volver arriba de la lista para buscar de nuevo' % motivo, 'lista')
    refrescar_lista()
    return 'segunda pasada'


def llegar_a_la_orden(candidatos, metodo, monto):
    """El bucle: lee, reconoce la pantalla, hace UNA acción. Termina en la pantalla "Vender USDT" del anunciante
    (el de la pre-orden o una reserva: ELEGIDO). candidatos: ver buscar_en_lista."""
    global EN_ORDEN
    ancho, alto = tamano_pantalla()
    veces = collections.Counter()
    estado = {}
    for _ in range(MAX_VUELTAS):
        frente = al_frente()
        if 'NotificationShade' in frente:
            veces['cortina'] += 1
            if veces['cortina'] > 3 or not cerrar_cortina():
                frenar('No pude cerrar la cortina de notificaciones', 'cortina')
            continue
        if PAQ not in frente:
            veces['traer'] += 1
            if veces['traer'] > 2 or not traer_binance():
                frenar('Binance no se abrió', 'inicio')
            time.sleep(1.5)
            continue
        # En la pantalla principal de Binance (MainActivity) el inicio es animado y la lectura se cuelga: 3 s y, si no
        # se deja leer, se toca P2P por posición (siempre está en el mismo lugar). En P2P y en la orden, lectura normal.
        ns = nodos(espera=3 if INICIO_ACT in frente else 8, intentos=1)
        p = que_es(ns)
        if EN_ORDEN and p == 'precio cambiado':
            # El anunciante cambió el precio: Entendido, atrás a la lista, refrescar y buscar de nuevo (como john).
            veces['precio cambiado'] += 1
            if veces['precio cambiado'] > 2:
                frenar('El precio de %s cambió otra vez: lo dejo' % ELEGIDO['apodo'], 'precio', ns)
            ok = con(ns, 'Entendido')[0]
            paso('el precio de %s cambió' % ELEGIDO['apodo'])
            tocar('Entendido (cambió el precio)', ok.x, ok.y, en_orden_ok=True)
            EN_ORDEN = False               # ya no se está armando esa orden: se sale sin tocar nada más
            if que_es(nodos()) == 'orden':
                tecla('BACK')
            estado['refrescar'] = True
            estado.pop('esperé orden', None)
            continue
        if EN_ORDEN and p != 'orden':      # ya tocó el Vender del anunciante: solo puede esperar la orden
            if estado.get('esperé orden'):
                frenar('Toqué Vender de %s pero no se abrió la orden' % ELEGIDO['apodo'], 'orden', ns)
            estado['esperé orden'] = True
            time.sleep(2)
            continue
        if p == 'orden':
            if EN_ORDEN:
                return ns
            tecla('BACK')                   # quedó abierta una orden vieja (de otra vez): se sale sin tocar nada
            hecho = 'salir de una orden vieja'
        elif p == 'p2p' and estado.get('refrescar'):
            del estado['refrescar']
            refrescar_lista()
            estado['tolerancia'] = 0.02    # el precio cambió: más margen para cortar la búsqueda (si Binance no dice)
            hecho = 'refrescar'
        elif p == 'p2p':
            hecho = en_p2p(ns, metodo, monto, estado)
            if hecho == 'listo':
                hecho = buscar_con_binance(candidatos, metodo, monto, estado, ns)
        elif p == 'p2p bajada':
            paso('la lista está bajada: la subo hasta arriba')
            adb('shell', 'input', 'swipe', str(ancho // 2), str(int(alto * .30)), str(ancho // 2),
                str(int(alto * .85)), '250')
            time.sleep(1.2)
            hecho = 'subir la lista'
        elif p == 'filtrar':
            hecho = en_filtrar(ns, monto, metodo, estado)
        elif p == 'monto':               # la hoja del chip Monto: no debería abrirse (se va por el embudo)
            en_monto(ns, monto)
            estado['filtro completo'] = False
            hecho = 'monto (hoja Quiero vender)'
        elif p == 'divisa':
            ves = sorted(con(ns, 'VES'), key=lambda n: n.y)
            if not ves:
                frenar('No encontré VES en Seleccionar divisa', 'divisa', ns)
            tocar('VES', ves[0].x, ves[0].y)
            hecho = 'VES'
        elif p == 'activo':
            tecla('BACK')                   # no hace falta: USDT es el que está; se cierra sin elegir
            hecho = 'cerrar Seleccionar activo'
        elif p == 'inicio':
            p2p = con(ns, 'P2P')
            if p2p:
                tocar('P2P', p2p[0].x, p2p[0].y)
            else:
                paso('no leo el inicio (animado): toco P2P por posición')
                adb('shell', 'input', 'tap', str(int(ancho * BOTON_P2P[0])), str(int(alto * BOTON_P2P[1])))
                time.sleep(2.5)
            hecho = 'P2P'
        elif p == 'cartel':
            n = [n for n in ns if norm(n.t) in CERRAR][0]
            tocar('"%s" del cartel' % n.t, n.x, n.y)
            hecho = 'cartel'
        else:
            if estado.get('esperé') and not EN_ORDEN and not estado.get('reinicié'):
                reiniciar_binance()         # una sola vez: vuelve al inicio, que sí se conoce
                estado.clear()
                estado['reinicié'] = True
                continue
            if estado.get('esperé') or EN_ORDEN:
                frenar('Pantalla que no conozco (no está grabada): grabala con --grabar', 'desconocida', ns)
            estado['esperé'] = True         # una vuelta de gracia: puede que estuviera cargando
            time.sleep(2)
            continue
        paso('[%s] %s' % (p, hecho))
        veces[hecho] += 1
        if veces[hecho] > LIMITE.get(hecho, 3):
            frenar('Hice "%s" %d veces y la pantalla no avanza' % (hecho, veces[hecho] - 1), 'trabado', ns)
    frenar('Demasiadas vueltas sin llegar a la orden', 'trabado')


# ---------- 5. Completar la orden (sin colocarla) ----------

def completar_orden(ns, apodo, metodo, monto, confianza=False):
    """Pantalla "Vender USDT" (grabación 05): deja el monto en VES y revisa que el método sea el tuyo.
    Solo toca "En VES", el campo y, si monto y método están bien, la casilla de términos. La fila del método NO se
    toca (la lista de tus métodos no está grabada): si no es el tuyo, avisa. "Realizar Orden" queda para vos."""
    if not con(ns, apodo):
        paso('ojo: no veo a %s en la orden' % apodo)
    # 21/12: última revisión, con lo que muestra la app abajo de "Info. del anunciante" (no se toca nada más)
    info = [n for n in ns if norm(n.t).startswith('info del anunciante') or norm(n.t).startswith('requisitos del anunciante')]
    texto = ' '.join(n.t for n in ns if info and n.y > info[0].y)
    motivo = '' if confianza else motivo_descarte(texto)   # de confianza: john le sigue confiando (21/12)
    if motivo:
        frenar('%s dice "%s" en su anuncio: no la armé. Volvé atrás (no toques Realizar Orden) y tocá Rearmar'
               % (apodo, motivo), 'titulares', ns)
    campos = [n for n in ns if n.clase == 'EditText']
    if not campos:
        frenar('No encontré dónde escribir el monto', 'orden', ns)
    if not any(n.t == 'VES' and abs(n.y - campos[0].y) < 70 for n in ns):   # el campo está en USDT
        en_ves = con(ns, 'En VES')
        if not en_ves:
            frenar('El monto está en USDT y no encontré "En VES"', 'orden', ns)
        tocar('"En VES"', en_ves[0].x, en_ves[0].y, en_orden_ok=True)
        ns = nodos()
        campos = [n for n in ns if n.clase == 'EditText']
    if numero(campos[0].t) != monto:
        escribir(campos[0], fmt_monto(monto), en_orden_ok=True)
        if teclado_visible():
            tecla('BACK')                   # solo si el teclado está: si no, BACK saldría de la orden
        ns = nodos()
        if que_es(ns) != 'orden':
            frenar('Se cerró la orden al escribir el monto', 'orden', ns)
    campos = [n for n in ns if n.clase == 'EditText']
    desde = max(n.y for n in con(ns, 'Vendes'))
    hasta = min([n.y for n in ns if norm(n.t).startswith('info del anunciante')] or [10 ** 5])
    fila = [n for n in ns if desde + 40 < n.y < hasta and n.t]
    paso('fila de método: %s' % (' | '.join(n.t for n in fila) or '(vacía)'))
    monto_ok = bool(campos) and numero(campos[0].t) == monto
    metodo_ok = any(compacto(metodo['nombre']) in compacto(n.t) or compacto(metodo['id']) in compacto(n.t)
                    for n in fila)
    casilla_ok = tildar_casilla(ns) if monto_ok and metodo_ok else False
    precio = precio_de_la_orden(ns)
    if precio and ELEGIDO is not None:
        ELEGIDO['precio_orden'] = precio
    return monto_ok, metodo_ok, casilla_ok


def precio_de_la_orden(ns):
    """El precio que muestra la orden arriba ("Precio  Bs 1,068.255"): puede no ser el de la búsqueda."""
    for t in con(ns, 'Precio'):
        for n in ns:
            if abs(n.y - t.y) < 30 and n.x > t.x and n.t.startswith('Bs') and numero(n.t):
                return numero(n.t)
    return None


def tildar_casilla(ns):
    """Tilda la casilla de términos ("Haz clic para aceptar…", la única CheckBox de la orden) y comprueba que quedó
    tildada. Solo se llama si monto y método están bien. "Realizar Orden" NUNCA: eso lo tocás vos (john, 15/11 17:14:
    la casilla sí, la orden no)."""
    casillas = [n for n in ns if n.clase == 'CheckBox']
    if len(casillas) != 1:
        paso('ojo: no encontré una sola casilla de términos (%d): la dejo para vos' % len(casillas))
        return False
    if not casillas[0].prendido:
        tocar('la casilla de términos', casillas[0].x, casillas[0].y, en_orden_ok=True)
        casillas = [n for n in nodos() if n.clase == 'CheckBox']
    ok = len(casillas) == 1 and bool(casillas[0].prendido)
    paso('casilla de términos: %s' % ('tildada' if ok else 'NO quedó tildada'))
    return ok


def armar_candidatos(ad, alts, monto, pago, confianza=()):
    """El anuncio de la pre-orden y sus reservas, cada uno revisado contra Binance (desde el teléfono): solo quedan
    los que siguen existiendo, aceptan el monto y el método. Devuelve (candidatos, método, principal): principal es
    el anuncio de la pre-orden tal como lo eligió el Apps Script (apodo y precio; precio None si ya no existe).
    confianza: los adNo de traders con órdenes con vos (de_confianza): esos no se descartan por su descripción."""
    candidatos, metodo, problemas = [], None, []
    principal = {'apodo': 'el anuncio %s' % ad, 'precio': None}
    # 23/12: los tres a la vez (antes uno tras otro: ~1 s cada uno antes de abrir la app)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as hilos:
        pedidos = [hilos.submit(detalle_anuncio, adno) for adno in [ad] + alts]
    for i, adno in enumerate([ad] + alts):
        quien = 'anuncio' if i == 0 else 'reserva %d' % i
        try:
            d = pedidos[i].result()
        except Frenado as e:
            problemas.append('%s: %s' % (quien, e))
            continue
        except (OSError, ValueError) as e:   # sin respuesta de Binance: no se sabe si sirve

            problemas.append('%s: Binance no respondió (%s)' % (quien, e))
            continue
        if i == 0:
            principal = {'apodo': d['apodo'], 'precio': d['precio']}
        if compacto(d['apodo']) in NO_USAR:
            problemas.append('%s (%s): está en NO USAR' % (quien, d['apodo']))
            continue
        motivo = '' if adno in confianza else motivo_descarte(d.get('descripcion', ''))
        if motivo:   # 21/12: "SOLO TITULARES" que el Apps Script no vio (descripción vacía en el VPS)
            problemas.append('%s (%s): su anuncio dice "%s"' % (quien, d['apodo'], motivo))
            continue
        try:
            m = elegir_metodo(d, pago)
        except Frenado as e:
            problemas.append('%s (%s): %s' % (quien, d['apodo'], e))
            continue
        if (d['min'] and monto < d['min']) or (d['max'] and monto > d['max']):
            problemas.append('%s (%s): %s Bs no entra en %s - %s' % (quien, d['apodo'], fmt_monto(monto),
                                                                     fmt_monto(d['min']), fmt_monto(d['max'])))
            continue
        metodo = metodo or m
        candidatos.append({'adNo': adno, 'apodo': d['apodo'], 'precio': d['precio'], 'reserva': i > 0,
                           'confianza': adno in confianza})
        paso('%s %s: %s, precio %s, límites %s-%s, %s' % (quien, adno, d['apodo'], d['precio'], fmt_monto(d['min']),
                                                         fmt_monto(d['max']), m['nombre']))
    for p in problemas:
        paso('no sirve: %s' % p)
    if not candidatos:
        # 23/12: el link ya estaba vencido (pasa con Rearmar o si se tardó en tocar Armar): se elige de la lista de ahora
        nuevos, metodo = frescos(monto, pago)
        if not nuevos:
            raise Frenado('Ni el anuncio ni las reservas sirven (%s) y en la lista de ahora no hay ninguno que sirva'
                          % ' · '.join(problemas))
        paso('el link está vencido: elijo de la lista de ahora (%s)' % nombres(nuevos))
        return nuevos, metodo, principal
    return candidatos, metodo, principal


def resumen(principal, elegido, monto, metodo, faltan, base):
    """El mensaje final y si hay que avisar (⚠️): se usó una reserva con un precio más de AVISO_RESERVA peor que el
    anuncio de la pre-orden, o no se pudo saber su precio."""
    precio = elegido.get('precio_orden') or elegido['precio']   # el de la orden manda (puede haber cambiado)
    texto = '%s%s · %s Bs · %s · precio %s.' % ('⭐ ' if elegido.get('confianza') else '', elegido['apodo'],
                                               fmt_monto(monto), metodo['nombre'], precio)
    alerta = False
    if not elegido['reserva'] and principal['precio']:
        dif = (principal['precio'] - precio) / principal['precio']
        if dif > AVISO_RESERVA:
            alerta = True
            texto += ' ⚠️ El precio bajó %.1f%% desde la pre-orden (%s).' % (dif * 100, principal['precio'])
    if elegido['reserva']:
        if principal['precio']:
            dif = (principal['precio'] - precio) / principal['precio']
            alerta = dif > AVISO_RESERVA
            nota = ' ⚠️ Precio %.1f%% peor que %s (%s).' % (dif * 100, principal['apodo'], principal['precio']) \
                if alerta else ''
        else:
            alerta, nota = True, ' ⚠️ No pude saber el precio del anuncio original para comparar.'
        texto = '%s (no estaba %s): %s%s' % ('🆕 ELEGIDO EN EL MOMENTO' if elegido.get('nuevo') else '🔁 RESERVA',
                                             principal['apodo'], texto, nota)
    if faltan:
        alerta = True
        texto += ' ⚠️ No pude confirmar ' + ' ni '.join(faltan) + '.'
    return texto + (' Revisá, tildá la casilla y tocá Realizar Orden vos.' if 'la casilla' in faltan else
                    ' Casilla tildada: revisá y tocá Realizar Orden vos.') + ' (%s.png)' % base, alerta


CANDADO = os.path.expanduser('~/.binance_orden.lock')


def un_solo_recorrido(ruta=CANDADO):
    """20/12: dos recorridos a la vez se pisan (uno toca mientras el otro lee y ninguno llega). Si ya hay uno
    armando, este no toca nada. Devuelve el archivo abierto (el candado dura lo que dura el proceso)."""
    import fcntl
    f = open(ruta, 'a+')
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        raise Frenado('Ya hay otra orden armándose en Binance: no toqué nada. Si esa se frenó, tocá Rearmar')
    return f


def recorrido(link):
    global EN_ORDEN, ELEGIDO, LINK_EN_CURSO
    LINK_EN_CURSO = link
    EN_ORDEN, ELEGIDO = False, None
    bexo_ntfy.SECUENCIA = secuencia_de(link)   # todos los avisos de este recorrido en UNA notificación
    ad, monto, pago, alts = leer_link(link)
    NO_USAR.clear()
    NO_USAR.update(no_usar(link))
    if not monto:
        raise Frenado('El link no trae el monto: subí el Apps Script nuevo y buscá el anuncio de nuevo')
    candidatos, metodo, principal = armar_candidatos(ad, alts, monto, pago, de_confianza(link))
    if not conectar():
        raise Frenado('No hay ADB. Tocá RECONECTAR en la notificación de ADB y probá de nuevo')
    if bloqueado():
        raise Frenado('El teléfono está bloqueado: desbloquealo y probá de nuevo')
    paquete_binance()
    avisar('Binance: armando la orden…', '%s · %s Bs · %s. No toques la pantalla' %
           (' / '.join(('⭐ ' if c.get('confianza') else '') + c['apodo'] for c in candidatos), fmt_monto(monto),
            metodo['nombre']), 2)
    ns = llegar_a_la_orden(candidatos, metodo, monto)
    monto_ok, metodo_ok, casilla_ok = completar_orden(ns, ELEGIDO['apodo'], metodo, monto, ELEGIDO.get('confianza'))
    base = guardar('listo')
    faltan = [x for x, ok in (('el monto', monto_ok), ('el método', metodo_ok), ('la casilla', casilla_ok)) if not ok]
    texto, alerta = resumen(principal, ELEGIDO, monto, metodo, faltan, base)
    if monto_ok:
        try:                                   # 30/12: el capture del chat al cliente, después de que liberes
            import capture_binance
            if capture_binance.anotar(link, monto, ELEGIDO['apodo']):
                paso('anoté la venta para el capture')
        except Exception as e:  # noqa: BLE001  (nunca frena la orden)
            paso('no anoté la venta para el capture: %s' % e)
    if copiar_datos(link):
        texto += ' 📋 Datos copiados: pegalos en el chat.'
    # alta (4): aparece arriba de la pantalla con una vibración corta (la 5 de ntfy vibra largo y repetido)
    avisar('Binance: %s' % ('⚠️ REVISÁ la orden' if alerta else 'ORDEN LISTA ✅ · tocá Realizar Orden'), texto, 4,
           botones=True)
    vibrar(150)
    return texto


# ---------- Herramientas ----------

def buscar_anuncios(monto, pago, filas=20, pagina=1, espera=15):
    """Los anuncios donde vendés USDT por VES con ese método y monto, en el orden de Binance (como la pre-orden)."""
    return _filtrar(_pagina_api(monto, pago, filas, pagina, espera), monto, pago)


def _pagina_api(monto, pago, filas=20, pagina=1, espera=15):
    cuerpo = {'asset': 'USDT', 'fiat': 'VES', 'tradeType': 'SELL', 'page': pagina, 'rows': filas,
              'payTypes': [pago] if pago else [], 'transAmount': fmt_monto(monto)}
    req = urllib.request.Request(BUSCAR, data=json.dumps(cuerpo).encode(),
                                 headers={'Content-Type': 'application/json', 'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=espera) as r:
        return json.load(r).get('data') or []


def _filtrar(datos, monto, pago):
    ads = [{'adNo': a['adv']['advNo'], 'apodo': a['advertiser']['nickName'], 'precio': float(a['adv']['price']),
            'min': float(a['adv']['minSingleTransAmount']),
            'max': float(a['adv'].get('dynamicMaxSingleTransAmount') or a['adv'].get('maxSingleTransAmount') or 0),
            'pagos': [m.get('identifier') for m in a['adv'].get('tradeMethods', [])]} for a in datos]
    # Solo los que aceptan ese monto y ese método (lo mismo que valida el recorrido antes de abrir la app)
    return [a for a in ads if a['min'] <= monto <= a['max'] and (not pago or pago in a['pagos'])]


def prueba(monto, pago, puesto, arrancar=True):
    """Elige un anuncio de prueba como la pre-orden (Binance, vender USDT por VES, ese método y monto), muestra
    los primeros y, si arrancar, corre el recorrido con el del puesto pedido (1 = el primero de la lista)."""
    ads = buscar_anuncios(monto, pago)
    if not ads:
        raise Frenado('Binance no devolvió anuncios para %s Bs con %s' % (fmt_monto(monto), pago))
    print('Anuncios de Binance: vender USDT · VES · %s · %s Bs' % (pago, fmt_monto(monto)))
    for i, a in enumerate(ads[:10], 1):
        print('%s%2d. %-22s %10s  %s-%s  %s' % ('>' if i == puesto else ' ', i, a['apodo'][:22], a['precio'],
                                                fmt_monto(a['min']), fmt_monto(a['max']), ','.join(a['pagos'])))
    if puesto > len(ads):
        raise Frenado('Hay solo %d anuncios' % len(ads))
    a = ads[puesto - 1]
    # reservas: los 2 siguientes de OTRO trader (sin filtro de frases: esto es solo para probar la app; las de verdad
    # las elige el Apps Script con sus filtros)
    alts = []
    for x in ads[puesto:]:
        if len(alts) < 2 and x['apodo'] != a['apodo'] and x['apodo'] not in [y['apodo'] for y in alts]:
            alts.append(x)
    link = LINK % (a['adNo'], fmt_monto(monto), urllib.parse.quote(pago))
    if alts:
        link += '&alt=' + ','.join(x['adNo'] for x in alts)
    print('\nPRUEBA: usuario %s · %s Bs · %s · precio %s · puesto %d' %
          (a['apodo'], fmt_monto(monto), pago, a['precio'], puesto))
    print('RESERVAS: %s\n%s' % (' · '.join('%s %s' % (x['apodo'], x['precio']) for x in alts) or 'ninguna', link),
          flush=True)
    if not arrancar:
        return link
    for i in range(5, 0, -1):
        print('  arranco en %d… (Ctrl+C para cancelar)' % i, flush=True)
        time.sleep(1)
    return recorrido(link)


def vibrar(ms):
    """Vibración corta sin esperar a que termine (-f: aunque el teléfono esté en silencio)."""
    subprocess.Popen(['termux-vibrate', '-f', '-d', str(ms)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def grabar(segundos=60):
    """Mientras hacés el camino A MANO, guarda cada pantalla nueva de Binance (xml + captura) en
    Descargas/binance_grabacion_HHMMSS/ (carpeta nueva cada vez: no pisa grabaciones anteriores).
    Vibra largo al empezar, cortito con cada pantalla guardada y dos veces al terminar.
    Esperá la vibración cortita (2-3 s) antes del toque siguiente."""
    if not conectar():
        raise Frenado('No hay ADB')
    paquete_binance()
    nombre = 'binance_grabacion_' + time.strftime('%H%M%S')
    carpeta = os.path.join(LOG_DIR, nombre)
    os.makedirs(carpeta, exist_ok=True)
    adb('shell', 'mkdir', '-p', '/sdcard/Download/' + nombre)
    print('Grabando %d s en Descargas/%s. Andá a Binance; después de cada toque esperá la vibración cortita.' %
          (segundos, nombre), flush=True)
    for i in range(5, 0, -1):         # tiempo para pasar a Binance
        print('  empiezo en %d…' % i, flush=True)
        time.sleep(1)
    vibrar(400)
    ultima, n, fin = None, 0, time.time() + segundos
    while time.time() < fin:
        xml = volcar(10, 1)
        ns = leer_nodos(xml)
        f = firma(ns)
        if ns and f != ultima:
            ultima, n = f, n + 1
            with open(os.path.join(carpeta, '%02d.xml' % n), 'w') as fx:
                fx.write(xml)
            adb('shell', 'screencap', '-p', '/sdcard/Download/%s/%02d.png' % (nombre, n))
            vibrar(60)
            resto = int(fin - time.time())
            avisar('Grabando Binance: %d pantallas' % n, 'Quedan %d s. Última: %s' % (max(resto, 0), que_es(ns)),
                   ntfy=False)
            print('  pantalla %d (%s): %s' % (n, que_es(ns), que_veo(ns)[:80]), flush=True)
        time.sleep(0.5)
    vibrar(300)
    time.sleep(0.6)
    vibrar(300)
    avisar('Grabación terminada', '%d pantallas en Descargas/%s' % (n, nombre), ntfy=False)
    print('Listo: %d pantallas en Descargas/%s' % (n, nombre))


if __name__ == '__main__':
    args = sys.argv[1:]
    try:
        if args[:1] == ['--pantalla']:
            if not conectar():
                raise Frenado('No hay ADB')
            paquete_binance()
            time.sleep(8)
            print('Guardé %s.png y .xml en Descargas' % guardar(args[1] if len(args) > 1 else 'pantalla'))
        elif args[:1] in (['--prueba'], ['--buscar']):
            # --prueba [MONTO] [MÉTODO] [PUESTO]   (5000 PagoMovil 1)
            monto = float(args[1]) if len(args) > 1 else 5000.0
            pago = args[2] if len(args) > 2 else 'PagoMovil'
            puesto = int(args[3]) if len(args) > 3 else 1
            r = prueba(monto, pago, puesto, arrancar=args[0] == '--prueba')
            if args[0] == '--prueba':
                print(r)
        elif args[:1] == ['--grabar']:
            grabar(int(args[1]) if len(args) > 1 and args[1].isdigit() else 60)
        elif len(args) == 1 and not args[0].startswith('--'):
            candado = un_solo_recorrido()  # noqa: F841
            r = recorrido(args[0])
            print(r)
        else:
            print(__doc__)
            sys.exit(2)
    except Frenado as e:
        print('FRENADO: %s' % e, flush=True)
        avisar('Binance: me frené ⚠️', str(e), 4, botones=True)
        sys.exit(1)
