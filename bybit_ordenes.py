#!/usr/bin/env python3
"""Sube tus órdenes P2P de Bybit a la planilla (hoja Ordenes_P2P, Exchange = Bybit). Solo lectura en Bybit.

Corre en el teléfono: Bybit bloquea las IP de EE.UU., así que el VPS y Apps Script no sirven.
Las órdenes se unen por número de orden con las que ya están (las del export no se repiten).
También manda tus anuncios con su estado (activo/pausado) para que la Brújula apague los que no están activos.

  python bybit_ordenes.py --probar        # no sube nada: muestra cuántas órdenes hay, las últimas 5 y tus anuncios
  python bybit_ordenes.py --dias 120      # primera carga (todo lo que haya)
  python bybit_ordenes.py                 # lo de cada 4 horas (telefono/subir.sh): últimos 7 días
  python bybit_ordenes.py --anuncios      # solo el estado de tus anuncios (cada 10 min, lo pide el VPS por ntfy)
  python bybit_ordenes.py --pagadores     # no sube nada: muestra quién te pagó cada venta y en qué cuenta tuya cayó

Quién te paga: de cada orden completada se pide el detalle una sola vez (queda guardado en ~/.bybit_pagadores.json)
y se manda el nombre real (KYC) de la contraparte y la cuenta de pago elegida. El Apps Script lo anota en la hoja
Pagadores_P2P y lleva la cuenta por contraparte en "Quién me paga" (27_Pagadores.gs).

Usa BYBIT_KEY, BYBIT_SECRET, WEBAPP_URL y ORDENES_TOKEN de ~/.subir-ordenes.env.
"""
import argparse
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from subir_ordenes import leer_env  # noqa: E402

BASE = 'https://api.bybit.com'
RECV = '20000'
POR_PAGINA = 30
DIA_MS = 24 * 3600 * 1000
# Estados de Bybit (número) → los nombres que entiende estadoP2P_ del Apps Script. El resto queda "En curso".
ESTADOS = {50: 'COMPLETED', 40: 'CANCELLED', 80: 'CANCELLED', 30: 'IN_APPEAL', 100: 'IN_APPEAL'}

_desfase_ms = None
_desfase_cuando = 0


def hora_bybit_ms():
    """Hora según Bybit (si el reloj del teléfono está corrido, Bybit rechaza la firma). Se vuelve a medir cada
    10 min: la alarma corre días seguidos y el reloj del teléfono se corre."""
    global _desfase_ms, _desfase_cuando
    if _desfase_ms is None or time.time() - _desfase_cuando > 600:
        with urllib.request.urlopen(BASE + '/v5/market/time', timeout=20) as r:
            _desfase_ms = int(json.loads(r.read())['time']) - int(time.time() * 1000)
        _desfase_cuando = time.time()
    return int(time.time() * 1000) + _desfase_ms


def pedir(cfg, ruta, cuerpo):
    datos = json.dumps(cuerpo, separators=(',', ':'))
    ts = str(hora_bybit_ms())
    firma = hmac.new(cfg['BYBIT_SECRET'].encode(), (ts + cfg['BYBIT_KEY'] + RECV + datos).encode(),
                     hashlib.sha256).hexdigest()
    req = urllib.request.Request(BASE + ruta, data=datos.encode(), method='POST', headers={
        'Content-Type': 'application/json', 'X-BAPI-API-KEY': cfg['BYBIT_KEY'], 'X-BAPI-SIGN': firma,
        'X-BAPI-SIGN-TYPE': '2', 'X-BAPI-TIMESTAMP': ts, 'X-BAPI-RECV-WINDOW': RECV})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            res = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise SystemExit('Bybit %s: %s' % (e.code, e.read()[:300].decode('utf-8', 'replace')))
    # El P2P de Bybit responde ret_code/ret_msg (el resto de la API usa retCode/retMsg).
    codigo = res.get('ret_code', res.get('retCode'))
    if codigo not in (0, '0'):
        raise SystemExit('Bybit %s: %s' % (codigo, res.get('ret_msg') or res.get('retMsg')))
    return res.get('result') or {}


def ordenes(cfg, dias):
    """Órdenes creadas en los últimos `dias`. Bybit las da de la más nueva a la más vieja, de a páginas."""
    desde = hora_bybit_ms() - dias * DIA_MS
    lista, pagina = [], 1
    while True:
        r = pedir(cfg, '/v5/p2p/order/simplifyList', {'page': pagina, 'size': POR_PAGINA})
        items = r.get('items') or []
        lista.extend(o for o in items if int(o.get('createDate') or 0) >= desde)
        viejas = [o for o in items if int(o.get('createDate') or 0) < desde]
        if not items or viejas or pagina * POR_PAGINA >= int(r.get('count') or 0):
            break
        pagina += 1
        time.sleep(0.3)
    return [{
        'numero': str(o.get('id')),
        'tipo': 'BUY' if str(o.get('side')) == '0' else 'SELL',
        'activo': o.get('tokenId') or '',
        'fiat': o.get('currencyId') or '',
        'total': float(o.get('amount') or 0),
        'precio': float(o.get('price') or 0),
        'cantidad': float(o.get('notifyTokenQuantity') or 0),
        'contraparte': o.get('targetNickName') or '',
        'estado': ESTADOS.get(int(o.get('status') or 0), 'EN_CURSO'),
        'hora': int(o.get('createDate') or 0),
        'comision': float(o.get('fee') or 0),
    } for o in lista]


# ---------- quién te paga ----------
CACHE_PAGADORES = os.path.expanduser('~/.bybit_pagadores.json')


def _cuenta_corta(t):
    """La cuenta de pago elegida en la orden, sin el número entero: "Prex · Juan Perez · …1234"."""
    if not isinstance(t, dict):
        return ''
    nro = str(t.get('accountNo') or '').replace(' ', '')
    partes = [t.get('paymentName') or _buscar(t, 'paymentName') or t.get('bankName') or str(t.get('paymentType') or ''),
              t.get('realName') or '', ('…' + nro[-4:]) if nro else '']
    return ' · '.join(str(p).strip() for p in partes if str(p).strip())


def pagadores(cfg, lista):
    """A cada orden completada (o en apelación) le agrega nombreReal (el nombre de la contraparte según Bybit) y
    cuentaPago (la cuenta que se eligió para pagar: en tus ventas, la tuya donde te pagaron). Lo que Bybit ya dio
    no se vuelve a pedir: las órdenes terminadas no cambian."""
    try:
        with open(CACHE_PAGADORES) as f:
            cache = json.load(f)
    except (OSError, ValueError):
        cache = {}
    nuevas = 0
    for o in lista:
        if o['estado'] not in ('COMPLETED', 'IN_APPEAL'):
            continue
        n = o['numero']
        if n not in cache:
            try:
                d = pedir(cfg, '/v5/p2p/order/info', {'orderId': n})
            except SystemExit as e:
                print('Bybit detalle %s: %s' % (n, e), flush=True)
                continue
            # En tu venta paga el comprador (buyerRealName); en tu compra pagás vos al vendedor (sellerRealName).
            nombre = d.get('buyerRealName') if o['tipo'] == 'SELL' else d.get('sellerRealName')
            cache[n] = {'nombreReal': (nombre or d.get('targetRealName') or '').strip(),
                        'cuentaPago': _cuenta_corta(d.get('confirmedPayTerm')),
                        'idContraparte': str(d.get('targetUserId') or '')}
            nuevas += 1
            time.sleep(0.2)
        o.update(cache[n])
    if nuevas:
        try:
            with open(CACHE_PAGADORES, 'w') as f:
                json.dump(cache, f, ensure_ascii=False)
        except OSError:
            pass
    return lista


def _buscar(obj, clave):
    """Primer valor de `clave` en cualquier nivel de un JSON (Bybit anida el método de pago)."""
    if isinstance(obj, dict):
        if obj.get(clave):
            return obj[clave]
        obj = list(obj.values())
    if isinstance(obj, list):
        for v in obj:
            hallado = _buscar(v, clave)
            if hallado:
                return hallado
    return None


_detalles = {}


def pendientes(cfg):
    """Órdenes P2P de Bybit sin terminar, con la forma de las de Binance para que la alarma las trate igual.
    Estados de Bybit: 10 = esperando que pague el comprador, 20 = pagada (falta liberar). Si sos el anunciante
    (makerUserId) va advertisementRole=MAKER; el detalle se pide una sola vez por orden."""
    r = pedir(cfg, '/v5/p2p/order/pending/simplifyList', {'page': 1, 'size': POR_PAGINA})
    lista = []
    for o in r.get('items') or []:
        n = str(o.get('id'))
        if n not in _detalles:
            try:
                _detalles[n] = pedir(cfg, '/v5/p2p/order/info', {'orderId': n})
            except SystemExit:
                _detalles[n] = {}
        d = _detalles[n]
        if d.get('makerUserId') and d.get('userId'):
            rol = 'MAKER' if str(d['makerUserId']) == str(d['userId']) else 'TAKER'
        else:
            rol = 'MAKER'                  # sin dato: mejor que suene de más que de menos
        estado = {10: 'TRADING', 20: 'BUYER_PAYED'}.get(int(o.get('status') or 0), 'OTRO')
        lista.append({'orderNumber': n, 'tradeType': 'BUY' if str(o.get('side')) == '0' else 'SELL',
                      'orderStatus': estado, 'advertisementRole': rol, 'totalPrice': o.get('amount'),
                      'fiat': o.get('currencyId') or '', 'amount': o.get('notifyTokenQuantity'),
                      'asset': o.get('tokenId') or '', 'createTime': int(o.get('createDate') or 0),
                      'payMethodName': _buscar(d, 'paymentName') or '', 'exchange': 'Bybit'})
    vivas = {o['orderNumber'] for o in lista}
    for n in list(_detalles):
        if n not in vivas:
            del _detalles[n]
    return lista


# Estado de tus anuncios en Bybit (status de /v5/p2p/item/personal/list): 10 en línea, 20 fuera de línea, 30 terminado.
ESTADO_ANUNCIO = {10: 'activo', 20: 'pausado', 30: 'terminado'}


def mis_anuncios(cfg):
    """Tus anuncios de Bybit con su estado, para que la Brújula sepa si están activos. None si Bybit no responde
    (así la Brújula dice "no sé" en vez de apagarlos)."""
    try:
        r = pedir(cfg, '/v5/p2p/item/personal/list', {})
    except SystemExit as e:   # pedir() corta con SystemExit: acá no frena la subida de órdenes
        print('Bybit anuncios: no pude leerlos (%s)' % e, flush=True)
        return None
    lista = []
    for a in r.get('items') or []:
        try:
            estado = ESTADO_ANUNCIO.get(int(a.get('status')), str(a.get('status')))
            lado = 'Compra' if str(a.get('side')) == '0' else 'Venta'
            lista.append({'id': str(a.get('id') or ''), 'tipo': lado, 'cripto': a.get('tokenId') or '',
                          'fiat': a.get('currencyId') or '', 'precio': float(a.get('price') or 0), 'estado': estado,
                          'queda': float(a.get('lastQuantity') or 0)})
        except (TypeError, ValueError):
            continue
    return lista


def subir(cfg, lista, anuncios=None):
    datos = {'ordenesBybit': lista, 'token': cfg['ORDENES_TOKEN']}
    if anuncios is not None:
        datos['anunciosBybit'] = anuncios
    cuerpo = json.dumps(datos).encode()
    req = urllib.request.Request(cfg['WEBAPP_URL'], data=cuerpo, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=120) as r:   # Apps Script responde 302; urllib lo sigue
        return r.read().decode('utf-8', 'replace')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--dias', type=int, default=7)
    ap.add_argument('--probar', action='store_true')
    ap.add_argument('--anuncios', action='store_true', help='solo el estado de tus anuncios (lo pide el VPS cada 10 min)')
    ap.add_argument('--pagadores', action='store_true', help='muestra quién te pagó cada venta (no sube nada)')
    args = ap.parse_args()
    cfg = leer_env()
    if not cfg.get('BYBIT_KEY') or not cfg.get('BYBIT_SECRET'):
        raise SystemExit('Falta BYBIT_KEY o BYBIT_SECRET en ~/.subir-ordenes.env')
    if args.anuncios:
        anuncios = mis_anuncios(cfg)
        if anuncios is None:
            raise SystemExit(1)
        cuerpo = json.dumps({'soloAnunciosBybit': True, 'anunciosBybit': anuncios, 'token': cfg['ORDENES_TOKEN']}).encode()
        req = urllib.request.Request(cfg['WEBAPP_URL'], data=cuerpo, headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=60) as r:
            print(time.strftime('%Y-%m-%d %H:%M'), 'Bybit: %d anuncios ->' % len(anuncios), r.read().decode('utf-8', 'replace')[:120], flush=True)
        raise SystemExit(0)
    lista = ordenes(cfg, 120 if args.probar else args.dias)
    if args.pagadores:
        ventas = [o for o in pagadores(cfg, lista) if o['tipo'] == 'SELL' and o.get('nombreReal') is not None
                  and o['estado'] == 'COMPLETED']
        print('Bybit, ventas completadas de los últimos %d días: %d' % (args.dias, len(ventas)))
        for o in ventas:
            print(time.strftime('%d/%m %H:%M', time.localtime(o['hora'] / 1000)), o['total'], o['fiat'],
                  o['contraparte'], '| nombre:', o.get('nombreReal') or '?', '| cobrado en:', o.get('cuentaPago') or '?')
        raise SystemExit(0)
    if not args.probar:
        pagadores(cfg, lista)
    if args.probar:
        print('Bybit, últimos 120 días: %d órdenes (compras %d, ventas %d, completadas %d)' % (
            len(lista), sum(o['tipo'] == 'BUY' for o in lista), sum(o['tipo'] == 'SELL' for o in lista),
            sum(o['estado'] == 'COMPLETED' for o in lista)))
        for o in lista[:5]:
            print(time.strftime('%d/%m %H:%M', time.localtime(o['hora'] / 1000)), o['numero'], o['tipo'],
                  o['cantidad'], o['activo'], '=', o['total'], o['fiat'], '@', o['precio'], o['contraparte'], o['estado'])
        anuncios = mis_anuncios(cfg)
        print('Tus anuncios:', 'no pude leerlos' if anuncios is None else len(anuncios))
        for a in anuncios or []:
            print('  ', a['tipo'], a['cripto'], a['fiat'], a['precio'], a['estado'], 'queda', a['queda'])
    else:
        anuncios = mis_anuncios(cfg)
        print(time.strftime('%Y-%m-%d %H:%M'), 'Bybit:', len(lista), 'órdenes,',
              'anuncios ?' if anuncios is None else '%d anuncios' % len(anuncios), '->', subir(cfg, lista, anuncios)[:300], flush=True)
