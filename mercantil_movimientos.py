#!/usr/bin/env python3
"""Lee los movimientos de Mercantil Móvil Personas por ADB y los coteja con tus remesas y tus órdenes P2P en VES.

Solo LEE: no toca Tpago, Transferencias ni nada que mueva plata. Lo único que hacés vos es poner la huella.

  python ~/bexo-scripts/mercantil_movimientos.py              # lee 7 días, manda a la planilla y avisa el resumen
  python ~/bexo-scripts/mercantil_movimientos.py --dias 15
  python ~/bexo-scripts/mercantil_movimientos.py --probar     # lee y muestra, sin mandar nada

Normalmente no se corre a mano: lo lanza el botón "Cotejar Mercantil" de la Brújula (o "🔁 Cotejar de nuevo" de su
aviso en ntfy), que manda "cotejar-mercantil" al tema de comandos que escucha telefono/escuchar_ntfy.py.

Qué hace:
  1. Entra a Mercantil con tu huella (entrar() de mercantil_pago.py) y lee el saldo de cada Cuenta Corriente.
  2. Abre cada cuenta, va bajando por sus movimientos y anota fecha, monto (+ entra, − sale), descripción y
     referencia, hasta pasar los días pedidos.
  3. Manda todo a la planilla (doPost {movsMercantil}, 27_CotejoMercantil.gs) junto con ~/.mercantil_pagados (las
     referencias de los pagos hechos desde el teléfono). La planilla explica cada movimiento y devuelve el resumen.
     Lee las dos cuentas: lo que pasa de una a la otra (recargar la de las transferencias) se empareja y no cuenta
     como entrada ni salida.
  4. Avisa en ntfy, en una sola notificación: entró, salió en remesas, en compras P2P y lo que no se explica.
Siempre deja una copia en Descargas/mercantil_movimientos.csv (tiene tus montos: no va al repo).
"""
import argparse
import csv
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mercantil_pago as mp  # noqa: E402

DESCARGAS = os.path.expanduser('~/storage/downloads')
CSV = os.path.join(DESCARGAS, 'mercantil_movimientos.csv')
ENV = os.path.expanduser('~/.subir-ordenes.env')
MAX_PANTALLAS = 25          # por cuenta: si después de bajar tanto no llegó a la fecha, corta y avisa
FECHA = re.compile(r'(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})(?:\s+(\d{1,2}):(\d{2}))?')
MONTO = re.compile(r'^([+-])?\s*(?:Bs\.?S?\.?\s*)?([+-])?\s*(\d{1,3}(?:\.\d{3})*,\d{2})$', re.I)
REF = re.compile(r'(?:ref(?:erencia)?\.?|n[°º]\s*(?:de\s*)?ref\.?|operaci[oó]n)\s*:?\s*(\d{4,})', re.I)


# ---------- leer la pantalla (sin teléfono: se prueba con pruebas/probar_mercantil_movimientos.py) ----------
def fecha_de(t):
    m = FECHA.search(t or '')
    if not m:
        return None
    d, mes, a = int(m.group(1)), int(m.group(2)), int(m.group(3))
    a = a + 2000 if a < 100 else a
    try:
        return datetime(a, mes, d, int(m.group(4) or 12), int(m.group(5) or 0)), bool(m.group(4))
    except ValueError:
        return None


def monto_de(t):
    """'-1.500,00' / 'Bs. 1.500,00' / '+ Bs 1.500,00' → float con signo (sin signo: positivo), o None."""
    m = MONTO.match((t or '').strip())
    if not m:
        return None
    v = float(m.group(3).replace('.', '').replace(',', '.'))
    return -v if '-' in ((m.group(1) or '') + (m.group(2) or '')) else v


def leer_lista(ns):
    """Movimientos de la pantalla: [{f, conHora, monto, desc, ref, y}]. Cada movimiento es una fila con un monto;
    la fecha es la última vista arriba (como encabezado o en la misma fila), la descripción el texto más largo de la
    fila y la referencia un número largo de la fila. Montos en rojo o con − son salidas."""
    montos = [n for n in ns if monto_de(n.t) is not None]
    fechas = sorted([(n.y, fecha_de(n.t)) for n in ns if fecha_de(n.t)], key=lambda x: x[0])
    filas = []
    for m in sorted(montos, key=lambda n: n.y):
        cerca = [n for n in ns if abs(n.y - m.y) < 70 and n is not m]
        f = [fd for y, fd in fechas if y <= m.y + 70]
        if not f:
            continue
        textos = [n.t.strip() for n in cerca if n.t.strip() and fecha_de(n.t) is None and monto_de(n.t) is None]
        ref = ''
        for t in textos:
            r = REF.search(t) or re.fullmatch(r'(\d{6,})', t)
            if r:
                ref = r.group(1)
        desc = max((t for t in textos if not re.fullmatch(r'\d+', t)), key=len, default='')
        valor = monto_de(m.t)
        if valor > 0 and re.search(r'\b(d[eé]bito|pago|env[ií]o|enviad|transferencia a|compra|comisi)', desc, re.I) \
                and not re.search(r'recib|cr[eé]dito|abono', desc, re.I) and not m.t.strip().startswith('+'):
            valor = -valor           # la app muestra el monto sin signo: lo dice la descripción
        filas.append({'f': f[-1][0], 'conHora': f[-1][1], 'monto': valor, 'desc': desc, 'ref': ref, 'y': m.y})
    return filas


def clave(f):
    return (f['f'].strftime('%d/%m/%Y'), round(f['monto'], 2), f['ref'] or f['desc'])


def leer_pagados(ruta=mp.PAGADOS):
    """~/.mercantil_pagados → [{mov, ref}] (solo los que tienen referencia)."""
    salida = []
    try:
        with open(ruta) as fh:
            for linea in fh:
                p = linea.split()
                if len(p) >= 2 and p[1] != '-':
                    salida.append({'mov': p[0], 'ref': p[1]})
    except OSError:
        pass
    return salida


def resumen_txt(r):
    """El texto del aviso de ntfy a partir de lo que devuelve la planilla."""
    def bs(v):
        return '{:,.0f}'.format(v or 0).replace(',', '.')
    s = r.get('salidas') or {}
    lineas = ['Del %s al %s · %d movimientos' % (r.get('desde', '?'), r.get('hasta', '?'), r.get('movimientos', 0)),
              'Entró Bs %s (ventas P2P %s, otras %s)' % (bs(r.get('entro')), bs((r.get('entradas') or {}).get('ventasP2P')),
                                                       bs((r.get('entradas') or {}).get('otras'))),
              'Salió Bs %s:' % bs(r.get('salio')),
              '  remesas %s%s' % (bs(s.get('remesas', 0) + s.get('remesasProbables', 0)),
                                  ' (%s por monto, sin referencia)' % bs(s['remesasProbables']) if s.get('remesasProbables') else ''),
              '  compras P2P %s' % bs(s.get('comprasP2P'))]
    if s.get('comisiones'):
        lineas.append('  comisiones %s' % bs(s['comisiones']))
    if s.get('propias'):
        lineas.append('Entre tus cuentas (no suma): %s' % bs(s['propias']))
    n = r.get('nSinExplicar') or 0
    lineas.append('Sin explicar: %d (salidas Bs %s). Detalle en la Brújula y en la hoja "Movs Mercantil".'
                  % (n, bs(s.get('sinExplicar'))) if n else 'Todo explicado ✅')
    return '\n'.join(lineas)


# ---------- el recorrido en el teléfono ----------
def abrir_cuenta(ns, cuenta):
    """Toca 'Cuenta Corriente *1111' y espera la lista de movimientos."""
    def toca(v):
        c = mp.nodo(v, 'Cuenta Corriente ' + cuenta)
        if c:
            mp.T.tocar(c.x, c.y)
    return mp.paso(toca, lambda v: bool(leer_lista(v)) or mp.hay(v, 'Movimientos'), 'movs_' + cuenta[-4:],
                   'Toqué la cuenta %s y no aparecieron sus movimientos' % cuenta,
                   antes=lambda v: mp.nodo(v, 'Cuenta Corriente ' + cuenta) is not None)


def leer_cuenta(ns, cuenta, desde):
    vistos, filas, iguales = set(), [], 0
    for _ in range(MAX_PANTALLAS):
        nuevas = 0
        for f in leer_lista(ns):
            k = clave(f)
            if k in vistos:
                continue
            vistos.add(k)
            nuevas += 1
            if f['f'] >= desde:
                f['cuenta'] = cuenta
                filas.append(f)
        lista = leer_lista(ns)
        if lista and min(f['f'] for f in lista) < desde:
            return filas, True
        iguales = iguales + 1 if not nuevas else 0
        if iguales >= 2:                    # bajó y no aparece nada nuevo: es el final de la lista
            return filas, True
        mp.T.bajar()
        mp.T.esperar(1.5)
        ns = mp.T.pantalla()
    return filas, False


def volver_a_cuentas(cuenta_siguiente):
    for _ in range(4):
        ns = mp.T.pantalla()
        if mp.nodo(ns, 'Cuenta Corriente ' + cuenta_siguiente):
            return ns
        mp.T.atras()
        mp.T.esperar(1.5)
    mp.frenar('No pude volver a la lista de cuentas', 'volver')


def recorrer(dias):
    mp.T = mp.T or mp.Telefono()
    desde = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=dias)
    ns = mp.entrar()
    mp.T.avisar('Mercantil: leyendo movimientos', 'Ya entré. No toques la pantalla: leo las cuentas de los últimos %d días.' % dias, 2)
    saldos, ns = mp.leer_saldos(ns)
    todas, incompletas = [], []
    cuentas = list(saldos)
    for i, c in enumerate(cuentas):
        if i:
            ns = volver_a_cuentas(c)
        ns = abrir_cuenta(ns, c)
        filas, completa = leer_cuenta(ns, c, desde)
        todas += filas
        if not completa:
            incompletas.append(c)
    mp.T.atras()
    return todas, saldos, incompletas


def guardar_csv(filas):
    try:
        with open(CSV, 'w', newline='') as fh:
            w = csv.writer(fh)
            w.writerow(['fecha', 'cuenta', 'monto', 'descripcion', 'referencia'])
            for f in filas:
                w.writerow([f['f'].strftime('%d/%m/%Y %H:%M'), f['cuenta'], '%.2f' % f['monto'], f['desc'], f['ref']])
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


def mandar(filas, saldos, pagados):
    cfg = leer_env()
    if not cfg.get('WEBAPP_URL') or not cfg.get('ORDENES_TOKEN'):
        raise mp.Frenado('Falta WEBAPP_URL u ORDENES_TOKEN en ~/.subir-ordenes.env')
    movs = [{'f': f['f'].strftime('%d/%m/%Y %H:%M') if f['conHora'] else f['f'].strftime('%d/%m/%Y'),
             'monto': round(f['monto'], 2), 'desc': f['desc'], 'ref': f['ref'], 'cuenta': f['cuenta']} for f in filas]
    cuerpo = json.dumps({'movsMercantil': movs, 'pagados': pagados, 'saldos': saldos, 'token': cfg['ORDENES_TOKEN']}).encode()
    req = urllib.request.Request(cfg['WEBAPP_URL'], data=cuerpo, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=180) as r:
        res = json.loads(r.read().decode('utf-8', 'replace'))
    if res.get('error') or not res.get('ok'):
        raise mp.Frenado('La planilla no pudo cotejar: %s' % (res.get('error') or 'sin respuesta'))
    return res


def boton_de_nuevo():
    import bexo_ntfy
    t = bexo_ntfy.tema()
    if not t:
        return []
    return [{'action': 'http', 'label': '🔁 Cotejar de nuevo', 'url': '%s/%s-cmd' % (bexo_ntfy.NTFY_URL, t),
             'method': 'POST', 'body': 'cotejar-mercantil', 'clear': True}]


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--dias', type=int, default=7, help='cuántos días para atrás (por defecto 7)')
    p.add_argument('--probar', action='store_true', help='lee y muestra, sin mandar nada')
    a = p.parse_args()
    import bexo_ntfy
    bexo_ntfy.SECUENCIA = 'cotejo-mercantil-' + time.strftime('%Y%m%d%H%M')
    mp.T = mp.Telefono()
    try:
        filas, saldos, incompletas = recorrer(a.dias)
        guardar_csv(filas)
        for f in filas:
            print('%s %s %12.2f %s %s' % (f['f'].strftime('%d/%m %H:%M'), f['cuenta'], f['monto'], f['ref'], f['desc'][:40]))
        if a.probar:
            print('Prueba: %d movimientos, no mandé nada. Copia en %s' % (len(filas), CSV))
            return
        r = mandar(filas, saldos, leer_pagados())
        texto = resumen_txt(r)
        if incompletas:
            texto += '\nOjo: en %s no llegué hasta hace %d días (la lista es muy larga).' % (', '.join(incompletas), a.dias)
        mp.T.avisar('Mercantil: cotejo listo ' + ('✅' if not r.get('nSinExplicar') else '🔎'), texto, 4, boton_de_nuevo())
        print(texto)
    except mp.Frenado as e:
        print('Frenado:', e)
        mp.T.avisar('Mercantil: no pude cotejar ⚠️', str(e)[:300], 4, boton_de_nuevo())
        sys.exit(1)


if __name__ == '__main__':
    main()
