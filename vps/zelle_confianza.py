#!/usr/bin/env python3
"""Brújula: apartado "Zelle de confianza". Trabaja solo cuando john toca Buscar (GET /zelle), nunca en el ciclo de 10 min.

Con el monto en USDT responde:
  conAnuncio: gente con la que ya completaste órdenes en Binance y que AHORA tiene un anuncio con Zelle.
  escribir:   gente que ya te hizo órdenes en USD de ese lado, para contactarla (link al perfil o a la orden).
  miPerfil:   link a tu perfil de Binance, donde se ven tus anuncios.

De dónde sale cada cosa:
  - Tus órdenes: Apps Script, ?dash=1&k=...&zelle=1 (20_DashboardP2P.gs, zelleHistorial_).
  - Anuncios: listado público de Binance, USDT/USD con Zelle.
  - La API de Binance tapa los apodos ("INV***"). Si el anuncio era de la otra persona, el detalle público del anuncio
    trae el apodo entero, su usuario (para el link) y los métodos de pago. Se guarda en zelle_contactos.json.
"""
import json
import os
import re
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

LISTADO = 'https://p2p.binance.com/bapi/c2c/v2/friendly/c2c/adv/search'
DETALLE = 'https://p2p.binance.com/bapi/c2c/v2/public/c2c/adv/selected-adv/'
PERFIL = 'https://p2p.binance.com/es/advertiserDetail?advertiserNo='
ORDEN = 'https://p2p.binance.com/es/fiatOrderDetail?orderNo='
PAGINAS_MAX = 40       # 800 anuncios
DETALLES_MAX = 20      # anuncios viejos que se averiguan por búsqueda (lo ya sabido queda guardado)
MONTO_MAX = 100000
CONTACTOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'zelle_contactos.json')
TURNO = threading.Lock()


def pedir(url, cuerpo=None, espera=15):
    req = urllib.request.Request(url, data=json.dumps(cuerpo).encode() if cuerpo else None,
                                 headers={'Content-Type': 'application/json', 'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=espera) as r:
        return json.loads(r.read().decode('utf-8'))


def anuncios_zelle(lado):
    """Todos los anuncios USDT/USD con Zelle. lado 'compra' = vos comprás. Devuelve (anuncios, completo)."""
    def pagina(p):
        return pedir(LISTADO, {'asset': 'USDT', 'fiat': 'USD', 'tradeType': 'BUY' if lado == 'compra' else 'SELL',
                               'page': p, 'rows': 20, 'payTypes': ['Zelle']})
    primera = pagina(1)
    if primera.get('code') != '000000':
        raise ValueError('Binance no devolvió el listado')
    paginas = -(-int(primera.get('total') or 0) // 20)
    with ThreadPoolExecutor(4) as hilos:
        resto = list(hilos.map(pagina, range(2, min(paginas, PAGINAS_MAX) + 1)))
    vistos = {}
    for p in [primera] + resto:
        for a in p.get('data') or []:
            vistos[str(a['adv']['advNo'])] = a
    return list(vistos.values()), paginas <= PAGINAS_MAX


def detalle_anuncio(ad):
    """{apodo, id, metodos} del dueño de un anuncio, aunque el anuncio ya esté cerrado."""
    d = pedir(DETALLE + ad).get('data') or {}
    quien, adv = d.get('advertiser') or {}, d.get('adv') or {}
    return {'apodo': quien.get('nickName') or '', 'id': quien.get('userNo') or '',
            'metodos': [m.get('identifier') or '' for m in adv.get('tradeMethods') or []]}


def leer_contactos():
    try:
        with open(CONTACTOS, encoding='utf-8') as f:
            c = json.load(f)
        return {'ids': dict(c.get('ids') or {}), 'ads': dict(c.get('ads') or {})}
    except Exception:  # noqa: BLE001
        return {'ids': {}, 'ads': {}}


def guardar_contactos(c):
    tmp = CONTACTOS + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(c, f, ensure_ascii=False)
    os.replace(tmp, CONTACTOS)


def link_perfil(uid):
    return PERFIL + uid if re.fullmatch(r'[A-Za-z0-9]{8,64}', uid or '') else ''


def averiguar_ads(ordenes, contactos):
    faltan = []
    for o in ordenes:
        ad = str(o.get('ad') or '')
        if ad.isdigit() and ad not in contactos['ads'] and ad not in faltan:
            faltan.append(ad)

    def uno(ad):
        try:
            return ad, detalle_anuncio(ad)
        except Exception:  # noqa: BLE001  (se prueba de nuevo en la próxima búsqueda)
            return ad, None
    with ThreadPoolExecutor(4) as hilos:
        for ad, d in hilos.map(uno, faltan[:DETALLES_MAX]):
            if d and d['apodo']:
                contactos['ads'][ad] = d


def armar(monto, lado, historial, anuncios, contactos, yo):
    """Cruza todo sin tocar la red. Ver el formato arriba."""
    conocidos = {}   # apodo -> {n, ultima}
    for apodo, d in (historial.get('conocidos') or {}).items():
        conocidos[apodo] = {'n': d[0], 'ultima': d[1]}

    gente = {}       # apodo (o apodo tapado + orden) -> órdenes en USD completadas
    for o in historial.get('ordenes') or []:
        info = contactos['ads'].get(str(o.get('ad') or '')) or {}
        apodo = o.get('contra') or ''
        suyo = o.get('rol') == 'Tomador'   # tomaste vos: el anuncio era de la otra persona
        if suyo and info.get('apodo'):
            if '***' in apodo:
                apodo = info['apodo']
                k = conocidos.setdefault(apodo, {'n': 0, 'ultima': 0})
                k['n'] += 1
                k['ultima'] = max(k['ultima'], o['f'])
            if info.get('id'):
                contactos['ids'][apodo] = info['id']
        metodos = info.get('metodos') or []
        zelle = None if not metodos else 'Zelle' in metodos
        clave = apodo if apodo and '***' not in apodo else apodo + o['orden']
        g = gente.setdefault(clave, {'apodo': apodo, 'ordenes': []})
        g['ordenes'].append({'orden': o['orden'], 'f': o['f'], 'tipo': o['tipo'], 'monto': o['monto'],
                             'precio': o['precio'], 'zelle': zelle})

    con_anuncio, con_zelle_hoy = [], set()
    for a in anuncios:
        adv, quien = a['adv'], a['advertiser']
        apodo, uid = quien.get('nickName') or '', quien.get('userNo') or ''
        if yo.get('userNo') and uid == yo['userNo']:
            continue
        if apodo not in conocidos:
            continue
        contactos['ids'][apodo] = uid
        con_zelle_hoy.add(apodo)
        precio = float(adv['price'])
        minimo, maximo = float(adv['minSingleTransAmount']), float(adv['dynamicMaxSingleTransAmount'])
        usd = round(monto * precio, 2)
        con_anuncio.append({
            'apodo': apodo, 'link': link_perfil(uid), 'precio': precio, 'min': minimo, 'max': maximo, 'usd': usd,
            'sirve': minimo <= usd <= maximo, 'n': conocidos[apodo]['n'], 'ultima': conocidos[apodo]['ultima'],
            'usdAntes': apodo in gente, 'finaliza': quien.get('monthFinishRate')})
    # Primero los que aceptan tu monto; después, el mejor precio para vos.
    con_anuncio.sort(key=lambda x: (not x['sirve'], x['precio'] if lado == 'compra' else -x['precio']))

    tipo = 'Compra' if lado == 'compra' else 'Venta'
    escribir = []
    for g in gente.values():
        del_lado = [o for o in g['ordenes'] if o['tipo'] == tipo and o['zelle'] is not False]
        if not del_lado or g['apodo'] in con_zelle_hoy:
            continue
        del_lado.sort(key=lambda o: -o['f'])
        cerca = min(del_lado, key=lambda o: abs(o['monto'] - monto))
        escribir.append({
            'apodo': g['apodo'], 'link': link_perfil(contactos['ids'].get(g['apodo'], '')),
            'linkOrden': ORDEN + del_lado[0]['orden'] if del_lado[0]['orden'].isdigit() else '',
            'orden': del_lado[0]['orden'], 'montos': [o['monto'] for o in del_lado[:4]], 'n': len(del_lado),
            'ultima': del_lado[0]['f'], 'zelle': any(o['zelle'] for o in del_lado), 'dif': abs(cerca['monto'] - monto)})
    escribir.sort(key=lambda x: (x['dif'], -x['ultima']))
    for x in escribir:
        del x['dif']
    return {'monto': monto, 'lado': lado, 'conAnuncio': con_anuncio, 'escribir': escribir,
            'revisados': len(anuncios), 'miPerfil': link_perfil(yo.get('userNo', ''))}


def buscar(monto_txt, lado, url_planilla, yo):
    """Punto de entrada de la Brújula. Devuelve el dict para la página, o {'error': ...}."""
    try:
        monto = float(str(monto_txt).replace(',', '.'))
    except ValueError:
        monto = 0
    if not 0 < monto <= MONTO_MAX:   # también descarta nan
        return {'error': 'Poné un monto en USDT, por ejemplo 350'}
    lado = 'venta' if lado == 'venta' else 'compra'
    if not TURNO.acquire(blocking=False):
        return {'error': 'Ya hay una búsqueda en curso, esperá unos segundos'}
    try:
        try:
            historial = pedir(url_planilla + '&zelle=1', espera=90)
        except Exception as e:  # noqa: BLE001
            print(time.strftime('%d/%m %H:%M:%S'), 'Zelle, planilla:', type(e).__name__, flush=True)
            return {'error': 'La planilla no respondió. Probá de nuevo en un minuto'}
        if 'conocidos' not in historial:
            return {'error': 'Falta actualizar la planilla: corré actualizar.sh en el teléfono'}
        try:
            anuncios, completo = anuncios_zelle(lado)
        except Exception as e:  # noqa: BLE001
            print(time.strftime('%d/%m %H:%M:%S'), 'Zelle, Binance:', e, flush=True)
            return {'error': 'Binance no respondió. Probá de nuevo en un minuto'}
        contactos = leer_contactos()
        averiguar_ads(historial.get('ordenes') or [], contactos)
        r = armar(monto, lado, historial, anuncios, contactos, yo)
        r['completo'] = completo
        try:
            guardar_contactos(contactos)
        except OSError as e:
            print(time.strftime('%d/%m %H:%M:%S'), 'Zelle, no pude guardar contactos:', e, flush=True)
        return r
    finally:
        TURNO.release()
