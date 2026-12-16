#!/usr/bin/env python3
"""Ficha de la contraparte de cada orden nueva de Bybit: negativos, positivos, antigüedad y últimos 30 días.

La app de Bybit a veces no muestra los reviews, así que cuando entra una orden la alarma (alerta_compras.py) pide los
datos de la contraparte a la API P2P (/v5/p2p/user/order/personal/info, misma key de solo lectura) y deja una
notificación aparte por ntfy (sin voz), de 2 líneas y con el botón 👎 VER NEGATIVOS (abre su perfil en la web de Bybit).
Si no está ~/.bexo-ntfy, sale como notificación de Termux.
Semáforo:
  🔴 cuenta bloqueada, de menos de 30 días, o 3+ negativos que son más del 2 % de sus reviews
  🟡 algún negativo, menos de 90 % completadas en 30 días o menos de 20 órdenes en total
  🟢 lo demás
Se acuerda de cada contraparte en ~/.bybit_contrapartes.json (no va al repo): cuántas órdenes tuvo con vos y cuántos
negativos tenía la última vez. Si le subieron los negativos desde entonces, lo dice.
La API da solo los números de los reviews, no el texto: el texto se lee con el botón.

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
import bexo_ntfy  # noqa: E402

MEMORIA = os.path.expanduser('~/.bybit_contrapartes.json')
PERFIL = 'https://www.bybit.com/fiat/trade/otc/profile/%s/USDT/USD/item'
DIA_S = 24 * 3600
VER_NEGATIVOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'telefono', 'ver_negativos.sh')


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
    return '%d años' % (dias // 365)


def _miles(n):
    return '{:,}'.format(int(n)).replace(',', '.')


def titulo(f):
    """'🟡 PepeUY · 👎 2 negativos' (+ el motivo si el semáforo es por otra cosa)."""
    color, motivo = semaforo(f)
    t = '%s %s · 👎 %d negativo%s' % (color, f['apodo'], f['negativos'], '' if f['negativos'] == 1 else 's')
    return t if 'negativo' in motivo or color == '🟢' else '%s · %s' % (t, motivo)


def texto(f, conocido=None):
    """Las 2 líneas de la tarjeta. `conocido`: lo que ya sabíamos de esta contraparte (de la memoria)."""
    l1 = '👍 %s · cuenta %s · 30 d: %d órdenes' % (_miles(f['positivos']), antiguedad(f['dias_cuenta']), f['ordenes_30d'])
    if f['completadas_30d'] is not None and f['ordenes_30d']:
        l1 += ' %d %%' % round(f['completadas_30d'])
    k = len(conocido.get('ordenes', [])) if conocido else 0
    l2 = 'Primera vez con vos' if not k else ('%d vez' % k if k == 1 else '%d veces' % k) + ' con vos'
    if conocido and f['negativos'] > conocido.get('negativos', 0):
        l2 += ' · ⚠️ +%d negativos nuevos' % (f['negativos'] - conocido.get('negativos', 0))
    return [l1, l2]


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
    lineas = texto(f, antes)
    if notificar:
        mascara = detalle.get('targetUserMaskId')
        link = PERFIL % mascara if mascara else ''
        if link:
            print(time.strftime('%Y-%m-%d %H:%M'), 'ficha Bybit', f['apodo'], link, flush=True)
        # Por ntfy: su botón "view" abre el link desde la app ntfy, que Android sí deja abrir pantallas.
        # Un botón de termux-notification corre en segundo plano y Android no lo deja abrir el navegador.
        acciones = [{'action': 'view', 'label': '👎 VER NEGATIVOS', 'url': link, 'clear': False}] if link else []
        if bexo_ntfy.publicar(titulo(f), '\n'.join(lineas), prioridad=4, acciones=acciones, click=link, esperar=True):
            notificar = False
    if notificar:
        cmd = ['termux-notification', '--id', 'ficha' + orden[-6:],
               '--title', titulo(f),
               '--content', '\n'.join(lineas), '--icon', 'person', '--priority', 'high']
        if link:
            abrir = 'sh %s %s' % (VER_NEGATIVOS, link)
            cmd += ['--action', abrir, '--button1', '👎 VER NEGATIVOS', '--button1-action', abrir]
        subprocess.run(cmd, check=False)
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
        print('\n' + titulo(f))
        print('\n'.join(lineas))
        if detalle.get('targetUserMaskId'):
            print('\nLink del perfil (fijate si abre bien):', PERFIL % detalle['targetUserMaskId'])
