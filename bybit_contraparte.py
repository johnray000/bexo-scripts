#!/usr/bin/env python3
"""Ficha de la contraparte de cada orden nueva de Bybit: negativos, positivos, antigüedad y últimos 30 días.

La app de Bybit a veces no muestra los reviews, así que cuando entra una orden la alarma (alerta_compras.py) pide los
datos de la contraparte a la API P2P (/v5/p2p/user/order/personal/info, misma key de solo lectura) y deja una
notificación aparte con un semáforo:
  🔴 cuenta bloqueada, de menos de 30 días, o 3+ negativos que son más del 2 % de sus reviews
  🟡 algún negativo, menos de 90 % completadas en 30 días o menos de 20 órdenes en total
  🟢 lo demás
Se acuerda de cada contraparte en ~/.bybit_contrapartes.json (no va al repo): cuántas órdenes tuvo con vos y cuántos
negativos tenía la última vez. Si le subieron los negativos desde entonces, lo dice.
La API da solo los números de los reviews, no el texto: el botón VER PERFIL abre su perfil en la web de Bybit.

  python bybit_contraparte.py                 # lista las contrapartes que ya viste (las de más negativos primero)
  python bybit_contraparte.py --buscar juan   # busca por apodo en esa lista
  python bybit_contraparte.py --probar        # ficha de la contraparte de tu última orden, con la respuesta cruda
"""
import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

MEMORIA = os.path.expanduser('~/.bybit_contrapartes.json')
PERFIL = 'https://www.bybit.com/fiat/trade/otc/profile/%s/USDT/USD/item'
DIA_S = 24 * 3600


def _num(v, defecto=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return defecto


def _porcentaje(v):
    """Bybit a veces da 98 y a veces 0.98: siempre devuelve 0-100, o None si no vino."""
    if v in (None, ''):
        return None
    p = _num(v, None)
    if p is None:
        return None
    return p * 100 if p <= 1 else p


def ficha(info):
    """Lo que importa de la respuesta de Bybit, con nombres nuestros."""
    buenos, malos = int(_num(info.get('goodAppraiseCount'))), int(_num(info.get('badAppraiseCount')))
    return {
        'apodo': info.get('nickName') or '?',
        'negativos': malos,
        'positivos': buenos,
        'positivos_pct': _porcentaje(info.get('goodAppraiseRate')),
        'dias_cuenta': int(_num(info.get('accountCreateDays'), -1)),
        'dias_opera': int(_num(info.get('firstTradeDays'), -1)),
        'ordenes_30d': int(_num(info.get('recentFinishCount'))),
        'completadas_30d': _porcentaje(info.get('recentRate')),
        'ordenes_total': int(_num(info.get('totalFinishCount'))),
        'usdt_30d': _num(info.get('recentTradeAmount')),
        'paga_min': _num(info.get('averageTransferTime'), None),
        'libera_min': _num(info.get('averageReleaseTime'), None),
        'kyc': ('%s %s' % (info.get('kycLevel') or '', info.get('kycCountryCode') or '')).strip(),
        'bloqueada': str(info.get('blocked') or 'N').upper() not in ('N', '0', 'FALSE', ''),
    }


def semaforo(f):
    """('🔴'|'🟡'|'🟢', motivo corto)."""
    reviews = f['negativos'] + f['positivos']
    if f['bloqueada']:
        return '🔴', 'cuenta BLOQUEADA por Bybit'
    if 0 <= f['dias_cuenta'] < 30:
        return '🔴', 'cuenta de %d días' % f['dias_cuenta']
    if f['negativos'] >= 3 and reviews and f['negativos'] / reviews > 0.02:
        return '🔴', '%d negativos' % f['negativos']
    if f['negativos']:
        return '🟡', '%d negativo%s' % (f['negativos'], 's' if f['negativos'] > 1 else '')
    if f['completadas_30d'] is not None and f['ordenes_30d'] and f['completadas_30d'] < 90:
        return '🟡', 'completa %d %% en 30 días' % f['completadas_30d']
    if f['ordenes_total'] < 20:
        return '🟡', 'solo %d órdenes en total' % f['ordenes_total']
    return '🟢', 'sin negativos'


def antiguedad(dias):
    if dias < 0:
        return '?'
    if dias < 60:
        return '%d días' % dias
    if dias < 730:
        return '%d meses' % (dias // 30)
    anios, meses = dias // 365, (dias % 365) // 30
    return '%d años' % anios + (' %d meses' % meses if meses else '')


def _miles(n):
    return '{:,}'.format(int(n)).replace(',', '.')


def texto(f, conocido=None):
    """Líneas de la notificación. `conocido`: lo que ya sabíamos de esta contraparte (de la memoria)."""
    pct = ' (%s %%)' % ('%.1f' % f['positivos_pct']).replace('.', ',') if f['positivos_pct'] is not None else ''
    lineas = ['👎 %d negativos · 👍 %s%s' % (f['negativos'], _miles(f['positivos']), pct)]
    if conocido and f['negativos'] > conocido.get('negativos', 0):
        lineas.append('⚠️ +%d negativos desde el %s' % (f['negativos'] - conocido.get('negativos', 0),
                                                        time.strftime('%d/%m', time.localtime(conocido.get('visto', 0)))))
    lineas.append('Cuenta: %s · opera hace %s' % (antiguedad(f['dias_cuenta']), antiguedad(f['dias_opera'])))
    l30 = '30 días: %d órdenes' % f['ordenes_30d']
    if f['completadas_30d'] is not None:
        l30 += ' · %d %% completadas' % round(f['completadas_30d'])
    if f['usdt_30d']:
        l30 += ' · %s USDT' % _miles(f['usdt_30d'])
    lineas.append(l30)
    tiempos = []
    if f['paga_min']:
        tiempos.append('paga en ~%d min' % round(f['paga_min']))
    if f['libera_min']:
        tiempos.append('libera en ~%d min' % round(f['libera_min']))
    if tiempos:
        lineas.append(' · '.join(tiempos).capitalize())
    if conocido and conocido.get('ordenes'):
        k = len(conocido['ordenes'])
        lineas.append('Con vos: %d orden%s antes (la última el %s)' % (
            k, '' if k == 1 else 'es', time.strftime('%d/%m', time.localtime(conocido.get('visto', 0)))))
    else:
        lineas.append('Primera vez que opera con vos')
    return lineas


def leer_memoria():
    try:
        with open(MEMORIA) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def guardar_memoria(mem):
    tmp = MEMORIA + '.tmp'
    with open(tmp, 'w') as fh:
        json.dump(mem, fh, ensure_ascii=False)
    os.replace(tmp, MEMORIA)


def pedir_info(cfg, detalle):
    """Respuesta cruda de Bybit sobre la contraparte de la orden (detalle = /v5/p2p/order/info)."""
    import bybit_ordenes
    return bybit_ordenes.pedir(cfg, '/v5/p2p/user/order/personal/info',
                               {'originalUid': str(detalle.get('targetUserId')), 'orderId': str(detalle.get('id'))})


def avisar(cfg, detalle, notificar=True, info=None):
    """Arma la ficha de la contraparte de esta orden, la muestra como notificación y la anota en la memoria.
    Devuelve (ficha, líneas) o None si la orden no trae contraparte."""
    uid = str(detalle.get('targetUserId') or '')
    if not uid:
        return None
    if info is None:
        info = pedir_info(cfg, detalle)
    f = ficha(info)
    if f['apodo'] == '?':
        f['apodo'] = detalle.get('targetNickName') or '?'
    mem = leer_memoria()
    conocido = mem.get(uid)
    orden = str(detalle.get('id') or '')
    antes = dict(conocido, ordenes=[o for o in conocido.get('ordenes', []) if o != orden]) if conocido else None
    color, motivo = semaforo(f)
    lineas = texto(f, antes)
    if notificar:
        mascara = detalle.get('targetUserMaskId')
        cmd = ['termux-notification', '--id', 'ficha' + orden[-6:],
               '--title', '%s Bybit · %s · %s' % (color, f['apodo'], motivo),
               '--content', '\n'.join(lineas), '--icon', 'person', '--priority', 'high']
        if mascara:
            link = PERFIL % mascara
            cmd += ['--action', 'termux-open-url %s' % link,
                    '--button1', 'VER PERFIL', '--button1-action', 'termux-open-url %s' % link]
        subprocess.run(cmd, check=False)
        if color == '🔴':
            subprocess.run(['termux-tts-speak', '-s', 'ALARM', 'Ojo con %s en Bybit: %s' % (f['apodo'], motivo)],
                           check=False)
    registro = dict(conocido or {}, apodo=f['apodo'], negativos=f['negativos'], positivos=f['positivos'],
                    dias_cuenta=f['dias_cuenta'], visto=int(time.time()), mascara=detalle.get('targetUserMaskId') or '')
    registro['ordenes'] = sorted(set((conocido or {}).get('ordenes', [])) | {orden})[-50:]
    mem[uid] = registro
    guardar_memoria(mem)
    return f, lineas


def ya_mostrada(detalle):
    """True si la ficha de esta orden ya salió (así al reiniciar la alarma no se repite)."""
    r = leer_memoria().get(str(detalle.get('targetUserId') or ''))
    return bool(r) and str(detalle.get('id') or '') in r.get('ordenes', [])


def listar(buscar=''):
    mem = leer_memoria()
    filas = [r for r in mem.values() if buscar.lower() in (r.get('apodo') or '').lower()]
    if not filas:
        print('Todavía no hay contrapartes anotadas' + (' con "%s"' % buscar if buscar else '') +
              ' (se anotan solas cuando entra una orden de Bybit).')
        return
    filas.sort(key=lambda r: (-r.get('negativos', 0), -r.get('visto', 0)))
    print('%-22s %5s %7s %8s %6s  %s' % ('Apodo', 'Neg', 'Pos', 'Cuenta', 'Conv.', 'Última vez'))
    for r in filas:
        print('%-22s %5d %7s %8s %6d  %s' % ((r.get('apodo') or '?')[:22], r.get('negativos', 0),
                                            _miles(r.get('positivos', 0)), antiguedad(r.get('dias_cuenta', -1)),
                                            len(r.get('ordenes', [])), time.strftime('%d/%m %H:%M', time.localtime(r.get('visto', 0)))))


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--buscar', default='')
    ap.add_argument('--probar', action='store_true')
    args = ap.parse_args()
    if not args.probar:
        listar(args.buscar)
        sys.exit(0)
    import bybit_ordenes
    from subir_ordenes import leer_env
    cfg = leer_env()
    r = bybit_ordenes.pedir(cfg, '/v5/p2p/order/simplifyList', {'page': 1, 'size': 1})
    items = r.get('items') or []
    if not items:
        raise SystemExit('No hay órdenes de Bybit para probar')
    detalle = bybit_ordenes.pedir(cfg, '/v5/p2p/order/info', {'orderId': str(items[0].get('id'))})
    info = pedir_info(cfg, detalle)
    print('Respuesta de Bybit (contraparte de tu última orden):')
    print(json.dumps(info, ensure_ascii=False, indent=1))
    hecho = avisar(cfg, detalle, notificar=True, info=info)
    if hecho:
        f, lineas = hecho
        color, motivo = semaforo(f)
        print('\n%s %s · %s' % (color, f['apodo'], motivo))
        print('\n'.join(lineas))
        if detalle.get('targetUserMaskId'):
            print('\nLink del perfil (fijate si abre bien):', PERFIL % detalle['targetUserMaskId'])
