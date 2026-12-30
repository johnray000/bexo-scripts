#!/usr/bin/env python3
"""Alarma en el teléfono por las órdenes de TUS anuncios de Binance P2P (compra y venta).

La app de Binance no avisa bien y, si no atendés a tiempo, las órdenes se cancelan y te cierran el anuncio
(16/11: 9 ventas canceladas por compradores entre 12:23 y 14:46 → anuncios de venta cerrados por 1 día).
Cada 2 min mira tus órdenes de Binance y de Bybit (keys de solo lectura de ~/.subir-ordenes.env; Bybit solo si está
BYBIT_KEY) y avisa con notificación + pitidos (sin voz desde el 19/12). Las dos se leen igual: la lista EN VIVO de
órdenes sin terminar (Bybit: order/pending; Binance: agent/orderMatch/listOrders). El historial de Binance queda de
respaldo y para saber si la orden es de tu anuncio; si la lista en vivo falla, la alarma sigue con el historial solo.
  - COMPRA abierta en tu anuncio, esperando que pagues: pitidos agudos al máximo, repite cada 5 min.
    "YA ME ENTERÉ" la calla 30 min; si después sigue sin pagar, vuelve con más pitidos.
  - VENTA nueva en tu anuncio: un ding-ding ("caja registradora") al 75% del volumen. Si en 10 min no tocaste
    "YA ME ENTERÉ", suena UNA vez más al máximo y nada más.
  - VENTA PAGADA (el comprador marcó "Pagado"): una escalera de notas al 75% y "TE PAGARON 1500 por Prex" en la
    notificación. Si en 10 min no tocaste "YA ME ENTERÉ", una vez más al máximo. Liberada o cancelada: no suena.
  - ANUNCIO DE OTRO (la orden la tomaste vos): solo suena cuando te pagaron y tenés que liberar. La notificación
    dice "Tu anuncio" o "Anuncio de otro".

  python alerta_compras.py            # queda corriendo (lo arranca telefono/alerta.sh)
  python alerta_compras.py --probar   # una sola vuelta, muestra lo que ve y suena una alarma de prueba
  python alerta_compras.py --sonar compra   # suena la alarma de compra (o venta) al máximo: para encontrar el teléfono
"""
import argparse
import hashlib
import hmac
import json
import math
import os
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import wave

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from subir_ordenes import firmar_y_pedir, hora_binance_ms, leer_env  # noqa: E402
import bybit_contraparte  # noqa: E402
import bybit_ordenes  # noqa: E402

CADA_S = 2 * 60                           # cada cuánto pregunta a Binance y a Bybit
HORA_MS = 3600 * 1000
VENTANA_VENTAS_H = 6                      # ventana de ventas que se piden a Binance
HOME = os.path.expanduser('~')
PITIDOS = {False: 3, True: 10}            # alarma normal / alarma después de "YA ME ENTERÉ"
CANCELADAS = ('CANCELLED', 'CANCELLED_BY_SYSTEM')
VOLUMEN_SUAVE = 0.75                      # ventas: primero al 75% del volumen multimedia...
SUBIR_VOLUMEN_S = 10 * 60                 # ...y si en 10 min no tocaste YA ME ENTERÉ, una vez más al máximo

# Lista en vivo de órdenes de Binance (la "Agent SAPI" que publicó Binance en 2026; anda con key de solo lectura).
# Doc: github.com/binance/binance-skills-hub, skills/binance/p2p/references/agent-sapi-api.md
LISTA_VIVO = 'https://api.binance.com/sapi/v1/c2c/agent/orderMatch/listOrders'
ESTADOS_VIVO = {0: 'PENDING', 1: 'TRADING', 2: 'BUYER_PAYED', 3: 'DISTRIBUTING', 4: 'COMPLETED', 5: 'IN_APPEAL',
                6: 'CANCELLED', 7: 'CANCELLED_BY_SYSTEM'}

# (tipo, estado de Binance) → qué aviso. repetir/silencio en segundos; veces: máximo de alarmas por orden.
AVISOS = {
    ('BUY', 'PENDING'): 'compra', ('BUY', 'TRADING'): 'compra',
    ('SELL', 'PENDING'): 'venta', ('SELL', 'TRADING'): 'venta',
    ('SELL', 'BUYER_PAYED'): 'liberar',
}
TEXTOS = {
    'compra': dict(repetir=5 * 60, silencio=30 * 60,
                   titulo='🚨 COMPRA ABIERTA: pagá %s', insiste='🚨🚨 SIGUE SIN PAGAR: %s'),
    'venta': dict(repetir=SUBIR_VOLUMEN_S, veces=2, sonido=1, silencio=7 * 24 * 3600,
                  titulo='💰 VENTA NUEVA: %s · abrí el chat', insiste=''),
    # El comprador marcó "Pagado": revisá la cuenta y liberá. Otro sonido (escalera) para no confundirla con una venta.
    'liberar': dict(repetir=SUBIR_VOLUMEN_S, veces=2, sonido=2, silencio=7 * 24 * 3600,
                    titulo='✅ TE PAGARON %s · revisá y liberá', insiste=''),
}


def ordenes_binance(cfg, tipo, horas, filas=50):
    """Todas tus órdenes de Binance (de tus anuncios y las que tomaste) de las últimas `horas`, BUY o SELL."""
    ahora = hora_binance_ms()
    r = firmar_y_pedir(cfg, {'tradeType': tipo, 'startTimestamp': ahora - horas * HORA_MS,
                             'endTimestamp': ahora, 'page': 1, 'rows': filas})
    return [dict(o, tradeType=tipo) for o in (r.get('data') or [])]


def mis_ordenes(cfg, tipo, horas):
    """Órdenes de tus propios anuncios (MAKER) de las últimas `horas`, de compra (BUY) o venta (SELL)."""
    return [o for o in ordenes_binance(cfg, tipo, horas) if o.get('advertisementRole') != 'TAKER']


# De quién es cada anuncio de Binance (advNo → MAKER si es tuyo, TAKER si es de otro). La lista en vivo no dice el
# rol: si la orden todavía no está en el historial, se mira de quién es el anuncio. Se aprende del historial y queda
# guardado; la primera vez se siembra con los últimos 30 días.
ARCHIVO_ANUNCIOS = os.path.join(HOME, '.alerta_anuncios.json')
_anuncios = None


def anuncios_conocidos():
    global _anuncios
    if _anuncios is None:
        try:
            with open(ARCHIVO_ANUNCIOS) as f:
                _anuncios = json.load(f)
        except (OSError, ValueError):
            _anuncios = {}
    return _anuncios


def aprender_anuncios(ordenes):
    conocidos, nuevos = anuncios_conocidos(), False
    for o in ordenes:
        adv, rol = o.get('advNo'), o.get('advertisementRole')
        if adv and rol in ('MAKER', 'TAKER') and conocidos.get(str(adv)) != rol:
            conocidos[str(adv)] = rol
            nuevos = True
    if nuevos:
        try:
            with open(ARCHIVO_ANUNCIOS, 'w') as f:
                json.dump(conocidos, f)
        except OSError:
            pass


def sembrar_anuncios(cfg):
    """Una sola vez (si no hay archivo): aprende de quién es cada anuncio con las órdenes de los últimos 30 días."""
    if os.path.exists(ARCHIVO_ANUNCIOS):
        return
    for tipo in ('BUY', 'SELL'):
        try:
            aprender_anuncios(ordenes_binance(cfg, tipo, 30 * 24 - 1, filas=100))
        except (Exception, SystemExit) as e:
            print(time.strftime('%Y-%m-%d %H:%M'), 'no pude sembrar los anuncios (%s): %s' % (tipo, e), flush=True)


def debe_sonar(o, clase):
    """En tu anuncio suena todo. Si tomaste el anuncio de otro, solo cuando te pagaron y tenés que liberar."""
    return o.get('advertisementRole') != 'TAKER' or clase == 'liberar'


def pedir_vivo(cfg, cuerpo, _reintento=True):
    """POST firmado a la lista en vivo: timestamp y firma van en la URL, los filtros en el cuerpo (JSON)."""
    query = urllib.parse.urlencode({'recvWindow': 10000, 'timestamp': hora_binance_ms()})
    firma = hmac.new(cfg['BINANCE_SECRET'].encode(), query.encode(), hashlib.sha256).hexdigest()
    req = urllib.request.Request(LISTA_VIVO + '?' + query + '&signature=' + firma, method='POST',
                                 data=json.dumps(cuerpo).encode(),
                                 headers={'X-MBX-APIKEY': cfg['BINANCE_KEY'], 'Content-Type': 'application/json',
                                          'User-Agent': 'binance-wallet/1.0.0 (Skill)'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            res = json.load(r)
    except urllib.error.HTTPError as e:
        texto = e.read()[:300].decode('utf-8', 'replace')
        if '-1021' in texto and _reintento:     # hora corrida: medir de nuevo y probar una vez más
            hora_binance_ms(forzar=True)
            return pedir_vivo(cfg, cuerpo, _reintento=False)
        raise SystemExit('Binance en vivo %s: %s' % (e.code, texto))
    if str(res.get('code')) not in ('000000', '0') and res.get('success') is not True:
        raise SystemExit('Binance en vivo %s: %s' % (res.get('code'), res.get('message') or res.get('msg')))
    datos = res.get('data')
    if isinstance(datos, dict):                 # por si viene paginado adentro de data
        datos = datos.get('list') or datos.get('data') or datos.get('rows') or []
    return datos or []


def _estado_vivo(v):
    try:
        return ESTADOS_VIVO.get(int(v), 'OTRO')
    except (TypeError, ValueError):
        return str(v or 'OTRO').upper()          # por si algún día lo manda con nombre


def _ms(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def binance_vivo(cfg):
    """Órdenes de Binance de las últimas horas leídas en vivo, con la misma forma que las del historial. Es lo mismo
    que hace Bybit con order/pending: el estado (sin pagar / pagada) sale al instante. El rol (si es de tu anuncio)
    no viene acá: lo completa vuelta() con el historial; sin dato queda MAKER (mejor que suene de más)."""
    desde = hora_binance_ms() - VENTANA_VENTAS_H * HORA_MS
    lista = []
    for pagina in range(1, 6):                  # 20 por página (el máximo): hasta 100 órdenes en 6 h
        items = pedir_vivo(cfg, {'startDate': desde, 'page': pagina, 'rows': 20})
        lista += items
        if len(items) < 20:
            break
    salida = []
    for o in lista:
        lado = str(o.get('tradeType'))
        salida.append({'orderNumber': str(o.get('orderNumber')),
                       'tradeType': 'BUY' if lado in ('0', 'BUY') else 'SELL',
                       'orderStatus': _estado_vivo(o.get('orderStatus')), 'estadoCrudo': o.get('orderStatus'),
                       'advertisementRole': 'MAKER', 'totalPrice': o.get('totalPrice'), 'fiat': o.get('fiat') or '',
                       'amount': o.get('amount'), 'asset': o.get('asset') or '', 'createTime': _ms(o.get('createTime')),
                       'advNo': o.get('advNo'),
                       'comprador': o.get('buyerNickname') or ''})   # capture_binance.py
    return salida


def unir_binance(vivo, historial):
    """Junta las dos fuentes de Binance. Manda el estado en vivo; del historial salen el rol (MAKER/TAKER) y el banco.
    Una orden activa que solo está en el historial también entra: si la lista en vivo no la trajo, mejor sonar."""
    por_n = {str(o.get('orderNumber')): o for o in historial}
    unidas = []
    for o in vivo:
        h = por_n.pop(o['orderNumber'], None)
        if h:
            o['advertisementRole'] = h.get('advertisementRole') or 'MAKER'
            o['payMethodName'] = h.get('payMethodName') or ''
            o['fiat'] = o['fiat'] or h.get('fiat') or ''
        elif o.get('advNo'):                    # todavía no está en el historial: ¿de quién es el anuncio?
            o['advertisementRole'] = anuncios_conocidos().get(str(o['advNo']), 'MAKER')
        unidas.append(o)
    return unidas + list(por_n.values())


def archivo_pitido(n):
    """WAV con n pitidos de 4000 Hz: bien agudo y todavía fuerte en el parlante de un teléfono."""
    ruta = os.path.join(HOME, '.alerta_pitido_%d.wav' % n)
    if not os.path.exists(ruta):
        tasa, tono, pausa = 44100, 0.25, 0.12
        muestras = []
        for _ in range(n):
            muestras += [int(32000 * math.sin(2 * math.pi * 4000 * i / tasa)) for i in range(int(tasa * tono))]
            muestras += [0] * int(tasa * pausa)
        with wave.open(ruta, 'wb') as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(tasa)
            w.writeframes(struct.pack('<%dh' % len(muestras), *muestras))
    return ruta, n * 0.37


# Sonidos para elegir el de las ventas (python alerta_compras.py --sonidos los toca uno por uno).
# Cada nota: (Hz al empezar, Hz al terminar, segundos, silencio después, campana). campana=True: golpe y se apaga.
DO, MI, SOL, DO2, MI2 = 1047, 1319, 1568, 2093, 2637
SONIDOS = {
    1: ('caja registradora: ding-ding agudo, como plata que entra',
        [(MI2, MI2, 0.35, 0.05, True), (DO2 * 2, DO2 * 2, 0.6, 0.3, True)]),   # elegida para las ventas (17/11)
    2: ('escalera: cuatro notas que suben rápido, dos veces',
        [(DO, DO, 0.11, 0.02, False), (MI, MI, 0.11, 0.02, False), (SOL, SOL, 0.11, 0.02, False),
         (DO2, DO2, 0.3, 0.35, False)] * 2),
    3: ('sirena corta: tres barridos de grave a agudo',
        [(700, 1800, 0.45, 0.12, False)] * 3),
}


def archivo_sonido(n):
    """WAV de la opción n de SONIDOS (se arma una vez y queda en ~)."""
    ruta = os.path.join(HOME, '.alerta_sonido_%d_v2.wav' % n)
    notas = SONIDOS[n][1]
    if not os.path.exists(ruta):
        tasa = 44100
        muestras = []
        for f0, f1, dura, pausa, campana in notas:
            total, fase = int(tasa * dura), 0.0
            for i in range(total):
                fase += 2 * math.pi * (f0 + (f1 - f0) * i / total) / tasa
                ataque = min(1.0, i / (tasa * 0.005))
                cola = math.exp(-5 * i / total) if campana else min(1.0, (total - i) / (tasa * 0.01))
                muestras.append(int(30000 * ataque * cola * math.sin(fase)))
            muestras += [0] * int(tasa * pausa)
        with wave.open(ruta, 'wb') as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(tasa)
            w.writeframes(struct.pack('<%dh' % len(muestras), *muestras))
    return ruta, sum(n_[2] + n_[3] for n_ in notas)


def tocar(ruta, dura, volumen=1.0):
    """Pone el volumen multimedia en `volumen` (fracción del máximo) mientras suena y después lo deja como estaba."""
    antes = None
    try:
        vols = json.loads(subprocess.run(['termux-volume'], capture_output=True, text=True).stdout or '[]')
        musica = next(v for v in vols if v.get('stream') == 'music')
        antes = musica['volume']
        subprocess.run(['termux-volume', 'music', str(max(1, round(musica['max_volume'] * volumen)))], check=False)
    except Exception:
        pass
    subprocess.run(['termux-media-player', 'play', ruta], check=False, capture_output=True)
    time.sleep(dura + 0.5)
    if antes is not None:
        subprocess.run(['termux-volume', 'music', str(antes)], check=False)


def pitar(n):
    tocar(*archivo_pitido(n))


def sonar_para_encontrar(clase='compra', veces=5):
    """Para encontrar el teléfono (comando "sonar" de ntfy, botón de la Brújula): la alarma de compra (pitidos
    agudos) o la de venta (caja registradora), al máximo, varias veces seguidas. No toca órdenes ni notificaciones."""
    for _ in range(veces):
        if clase == 'venta':
            tocar(*archivo_sonido(TEXTOS['venta']['sonido']), volumen=1.0)
        else:
            pitar(PITIDOS[True])
        time.sleep(0.8)


def probar_sonidos():
    """Toca las opciones de venta al 75% del volumen, cada una dos veces (el número sale en pantalla)."""
    for n, (desc, _) in sorted(SONIDOS.items()):
        print('Opción %d: %s' % (n, desc), flush=True)
        time.sleep(0.5)
        for _ in range(2):
            tocar(*archivo_sonido(n), volumen=VOLUMEN_SUAVE)
            time.sleep(0.8)
        time.sleep(1.5)
    print('Para escuchar una sola de nuevo: python ~/bexo-scripts/alerta_compras.py --sonidos 2')


def marca_ya(n, clase):
    """Archivo que toca el botón YA ME ENTERÉ. Va por orden Y estado: callar 'venta nueva' no calla 'te pagaron'."""
    return os.path.join(HOME, '.alerta_ya_%s_%s' % (n[-9:], clase))


def montos(o):
    try:
        monto = '{:,}'.format(int(float(o.get('totalPrice')))).replace(',', '.')
    except (TypeError, ValueError):
        monto = str(o.get('totalPrice'))
    return '%s %s' % (monto, o.get('fiat') or '')


def notificar(id_, titulo, contenido, pitidos, boton=None, sonido=None, volumen=1.0):
    cmd = ['termux-notification', '--id', id_, '--title', titulo, '--content', contenido,
           '--icon', 'warning', '--led-color', 'ff0000',
           '--priority', 'max', '--vibrate', '1000,500,1000,500,1000']
    if boton:
        cmd += ['--button1', 'YA ME ENTERÉ', '--button1-action', 'touch %s; termux-notification-remove %s' % (boton, id_)]
    subprocess.run(cmd, check=False)
    if sonido:
        tocar(*archivo_sonido(sonido), volumen=volumen)
    else:
        pitar(pitidos)


# Cómo se muestra cada método de pago (se busca el pedazo, sin mayúsculas ni acentos, en lo que manda Binance).
BANCOS = (('prex', 'Prex'), ('itau', 'Itaú'), ('midinero', 'Mi Dinero'), ('redpagos', 'Mi Dinero'),
          ('mercado', 'Mercado Pago'), ('oca', 'OCA'))
CAMPOS_METODO = ('payMethodName', 'tradeMethodName', 'payMethod', 'payType')


def banco(o):
    """Método de pago de la orden escrito lindo ('Prex', 'Itaú'…), o '' si Binance no lo manda."""
    crudo = next((str(o[k]) for k in CAMPOS_METODO if o.get(k)), '')
    plano = crudo.lower().replace('ú', 'u').replace(' ', '').replace('_', '')
    return next((lindo for clave, lindo in BANCOS if clave in plano), crudo)


def sonar(o, clase, insiste=False, fuerte=True):
    """fuerte=False: las ventas suenan al 75% del volumen; si en 10 min no tocaste YA ME ENTERÉ, una vez más al máximo."""
    n = str(o.get('orderNumber'))
    t = TEXTOS[clase]
    monto = montos(o)
    if t.get('sonido') and banco(o):
        monto = '%s por %s' % (monto, banco(o))
    if o.get('exchange'):
        monto = '%s en %s' % (monto, o['exchange'])
    cant = '%s %s' % (o.get('amount'), o.get('asset'))
    minutos = max(0, int((time.time() * 1000 - _ms(o.get('createTime'))) / 60000)) if _ms(o.get('createTime')) else 0
    notificar(n[-9:], t['insiste' if insiste else 'titulo'] % monto,
              '%s%s · abierta hace %d min · orden …%s' % (
                  'Anuncio de otro · ' if o.get('advertisementRole') == 'TAKER' else 'Tu anuncio · ', cant, minutos, n[-6:]),
              PITIDOS[insiste], boton=marca_ya(n, clase),
              sonido=t.get('sonido'), volumen=1.0 if fuerte else VOLUMEN_SUAVE)
    print(time.strftime('%Y-%m-%d %H:%M:%S'), 'alarma', clase, 'insiste' if insiste else '', monto, '…' + n[-6:],
          flush=True)


class Estado:
    def __init__(self):
        self.avisadas = {}          # orden → (clase, cuándo sonó la última vez)
        self.fichas = set()         # órdenes de Bybit cuya ficha de contraparte ya salió (o falló 3 veces)
        self.fallos_ficha = {}
        self.fuente_binance = None  # 'vivo' o 'historial': se anota en el log solo cuando cambia


def revisar_activas(activas, est, ahora, limpiar=True):
    for o, clase in activas:
        n = str(o.get('orderNumber'))
        marca = marca_ya(n, clase)
        ya = os.path.getmtime(marca) if os.path.exists(marca) else 0
        t = TEXTOS[clase]
        if ya and ahora - ya < t['silencio']:
            continue
        clase_antes, ultimo, primera, veces = est.avisadas.get(n, (None, 0, ahora, 0))
        if clase_antes != clase:
            ultimo, primera, veces = 0, ahora, 0
        if veces >= t.get('veces', 10 ** 9):
            continue
        # Al terminar el silencio suena enseguida; después, cada `repetir` hasta otro "YA ME ENTERÉ".
        if ahora - ultimo >= t['repetir'] or (ya and ultimo < ya + t['silencio']):
            sonar(o, clase, insiste=bool(ya), fuerte=not t.get('sonido') or ahora - primera >= SUBIR_VOLUMEN_S)
            est.avisadas[n] = (clase, ahora, primera, veces + 1)
    if not limpiar:                         # Binance falló en una mitad: no borrar lo que no se pudo ver
        return
    vivas = {str(o.get('orderNumber')): clase for o, clase in activas}
    for n in list(est.avisadas):
        if n not in vivas:
            del est.avisadas[n]
            subprocess.run(['termux-notification-remove', n[-9:]], check=False)
    for archivo in os.listdir(HOME):        # borra las marcas de órdenes que ya no esperan nada
        if archivo.startswith('.alerta_ya_'):
            partes = archivo[len('.alerta_ya_'):].split('_', 1)
            if not any(n[-9:] == partes[0] and vivas[n] == (partes[1] if len(partes) > 1 else '') for n in vivas):
                try:
                    os.remove(os.path.join(HOME, archivo))
                except OSError:
                    pass


def fichas_bybit(cfg, est, pend):
    """Una notificación por orden nueva de Bybit con los negativos y la antigüedad de la contraparte
    (bybit_contraparte.py). Si Bybit no da el dato, lo intenta en las 2 vueltas siguientes y después lo deja."""
    for o in pend:
        n = o['orderNumber']
        if n in est.fichas:
            continue
        detalle = bybit_ordenes.detalle(n)
        if detalle:
            detalle = dict(detalle, id=detalle.get('id') or n)
        try:
            if not detalle or not bybit_contraparte.ya_mostrada(detalle):
                if not detalle:
                    raise ValueError('sin detalle de la orden')
                bybit_contraparte.avisar(cfg, detalle)
            est.fichas.add(n)
        except (Exception, SystemExit) as e:
            est.fallos_ficha[n] = est.fallos_ficha.get(n, 0) + 1
            print(time.strftime('%Y-%m-%d %H:%M'), 'ficha Bybit …%s no salió: %s' % (n[-6:], e), flush=True)
            if est.fallos_ficha[n] >= 3:
                est.fichas.add(n)
    vivas = {o['orderNumber'] for o in pend}
    est.fichas &= vivas
    est.fallos_ficha = {n: v for n, v in est.fallos_ficha.items() if n in vivas}


def vuelta(cfg, est):
    """Una revisión de Binance (en vivo + historial) y Bybit. Si una parte falla, las otras igual se revisan."""
    activas, error = [], None
    historial, ventas, error_hist = [], None, None
    sembrar_anuncios(cfg)
    for tipo, horas in (('BUY', 2), ('SELL', VENTANA_VENTAS_H)):
        try:
            lista = ordenes_binance(cfg, tipo, horas)
        except (Exception, SystemExit) as e:
            error_hist = e
            continue
        if tipo == 'SELL':
            ventas = [o for o in lista if o.get('advertisementRole') != 'TAKER']
        historial += lista
    aprender_anuncios(historial)
    try:
        binance = unir_binance(binance_vivo(cfg), historial)
        fuente, error_vivo = 'vivo', None    # en vivo trae todas: aunque falle el historial, se puede limpiar
    except (Exception, SystemExit) as e:
        binance, fuente, error_vivo = historial, 'historial', e
        error = error_hist                    # solo historial: si falló una mitad, no limpiar
    if fuente != est.fuente_binance:
        print(time.strftime('%Y-%m-%d %H:%M'), 'Binance: leyendo',
              'la lista en vivo' if fuente == 'vivo' else 'solo el historial (en vivo falló: %s)' % error_vivo,
              flush=True)
        est.fuente_binance = fuente
    activas += [(o, AVISOS[(o['tradeType'], o.get('orderStatus'))]) for o in binance
                if (o['tradeType'], o.get('orderStatus')) in AVISOS
                and debe_sonar(o, AVISOS[(o['tradeType'], o.get('orderStatus'))])]
    if cfg.get('BYBIT_KEY'):                 # Bybit: solo si está la key en el .env
        try:
            pend = bybit_ordenes.pendientes(cfg)
            activas += [(o, AVISOS[(o['tradeType'], o['orderStatus'])]) for o in pend
                        if (o['tradeType'], o['orderStatus']) in AVISOS
                        and debe_sonar(o, AVISOS[(o['tradeType'], o['orderStatus'])])]
            fichas_bybit(cfg, est, pend)
        except (Exception, SystemExit) as e:
            error = error or e
    revisar_activas(activas, est, time.time(), limpiar=error is None)
    if error:
        raise error
    return activas, ventas or []


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--probar', action='store_true')
    ap.add_argument('--sonidos', nargs='?', type=int, const=0, help='prueba los sonidos de venta (o solo el número dado)')
    ap.add_argument('--sonar', nargs='?', const='compra', choices=('compra', 'venta'),
                    help='suena la alarma al máximo para encontrar el teléfono')
    args = ap.parse_args()
    if args.sonar:
        sonar_para_encontrar(args.sonar)
        sys.exit(0)
    if args.sonidos is not None:
        if args.sonidos:
            tocar(*archivo_sonido(args.sonidos), volumen=VOLUMEN_SUAVE)
        else:
            probar_sonidos()
        sys.exit(0)
    cfg = leer_env()
    if args.probar:
        est = Estado()
        activas, ventas = vuelta(cfg, est)
        try:
            vivo = binance_vivo(cfg)
            print('Binance en vivo: %d órdenes en las últimas %d h (%s)' % (len(vivo), VENTANA_VENTAS_H, ', '.join(
                '%s %s(%s)' % (o['tradeType'], o['orderStatus'], o['estadoCrudo']) for o in vivo[:8]) or '-'))
        except (Exception, SystemExit) as e:
            print('Binance en vivo: NO ANDA, sigo con el historial solo:', e)
        if cfg.get('BYBIT_KEY'):
            try:
                pend = bybit_ordenes.pendientes(cfg)
                print('Bybit: %d órdenes sin terminar (%s)' % (len(pend), ', '.join(
                    '%s %s %s' % (o['tradeType'], o['orderStatus'], o['advertisementRole']) for o in pend) or '-'))
            except (Exception, SystemExit) as e:
                print('Bybit: no pude leer las pendientes:', e)
        else:
            print('Bybit: falta BYBIT_KEY en el .env, no la miro')
        for clase in ('compra', 'venta', 'liberar'):
            print('%-8s' % clase, sum(1 for _, c in activas if c == clase))
        print('Ventas de tus anuncios en las últimas %d h: %d (canceladas: %d)' % (
            VENTANA_VENTAS_H, len(ventas), sum(1 for o in ventas if o.get('orderStatus') in CANCELADAS)))
        # Qué campos manda Binance en tus ventas (para confirmar de dónde sale el banco). No muestra apodos.
        ultimas = mis_ordenes(cfg, 'SELL', 72)
        if ultimas:
            o = ultimas[0]
            print('Campos de tu última venta:', ', '.join(sorted(o)))
            print('Banco que se diría:', repr(banco(o)),
                  {k: o.get(k) for k in o if any(x in k.lower() for x in ('pay', 'method', 'bank'))})
        else:
            print('No hay ventas en las últimas 72 h para ver los campos')
        sonar({'orderNumber': '000000000', 'totalPrice': '1500', 'fiat': 'UYU', 'amount': '34.48',
               'asset': 'USDT', 'createTime': hora_binance_ms(), 'payMethodName': 'Prex'}, 'venta')
        time.sleep(2)
        sonar({'orderNumber': '000000001', 'totalPrice': '1500', 'fiat': 'UYU', 'amount': '34.48',
               'asset': 'USDT', 'createTime': hora_binance_ms(), 'payMethodName': 'Prex'}, 'liberar')
        sys.exit(0)
    est = Estado()
    print(time.strftime('%Y-%m-%d %H:%M'), 'alerta de compras y ventas arrancada', flush=True)
    while True:
        try:
            vuelta(cfg, est)
        except (Exception, SystemExit) as e:   # sin internet o Binance caído: sigue intentando
            print(time.strftime('%Y-%m-%d %H:%M'), 'error:', e, flush=True)
        time.sleep(CADA_S)
