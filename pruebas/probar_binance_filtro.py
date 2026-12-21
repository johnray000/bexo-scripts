"""Filtro de Binance: la sección de métodos se encuentra con el título viejo y con el nuevo (20/12: "Método(s) de pago").
Uso: python3 pruebas/probar_binance_filtro.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import binance_orden as b  # noqa: E402

N = b.N
bien = n = 0


def ver(nombre, ok, detalle=''):
    global bien, n
    n += 1
    bien += bool(ok)
    print('%s %s%s' % ('BIEN' if ok else 'MAL ', nombre, ' · ' + str(detalle) if detalle else ''))


def pantalla(titulo, etiqueta='Todo'):
    """Como la captura del 20/12: título, etiqueta a la derecha, 6 botones y abajo País/región."""
    return [N(titulo, 230, 1288, 'TextView', '', False, None), N(etiqueta, 935, 1285, 'TextView', '', True, None),
            N('Todo', 284, 1406, 'Button', '', True, None), N('Pago Movil', 795, 1406, 'Button', '', True, None),
            N('Banesco', 284, 1521, 'Button', '', True, None), N('Banco de Venezuela', 795, 1521, 'Button', '', True, None),
            N('Mercantil', 284, 1636, 'Button', '', True, None),
            N('Transferencia Bancaria', 795, 1636, 'Button', '', True, None),
            N('País/región', 150, 1842, 'TextView', '', False, None), N('Restablecer', 284, 2200, 'Button', '', True, None)]


merc = {'id': 'Mercantil', 'nombre': 'Mercantil'}
for tit in ('Método de Pago', 'Método(s) de pago'):
    ns = pantalla(tit)
    ver('"%s": encuentra Mercantil entre los botones' % tit, any(b.es_metodo(x.t, merc) for x in b.botones_metodo(ns)))
    ver('"%s": la etiqueta dice Todo y no hay ninguno elegido' % tit,
        b.etiqueta_metodo(ns) == 'Todo' and b.seleccionados(ns) is None)
ver('con uno elegido la etiqueta lo muestra', b.seleccionados(pantalla('Método(s) de pago', 'Mercantil')) == 1)
ver('sin el título no hay botones', b.botones_metodo(pantalla('Otra cosa')) == [])

# 21/12: lista bajada (sin Comprar / Vender arriba) no es el inicio
bajada = [N('USDT', 130, 157, 'TextView', '', True, None), N('114,000', 330, 157, 'TextView', '', True, None),
          N('TKD_Trader', 175, 1028, 'TextView', '', False, None), N('Vender', 942, 1309, 'TextView', '', True, None),
          N('P2P', 108, 2257, 'TextView', '', True, None), N('Órdenes', 324, 2257, 'TextView', '', True, None),
          N('Anuncios', 540, 2257, 'TextView', '', True, None), N('Chat', 756, 2257, 'TextView', '', True, None)]
ver('lista bajada: la reconoce (no es el inicio)', b.que_es(bajada) == 'p2p bajada', b.que_es(bajada))
arriba = bajada + [N('Comprar', 150, 350, 'TextView', '', True, None), N('Vender', 350, 350, 'TextView', '', True, None),
                   N('Rápido', 220, 196, 'TextView', '', True, None)]
ver('lista arriba: sigue siendo p2p', b.que_es(arriba) == 'p2p', b.que_es(arriba))
ver('inicio: sigue siendo inicio', b.que_es([N('P2P', 160, 700, 'TextView', '', True, None),
                                             N('Depositar', 400, 700, 'TextView', '', True, None)]) == 'inicio')

print('%d de %d bien' % (bien, n))
sys.exit(0 if bien == n else 1)
