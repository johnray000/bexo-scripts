#!/usr/bin/env python3
"""Prueba sin red bexo_ntfy.py y telefono/escuchar_ntfy.py:  python3 pruebas/probar_ntfy_telefono.py"""
import json
import os
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, 'telefono'))
import bexo_ntfy  # noqa: E402
import escuchar_ntfy as esc  # noqa: E402

bien = n = 0


def ver(nombre, ok, detalle=''):
    global bien, n
    n += 1
    bien += bool(ok)
    print('%s %s%s' % ('BIEN' if ok else 'MAL ', nombre, ' · ' + str(detalle) if detalle else ''))


# bexo_ntfy: sin archivo de tema no manda nada; con tema manda JSON al tema
mandados = []
bexo_ntfy.urllib.request.urlopen = lambda req, timeout=10: mandados.append(json.loads(req.data)) or \
    type('R', (), {'read': lambda self: b''})()
bexo_ntfy.ARCHIVO_TEMA = '/no/existe'
ver('sin ~/.bexo-ntfy no manda', bexo_ntfy.publicar('t', 'x', esperar=True) is False and not mandados)
tmp = tempfile.NamedTemporaryFile('w', delete=False)
tmp.write('bexo-prueba\n')
tmp.close()
bexo_ntfy.ARCHIVO_TEMA = tmp.name
bexo_ntfy.publicar('Binance: me frené ⚠️', 'motivo', 4, esperar=True)
ver('con tema manda al tema con prioridad', mandados and mandados[0]['topic'] == 'bexo-prueba' and
    mandados[0]['priority'] == 4 and mandados[0]['title'] == 'Binance: me frené ⚠️', mandados)

# escuchar_ntfy.procesar
corridos, avisos = [], []
esc.correr_binance = corridos.append
esc.publicar = lambda *a, **k: avisos.append(a)
L = 'https://c2c.binance.com/es-LA/adv?code=1295&monto=5000&pago=PagoMovil&alt=11,22'
ahora = 1_000_000.0
ver('link nuevo → arma', esc.procesar({'message': L, 'time': ahora - 3}, ahora) == 'binance' and corridos == [L])
ver('link viejo (3 min) → ignora', esc.procesar({'message': L, 'time': ahora - 180}, ahora) == 'viejo' and len(corridos) == 1)
# 21/12: el teléfono estaba ocupado. La orden espera su turno y se avisa en su misma notificación
avisos_k = []
esc.publicar = lambda *a, **k: avisos.append(a) or avisos_k.append(k)
LS = L + '&mov=MOV-8&seq=rec-MOV-8'
esc.OCUPADO[0] = 'leyendo los movimientos de Mercantil'
ver('llega mientras está ocupado: avisa ya, en la notificación de esa orden', esc.avisar_ocupado(LS) and
    avisos_k[-1].get('secuencia') == 'rec-MOV-8' and 'ocupado' in avisos[-1][0] or 'Esperando' in avisos[-1][0], avisos[-1])
# 30/12: "sonar" para encontrar el teléfono (botón de la Brújula o a mano desde ntfy)
sonados = []
esc.correr_sonar = sonados.append
ver('"sonar" → suena la alarma de compra', esc.procesar({'message': 'sonar', 'time': ahora - 2}, ahora) == 'sonar' and sonados[-1] == 'compra', sonados)
ver('"sonar venta" → suena la de venta', esc.procesar({'message': 'Sonar Venta', 'time': ahora - 2}, ahora) == 'sonar' and sonados[-1] == 'venta', sonados)
ver('"sonar" viejo (3 min) → no suena', esc.procesar({'message': 'sonar', 'time': ahora - 180}, ahora) == 'viejo' and len(sonados) == 2)
esc.OCUPADO[0] = ''
ver('libre: no avisa nada', not esc.avisar_ocupado(LS))
ver('esperó su turno 3 min (llegó a tiempo) → la arma igual',
    esc.procesar({'message': LS, 'time': ahora - 180}, ahora, recibido=ahora - 178) == 'binance' and corridos[-1] == LS)
ver('esperó más de 5 min → no la arma, avisa con Rearmar en la misma notificación',
    esc.procesar({'message': LS, 'time': ahora - 400}, ahora, recibido=ahora - 398) == 'viejo' and
    avisos_k[-1].get('secuencia') == 'rec-MOV-8' and any(b['label'] == '🔁 Rearmar' for b in avisos_k[-1].get('acciones', [])),
    avisos_k[-1])
ver('mientras arma, el teléfono queda "ocupado" y después se libera',
    esc.OCUPADO[0] == '')
_cb = esc.correr_binance
esc.correr_binance = lambda link: corridos.append(esc.OCUPADO[0])
esc.procesar({'message': LS, 'time': ahora}, ahora)
ver('… y durante la orden dice qué está haciendo', corridos[-1] == 'armando una orden de Binance', corridos[-1])
esc.correr_binance = _cb
esc.publicar = lambda *a, **k: avisos.append(a)
del corridos[1:]   # las de arriba no cuentan para lo que sigue
ver('otra cosa → desconocido', esc.procesar({'message': 'rm -rf /', 'time': ahora}, ahora) == 'desconocido' and
    len(corridos) == 1)
ver('link de otro sitio → desconocido', esc.procesar({'message': 'https://evil.com/?code=1', 'time': ahora}, ahora) ==
    'desconocido')
ver('link con espacios y salto → arma el link limpio',
    esc.procesar({'message': '  ' + L + '\n', 'time': ahora}, ahora) == 'binance' and corridos[-1] == L)
# botones del final del recorrido (Rearmar / FIN)
import urllib.parse  # noqa: E402
FIN = 'https://script.google.com/macros/s/X/exec?p2p=fin&id=MOV-77&k=clave'
LF = L + '&mov=MOV-77&fin=' + urllib.parse.quote(FIN, safe='')
b = bexo_ntfy.botones_orden(LF)
ver('Rearmar: POST del mismo link al tema de comandos', b and b[0]['label'] == '🔁 Rearmar' and
    b[0]['url'] == 'https://ntfy.sh/bexo-prueba-cmd' and b[0]['body'] == LF and b[0]['clear'] is False, b and b[0])
ver('FIN: GET a la dirección que vino en el link', len(b) == 2 and b[1]['label'] == '✅ FIN' and b[1]['url'] == FIN, b)
ver('sin fin= (prueba a mano): solo Rearmar', [x['label'] for x in bexo_ntfy.botones_orden(L)] == ['🔁 Rearmar'])
ver('sin link: sin botones', bexo_ntfy.botones_orden(None) == [])
ver('el link con mov y fin lo acepta el teléfono', esc.procesar({'message': LF, 'time': ahora}, ahora) == 'binance' and
    corridos[-1] == LF)
mandados.clear()
bexo_ntfy.publicar('ORDEN LISTA', 'x', 5, esperar=True, acciones=b)
ver('los botones viajan en el aviso', mandados and [a['label'] for a in mandados[0]['actions']] == ['🔁 Rearmar', '✅ FIN'])
os.unlink(tmp.name)
# "mercantil <id>" (botón 📲 Mercantil): pide los datos a la planilla y corre mercantil_pago.py
import mercantil_pago  # noqa: E402
mercantil_pago.PAGADOS = tempfile.mktemp()
esc.LOG_MERCANTIL = tempfile.mktemp()
llamados, avisos[:] = [], []
esc.correr_mercantil = (lambda orig: (lambda mov: llamados.append(mov) or orig(mov, pedir=pedir_falso, correr=correr_falso)))(esc.correr_mercantil)
DATOS = {'ok': True, 'telefono': '04141234567', 'cedula': '12345678', 'banco': '0105', 'monto': 7500,
         'fin': 'https://script.google.com/macros/s/X/exec?p2p=fin&id=MOV-5&k=c'}
corridas = []
def pedir_falso(mov):
    if mov == 'MOV-ERR':
        raise ValueError('La cuenta del cliente no es un Pago Móvil')
    return DATOS
def correr_falso(args, **k):
    corridas.append(args)
    return type('R', (), {'returncode': 0})()
ver('mercantil <id> → corre el recorrido', esc.procesar({'message': 'mercantil MOV-5', 'time': ahora}, ahora) == 'mercantil'
    and llamados == ['MOV-5'], llamados)
a = corridas and corridas[-1]
ver('con los datos de la planilla, --mov y --fin', a and a[a.index('--telefono') + 1] == '04141234567' and
    a[a.index('--banco') + 1] == '0105' and a[a.index('--monto') + 1] == '7500' and a[a.index('--mov') + 1] == 'MOV-5' and
    a[a.index('--fin') + 1] == DATOS['fin'], a)
esc.procesar({'message': 'mercantil MOV-ERR', 'time': ahora}, ahora)
ver('sin datos: avisa el motivo y no corre nada', len(corridas) == 1 and avisos and
    avisos[-1][0] == 'Mercantil: no pude leer los datos' and 'Pago Móvil' in avisos[-1][1], avisos[-1:])
mercantil_pago.marcar_pagado('MOV-5', '123')
esc.procesar({'message': 'mercantil MOV-5', 'time': ahora}, ahora)
ver('ya pagado: no lo paga de nuevo', len(corridas) == 1 and avisos[-1][0] == 'Mercantil: ese ya lo pagaste', avisos[-1:])
TRANSF = {'ok': True, 'tipo': 'TRANSF', 'cuenta': '01020000000000001234', 'cedula': '12345678', 'titular': 'Ana Pérez',
          'banco': '0102', 'monto': 10000, 'fin': DATOS['fin']}
pedir_viejo = pedir_falso
pedir_falso = lambda mov: TRANSF if mov == 'MOV-T' else pedir_viejo(mov)
esc.procesar({'message': 'mercantil MOV-T', 'time': ahora}, ahora)
a = corridas[-1]
ver('15/12: transferencia → mercantil_transferencia.py con cuenta, cédula, nombre, monto, --mov y --fin',
    a[1].endswith('mercantil_transferencia.py') and a[a.index('--cuenta') + 1] == TRANSF['cuenta'] and
    a[a.index('--nombre') + 1] == 'Ana Pérez' and a[a.index('--cedula') + 1] == '12345678' and
    a[a.index('--monto') + 1] == '10000' and a[a.index('--mov') + 1] == 'MOV-T' and '--telefono' not in a, a)
ver('pago móvil sigue yendo a mercantil_pago.py', corridas[0][1].endswith('mercantil_pago.py'))
ver('mercantil viejo (3 min) → ignora', esc.procesar({'message': 'mercantil MOV-6', 'time': ahora - 180}, ahora) == 'viejo')
anun = []
esc.correr_anuncios = lambda: anun.append(1)
n_av = len(avisos)
ver('anuncios-bybit → manda el estado de los anuncios', esc.procesar({'message': 'anuncios-bybit', 'time': ahora}, ahora) == 'anuncios' and anun == [1])
ver('anuncios-bybit viejo → se tira sin avisar', esc.procesar({'message': 'anuncios-bybit', 'time': ahora - 900}, ahora) == 'viejo' and len(avisos) == n_av and anun == [1])
ver('mercantil con cosas raras → desconocido',
    esc.procesar({'message': 'mercantil MOV-5; rm -rf /', 'time': ahora}, ahora) == 'desconocido')
def _motivo_env():
    try:
        esc.pedir_datos_pm('X', cfg={})
    except ValueError as e:
        return 'subir-ordenes.env' in str(e)
    return False


ver('pedir_datos_pm sin ~/.subir-ordenes.env: motivo claro', _motivo_env())

# telefono/reenviar_tarjeta.py
import reenviar_tarjeta as rt  # noqa: E402
def abrir_falso(resp):
    def f(req, timeout=0):
        abrir_falso.cuerpo = json.loads(req.data)
        return type('R', (), {'read': lambda self: json.dumps(resp).encode(), '__enter__': lambda self: self,
                              '__exit__': lambda self, *a: False})()
    return f
CFG = {'WEBAPP_URL': 'https://script.google.com/macros/s/X/exec', 'ORDENES_TOKEN': 'tok'}
r = rt.reenviar(CFG, abrir_falso({'ok': True, 'msg': 'Tarjeta reenviada: Riki · 50.000 ARS · 12:40'}))
ver('reenviar tarjeta: pide con el token y muestra el resultado', r == '✅ Tarjeta reenviada: Riki · 50.000 ARS · 12:40' and
    abrir_falso.cuerpo == {'reenviarTarjeta': True, 'token': 'tok', 'cuantas': 1}, r)
rt.reenviar(CFG, abrir_falso({'ok': True, 'msg': 'x'}), cuantas=2)
ver('reenviar 2: pide las dos', abrir_falso.cuerpo.get('cuantas') == 2)
ver('el número de la línea de comandos: 1 a 5', [rt.cuantas_de([]), rt.cuantas_de(['2']), rt.cuantas_de(['9']), rt.cuantas_de(['x'])] == [1, 2, 5, 1])
ver('reenviar sin pendientes: lo dice', rt.reenviar(CFG, abrir_falso({'ok': False, 'msg': 'No hay comprobantes en ARS sin confirmar.'})).startswith('⚠️ No hay'))
ver('reenviar sin ~/.subir-ordenes.env: motivo claro', 'subir-ordenes.env' in rt.reenviar({}))

# reparto: "mercantil MOV-5#2" → pide ese pago y pasa --partes
DATOS['partes'] = 2
corridas[:] = []
mercantil_pago.PAGADOS = tempfile.mktemp()
ver('mercantil <id>#2 → corre el pago 2 con --partes', esc.procesar({'message': 'mercantil MOV-5#2', 'time': ahora}, ahora) == 'mercantil'
    and corridas and corridas[-1][corridas[-1].index('--mov') + 1] == 'MOV-5#2' and corridas[-1][corridas[-1].index('--partes') + 1] == '2',
    corridas[-1:] and corridas[-1][-6:])

# 3/12: el teléfono se queda sin red un momento → reintenta la lectura antes de avisar
_orig = esc.urllib.request.urlopen
intentos = []
class _R:
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def read(self): return json.dumps({'ok': True, 'monto': 1}).encode()
def _sin_red(n_fallas):
    def f(req, timeout=60):
        intentos.append(1)
        if len(intentos) <= n_fallas: raise OSError('[Errno 101] Network is unreachable')
        return _R()
    return f
esc.ESPERAS_RED = (0, 0)
esc.urllib.request.urlopen = _sin_red(2)
cfg_ok = {'WEBAPP_URL': 'https://x', 'ORDENES_TOKEN': 't'}
ver('sin red 2 veces: al tercer intento lee los datos', esc.pedir_datos_pm('M', cfg_ok).get('ok') and len(intentos) == 3, len(intentos))
intentos.clear()
esc.urllib.request.urlopen = _sin_red(5)
try:
    esc.pedir_datos_pm('M', cfg_ok); ok = False; motivo = ''
except ValueError as e:
    ok = 'reintentando 2 veces' in str(e); motivo = str(e)
ver('sin red siempre: avisa después de 3 intentos', ok and len(intentos) == 3, motivo)
esc.urllib.request.urlopen = _orig

# 20/12: dos escuchando a la vez armaban la misma orden dos veces. El nuevo corta al viejo y se queda solo.
import subprocess as _sp, tempfile as _tf, time  # noqa: E401,E402
_cand = _tf.mktemp()
_viejo = _sp.Popen([sys.executable, '-c', 'import sys, time; sys.path.insert(0, %r); import escuchar_ntfy as e; '
                    'c = e.quedarme_solo(%r); time.sleep(30)' % (os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'telefono'), _cand)])
for _ in range(50):
    time.sleep(0.1)
    if open(_cand).read().strip() == str(_viejo.pid):
        break
_f = esc.quedarme_solo(_cand, espera_s=5)
ver('arranca otro escuchando: corta al viejo y se queda con el candado',
    _viejo.wait(timeout=5) is not None and open(_cand).read().strip() == str(os.getpid()))
_f.close()

# 23/12: reparto en 4: al terminar un pago, "▶ Pago N" arranca el siguiente (la tarjeta solo muestra 2)
import mercantil_pago  # noqa: E402
_t = bexo_ntfy.tema
bexo_ntfy.tema = lambda: 'bexo-prueba'
bs = mercantil_pago.botones('MOV-7#2', '', faltan=[3, 4])
ver('pago 2 de 4 hecho: botón ▶ Pago 3 al tema de comandos', bs and bs[0]['label'] == '▶ Pago 3' and
    bs[0]['body'] == 'mercantil MOV-7#3' and bs[0]['url'].endswith('-cmd'), bs)
ver('sin pagos pendientes no hay ▶', not any('▶' in b['label'] for b in mercantil_pago.botones('MOV-7#4', 'https://x/fin')))
bexo_ntfy.tema = _t
print('%d de %d bien' % (bien, n))
sys.exit(0 if bien == n else 1)
