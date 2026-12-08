#!/usr/bin/env python3
"""Lee de la API de Bitget tu progreso para publicar anuncios P2P y lo manda a la planilla (hoja Bitget_Hitos),
que es lo que muestra la tarjeta "Habilitar anuncios en Bitget" de la Brújula. En el mismo envío van tus órdenes
P2P de Bitget a Ordenes_P2P (Exchange = Bitget), para que sumen a ganancias y caja como las de Bybit (08/12).

  python bitget_hitos.py --probar   # muestra lo que contesta Bitget y los números, sin mandar nada
  python bitget_hitos.py            # lee y manda (lo corre telefono/subir.sh cada 4 horas)

De dónde sale cada número:
- Órdenes y tasa de los últimos 30 días, y la fecha de alta: tu perfil P2P (/api/v2/p2p/merchantInfo).
- Usuarios distintos (30 días) y volumen en USDT (6 meses): tus órdenes (/api/v2/p2p/orderList), de a 7 días
  porque Bitget no deja pedir tramos más largos.

Lee de ~/.subir-ordenes.env: BITGET_KEY, BITGET_SECRET, BITGET_PASSPHRASE (key de solo lectura), WEBAPP_URL, ORDENES_TOKEN.
Pedirlo desde el teléfono (Uruguay): desde EE.UU. Bitget puede no responder.
"""
import argparse
import base64
import datetime
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from subir_ordenes import leer_env  # noqa: E402

BASE = 'https://api.bitget.com'
DIA_MS = 24 * 3600 * 1000
TRAMO_MS = 7 * DIA_MS          # lo máximo que deja orderList entre startTime y endTime


class ErrorBitget(Exception):
    pass


def pedir(cfg, ruta, params):
    """GET firmado a Bitget. Devuelve 'data' o tira ErrorBitget con lo que contestó."""
    query = urllib.parse.urlencode(params)
    ruta_q = ruta + ('?' + query if query else '')
    hora = str(int(time.time() * 1000))
    firma = base64.b64encode(hmac.new(cfg['BITGET_SECRET'].encode(), (hora + 'GET' + ruta_q).encode(),
                                      hashlib.sha256).digest()).decode()
    req = urllib.request.Request(BASE + ruta_q, headers={
        'ACCESS-KEY': cfg['BITGET_KEY'], 'ACCESS-SIGN': firma, 'ACCESS-TIMESTAMP': hora,
        'ACCESS-PASSPHRASE': cfg['BITGET_PASSPHRASE'], 'Content-Type': 'application/json', 'locale': 'es-ES'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            res = json.load(r)
    except urllib.error.HTTPError as e:
        raise ErrorBitget('%s HTTP %s: %s' % (ruta, e.code, e.read()[:300].decode('utf-8', 'replace')))
    except urllib.error.URLError as e:
        raise ErrorBitget('%s sin conexión: %s' % (ruta, e.reason))
    if str(res.get('code')) != '00000':
        raise ErrorBitget('%s: %s' % (ruta, json.dumps(res, ensure_ascii=False)[:300]))
    return res.get('data')


def ordenes(cfg, desde_ms, hasta_ms):
    """Todas tus órdenes P2P entre dos fechas, en tramos de 7 días y de a 100."""
    todas, vistas, fin = [], set(), hasta_ms
    while fin > desde_ms:
        inicio = max(desde_ms, fin - TRAMO_MS + 1)
        menor = None
        for _ in range(20):
            p = {'startTime': inicio, 'endTime': fin, 'limit': 100}
            if menor:
                p['idLessThan'] = menor
            datos = pedir(cfg, '/api/v2/p2p/orderList', p) or {}
            lista = datos.get('orderList') or []
            for o in lista:
                if o.get('orderId') not in vistas:
                    vistas.add(o.get('orderId'))
                    o['_tramo'] = fin       # por si Bitget no trae la fecha: la orden es de este tramo de 7 días
                    todas.append(o)
            menor = datos.get('minOrderId')
            if len(lista) < 100 or not menor:
                break
            time.sleep(0.15)
        fin = inicio - 1
        time.sleep(0.15)
    return todas


def creada(o):
    """Fecha de la orden en ms. Bitget la manda como cTime (la doc dice ctime); si no viene, el fin de su tramo."""
    for k in ('cTime', 'ctime', 'createTime'):
        try:
            if int(o.get(k) or 0):
                return int(o[k])
        except (TypeError, ValueError):
            pass
    return int(o.get('_tramo') or 0)


def contraparte(o):
    """El otro usuario de la orden: si compraste, el vendedor; si vendiste, el comprador."""
    if str(o.get('side', '')).lower() == 'buy':
        return o.get('sellerRealName') or ''
    return o.get('buyerRealName') or ''


def calcular(perfil, lista, ahora):
    hechas = [o for o in lista if str(o.get('status', '')).lower() == 'completed']
    h30 = [o for o in hechas if creada(o) >= ahora - 30 * DIA_MS]
    usuarios = {contraparte(o) for o in h30 if contraparte(o)}
    volumen = sum(float(o.get('count') or 0) for o in hechas if str(o.get('coin', '')).upper() in ('USDT', 'USDC'))
    tasa = float(perfil.get('completionRate30d') or 0)
    if tasa <= 1:                   # Bitget la da como 0 a 1
        tasa *= 100
    return {
        # Las órdenes de 30 días las da Bitget en el perfil (es el número que mira para habilitarte).
        'ordenes': int(float(perfil.get('trades30d') or 0)) or len(h30),
        'usuarios': len(usuarios),
        'tasa': round(tasa, 1),
        'volumen': round(volumen, 2),
        'alta': int(perfil.get('registerTime') or 0),
    }


# Estados de Bitget → los nombres que entiende estadoP2P_ del Apps Script. El resto queda "En curso".
ESTADOS = {'completed': 'COMPLETED', 'cancelled': 'CANCELLED', 'canceled': 'CANCELLED', 'appeal': 'IN_APPEAL'}


def _num(o, *claves):
    for k in claves:
        try:
            v = float(o.get(k) or 0)
        except (TypeError, ValueError):
            continue
        if v:
            return v
    return 0.0


def para_planilla(lista):
    """Tus órdenes de Bitget con la misma forma que las de Bybit (16_Bybit.gs las agrega por número de orden)."""
    salida = []
    for o in lista:
        numero = str(o.get('orderNo') or o.get('orderId') or '').strip()
        if not numero:
            continue
        cant, total = _num(o, 'count', 'quantity'), _num(o, 'amount', 'totalAmount')
        salida.append({
            'numero': numero,
            'tipo': 'BUY' if str(o.get('side', '')).lower() == 'buy' else 'SELL',
            'activo': str(o.get('coin') or '').upper(),
            'fiat': str(o.get('fiat') or '').upper(),
            'total': total,
            'precio': _num(o, 'price') or (total / cant if cant else 0),
            'cantidad': cant,
            'contraparte': contraparte(o),
            'estado': ESTADOS.get(str(o.get('status', '')).lower(), 'EN_CURSO'),
            'hora': creada(o),
            'comision': _num(o, 'fee'),
        })
    return salida


def subir(cfg, hitos, lista=None):
    datos = {'bitgetHitos': hitos, 'token': cfg['ORDENES_TOKEN']}
    if lista is not None:
        datos['ordenesBitget'] = para_planilla(lista)
    cuerpo = json.dumps(datos).encode()
    req = urllib.request.Request(cfg['WEBAPP_URL'], data=cuerpo, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=120) as r:    # Apps Script responde con un 302; urllib lo sigue
        return r.read().decode('utf-8', 'replace')


def probar_anuncios(cfg, ahora):
    """Anuncios de otros en Bitget (comprar USDT con ARS). Solo para ver si la API los da."""
    try:
        datos = pedir(cfg, '/api/v2/p2p/advList', {
            'startTime': ahora - 30 * DIA_MS, 'status': 'online', 'side': 'sell', 'coin': 'USDT', 'fiat': 'ARS',
            'sourceType': 'competitior', 'orderBy': 'price', 'limit': 5})
        print(json.dumps(datos, ensure_ascii=False)[:1500])
    except ErrorBitget as e:
        print('No:', e)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--probar', action='store_true')
    args = ap.parse_args()
    cfg = leer_env()
    faltan = [k for k in ('BITGET_KEY', 'BITGET_SECRET', 'BITGET_PASSPHRASE') if not cfg.get(k)]
    if faltan:
        raise SystemExit('Faltan en ~/.subir-ordenes.env: ' + ', '.join(faltan))
    ahora = int(time.time() * 1000)
    try:
        perfil = pedir(cfg, '/api/v2/p2p/merchantInfo', {}) or {}
        lista = ordenes(cfg, ahora - 180 * DIA_MS, ahora)
    except ErrorBitget as e:
        raise SystemExit('Bitget: %s' % e)
    hitos = calcular(perfil, lista, ahora)

    if args.probar:
        print('=== Tus órdenes P2P de los últimos 6 meses: %d ===' % len(lista))
        for o in sorted(lista, key=creada):
            print('%s  %-4s %8s %s  %s  con: %s' % (
                datetime.datetime.fromtimestamp(creada(o) / 1000).strftime('%d/%m/%Y'),
                o.get('side'), o.get('count'), o.get('coin'), o.get('status'), contraparte(o) or '?'))
        print('\n=== Así irían a Ordenes_P2P (las 5 últimas) ===')
        for o in sorted(para_planilla(lista), key=lambda x: -x['hora'])[:5]:
            print('  %s %s %s %s = %s %s @ %s  %s' % (time.strftime('%d/%m %H:%M', time.localtime(o['hora'] / 1000)),
                  o['tipo'], o['cantidad'], o['activo'], o['total'], o['fiat'], o['precio'], o['estado']))
        print('\n=== Anuncios de otros en Bitget: comprar USDT con ARS ===')
        probar_anuncios(cfg, ahora)
        print('\n=== Números para la tarjeta ===')
        print('Órdenes completadas (30 días): %d de 5' % hitos['ordenes'])
        print('Usuarios distintos (30 días): %d de 5' % hitos['usuarios'])
        print('Tasa de finalización (30 días): %s %% (pide 80 %%)' % hitos['tasa'])
        print('Volumen USDT (6 meses): %.2f de 500' % hitos['volumen'])
        if hitos['alta']:
            print('Alta de la cuenta: %s' % datetime.datetime.fromtimestamp(hitos['alta'] / 1000).strftime('%d/%m/%Y'))
        print('\nMandale todo esto a Claude.')
    else:
        print(time.strftime('%Y-%m-%d %H:%M'), 'Bitget', json.dumps(hitos), '+ %d órdenes ->' % len(lista), subir(cfg, hitos, lista)[:200], flush=True)
