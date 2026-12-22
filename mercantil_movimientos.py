#!/usr/bin/env python3
"""Lee los movimientos de Mercantil Móvil Personas por ADB y los coteja con tus remesas y tus órdenes P2P en VES.

Solo LEE: no toca Tpago, Transferencias ni nada que mueva plata. Lo único que hacés vos es poner la huella.

  python ~/bexo-scripts/mercantil_movimientos.py              # lee lo nuevo, manda a la planilla y avisa
  python ~/bexo-scripts/mercantil_movimientos.py --dias 15    # relee 15 días (no duplica)
  python ~/bexo-scripts/mercantil_movimientos.py --probar     # lee y muestra, sin mandar nada
  python ~/bexo-scripts/mercantil_movimientos.py --desde 15/12/2026 --hasta 17/12/2026   # además, esos días con la lupa

Normalmente no se corre a mano: lo lanza el botón "Leer Mercantil" de la Brújula (o "🔁 Cotejar de nuevo" de su
aviso en ntfy), que manda "cotejar-mercantil" al tema de comandos que escucha telefono/escuchar_ntfy.py.

Qué hace:
  1. Entra a Mercantil con tu huella (entrar() de mercantil_pago.py) y lee el saldo de cada Cuenta Corriente.
  2. Abre cada cuenta ("Detalle de tu cuenta", grabación del 21/12) y va bajando por sus movimientos: descripción,
     fecha y monto (+ entra, − sale), hasta donde llegó la última vez. La app muestra solo los últimos ~30: si no
     alcanzan, lo que falta se busca con la lupa, día por día y por separado entradas y salidas (grabación del 21/12 a la
     noche; john: "al ser muchos a veces no entra" el rango entero).
     De cada entrada nueva abre el detalle: referencia, hora y quién la mandó (columnas "Ordenante"… de la hoja). Lo ya
     abierto queda en ~/.mercantil_detalles.json y no se vuelve a abrir.
  3. Sube las órdenes de Binance y Bybit y manda todo a la planilla (doPost {movsMercantil}, 27_CotejoMercantil.gs) junto con ~/.mercantil_pagados (los
     pagos hechos desde el teléfono: comprobante, día y monto). La planilla explica cada movimiento y devuelve el resumen.
     Lee las dos cuentas: lo que pasa de una a la otra (recargar la de las transferencias) se empareja y no cuenta
     como entrada ni salida.
  4. Avisa en ntfy, en una sola notificación: con cuánto arrancaste hoy, qué entró, qué salió y cuánto te queda.
Hasta dónde lee: la primera vez, 7 días. Después, hasta el día del último movimiento anotado de cada cuenta, que queda
marcado en ~/.mercantil_ultimo.json. Ese día se relee entero porque el banco puede sumarle movimientos; la planilla no
duplica. La marca avanza recién cuando la planilla confirmó que los guardó.
El aviso es del día de hoy; el histórico de la Brújula, de los últimos 30 días, con lo ya anotado.
Siempre deja una copia en Descargas/mercantil_movimientos.csv (tiene tus montos: no va al repo).
"""
import argparse
import csv
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mercantil_pago as mp  # noqa: E402

RAIZ = os.path.dirname(os.path.abspath(__file__))
DESCARGAS = os.path.expanduser('~/storage/downloads')
CSV = os.path.join(DESCARGAS, 'mercantil_movimientos.csv')
ENV = os.path.expanduser('~/.subir-ordenes.env')
MARCA = os.path.expanduser('~/.mercantil_ultimo.json')
TOPE = os.path.expanduser('~/.mercantil_tope.json')            # los primeros de la última lista de cada cuenta
DETALLES = os.path.expanduser('~/.mercantil_detalles.json')    # lo leído en el detalle de cada entrada
DIAS = 7                    # la primera lectura y el período del resumen
MAX_DIAS_LUPA = 10          # por cuenta y por vez: cada día son dos búsquedas de ~40 s
LISTA_LLENA = 25            # con menos movimientos que estos, la lista es todo lo que hay (muestra hasta 30)
MAX_PANTALLAS = 150         # por cuenta: si después de bajar tanto no llegó a la fecha, corta y avisa
FECHA = re.compile(r'^(\d{2})/(\d{2})/(\d{4})$')
MONTO = re.compile(r'^(-)?\s*(\d{1,3}(?:\.\d{3})*,\d{2})$')
# La tarjeta de arriba queda fija y se mueve solo la lista (y de 1150 a 2050 en 1080x2400; cada movimiento mide 200).
# Se desliza despacio y corto, para que siempre queden movimientos ya leídos con los que enganchar.
DESLIZAR = (1900, 1400, 1200)   # desde y, hasta y, ms
SALTO = DESLIZAR[0] - DESLIZAR[1]
PASO_CORTO = 150


# ---------- leer la pantalla (sin teléfono: se prueba con pruebas/probar_mercantil_movimientos.py) ----------
def fecha_de(t):
    m = FECHA.match((t or '').strip())
    try:
        return datetime(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None
    except ValueError:
        return None


def monto_de(t):
    """'-1.500,00' → -1500.0; None si no es un monto."""
    m = MONTO.match((t or '').strip())
    if not m:
        return None
    v = float(m.group(2).replace('.', '').replace(',', '.'))
    return -v if m.group(1) else v


def leer_lista(ns):
    """Movimientos enteros de la pantalla, de arriba abajo: [{f, monto, desc, y}]. Cada uno son tres renglones seguidos:
    descripción, fecha y monto. Los cortados por el borde se saltean: aparecen enteros en otra pantalla."""
    # el rótulo de la búsqueda ("Ingresos | 20/12/2026 - 21/12/2026") está fijo justo arriba: no es una descripción
    ns = sorted((n for n in ns if n.t and not re.match(r'(Ingresos|Egresos) \||Búsqueda por:', n.t)), key=lambda n: n.y)
    filas = []
    for d, f, m in zip(ns, ns[1:], ns[2:]):
        fecha, monto = fecha_de(f.t), monto_de(m.t)
        if fecha is None or monto is None or fecha_de(d.t) is not None or monto_de(d.t) is not None:
            continue
        if f.y - d.y > 90 or m.y - f.y > 90:
            continue
        filas.append({'f': fecha, 'monto': monto, 'desc': d.t.strip(), 'y': m.y})
    return filas


def igual(a, b):
    return (a['f'], a['monto'], a['desc']) == (b['f'], b['monto'], b['desc'])


def cuanto_deslizar(ns, filas):
    """Cuánto avanzar para que el último movimiento a la vista siga entero después (con qué enganchar). Si los que se ven se
    repiten de forma que, corriéndose menos de lo pedido (llega al final), no se sabría cuánto se corrió, se avanza menos de
    un movimiento por vez."""
    if not filas:
        return SALTO
    arriba = 1269 if mp.hay(ns, 'Búsqueda por:') else 1150          # donde empieza la lista en cada pantalla
    salto = max(PASO_CORTO, min(SALTO, filas[-1]['y'] - 116 - arriba - 100))
    n = len(filas)
    for m in range(1, min(n - 1, (salto + 80) // 200) + 1):
        if any(all(igual(a, b) for a, b in zip(filas[k:], filas[m:])) for k in range(m)):
            return PASO_CORTO
    return salto


def enganchar(todas, nuevas, salto=SALTO):
    """Suma a todas (lo leído, con la y que tenía en la última pantalla) lo nuevo de la pantalla siguiente. Hay
    movimientos idénticos el mismo día (dos comisiones iguales): no se comparan por contenido solo, también tiene que
    coincidir cuánto se corrió la lista (salto: cuánto se deslizó). Devuelve cuánto se corrió, o None si no engancha (se saltearía alguno)."""
    if not todas:
        todas.extend(nuevas)
        return SALTO
    opciones = []
    for p in range(len(todas)):
        pares = list(zip(todas[p:], nuevas))
        if not all(igual(a, b) for a, b in pares):
            continue
        corridas = [a['y'] - b['y'] for a, b in pares]
        if max(corridas) - min(corridas) <= 40 and (-5 <= corridas[0] <= 190 if salto <= PASO_CORTO else -40 <= corridas[0] <= salto + 250):
            opciones.append((abs(corridas[0] - salto) + (1000 if corridas[0] > salto + 80 else 0), p, corridas[0]))
    if not opciones:
        return None
    # La pantalla quedó igual (final de la lista): no se movió, aunque los repetidos también calcen corridos.
    _, p, corrida = next((o for o in opciones if abs(o[2]) <= 5), None) or min(opciones)
    for f in todas:
        f['y'] -= corrida
    for i, f in enumerate(nuevas):
        if p + i < len(todas):
            todas[p + i]['y'] = f['y']
        else:
            todas.append(f)
    return corrida


def leer_pagados(ruta=mp.PAGADOS, ahora=None):
    """~/.mercantil_pagados → [{mov, ref, f, monto}] de los últimos 60 días. Cada línea: "MOV ref dd/mm HH:MM [monto]"
    (el monto se guarda desde el 21/12; en los anteriores va 0 y la planilla lo calcula con el comprobante)."""
    ahora, salida = ahora or datetime.now(), []
    try:
        with open(ruta) as fh:
            for linea in fh:
                m = re.match(r'(\S+) (.*?) (\d\d/\d\d) (\d\d:\d\d)(?: ([\d.]+))?\s*$', linea)
                if not m:
                    continue
                f = datetime.strptime('%s/%d %s' % (m.group(3), ahora.year, m.group(4)), '%d/%m/%Y %H:%M') \
                    if m.group(3) != '29/02' else None
                if f and f > ahora + timedelta(days=1):
                    f = f.replace(year=f.year - 1)
                if f and ahora - f < timedelta(days=60):
                    salida.append({'mov': m.group(1), 'ref': m.group(2), 'f': f.strftime('%d/%m/%Y %H:%M'),
                                   'monto': float(m.group(5) or 0)})
    except OSError:
        pass
    return salida


def resumen_txt(r):
    """El aviso de ntfy: las cuentas de HOY, que es lo que se controla de memoria (21/12, john: "no entiendo bien la
    notificación"). La semana y el detalle, en la Brújula. ntfy.sh es público: sin nombres de clientes."""
    def bs(v):
        return '{:,.0f}'.format(v or 0).replace(',', '.')
    h, lineas = r.get('hoy') or {}, []
    if h:
        lineas = ['Hoy arrancaste con Bs %s' % bs(h['inicio']) if h['inicio'] is not None else
                  'De hoy no pude ver todo, así que no sé con cuánto arrancaste',
                  '+ entró Bs %s (%d venta%s P2P: %s)' % (bs(h['entro']), h['nVentas'], '' if h['nVentas'] == 1 else 's', bs(h['ventas'])),
                  '− salió Bs %s (remesas %s, compras P2P %s, comisiones %s)' % (bs(h['salio']), bs(h['remesas']), bs(h['compras']),
                                                                              bs(h['comisiones'])),
                  '= te quedan Bs %s' % bs(h['fin'])]
        n = h['sinExplicar']
        lineas.append('Hoy hay %d sin explicar: miralo%s en la Brújula.' % (n, '' if n == 1 else 's') if n else 'Todo lo de hoy está explicado ✅')
    for c in r.get('huecos') or []:
        lineas.append('Ojo: en la %s puede faltar algo entre la vez anterior y esta .' % c)
    return '\n'.join(lineas)


# ---------- hasta dónde llegó la última vez ----------
def leer_marca(ruta=None):
    """{'*1111': fecha del último movimiento anotado}. Vacío si es la primera vez o el archivo está roto."""
    try:
        with open(ruta or MARCA) as fh:
            return {c: datetime.strptime(f, '%d/%m/%Y') for c, f in json.load(fh).items()}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def guardar_marca(filas, cortadas=(), ruta=None):
    """Después de que la planilla guardó. Una cuenta sin movimientos nuevos conserva su marca; una lectura cortada no
    la mueve (quedaría un hueco sin leer)."""
    marca = leer_marca(ruta)
    for f in filas:
        if f['cuenta'] not in cortadas:
            marca[f['cuenta']] = max(f['f'], marca.get(f['cuenta'], f['f']))
    tmp = (ruta or MARCA) + '.tmp'
    with open(tmp, 'w') as fh:
        json.dump({c: f.strftime('%d/%m/%Y') for c, f in marca.items()}, fh)
    os.replace(tmp, ruta or MARCA)


# ---------- el recorrido en el teléfono ----------
def en_detalle(ns, cuenta):
    return mp.hay(ns, 'Detalle de tu cuenta') and mp.nodo(ns, 'Cta. Corriente ' + cuenta) is not None


def abrir_cuenta(ns, cuenta):
    """Toca 'Cuenta Corriente *1111' en el Resumen y espera 'Detalle de tu cuenta' con esa cuenta y su lista."""
    def toca(v):
        c = mp.nodo(v, 'Cuenta Corriente ' + cuenta)
        if c:
            mp.T.tocar(c.x, c.y)
    ns = mp.paso(toca, lambda v: en_detalle(v, cuenta), 'movs', 'Toqué la cuenta %s y no se abrió su detalle' % cuenta,
                 antes=lambda v: mp.nodo(v, 'Cuenta Corriente ' + cuenta) is not None)
    return mp.esperar_pantalla(lambda v: en_detalle(v, cuenta) and leer_lista(v), 15) or ns


def deslizar(ns, filas):
    """Avanza la lista. Devuelve cuánto se deslizó."""
    salto = cuanto_deslizar(ns, filas)
    mp.T.b.adb('shell', 'input', 'swipe', '540', str(DESLIZAR[0]), '540', str(DESLIZAR[0] - salto), str(max(600, DESLIZAR[2] * salto // SALTO)))
    return salto


def termina_aca(ns, filas):
    """¿Se ve el final de la lista? El cartel de los 30 movimientos, o espacio vacío debajo del último."""
    if any('maximo de 30 movimientos' in mp.compacto(n.t) for n in ns):
        return True
    return bool(filas) and filas[-1]['y'] < 1850 and not any(filas[-1]['y'] + 30 < n.y < 2060 for n in ns if n.t)


def bajar_lista(ns, cuenta, desde=None):
    """Baja por la lista que está en pantalla hasta pasar la fecha. Devuelve (todos los leídos, estado): 'ok', 'fin' (se
    terminó la lista antes de llegar a la fecha) o 'corte' (demasiadas pantallas)."""
    todas, quieta, estado, salto = [], 0, 'corte', SALTO
    for _ in range(MAX_PANTALLAS):
        if not en_detalle(ns, cuenta):
            mp.frenar('Se salió del detalle de la cuenta %s' % cuenta, 'movs')
        nuevas = leer_lista(ns)
        primera = not todas
        corrida = enganchar(todas, nuevas, salto) if nuevas else 0
        if corrida is None:
            # puede ser una pantalla a medio cargar: se mira una vez más antes de frenar
            mp.T.esperar(2)
            ns = mp.T.pantalla()
            nuevas = leer_lista(ns)
            corrida = enganchar(todas, nuevas, salto)
            if corrida is None:
                mp.frenar('Bajando por la cuenta %s se me pudo saltear algún movimiento: prefiero no darte un número '
                          'equivocado' % cuenta, 'movs')
        if desde and todas and todas[-1]['f'] < desde:
            estado = 'ok'
            break
        if termina_aca(ns, nuevas):
            estado = 'fin'
            break
        quieta = quieta + 1 if not primera and abs(corrida) < 20 or not nuevas else 0
        if quieta >= 3:                     # tres veces sin moverse: es el final de la lista
            estado = 'fin'
            break
        salto = deslizar(ns, nuevas)
        mp.T.esperar(1)
        ns = mp.T.pantalla()
    return todas, estado


# ---------- el detalle de cada entrada: referencia, hora y quién la mandó ----------
ORDENADA = re.compile(r'ordenada por\s+([vejpg]-?\d{5,10})\s+(.+?)\s+cuenta\s+(\d{10,20})(?:\s+de\s+(.+?))?'
                      r'(?:\s+por concepto de.*)?$', re.I)


def leer_detalle(ns):
    """La hoja que se abre al tocar un movimiento → {ref, horaReal, detalleBanco, ordenante, cedula, banco, cuentaOrigen,
    monto}, o None si no está abierta o no terminó de cargar. No todas dicen quién mandó: a veces la descripción es la
    misma de la lista. La hora de la app es la de Venezuela: se guarda la de Uruguay."""
    v = {}
    for a, b in zip(ns, ns[1:]):
        for rotulo in ('Nro. de Referencia:', 'Fecha y hora:', 'Descripción:'):
            if mp.compacto(a.t) == mp.compacto(rotulo):
                v[rotulo] = b
    if len(v) < 3:
        return None
    monto = [mp.bs(n.t) for n in ns if n.t.startswith('Bs.') and n.y > v['Descripción:'].y]
    if not monto:
        return None
    texto = re.sub(r'\s+', ' ', v['Descripción:'].t).strip()
    d = {'ref': mp.digitos(v['Nro. de Referencia:'].t), 'horaReal': '', 'detalleBanco': texto[:300], 'ordenante': '',
         'cedula': '', 'banco': '', 'cuentaOrigen': '', 'monto': monto[0]}
    h = re.match(r'(\d\d/\d\d/\d{4}) a las (\d{1,2}):(\d\d)\s*([ap])', v['Fecha y hora:'].t.strip(), re.I)
    if h:
        f = datetime.strptime(h.group(1), '%d/%m/%Y') + timedelta(
            hours=int(h.group(2)) % 12 + (12 if h.group(4).lower() == 'p' else 0) + 1, minutes=int(h.group(3)))
        d['horaReal'] = f.strftime('%d/%m/%Y %H:%M')
    m = ORDENADA.search(texto)
    if m:
        d.update(cedula=m.group(1).upper().replace('-', ''), ordenante=m.group(2).title(), cuentaOrigen=m.group(3),
                 banco=(m.group(4) or '').split(',')[0].strip().capitalize())
    else:                                   # pago móvil: todavía no se vio qué dice; se rescata lo que se reconozca
        c, t = re.search(r'\b([vejpg])-?(\d{6,9})\b', texto, re.I), re.search(r'\b(?:58|0)(4\d{9})\b', texto)
        d['cedula'] = (c.group(1) + c.group(2)).upper() if c else ''
        d['cuentaOrigen'] = '0' + t.group(1) if t else ''
    return d


def detalle_abierto(ns):
    return mp.nodo(ns, 'Nro. de Referencia:') is not None


def abrir_detalle(fila):
    """Toca el movimiento, lee su hoja y la cierra con la X. None si no se abrió o es de otro monto."""
    d = None
    for _ in range(2):
        mp.T.tocar(540, fila['y'] - 60)
        ns = mp.esperar_pantalla(leer_detalle, 12, cada=0.5)
        if ns:
            d = leer_detalle(ns)
            break
    for _ in range(4):
        r = mp.nodo(mp.T.pantalla(), 'Nro. de Referencia:')
        if not r:
            break
        mp.T.tocar(1020, r.y - 131)         # la X, arriba a la derecha de la hoja
        mp.T.esperar(1)
    else:
        mp.frenar('Abrí el detalle de un movimiento y no se cerró', 'detalle')
    return d if d and abs(d.pop('monto') - abs(fila['monto'])) < 0.01 else None


def clave(f):
    return '|'.join([f.get('cuenta', ''), f['f'].strftime('%d/%m/%Y'), f['desc'], '%.2f' % f['monto']])


def leer_json(ruta):
    try:
        with open(ruta) as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def guardar_json(ruta, d):
    with open(ruta + '.tmp', 'w') as fh:
        json.dump(d, fh)
    os.replace(ruta + '.tmp', ruta)


def anotar_detalle(k, d):
    guardados = leer_json(DETALLES)
    limite = datetime.now() - timedelta(days=45)
    guardados = {c: v for c, v in guardados.items() if datetime.strptime(c.split('|')[1], '%d/%m/%Y') > limite}
    if d['ref'] not in [x['ref'] for x in guardados.get(k, [])]:
        guardados.setdefault(k, []).append(d)
        guardar_json(DETALLES, guardados)


def poner_detalles(filas, inicio):
    """Completa las entradas de filas (la lista en pantalla, ya leída entera) con su detalle. inicio = lo que se veía arriba de
    todo. Si algo no sale, esas entradas quedan sin detalle: el cotejo sirve igual."""
    guardados, grupos, faltan = leer_json(DETALLES), {}, set()
    for i, f in enumerate(filas):
        if f['monto'] > 0 and not re.match(r'transferencia de fondos|devoluci', f['desc'], re.I):
            grupos.setdefault(clave(f), []).append(i)
    for k, idx in grupos.items():
        ya = guardados.get(k, [])
        if len(ya) >= len(idx):
            for i, d in zip(idx, ya):
                filas[i].update(d)
        else:                               # con repetidos no se sabe cuál es el nuevo: se abren todos
            faltan.update(idx)
    fallos = 0
    while faltan and fallos < 2:
        if not volver_arriba(inicio):
            break
        vistas, quieta, seguir, salto = [], 0, True, SALTO
        while faltan and seguir and fallos < 2:
            ns = mp.T.pantalla()
            nuevas = leer_lista(ns)
            primera = not vistas
            corrida = enganchar(vistas, nuevas, salto)
            if corrida is None or not all(igual(a, b) for a, b in zip(vistas, filas)):
                return
            ys = [n['y'] for n in nuevas]
            for i in sorted(faltan):
                if i >= len(vistas) or vistas[i]['y'] not in ys:
                    continue
                d = abrir_detalle(vistas[i])
                faltan.discard(i)
                if d:
                    fallos = 0
                    filas[i].update(d)
                    anotar_detalle(clave(filas[i]), d)
                else:
                    fallos += 1
                despues = leer_lista(mp.T.pantalla())
                if fallos >= 2 or not misma_pantalla(despues, nuevas):   # al cerrar, la lista se movió: de nuevo desde arriba
                    seguir = False
                    break
            quieta = quieta + 1 if not primera and abs(corrida) < 20 else 0
            if quieta >= 3:
                return
            if faltan and seguir:
                salto = deslizar(ns, nuevas)
                mp.T.esperar(1)


def misma_pantalla(a, b):
    return len(a) == len(b) and all(igual(x, y) and abs(x['y'] - y['y']) <= 10 for x, y in zip(a, b))


def volver_arriba(inicio):
    for _ in range(MAX_PANTALLAS):
        if misma_pantalla(leer_lista(mp.T.pantalla()), inicio):
            return True
        mp.T.b.adb('shell', 'input', 'swipe', '540', '1300', '540', '1950', '250')
        mp.T.esperar(1)
    return False


def leer_y_detallar(ns, cuenta, desde=None):
    """(movimientos con su detalle, estado, cuántos mostró la lista en total)."""
    inicio = leer_lista(ns)
    todas, estado = bajar_lista(ns, cuenta, desde)
    filas = [dict(f, cuenta=cuenta) for f in todas if not desde or f['f'] >= desde]
    poner_detalles(filas, inicio)
    return filas, estado, len(todas)


# ---------- la lupa: buscar un día, por separado entradas ("Ingresos") y salidas ("Egresos") ----------
MESES = ('ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic')
SIN_RESULTADOS = re.compile(r'\bno (se encontr|se obtuv|existen|hay|posee|tiene|registra)|sin (movimientos|resultados|transacciones)')


def en_formulario(ns):
    return mp.hay(ns, 'Tipo de transacción:') and mp.hay(ns, 'Buscar')


def en_busqueda(ns):
    return mp.hay(ns, 'Búsqueda por:') and not mp.hay(ns, 'Tipo de transacción:')


def en_calendario(ns):
    return mp.hay(ns, 'CANCELAR') and mp.hay(ns, 'ACEPTAR') and fecha_calendario(ns) is not None


def fecha_calendario(ns):
    """La fecha elegida, del encabezado: '2026' y 'Lun, 21 de dic'."""
    ano = next((int(n.t) for n in ns if re.match(r'20\d\d$', n.t)), None)
    for n in ns:
        m = re.match(r'\w+\.?, (\d{1,2}) de (\w{3})', n.t)
        if m and ano and m.group(2).lower() in MESES:
            return datetime(ano, MESES.index(m.group(2).lower()) + 1, int(m.group(1)))
    return None


def valor_bajo(ns, rotulo):
    r = mp.nodo(ns, rotulo)
    v = [n for n in ns if r and 0 < n.y - r.y < 150 and n.t]
    return v[0] if v else None


def tocar_nodo(buscar_nodo):
    def toca(v):
        n = buscar_nodo(v)
        if n:
            mp.T.tocar(n.x, n.y)
    return toca


def marcar_dia(dia):
    """En el calendario abierto: retrocede hasta el mes, toca el día y Aceptar (con el encabezado ya en ese día)."""
    for _ in range(16):
        ns = mp.T.pantalla()
        if fecha_calendario(ns) != dia:
            n = mp.nodo(ns, str(dia.day))
            if n:
                mp.T.tocar(n.x, n.y)
                mp.T.esperar(0.5)
                ns = mp.T.pantalla()
        if fecha_calendario(ns) == dia:
            b = mp.nodo(ns, 'ACEPTAR')
            mp.T.tocar(b.x, b.y)
            mp.T.esperar(1)
            return
        atras = mp.nodo(ns, 'Mes anterior')
        if not atras:
            break
        mp.T.tocar(atras.x, atras.y)
        mp.T.esperar(1)
    mp.frenar('No pude elegir el %s en el calendario' % dia.strftime('%d/%m'), 'calendario')


def reabrir_cuenta(cuenta):
    """Desde cualquier pantalla: Atrás hasta el Resumen (nunca desde el Resumen: sale de la app) y abre la cuenta."""
    for _ in range(5):
        ns = mp.T.pantalla()
        if mp.hay(ns, 'Resumen financiero'):
            return abrir_cuenta(mp.leer_saldos(ns)[1], cuenta)
        if mp.nodo(ns, 'Identificación biométrica'):
            mp.frenar('Mercantil cerró la sesión', 'volver')
        mp.T.atras()
        mp.esperar_pantalla(lambda v: mp.hay(v, 'Resumen financiero'), 5)
    mp.frenar('No pude volver a la cuenta %s' % cuenta, 'volver')


def abrir_formulario(cuenta):
    ns = mp.T.pantalla()
    if en_formulario(ns):
        return ns

    def lupa(v):                            # el tercer ícono de la tarjeta; con una búsqueda hecha, ahí está la X que la saca
        if en_detalle(v, cuenta) and not en_formulario(v):
            mp.T.tocar(326, 760)
    if en_busqueda(ns):
        lupa(ns)
        ns = mp.esperar_pantalla(lambda v: en_formulario(v) or en_detalle(v, cuenta) and not en_busqueda(v), 15)
        if ns and en_formulario(ns):
            return ns
    if not ns or not en_detalle(ns, cuenta):
        reabrir_cuenta(cuenta)
    return mp.paso(lupa, en_formulario, 'lupa', 'Toqué la lupa y no se abrió la búsqueda', antes=lambda v: not en_formulario(v))


def buscar_dia(cuenta, tipo, dia):
    """Los movimientos de un día con la lupa. tipo: 'Ingresos' o 'Egresos'. Si algo no coincide, Frenado."""
    texto = dia.strftime('%d/%m/%Y')
    rango = '%s - %s' % (texto, texto)

    def dos(v):                             # la lista de tipos abierta
        return mp.hay(v, 'Ingresos') and mp.hay(v, 'Egresos')

    def con_tipo(v):
        n = valor_bajo(v, 'Tipo de transacción:')
        return not dos(v) and n is not None and mp.compacto(n.t) == mp.compacto(tipo)

    def con_rango(v):
        n = valor_bajo(v, 'Fecha a consultar:')
        return n is not None and n.t == rango

    def toca(cual):
        def f(v):
            n = cual(v)
            if n:
                mp.T.tocar(n.x, n.y)
        return f

    def resultado(v):
        n = [x for x in v if mp.compacto(x.t).startswith(mp.compacto(tipo) + ' |')]
        return en_busqueda(v) and bool(n) and rango in n[0].t

    def cartel(v):
        return any(SIN_RESULTADOS.search(mp.compacto(n.t)) for n in v)

    ns = abrir_formulario(cuenta)
    if not con_tipo(ns):
        mp.paso(toca(lambda v: valor_bajo(v, 'Tipo de transacción:')), dos, 'lupa', 'No se abrió la lista de tipos', antes=en_formulario)
        # la opción es la de más abajo: el valor ya elegido también dice Ingresos o Egresos
        ns = mp.paso(toca(lambda v: max((n for n in v if mp.compacto(n.t) == mp.compacto(tipo)), key=lambda n: n.y, default=None)),
                     con_tipo, 'lupa', 'No pude elegir ' + tipo, antes=dos)
    if not con_rango(ns):
        mp.paso(toca(lambda v: valor_bajo(v, 'Fecha a consultar:')), en_calendario, 'lupa', 'No se abrió el calendario', antes=en_formulario)
        for _ in range(4):                  # son dos calendarios seguidos, desde y hasta: en los dos va el mismo día
            ns = mp.esperar_pantalla(lambda v: en_calendario(v) or con_rango(v), 8)
            if not ns or not en_calendario(ns):
                break
            marcar_dia(dia)
        if not ns or not con_rango(ns):
            mp.frenar('No quedó puesto el %s en la búsqueda' % texto, 'lupa')
    if not con_tipo(ns):
        mp.frenar('Se perdió el tipo %s en la búsqueda' % tipo, 'lupa')
    mp.paso(toca(lambda v: mp.nodo(v, 'Buscar')), lambda v: resultado(v) or cartel(v), 'busqueda',
            'La búsqueda del %s no trajo una respuesta que conozca' % texto, antes=en_formulario, intentos=1)
    ns = mp.esperar_pantalla(lambda v: cartel(v) or resultado(v) and leer_lista(v), 8)
    if not ns:                              # la búsqueda anduvo y no hay nada en la lista
        print('Sin movimientos: %s %s %s (%s)' % (cuenta, tipo, texto, mp.T.guardar('sin_resultados')), flush=True)
        return []
    if cartel(ns):
        print('Sin movimientos: %s %s %s' % (cuenta, tipo, texto), flush=True)
        b = [n for n in ns if mp.compacto(n.t) in [mp.compacto(x) for x in mp.BOTONES_ERROR]]
        if b:
            mp.T.tocar(b[-1].x, b[-1].y)
            mp.T.esperar(1)
        return []
    inicio = leer_lista(ns)
    todas, estado = bajar_lista(ns, cuenta)
    if estado == 'corte' or any(f['f'] != dia for f in todas):
        mp.frenar('La búsqueda del %s trajo otra cosa' % texto, 'busqueda')
    signo = 1 if tipo == 'Ingresos' else -1
    filas = [dict(f, cuenta=cuenta, monto=signo * abs(f['monto'])) for f in todas]
    if tipo == 'Ingresos':
        poner_detalles(filas, inicio)
    return filas


def buscar_dias(cuenta, dias):
    """Cada día (del más nuevo al más viejo), entradas y salidas → (movimientos, días que no se pudieron ver enteros)."""
    filas, faltan, seguidos = [], [], 0
    for i, dia in enumerate(dias):
        if seguidos >= 2:                   # la lupa no está andando: no se insiste con cada día
            faltan.append(dia)
            continue
        mp.T.avisar('Mercantil: buscando el %s' % dia.strftime('%d/%m'), 'Cuenta %s, día %d de %d. No toques la pantalla.'
                    % (cuenta, i + 1, len(dias)), 2)
        del_dia, entero = [], True
        for tipo in ('Ingresos', 'Egresos'):
            for vez in range(2):
                try:
                    del_dia += buscar_dia(cuenta, tipo, dia)
                    break
                except mp.Frenado as e:
                    print('%s %s %s: %s' % (cuenta, tipo, dia.strftime('%d/%m'), e), flush=True)
                    reabrir_cuenta(cuenta)
            else:
                entero = False
        filas += del_dia
        seguidos = 0 if entero else seguidos + 1
        if not entero:
            faltan.append(dia)
    return filas, faltan


def sumar_busqueda(lista, buscadas):
    """Une la lista con lo buscado sin repetir: los de la lista quedan en su orden, y de cada día buscado se agrega lo que
    no estaba (puede haber iguales: se cuentan)."""
    hay = {}
    for f in lista:
        hay.setdefault(clave(f), []).append(f.get('ref'))
    nuevas = []
    for k in dict.fromkeys(clave(f) for f in buscadas):
        grupo, ya = [f for f in buscadas if clave(f) == k], hay.get(k, [])
        grupo.sort(key=lambda f: bool(f.get('ref')) and f['ref'] in ya)      # primero los que seguro no estaban
        nuevas += [id(f) for f in grupo[:max(0, len(grupo) - len(ya))]]
    return sorted(lista + [f for f in buscadas if id(f) in nuevas], key=lambda f: f['f'], reverse=True)


# ---------- ¿la lista de hoy engancha con la de la última vez? Si engancha, no hay nada que buscar ----------
def engancha(cuenta, filas, ruta=None):
    tope = leer_json(ruta or TOPE).get(cuenta) or []
    ks = [clave(f) for f in filas]
    return len(tope) >= 3 and any(ks[p:p + len(tope)] == tope for p in range(len(ks)))


def guardar_tope(topes, ruta=None):
    guardar_json(ruta or TOPE, dict(leer_json(ruta or TOPE), **topes))



def volver_al_resumen():
    for _ in range(3):
        mp.T.atras()                        # desde el Resumen, Atrás sale de la app: se repite solo si sigue en la cuenta
        ns = mp.esperar_pantalla(lambda v: mp.hay(v, 'Resumen financiero'), 20)
        if ns:
            return ns
        if not mp.hay(mp.T.pantalla(), 'Detalle de tu cuenta'):
            break
    mp.frenar('No pude volver al Resumen financiero', 'volver')


def dias_entre(desde, hasta):
    """Del más nuevo al más viejo."""
    return [hasta - timedelta(days=i) for i in range((hasta - desde).days + 1)]


def recorrer(dias=None, rango=None):
    """(movimientos, saldos, desde cuándo es el resumen, avisos, cuentas cortadas, lupa). Sin dias: hasta la marca. Con
    rango (desde, hasta): además, esos días con la lupa. lupa = {completos: [{cuenta, de, a}], faltan: [{cuenta, f}], topes}."""
    hoy = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    marca = {} if dias else leer_marca()
    inicio = hoy - timedelta(days=dias or DIAS)
    ns = mp.entrar()
    mp.T.avisar('Mercantil: leyendo movimientos', 'Ya entré. No toques la pantalla: leo tus cuentas. Puede tardar varios minutos.', 2)
    saldos, ns = mp.leer_saldos(ns)
    todas, avisos, cortadas = [], [], []
    lupa = {'completos': [], 'faltan': [], 'topes': {}}
    desdes = {c: marca.get(c, inicio) for c in saldos}
    for i, c in enumerate(saldos):
        if i:
            if mp.hay(mp.T.pantalla(), 'Resumen financiero'):
                _, ns = mp.leer_saldos(mp.T.pantalla())
            else:
                _, ns = mp.leer_saldos(volver_al_resumen())
        ns = abrir_cuenta(ns, c)
        buscar, resto = [], []
        filas, estado, vio = leer_y_detallar(ns, c, desdes[c])
        lupa['topes'][c] = [clave(f) for f in filas[:6]]
        if estado == 'corte':
            cortadas.append(c)
            avisos.append('La %s tiene demasiados movimientos: leí hasta el %s.' % (c, filas[-1]['f'].strftime('%d/%m')))
        elif estado == 'fin' and filas and vio >= LISTA_LLENA and (dias or not engancha(c, filas)):
            # la app no muestra más: desde el día en que se cortó hacia atrás, con la lupa
            buscar = dias_entre(desdes[c], filas[-1]['f'])
            buscar, resto = buscar[:MAX_DIAS_LUPA], buscar[MAX_DIAS_LUPA:]
        if rango:
            buscar = sorted(set(buscar) | set(dias_entre(*rango)), reverse=True)
            resto = [d for d in resto if d not in buscar]
        if buscar:
            buscadas, faltan = buscar_dias(c, buscar)
            filas = sumar_busqueda(filas, buscadas)
            faltan += resto
            lupa['faltan'] += [{'cuenta': c, 'f': d} for d in faltan]
            if faltan:
                avisos.append('En la %s no pude ver entero el %s. Pedilo desde la Brújula, en "Revisar otros días".'
                              % (c, ', '.join(d.strftime('%d/%m') for d in sorted(faltan))))
            for d in buscar:
                if d in faltan:
                    continue
                ult = lupa['completos'][-1] if lupa['completos'] else {}
                if ult.get('cuenta') == c and ult['de'] - d == timedelta(days=1):
                    ult['de'] = d
                else:
                    lupa['completos'].append({'cuenta': c, 'de': d, 'a': d})
        todas += filas
    if rango and not lupa['faltan']:
        avisos.append('Revisé los días que pediste (%s). Están en el histórico de la Brújula.'
                      % ' al '.join(dict.fromkeys(d.strftime('%d/%m') for d in rango)))
    desde = min([hoy - timedelta(days=DIAS)] + list(desdes.values()))
    return todas, saldos, desde, avisos, cortadas, lupa


def guardar_csv(filas):
    try:
        with open(CSV, 'w', newline='') as fh:
            w = csv.writer(fh)
            w.writerow(['fecha', 'cuenta', 'monto', 'descripcion'])
            for f in filas:
                w.writerow([f['f'].strftime('%d/%m/%Y'), f['cuenta'], '%.2f' % f['monto'], f['desc']])
    except OSError:
        pass


def leer_env(ruta=ENV):
    cfg = {}
    try:
        with open(ruta) as fh:
            for linea in fh:
                if '=' in linea and not linea.startswith('#'):
                    k, v = linea.strip().split('=', 1)
                    cfg[k] = v
    except OSError:
        pass
    return cfg


DEL_DETALLE = ('ref', 'horaReal', 'ordenante', 'cedula', 'banco', 'cuentaOrigen', 'detalleBanco')


def mandar(filas, saldos, pagados, desde, lupa=None):
    cfg = leer_env()
    if not cfg.get('WEBAPP_URL') or not cfg.get('ORDENES_TOKEN'):
        raise mp.Frenado('Falta WEBAPP_URL u ORDENES_TOKEN en ~/.subir-ordenes.env')
    dia, lupa = (lambda d: d.strftime('%d/%m/%Y')), lupa or {}
    movs = [dict({'f': dia(f['f']), 'monto': f['monto'], 'desc': f['desc'], 'cuenta': f['cuenta']},
                 **{k: f[k] for k in DEL_DETALLE if f.get(k)}) for f in filas]
    cuerpo = json.dumps({'movsMercantil': movs,
                         'completos': [{'cuenta': x['cuenta'], 'de': dia(x['de']), 'a': dia(x['a'])} for x in lupa.get('completos', [])],
                         'faltan': [{'cuenta': x['cuenta'], 'f': dia(x['f'])} for x in lupa.get('faltan', [])],
                         'pagados': pagados, 'saldos': saldos, 'desde': desde.strftime('%d/%m/%Y'),
                         'token': cfg['ORDENES_TOKEN']}).encode()
    req = urllib.request.Request(cfg['WEBAPP_URL'], data=cuerpo, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=180) as r:
        res = json.loads(r.read().decode('utf-8', 'replace'))
    if res.get('error') or not res.get('ok'):
        raise mp.Frenado('La planilla no pudo cotejar: %s' % (res.get('error') or 'sin respuesta'))
    return res


def subir_ordenes():
    """Antes de cotejar, las órdenes de Binance y Bybit al día: si no, una venta recién hecha sale "sin explicar"
    (21/12: una de Bybit seguía "En curso" en la planilla). Si falla, se coteja igual con lo que haya."""
    scripts = ['subir_ordenes.py'] + (['bybit_ordenes.py'] if leer_env().get('BYBIT_KEY') else [])
    for s in scripts:
        try:
            subprocess.run([sys.executable, os.path.join(RAIZ, s)], timeout=180, check=False)
        except (OSError, subprocess.TimeoutExpired) as e:
            print('No pude subir las órdenes (%s): %s' % (s, e), flush=True)


def boton_de_nuevo():
    import bexo_ntfy
    t = bexo_ntfy.tema()
    if not t:
        return []
    return [{'action': 'http', 'label': '🔁 Cotejar de nuevo', 'url': '%s/%s-cmd' % (bexo_ntfy.NTFY_URL, t),
             'method': 'POST', 'body': 'cotejar-mercantil', 'clear': True}]


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--dias', type=int, help='relee estos días (sin esto: hasta el último movimiento anotado)')
    p.add_argument('--probar', action='store_true', help='lee y muestra, sin mandar nada')
    p.add_argument('--desde', help='dd/mm/aaaa: además busca con la lupa desde este día')
    p.add_argument('--hasta', help='dd/mm/aaaa: hasta este día (sin esto: el mismo de --desde)')
    a = p.parse_args()
    rango = None
    if a.desde:
        rango = (fecha_de(a.desde), fecha_de(a.hasta or a.desde))
        if not rango[0] or not rango[1] or not 0 <= (rango[1] - rango[0]).days < MAX_DIAS_LUPA or rango[1] > datetime.now():
            sys.exit('Las fechas van dd/mm/aaaa, hasta %d días por vez y no futuras' % MAX_DIAS_LUPA)
    import bexo_ntfy
    bexo_ntfy.SECUENCIA = 'cotejo-mercantil'      # siempre la misma notificación
    mp.T = mp.Telefono()
    try:
        filas, saldos, desde, avisos, cortadas, lupa = recorrer(a.dias, rango)
        guardar_csv(filas)
        for f in filas:
            print('%s %s %12.2f %s' % (f['f'].strftime('%d/%m'), f['cuenta'], f['monto'], f['desc'][:45]))
        if a.probar:
            texto = '\n'.join(['Leí %d movimientos, no mandé nada. Copia en %s' % (len(filas), CSV)] + avisos)
            mp.T.avisar('Mercantil: prueba de lectura lista', texto, 3)
            print(texto)
            return
        subir_ordenes()
        r = mandar(filas, saldos, leer_pagados(), desde, lupa)
        guardar_marca(filas, cortadas)
        guardar_tope(lupa['topes'])
        texto = '\n'.join([resumen_txt(r)] + avisos)
        mp.T.avisar('Mercantil: cotejo listo ' + ('✅' if not (r.get('hoy') or {}).get('sinExplicar') else '🔎'), texto, 4, boton_de_nuevo())
        print(texto)
    except Exception as e:  # noqa: BLE001  (sin red, ADB cortado…: que el aviso no quede en "leyendo")
        print('Frenado:', repr(e))
        mp.T.avisar('Mercantil: no pude cotejar ⚠️', str(e)[:300], 4, boton_de_nuevo())
        sys.exit(1)


if __name__ == '__main__':
    main()
