#!/usr/bin/env python3
"""Brújula P2P (tablero P2P): servidor chiquito para el VPS (solo librería estándar, ~15 MB de RAM).

- Cada 10 min le pide los números al Apps Script (DASH_URL, que ya trae ?dash=1&k=TOKEN) y los guarda en data.json.
- Sirve index.html y data.json con usuario y clave (Basic Auth).
- Hitos de Bitget: vienen del Apps Script (hoja Bitget_Hitos, la llena bitget_hitos.py desde el teléfono con la API de Bitget).
- Configuración en /etc/dashboard-p2p.env (no está en el repo):
    DASH_URL=https://script.google.com/macros/s/.../exec?dash=1&k=...
    DASH_USUARIO=john
    DASH_CLAVE=...
    DASH_PUERTO=8090
    DASH_NTFY_TEMA=bexo-...   (opcional: con esto "Actualizar ahora" le pide al teléfono que suba las órdenes)
    DASH_OKX_APODO=...        (opcional: tu apodo de OKX, para buscar tus anuncios en el listado público)
Prueba de OKX:  sudo python3 /opt/dashboard-p2p/dashboard_p2p.py --okx
Lo instala vps/dashboard_instalar.sh como servicio systemd "dashboard-p2p".
"""
import base64
import hmac
import json
import os
import sqlite3
import threading
import time
import urllib.parse
import urllib.error
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import zelle_confianza   # apartado "Zelle de confianza" (mismo directorio)

CARPETA = os.path.dirname(os.path.abspath(__file__))
DATOS = os.path.join(CARPETA, 'data.json')
URL = os.environ.get('DASH_URL', '')
USUARIO = os.environ.get('DASH_USUARIO', 'john')
CLAVE = os.environ.get('DASH_CLAVE', '')
PUERTO = int(os.environ.get('DASH_PUERTO', '8090'))
CADA = int(os.environ.get('DASH_CADA_SEG', '600'))
ULTIMO_PEDIDO = 0
NTFY_TEMA = os.environ.get('DASH_NTFY_TEMA', '')   # el de ~/.bexo-ntfy del teléfono (opcional)
TELEFONO = {'pedido': 0}
OKX_APODO = os.environ.get('DASH_OKX_APODO', '').strip()
# El radar (otro servicio en este mismo VPS) ya lee los listados de OKX y guarda TUS anuncios en mis_hist.
# Si está andando, la Brújula lo usa en vez de pedirle a OKX de nuevo (OKX corta con 429 si le piden de más).
RADAR_DB = os.environ.get('DASH_RADAR_DB', '/opt/radar-p2p/radar.db')
ESPERADO = 'Basic ' + base64.b64encode(f'{USUARIO}:{CLAVE}'.encode()).decode()


def log(msg):
    print(time.strftime('%d/%m %H:%M:%S'), msg, flush=True)


BINANCE = 'https://p2p.binance.com/bapi/c2c/v2/friendly/c2c/adv/search'
PAGINAS_MAX = 15   # 300 anuncios; UYU suele tener menos de 150


def pagina_binance(asset, tipo_taker, pagina):
    cuerpo = {'asset': asset, 'fiat': 'UYU', 'tradeType': tipo_taker, 'page': pagina, 'rows': 20, 'payTypes': []}
    req = urllib.request.Request(BINANCE, data=json.dumps(cuerpo).encode(),
                                 headers={'Content-Type': 'application/json', 'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r).get('data') or []


YO = os.path.join(CARPETA, 'yo_binance.json')   # tu usuario de Binance (userNo y apodo), lo aprende solo


def leer_yo():
    try:
        with open(YO, encoding='utf-8') as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return {}


def anuncios_binance_vivos():
    """Busca TUS anuncios de Binance en el listado público UYU, por tipo y cripto (Compra/Venta × USDT/USDC).

    Binance a veces cierra un anuncio (sin límite) y crea otro con otro número, así que no se sigue el n°:
    se reconoce tu usuario (userNo). Lo aprende la primera vez que encuentra uno de los n° de anuncio que mandó
    la planilla y lo guarda en yo_binance.json. Devuelve {"Venta|USDT": {...}, ...}:
      visible: True  -> precio, puesto, total, completo, mejor (el mejor de otro), metodos, cuantos (tus anuncios ahí)
      visible: False -> revisados (cuántos anuncios miré) y solo si recorrí el listado entero.
    Si no sé tu usuario o Binance falla, ese grupo no va (el tablero dice "precio de últ. orden")."""
    global ESTADO_BINANCE
    try:
        with open(DATOS, encoding='utf-8') as f:
            mios = json.load(f).get('misAnunciosBinance') or {}
    except Exception:  # noqa: BLE001
        mios = {}
    yo = leer_yo()
    ESTADO_BINANCE = {'grupos': 0, 'encontrados': 0, 'usuario': yo.get('apodo', ''), 'error': ''}
    if not yo and not mios:
        ESTADO_BINANCE['error'] = 'todavía no sé cuál es tu usuario de Binance (la planilla no mandó tus anuncios)'
        return {}
    vivos = {}
    for asset in ('USDT', 'USDC'):
        for tipo, taker in (('Venta', 'BUY'), ('Compra', 'SELL')):   # tu VENTA la ve quien quiere COMPRAR
            puesto, mejor, completo, mias = 0, None, False, []
            try:
                for pagina in range(1, PAGINAS_MAX + 1):
                    lista = pagina_binance(asset, taker, pagina)
                    for a in lista:
                        puesto += 1
                        adv, quien = a.get('adv') or {}, a.get('advertiser') or {}
                        n, uid = str(adv.get('advNo')), str(quien.get('userNo') or quien.get('nickName') or '')
                        if not yo.get('userNo') and n in mios and uid:   # aprende quién sos
                            yo = {'userNo': uid, 'apodo': quien.get('nickName') or ''}
                            with open(YO, 'w', encoding='utf-8') as f:
                                json.dump(yo, f)
                            log(f"Aprendí tu usuario de Binance: {yo['apodo']}")
                        if (uid and uid == yo.get('userNo')) or n in mios:
                            mias.append({'precio': float(adv['price']), 'puesto': puesto, 'ad': n,
                                         'metodos': [m.get('tradeMethodName') or m.get('identifier') or ''
                                                     for m in adv.get('tradeMethods') or []]})
                        elif mejor is None:
                            mejor = float(adv['price'])
                    if len(lista) < 20:
                        completo = True
                        break
            except Exception as e:  # noqa: BLE001
                log(f'Binance {asset} {taker}: {e}')
                ESTADO_BINANCE['error'] = f'Binance no respondió: {e}'[:160]
                continue
            clave = f'{tipo}|{asset}'
            ESTADO_BINANCE['grupos'] += 1
            if mias:
                m = mias[0]   # el mejor ubicado
                vivos[clave] = dict(m, tipo=tipo, cripto=asset, visible=True, total=puesto, completo=completo,
                                    mejor=mejor, cuantos=len(mias))
                ESTADO_BINANCE['encontrados'] += 1
            elif completo and puesto and yo.get('userNo'):   # listado vacío = no sé
                vivos[clave] = {'tipo': tipo, 'cripto': asset, 'visible': False, 'revisados': puesto}
            if not completo:
                log(f'Binance {asset} {taker}: más de {puesto} anuncios, no lo recorrí entero')
    ESTADO_BINANCE['usuario'] = yo.get('apodo', '')
    log(f"Binance en vivo: {ESTADO_BINANCE['encontrados']} grupos con anuncio tuyo visible")
    return vivos


ESTADO_BINANCE = {}

OKX_LIBRO = ('https://www.okx.com/v3/c2c/tradingOrders/books?quoteCurrency={fiat}&baseCurrency={cripto}&side={lado}'
             '&paymentMethod=all&userType=all&showTrade=false&showFollow=false&showAlreadyTraded=false'
             '&isAbleFilter=false&receivingAds=false')


def libro_okx(cripto, lado, fiat='uyu'):
    """Listado público P2P de OKX (sin login). lado 'sell' = anuncios que VENDEN cripto (tu Venta), 'buy' = tu Compra.
    Devuelve la lista en el orden en que la muestra OKX (el primero es el mejor precio)."""
    url = OKX_LIBRO.format(fiat=fiat, cripto=cripto.lower(), lado=lado)
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json'})
    for intento in (1, 2):   # OKX corta con 429 si se le pide muy seguido: un reintento después de una pausa
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                res = json.load(r)
            break
        except urllib.error.HTTPError as e:
            if e.code != 429 or intento == 2:
                raise
            time.sleep(4)
    if str(res.get('code')) not in ('0', ''):
        raise ValueError(f"OKX code {res.get('code')}: {res.get('msg') or res.get('error_message') or ''}"[:120])
    return (res.get('data') or {}).get(lado) or []


def anuncios_desde_radar(ex='okexp2p', con_uyu=False):
    """Tus anuncios de un exchange según el radar, fuera de USDT/USDC en UYU: {"Compra|ETH|ARS": {...}} (solo los que
    aparecen en los 20 primeros de cada listado). None si el radar no está, no anduvo en los últimos 15 min o no se puede leer."""
    if not os.path.exists(RADAR_DB):
        return None
    try:
        con = sqlite3.connect(f'file:{RADAR_DB}?mode=ro', uri=True, timeout=5)
        try:
            ultimo = con.execute('SELECT MAX(ts) FROM ciclos').fetchone()[0]
            if not ultimo or time.time() - ultimo > 15 * 60:
                return None
            filas = con.execute('SELECT k, precio, pos, total, p1, MAX(ts) FROM mis_hist WHERE ts >= ? AND k LIKE ? GROUP BY k',
                                (ultimo - 5 * 60, ex + '|%')).fetchall()
        finally:
            con.close()
    except Exception as e:  # noqa: BLE001
        log(f'radar: no pude leer {RADAR_DB}: {e}')
        return None
    vivos = {}
    for k, precio, pos, total, p1, ts in filas:
        try:
            _, coin, fiat, lado = k.split('|')
        except ValueError:
            continue
        tipo = 'Venta' if lado == 'venta' else 'Compra'
        if fiat == 'UYU' and coin in ('USDT', 'USDC') and not con_uyu:
            continue   # en OKX esos los busca la Brújula misma en todo el listado
        clave = f'{tipo}|{coin}|{fiat}'
        vivos[clave] = {'tipo': tipo, 'cripto': coin, 'visible': True, 'precio': float(precio or 0), 'puesto': pos,
                        'total': total, 'mejor': p1, 'cuantos': 1, 'haceMin': round((time.time() - ts) / 60)}
    return vivos


def bitget_pistas(ahora=None):
    """Cómo está el P2P de Bitget en UYU, VES y ARS, con las cotizaciones que guarda el radar (7 días): precio ahora y
    margen si publicás primero en las dos puntas (venta = lo que piden, compra = lo que pagan). None sin datos."""
    if not os.path.exists(RADAR_DB):
        return None
    ahora = ahora or time.time()
    try:
        con = sqlite3.connect(f'file:{RADAR_DB}?mode=ro', uri=True, timeout=5)
        try:
            filas = con.execute("SELECT ts, fiat, ask, bid FROM cotizaciones WHERE ex = 'bitgetp2p' AND coin = 'USDT' "
                                "AND fiat IN ('UYU','VES','ARS') AND ts >= ? AND ask > 0 AND bid > 0 ORDER BY ts",
                                (int(ahora) - 7 * 86400,)).fetchall()
            visto = con.execute("SELECT 1 FROM mis_hist WHERE k LIKE 'bitgetp2p|%' LIMIT 1").fetchone() is not None
        finally:
            con.close()
    except Exception as e:  # noqa: BLE001
        log(f'radar: no pude leer Bitget de {RADAR_DB}: {e}')
        return None
    monedas = []
    for mon in ('UYU', 'VES', 'ARS'):
        f = [(ts, ask, bid) for ts, m, ask, bid in filas if m == mon]
        if not f:
            continue
        margenes = sorted((ask / bid - 1) * 100 for _, ask, bid in f)
        horas = {}
        for ts, ask, bid in f:
            horas.setdefault(int((ts - 3 * 3600) % 86400 // 3600), []).append((ask / bid - 1) * 100)   # hora de Uruguay
        mejor = max(horas, key=lambda h: sum(horas[h]) / len(horas[h]))
        ts, ask, bid = f[-1]
        monedas.append({'mon': mon, 'venta': ask, 'compra': bid, 'margen': round((ask / bid - 1) * 100, 1),
                        'tipico': round(margenes[len(margenes) // 2], 1), 'hora': mejor,
                        'margenHora': round(sum(horas[mejor]) / len(horas[mejor]), 1),
                        'hace': round((ahora - ts) / 60), 'muestras': len(f)})
    return {'monedas': monedas, 'visto': visto} if monedas else None


def mercado_desde_radar():
    """Precio de mercado del USDT en cada moneda según el radar (tabla mercado_hist, donde se amontonan los anuncios de
    todos los exchanges): {"ARS": {"compra": 1733, "venta": 1725, "hace": 4}}. Solo lecturas confiables de las
    últimas 2 horas. None si el radar no está o no se puede leer (la página usa entonces la hoja Tasas)."""
    if not os.path.exists(RADAR_DB):
        return None
    try:
        con = sqlite3.connect(f'file:{RADAR_DB}?mode=ro', uri=True, timeout=5)
        try:
            filas = con.execute('SELECT fiat, compra, venta, MAX(ts) FROM mercado_hist WHERE conf = 1 AND ts >= ? GROUP BY fiat',
                                (int(time.time()) - 2 * 3600,)).fetchall()
        finally:
            con.close()
    except Exception as e:  # noqa: BLE001
        log(f'radar: no pude leer el mercado de {RADAR_DB}: {e}')
        return None
    return {f: {'compra': c, 'venta': v, 'hace': round((time.time() - ts) / 60)} for f, c, v, ts in filas if c and v} or None


def anuncios_okx_vivos():
    """Busca TUS anuncios de OKX en el listado público UYU por tu apodo (DASH_OKX_APODO). Mismo formato que Binance:
    {"Venta|USDT": {visible: True, precio, puesto, total, mejor} | {visible: False, revisados}}.
    Si OKX no responde o no sé tu apodo, ese grupo no va (el tablero sigue sin saber si está activo)."""
    global ESTADO_OKX
    ESTADO_OKX = {'usuario': OKX_APODO, 'grupos': 0, 'encontrados': 0, 'error': ''}
    radar = anuncios_desde_radar('okexp2p')   # BTC/ETH y VES/ARS: del radar si anda (sin pedirle más a OKX)
    if not OKX_APODO:
        ESTADO_OKX['error'] = 'falta tu apodo de OKX (DASH_OKX_APODO)'
        return {}
    yo = OKX_APODO.casefold()
    vivos = {}
    # UYU en USDT/USDC: estado completo en cada vuelta (activo o no) para sugerir precio.
    # El resto (BTC/ETH en UYU, y VES y ARS): OKX corta con 429 si se le piden 32 listados juntos, así que se revisan
    # OKX_POR_VUELTA por vuelta, rotando (cada uno ~1 vez por hora), y se recuerda lo último que se vio.
    global OKX_ROTA
    otros = [(c, 'UYU') for c in ('BTC', 'ETH')] + [(c, f) for f in ('VES', 'ARS') for c in ('USDT', 'USDC', 'BTC', 'ETH')]
    pares = otros
    turno = [pares[(OKX_ROTA + i) % len(pares)] for i in range(OKX_POR_VUELTA)]
    OKX_ROTA = (OKX_ROTA + OKX_POR_VUELTA) % len(pares)
    combos = [(c, 'UYU', True) for c in ('USDT', 'USDC')] + ([(c, f, False) for c, f in turno] if radar is None else [])
    ahora = time.time()
    for cripto, fiat, completo in combos:
        for tipo, lado in (('Venta', 'sell'), ('Compra', 'buy')):
            time.sleep(1.5)
            clave = f'{tipo}|{cripto}' if completo else f'{tipo}|{cripto}|{fiat}'
            try:
                lista = libro_okx(cripto, lado, fiat.lower())
            except Exception as e:  # noqa: BLE001
                log(f'OKX {cripto}/{fiat} {lado}: {e}')
                if completo:
                    ESTADO_OKX['error'] = f'OKX no respondió: {e}'[:160]
                continue
            if not lista:   # listado vacío = no sé (puede ser un bloqueo, no que no tengas anuncio)
                if not completo:
                    OKX_OTROS[clave] = (ahora, None)
                continue
            if completo:
                ESTADO_OKX['grupos'] += 1
            mias, mejor = [], None
            for i, a in enumerate(lista, 1):
                if str(a.get('nickName') or '').strip().casefold() == yo:
                    mias.append({'precio': float(a.get('price') or 0), 'puesto': i})
                elif mejor is None:
                    mejor = float(a.get('price') or 0)
            if mias:
                dato = dict(mias[0], tipo=tipo, cripto=cripto, visible=True, total=len(lista), mejor=mejor, cuantos=len(mias))
                if completo:
                    vivos[clave] = dato
                    ESTADO_OKX['encontrados'] += 1
                else:
                    OKX_OTROS[clave] = (ahora, dato)
            elif completo:
                vivos[clave] = {'tipo': tipo, 'cripto': cripto, 'visible': False, 'revisados': len(lista)}
            else:
                OKX_OTROS[clave] = (ahora, None)
    if radar is not None:
        vivos.update(radar)
        ESTADO_OKX['encontrados'] += len(radar)
        OKX_OTROS.clear()
    # Los otros listados (sin radar): lo último que se vio, si es de hace menos de 90 min.
    for clave, (cuando, dato) in OKX_OTROS.items():
        if dato and ahora - cuando < 90 * 60:
            vivos[clave] = dict(dato, haceMin=round((ahora - cuando) / 60))
            ESTADO_OKX['encontrados'] += 1
    log(f"OKX en vivo: {ESTADO_OKX['encontrados']} grupos con anuncio tuyo visible")
    return vivos


ESTADO_OKX = {}
OKX_OTROS = {}      # "Compra|ETH|ARS" -> (cuándo se miró, dato o None)
OKX_ROTA = 0
OKX_POR_VUELTA = 4  # listados extra por vuelta (x2 lados)


def probar_okx():
    """sudo python3 dashboard_p2p.py --okx : muestra si OKX responde desde este VPS y quién publica en UYU."""
    print('Tu apodo de OKX (DASH_OKX_APODO):', OKX_APODO or '(no está cargado)')
    for tipo, lado in (('Venta', 'sell'), ('Compra', 'buy')):
        try:
            lista = libro_okx('USDT', lado)
        except Exception as e:  # noqa: BLE001
            print(f'{tipo} USDT/UYU: OKX NO RESPONDE desde este VPS ({e})')
            continue
        print(f'{tipo} USDT/UYU: {len(lista)} anuncios')
        for i, a in enumerate(lista[:15], 1):
            marca = '  <- vos' if OKX_APODO and str(a.get('nickName') or '').strip().casefold() == OKX_APODO.casefold() else ''
            print(f"  {i:>2}. {a.get('price')}  {a.get('nickName')}{marca}")
    # Resumen de los otros listados (VES, ARS, BTC, ETH): del radar si anda; si no, preguntando a OKX despacio.
    radar = anuncios_desde_radar('okexp2p')
    if radar is not None:
        print('Tus anuncios de OKX en otras monedas (los lee el radar, sin pedirle más a OKX):')
        for k, v in sorted(radar.items()):
            print(f"  {k.replace('|', ' ')}: {v['precio']:g}  puesto {v['puesto']} de {v['total']}")
        if not radar:
            print('  ninguno en los 20 primeros de cada listado')
        return
    yo = (OKX_APODO or '').casefold()
    print('Tus anuncios en los otros listados de OKX (va despacio para que OKX no corte):')
    for fiat in ('UYU', 'VES', 'ARS'):
        for cripto in ('USDT', 'USDC', 'BTC', 'ETH'):
            for tipo, lado in (('Venta', 'sell'), ('Compra', 'buy')):
                time.sleep(2)
                try:
                    lista = libro_okx(cripto, lado, fiat.lower())
                except Exception as e:  # noqa: BLE001
                    print(f'  {tipo} {cripto}/{fiat}: NO RESPONDE ({str(e)[:60]})')
                    continue
                pos = [i for i, a in enumerate(lista, 1) if str(a.get('nickName') or '').strip().casefold() == yo]
                print(f'  {tipo} {cripto}/{fiat}: {len(lista)} anuncios' + (f' · vos en el puesto {pos[0]}' if pos else ''))


def actualizar(okx=False):
    """Pide los números al Apps Script. Si falla, deja el data.json anterior y anota el error."""
    try:
        url = URL + ('&okx=1' if okx else '')   # okx=1: el Apps Script trae antes las órdenes de OKX
        vivos = anuncios_binance_vivos()
        if vivos:
            url += '&vivos=' + urllib.parse.quote(json.dumps(vivos, separators=(',', ':')))
        # Bybit: lo que ve el radar en el listado público manda (la API de Bybit dice "en línea" aunque el anuncio
        # no se vea: sin saldo o con la cuenta fuera de línea, 02/12). {} = el radar anda y no ve ninguno tuyo.
        bybit_radar = anuncios_desde_radar('bybitp2p', con_uyu=True)
        if bybit_radar is not None:
            url += '&radarBybit=' + urllib.parse.quote(json.dumps(bybit_radar, separators=(',', ':')))
        # Bitget (08/12): tus anuncios según el radar. Solo si ve alguno: si en el radar no está cargado tu apodo de
        # Bitget daría {} y apagaría anuncios que sí están; sin dato quedan "no sé".
        bitget_radar = anuncios_desde_radar('bitgetp2p', con_uyu=True)
        if bitget_radar:
            url += '&radarBitget=' + urllib.parse.quote(json.dumps(bitget_radar, separators=(',', ':')))
        okx_vivos = anuncios_okx_vivos()
        if okx_vivos:
            url += '&okxVivos=' + urllib.parse.quote(json.dumps(okx_vivos, separators=(',', ':')))
        with urllib.request.urlopen(url, timeout=90) as r:   # sigue solo la redirección de Google
            datos = json.loads(r.read().decode('utf-8'))
        if 'error' in datos:
            raise ValueError(datos['error'])
        datos['mercado'] = mercado_desde_radar()
        datos['bitgetPistas'] = bitget_pistas()
        datos['servidor'] = {'ok': True, 'hora': int(time.time()), 'binance': ESTADO_BINANCE, 'okx': ESTADO_OKX,
                             'telefono': {'activo': bool(NTFY_TEMA), 'pedido': TELEFONO['pedido']}}
    except Exception as e:  # noqa: BLE001
        log(f'No pude actualizar: {e}')
        try:
            with open(DATOS, encoding='utf-8') as f:
                datos = json.load(f)
        except Exception:  # noqa: BLE001
            datos = {}
        datos['servidor'] = {'ok': False, 'hora': int(time.time()), 'error': str(e)[:200]}
    tmp = DATOS + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(datos, f, ensure_ascii=False)
    os.replace(tmp, DATOS)


def pedir_al_telefono():
    """Le pide al teléfono (por ntfy, tema-cmd) que suba ya las órdenes de Binance y Bybit, y 90 s después
    vuelve a pedir los números a la planilla. Como mucho una vez cada 2 min. Devuelve True si mandó el pedido."""
    if not NTFY_TEMA or time.time() - TELEFONO['pedido'] < 120:
        return False
    try:
        req = urllib.request.Request(f'https://ntfy.sh/{NTFY_TEMA}-cmd', data=b'subir-ordenes')
        urllib.request.urlopen(req, timeout=10).read()
    except Exception as e:  # noqa: BLE001
        log(f'No pude avisarle al teléfono: {e}')
        return False
    TELEFONO['pedido'] = int(time.time())
    log('Le pedí al teléfono que suba las órdenes')

    def despues():
        time.sleep(90)
        actualizar()
    threading.Thread(target=despues, daemon=True).start()
    return True


COTEJO = {'pedido': 0}
COTEJO_MAX_DIAS = 7


def pedir_cotejo_mercantil(desde='', hasta=''):
    """Botón "Leer Mercantil": le pide al teléfono (ntfy, tema-cmd) que lea los movimientos de Mercantil y los
    coteje (mercantil_movimientos.py). Con desde y hasta (aaaa-mm-dd, "Otros días") busca además esos días. Como mucho
    uno por minuto. Devuelve {ok} o {error} para la página."""
    orden = 'cotejar-mercantil'
    if desde or hasta:   # el botón de la página ya valida; esto es por las dudas
        try:
            d, h = (datetime.strptime(x, '%Y-%m-%d') for x in (desde, hasta or desde))
        except ValueError:
            return {'error': 'Elegí las dos fechas'}
        if h < d:
            return {'error': 'La primera fecha tiene que ser anterior a la segunda'}
        if (h - d).days >= COTEJO_MAX_DIAS:
            return {'error': f'Hasta {COTEJO_MAX_DIAS} días por vez: tarda unos 3 minutos por día'}
        orden += d.strftime(' %d/%m/%Y') + h.strftime(' %d/%m/%Y')
    if not NTFY_TEMA:
        return {'error': 'Falta DASH_NTFY_TEMA en /etc/dashboard-p2p.env'}
    if time.time() - COTEJO['pedido'] < 60:
        return {'error': 'Ya se lo pedí hace un momento: poné tu huella en Mercantil'}
    try:
        req = urllib.request.Request(f'https://ntfy.sh/{NTFY_TEMA}-cmd', data=orden.encode())
        urllib.request.urlopen(req, timeout=10).read()
    except Exception as e:  # noqa: BLE001
        log(f'No pude pedirle el cotejo al teléfono: {e}')
        return {'error': 'No pude avisarle al teléfono'}
    COTEJO['pedido'] = int(time.time())
    log('Le pedí al teléfono el cotejo de Mercantil')

    def hora_leida():
        try:
            with open(DATOS, encoding='utf-8') as f:
                return (json.load(f).get('cotejoMercantil') or {}).get('hora')
        except (OSError, ValueError, AttributeError):
            return None
    antes = hora_leida()

    def despues():   # huella + lectura + planilla: varios minutos. Se mira seguido para mostrarlo apenas llega.
        for _ in range(15):
            time.sleep(120)
            actualizar()
            if hora_leida() != antes:
                break
    threading.Thread(target=despues, daemon=True).start()
    return {'ok': True}


SONAR = {'pedido': 0}


def pedir_sonar(clase='compra'):
    """Botón "Hacer sonar el teléfono": le pide al teléfono (ntfy, tema-cmd) que suene su alarma al máximo, para
    encontrarlo. Como mucho uno cada 20 s. Devuelve {ok} o {error} para la página."""
    if not NTFY_TEMA:
        return {'error': 'Falta DASH_NTFY_TEMA en /etc/dashboard-p2p.env'}
    if time.time() - SONAR['pedido'] < 20:
        return {'error': 'Ya se lo pedí recién: esperá que termine de sonar'}
    orden = 'sonar venta' if clase == 'venta' else 'sonar'
    try:
        req = urllib.request.Request(f'https://ntfy.sh/{NTFY_TEMA}-cmd', data=orden.encode())
        urllib.request.urlopen(req, timeout=10).read()
    except Exception as e:  # noqa: BLE001
        log(f'No pude pedirle al teléfono que suene: {e}')
        return {'error': 'No pude avisarle al teléfono'}
    SONAR['pedido'] = int(time.time())
    log('Le pedí al teléfono que suene')
    return {'ok': True}


def pedir_anuncios_bybit():
    """Le pide al teléfono (ntfy) el estado de tus anuncios de Bybit. Bybit no responde a la IP del VPS, así que
    lo lee el teléfono y lo manda a la planilla. True si mandó el pedido (después hay que esperar unos 40 s)."""
    if not NTFY_TEMA:
        return False
    try:
        req = urllib.request.Request(f'https://ntfy.sh/{NTFY_TEMA}-cmd', data=b'anuncios-bybit')
        urllib.request.urlopen(req, timeout=10).read()
        return True
    except Exception as e:  # noqa: BLE001
        log(f'No pude pedirle los anuncios de Bybit al teléfono: {e}')
        return False


def bucle():
    while True:
        if pedir_anuncios_bybit():
            time.sleep(40)   # el teléfono lee Bybit y lo manda a la planilla antes de que pidamos los números
        actualizar()
        time.sleep(max(60, CADA - 40))


class Pagina(BaseHTTPRequestHandler):
    def log_message(self, *a):  # sin log por cada pedido
        pass

    def _mandar(self, codigo, cuerpo, tipo):
        self.send_response(codigo)
        self.send_header('Content-Type', tipo)
        self.send_header('Content-Length', str(len(cuerpo)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(cuerpo)

    def _autorizado(self):
        if CLAVE and hmac.compare_digest(self.headers.get('Authorization', ''), ESPERADO):
            return True
        self.send_response(401)
        self.send_header('WWW-Authenticate', 'Basic realm="Brujula P2P", charset="UTF-8"')
        self.send_header('Content-Length', '0')
        self.end_headers()
        return False

    def do_GET(self):
        if not self._autorizado():
            return
        ruta = self.path.split('?')[0]
        if ruta in ('/', '/index.html'):
            archivo, tipo = 'index.html', 'text/html; charset=utf-8'
        elif ruta == '/data.json':
            archivo, tipo = 'data.json', 'application/json; charset=utf-8'
        elif ruta == '/actualizar':   # botón "actualizar ahora" de la página (como mucho 1 vez por minuto)
            global ULTIMO_PEDIDO
            pedir_al_telefono()   # el teléfono sube Binance y Bybit, y en 90 s se vuelve a calcular
            if time.time() - ULTIMO_PEDIDO > 60:
                ULTIMO_PEDIDO = time.time()
                actualizar(okx=True)   # OKX lo trae el Apps Script desde su API, en el momento
            archivo, tipo = 'data.json', 'application/json; charset=utf-8'
        elif ruta == '/cotejar-mercantil':   # botón "Leer Mercantil" (27_CotejoMercantil.gs)
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            res = pedir_cotejo_mercantil(q.get('desde', [''])[0], q.get('hasta', [''])[0])
            return self._mandar(200, json.dumps(res).encode(), 'application/json; charset=utf-8')
        elif ruta == '/sonar':   # botón "Hacer sonar el teléfono": para encontrarlo si no sabés dónde quedó
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            res = pedir_sonar(q.get('clase', ['compra'])[0])
            return self._mandar(200, json.dumps(res).encode(), 'application/json; charset=utf-8')
        elif ruta == '/zelle':   # apartado "Zelle de confianza": busca solo cuando lo pedís
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            res = zelle_confianza.buscar(q.get('monto', [''])[0], q.get('lado', [''])[0], URL, leer_yo())
            return self._mandar(200, json.dumps(res, ensure_ascii=False).encode(), 'application/json; charset=utf-8')
        else:
            return self._mandar(404, b'', 'text/plain')
        try:
            with open(os.path.join(CARPETA, archivo), 'rb') as f:
                self._mandar(200, f.read(), tipo)
        except FileNotFoundError:
            self._mandar(503, b'{"error":"todavia sin datos"}', 'application/json')


if __name__ == '__main__':
    import sys
    if '--okx' in sys.argv:
        probar_okx()
        raise SystemExit(0)
    if not URL or not CLAVE:
        raise SystemExit('Falta DASH_URL o DASH_CLAVE en /etc/dashboard-p2p.env')
    threading.Thread(target=bucle, daemon=True).start()
    log(f'Brújula P2P en el puerto {PUERTO}, actualiza cada {CADA // 60} min')
    ThreadingHTTPServer(('0.0.0.0', PUERTO), Pagina).serve_forever()
