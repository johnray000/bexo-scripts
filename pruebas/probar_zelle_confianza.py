#!/usr/bin/env python3
"""Prueba sin red el apartado "Zelle de confianza" de la Brújula:  python3 pruebas/probar_zelle_confianza.py
Los apodos son inventados."""
import os
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, 'vps'))
import zelle_confianza as z  # noqa: E402

z.CONTACTOS = os.path.join(tempfile.mkdtemp(), 'contactos.json')
YO = {'userNo': 'sYO00000000', 'apodo': 'yo'}


def anuncio(n, apodo, precio, minimo, maximo):
    return {'adv': {'advNo': str(n), 'price': str(precio), 'minSingleTransAmount': str(minimo),
                    'dynamicMaxSingleTransAmount': str(maximo)},
            'advertiser': {'nickName': apodo, 'userNo': 's' + apodo + '0000000', 'monthFinishRate': 0.99}}


def orden(n, tipo, monto, contra, rol='', ad='', f=1000):
    return {'orden': str(n), 'f': f, 'tipo': tipo, 'monto': monto, 'precio': 1.03, 'contra': contra, 'rol': rol, 'ad': ad}


HIST = {'conocidos': {'caro': [1, 5], 'barato': [3, 9], 'grande': [2, 7], 'viejo': [2, 4], 'compro': [1, 3]},
        'ordenes': [orden(1, 'Compra', 300, 'viejo', f=10), orden(2, 'Compra', 350, 'viejo', f=20),
                    orden(3, 'Compra', 50, 'chico', f=30), orden(4, 'Venta', 100, 'compro'),
                    orden(5, 'Compra', 100, 'TAP***', 'Tomador', '111', f=40),
                    orden(6, 'Compra', 100, 'PIC***', 'Tomador', '222', f=50),
                    orden(7, 'Compra', 99, 'MIO***', 'Anunciante', '333', f=60)]}
ADS = [anuncio(1, 'caro', 1.05, 100, 500), anuncio(2, 'barato', 1.02, 100, 500), anuncio(3, 'grande', 1.01, 1000, 5000),
       anuncio(4, 'desconocido', 1.0, 10, 5000)]
DETALLES = {'111': {'apodo': 'tapado', 'id': 'stapado0000', 'metodos': ['Zelle']},
            '222': {'apodo': 'pichincha', 'id': 'spich000000', 'metodos': ['BancoPichincha']},
            '333': {'apodo': 'yo', 'id': 'sYO00000000', 'metodos': ['Zelle']}}
pedidos = []


def falso_pedir(url, cuerpo=None, espera=15):
    pedidos.append((url, cuerpo))
    if 'zelle=1' in url:
        return HIST
    if url.startswith(z.DETALLE):
        d = DETALLES[url[len(z.DETALLE):]]
        return {'data': {'adv': {'tradeMethods': [{'identifier': m} for m in d['metodos']]},
                         'advertiser': {'nickName': d['apodo'], 'userNo': d['id']}}}
    todos = ADS + [anuncio(100 + i, 'x%d' % i, 1.2, 1, 2) for i in range(21)]   # 25 anuncios: dos páginas
    p = cuerpo['page']
    return {'code': '000000', 'total': len(todos), 'data': todos[(p - 1) * 20:p * 20]}


z.pedir = falso_pedir
casos = []


def igual(nombre, a, b):
    casos.append(a == b)
    print('BIEN' if a == b else 'MAL ', nombre, '' if a == b else '\n      esperaba %r y dio %r' % (b, a))


r = z.buscar('350', 'compra', 'http://planilla?dash=1', YO)
igual('primero los que aceptan el monto, por mejor precio', [a['apodo'] for a in r['conAnuncio']], ['barato', 'caro', 'grande'])
igual('el monto en USDT se pasa a USD con el precio del anuncio', r['conAnuncio'][0]['usd'], 357.0)
igual('el que pide mínimo 1000 no sirve', [a['sirve'] for a in r['conAnuncio']], [True, True, False])
igual('los desconocidos no aparecen', 'desconocido' in str(r), False)
igual('recorre todas las páginas', (r['revisados'], r['completo']), (25, True))
igual('a quién escribirle, el monto más parecido primero', [e['apodo'] for e in r['escribir']], ['viejo', 'tapado', 'MIO***', 'chico'])
igual('junta las órdenes de la misma persona', r['escribir'][0]['montos'], [350, 300])
igual('apodo tapado: se destapa por el anuncio y trae el link', r['escribir'][1]['link'], z.PERFIL + 'stapado0000')
igual('si tomaron TU anuncio, no te pone a vos como contraparte', r['escribir'][2]['link'], '')
igual('las que no fueron por Zelle no van', 'pichincha' in str(r['escribir']), False)
igual('no te lista a vos y pasa tu perfil', r['miPerfil'], z.PERFIL + 'sYO00000000')
antes = len([u for u, _ in pedidos if u.startswith(z.DETALLE)])
r = z.buscar('100', 'compra', 'http://planilla?dash=1', YO)
igual('los anuncios ya averiguados no se piden de nuevo', len([u for u, _ in pedidos if u.startswith(z.DETALLE)]), antes)
igual('el link al perfil aprendido queda guardado', z.leer_contactos()['ids']['tapado'], 'stapado0000')
r = z.buscar('100', 'venta', 'http://planilla?dash=1', YO)
igual('venta: solo los que te compraron', [e['apodo'] for e in r['escribir']], ['compro'])
igual('venta: el mejor precio es el más alto', [a['apodo'] for a in r['conAnuncio'] if a['sirve']], ['caro', 'barato'])
n = len(pedidos)
igual('montos inválidos no consultan nada', [('error' in z.buscar(m, 'compra', 'u', YO)) for m in ('', 'abc', '-5', '0', 'nan', 'inf')] + [len(pedidos) == n], [True] * 7)
HIST = {'anuncios': []}
igual('Apps Script sin actualizar: lo dice', 'actualizar.sh' in z.buscar('100', 'compra', 'u', YO)['error'], True)

print('%d de %d bien' % (sum(casos), len(casos)))
sys.exit(0 if all(casos) else 1)
