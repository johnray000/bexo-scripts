#!/usr/bin/env python3
"""Prueba sin red la ficha de contraparte de Bybit y su paso por la alarma:  python3 pruebas/probar_bybit_contraparte.py"""
import os
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
import alerta_compras as ac  # noqa: E402
import bybit_contraparte as bc  # noqa: E402
import bybit_ordenes as bo  # noqa: E402

bien = n = 0


def ver(nombre, ok, detalle=''):
    global bien, n
    n += 1
    bien += bool(ok)
    print('%s %s%s' % ('BIEN' if ok else 'MAL ', nombre, ' · ' + str(detalle) if detalle else ''))


comandos = []
bc.subprocess.run = ac.subprocess.run = lambda cmd, **k: comandos.append(cmd)
bc.MEMORIA = os.path.join(tempfile.mkdtemp(), 'mem.json')
bc.bexo_ntfy.ARCHIVO_TEMA = '/no/existe'   # sin ntfy: notificación de Termux

INFO = {'nickName': 'PepeUY', 'goodAppraiseCount': 340, 'badAppraiseCount': 2, 'goodAppraiseRate': '99.41',
        'accountCreateDays': 820, 'firstTradeDays': 400, 'recentFinishCount': 85, 'recentRate': 97,
        'totalFinishCount': 900, 'recentTradeAmount': '12345.6', 'averageTransferTime': '4.2',
        'averageReleaseTime': '1.8', 'kycLevel': 2, 'kycCountryCode': 'UY', 'blocked': 'N'}
DET = {'id': '1999000111222333', 'targetUserId': '777', 'targetNickName': 'PepeUY', 'targetUserMaskId': 'abc123'}

# Semáforo
f = bc.ficha(INFO)
ver('2 negativos de 342 es amarillo', bc.semaforo(f)[0] == '🟡', bc.semaforo(f))
ver('bloqueada es rojo', bc.semaforo(bc.ficha(dict(INFO, blocked='Y')))[0] == '🔴')
ver('cuenta nueva es rojo', bc.semaforo(bc.ficha(dict(INFO, accountCreateDays=10)))[0] == '🔴')
ver('5 negativos de 100 es rojo', bc.semaforo(bc.ficha(dict(INFO, goodAppraiseCount=95, badAppraiseCount=5)))[0] == '🔴')
ver('3 negativos de 3000 es amarillo', bc.semaforo(bc.ficha(dict(INFO, goodAppraiseCount=2997, badAppraiseCount=3)))[0] == '🟡')
ver('sin negativos es verde', bc.semaforo(bc.ficha(dict(INFO, badAppraiseCount=0)))[0] == '🟢')
ver('tasa 0.97 se lee como 97 %', bc.ficha(dict(INFO, recentRate='0.97'))['completadas_30d'] == 97)
ver('2 años', bc.antiguedad(820) == '2 años', bc.antiguedad(820))

# Primera orden: notificación con botón al perfil, sin voz (amarillo)
f, lineas = bc.avisar({}, DET, info=INFO)
noti = comandos[-1]
ver('notificación con título', noti[0] == 'termux-notification' and '🟡 PepeUY · 👎 2 negativos' in noti, noti[4])
ver('dice primera vez', 'Primera vez con vos' in lineas)
ver('solo 2 líneas', len(lineas) == 2, lineas)
ver('botón VER NEGATIVOS con el link', '👎 VER NEGATIVOS' in noti and 'sh %s %s' % (bc.VER_NEGATIVOS, bc.PERFIL % 'abc123') in noti)
ver('cero voz', not any(c[0] == 'termux-tts-speak' for c in comandos))
ver('quedó anotada', bc.ya_mostrada(DET))
print('   ' + noti[4] + '\n   ' + noti[6].replace('\n', '\n   '))

# Segunda orden, le subieron los negativos a 5: rojo, habla y avisa el aumento
comandos.clear()
det2 = dict(DET, id='1999000111222999')
f, lineas = bc.avisar({}, det2, info=dict(INFO, badAppraiseCount=5, goodAppraiseCount=200))
ver('rojo tampoco habla', not any(c[0] == 'termux-tts-speak' for c in comandos))
ver('rojo en el título', comandos[-1][4].startswith('🔴 PepeUY · 👎 5 negativos'), comandos[-1][4])
ver('avisa +3 negativos', any('+3 negativos nuevos' in l for l in lineas), lineas)
ver('cuenta 1 vez antes', lineas[1].startswith('1 vez con vos'), lineas)
print('   ' + comandos[-1][4] + '\n   ' + comandos[-1][6].replace('\n', '\n   '))
ver('cuenta nueva: motivo en el título', bc.titulo(bc.ficha(dict(INFO, badAppraiseCount=0, accountCreateDays=10))) ==
    '🔴 PepeUY · 👎 0 negativos · cuenta de 10 días')
ver('la memoria tiene las 2 órdenes', len(bc.leer_memoria()['777']['ordenes']) == 2)

# Por la alarma: una ficha por orden, aunque la vuelta se repita; si falla, reintenta y a las 3 la deja
comandos.clear()
pedidos = []
bc.pedir_info = lambda cfg, d: pedidos.append(d['id']) or INFO
bo._detalles.clear()
bo._detalles['555'] = {'id': '555', 'targetUserId': '888'}
est = ac.Estado()
pend = [{'orderNumber': '555'}]
ac.fichas_bybit({}, est, pend)
ac.fichas_bybit({}, est, pend)
ver('una sola ficha por orden', pedidos == ['555'], pedidos)
est2 = ac.Estado()
ac.fichas_bybit({}, est2, pend)
ver('al reiniciar la alarma no se repite', pedidos == ['555'], pedidos)
bo._detalles['556'] = {'id': '556', 'targetUserId': '999'}


def falla(cfg, d):
    raise SystemExit('Bybit 10001: x')


bc.pedir_info = falla
pend = [{'orderNumber': '556'}]
for _ in range(4):
    ac.fichas_bybit({}, est, pend)
ver('falla 3 veces y la deja', est.fallos_ficha.get('556') == 3 and '556' in est.fichas, est.fallos_ficha)
ac.fichas_bybit({}, est, [])
ver('orden terminada se olvida', not est.fichas and not est.fallos_ficha)

# Con ntfy: va por ntfy con botón view y click al perfil, y no sale la de Termux
import json  # noqa: E402
tema = tempfile.NamedTemporaryFile('w', delete=False)
tema.write('bexo-prueba')
tema.close()
bc.bexo_ntfy.ARCHIVO_TEMA = tema.name
ntfy = []
bc.bexo_ntfy.urllib.request.urlopen = lambda req, timeout=10: ntfy.append(json.loads(req.data)) or \
    type('R', (), {'read': lambda self: b''})()
comandos.clear()
bc.avisar({}, dict(DET, id='1999000111222444'), info=INFO)
m = ntfy[-1] if ntfy else {}
ver('ficha por ntfy', m.get('title', '').startswith('🟡 PepeUY · 👎 2 negativos'), m.get('title'))
ver('botón view VER NEGATIVOS', (m.get('actions') or [{}])[0].get('action') == 'view' and
    m['actions'][0]['label'] == '👎 VER NEGATIVOS' and m['actions'][0]['url'] == bc.PERFIL % 'abc123', m.get('actions'))
ver('tocar la notificación abre el perfil', m.get('click') == bc.PERFIL % 'abc123')
ver('sin notificación de Termux ni voz', not any(c[0] in ('termux-notification', 'termux-tts-speak') for c in comandos), comandos)

# Lista por consola
bc.listar()
bc.listar('pepe')

print('\n%d de %d bien' % (bien, n))
sys.exit(0 if bien == n else 1)
