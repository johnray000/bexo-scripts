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

# 21/12: el filtro de terceros también en el teléfono (PEDOSPRO: "SOLO TITULARES" pasó con la descripción vacía)
for texto, descarta in (('Saludos, SOLO TITULARES Los pagos se realizan rápidamente solo a titulares', True),
                        ('No acepto pago de terceros bajo ningún término', True),
                        ('No realizo pago a cuentas de terceros', True),            # frase de la hoja Filtro
                        ('Activo pagos de terceros', False),
                        ('Pago desde tercero, si no leiste los terminos no me culpes', False),
                        ('Soy titular, pago rápido', False), ('', False)):
    m = b.motivo_descarte(texto)
    ver('filtro: %s → %s' % (texto[:40] or '(vacía)', m or 'pasa'), bool(m) == descarta)

# el anuncio de la pre-orden dice "solo titulares": se usa la reserva, sin abrir la app con ese
_orig = b.detalle_anuncio
DET = {'1': {'apodo': 'Titulares', 'precio': 100.0, 'min': 1, 'max': 99999, 'descripcion': 'Saludos, SOLO TITULARES',
             'metodos': [{'id': 'PagoMovil', 'nombre': 'Pago Movil'}]},
       '2': {'apodo': 'Reserva', 'precio': 99.9, 'min': 1, 'max': 99999, 'descripcion': 'Pago rápido',
             'metodos': [{'id': 'PagoMovil', 'nombre': 'Pago Movil'}]}}
b.detalle_anuncio = lambda ad: DET[ad]
b.paso = lambda t: None
cands, met, princ = b.armar_candidatos('1', ['2'], 5000, 'PagoMovil')
ver('pre-orden "solo titulares": queda solo la reserva', [c['apodo'] for c in cands] == ['Reserva'], cands)
# 21/12 (john): si es de confianza (conf= del Apps Script) se usa igual
LINK = 'https://c2c.binance.com/es-LA/adv?code=1&monto=5000&pago=PagoMovil&alt=2&conf=1&mov=MOV-9&seq=rec-MOV-9'
ver('el link dice cuáles son de confianza', b.de_confianza(LINK) == {'1'}, b.de_confianza(LINK))
cands, met, princ = b.armar_candidatos('1', ['2'], 5000, 'PagoMovil', b.de_confianza(LINK))
ver('de confianza con "solo titulares": se usa igual', [c['apodo'] for c in cands] == ['Titulares', 'Reserva'] and
    cands[0]['confianza'] and not cands[1]['confianza'], cands)
b.detalle_anuncio = _orig

# en la pantalla de la orden: si la app muestra "solo titulares", se frena sin tocar nada
orden = [N('Vender USDT', 540, 140, 'TextView', '', False, None), N('Vendes', 135, 723, 'TextView', '', False, None),
         N('Info. del anunciante', 214, 1140, 'TextView', '', False, None),
         N('Saludos, SOLO TITULARES', 250, 1394, 'TextView', '', False, None),
         N('Realizar Orden', 540, 2190, 'Button', '', True, None)]
b.frenar = lambda motivo, nombre='', ns=None: (_ for _ in ()).throw(b.Frenado(motivo))
try:
    b.completar_orden(orden, 'PEDOSPRO', {'id': 'PagoMovil', 'nombre': 'Pago Movil'}, 11400)
    r = 'no frenó'
except b.Frenado as e:
    r = str(e)
ver('orden con "solo titulares": se frena antes de tocar', 'no la armé' in r, r)
try:
    b.completar_orden(orden, 'PEDOSPRO', {'id': 'PagoMovil', 'nombre': 'Pago Movil'}, 11400, confianza=True)
    r = 'no frenó'
except b.Frenado as e:
    r = str(e)
ver('orden de confianza con "solo titulares": no se frena por eso', 'no la armé' not in r, r)

# 21/12: una sola notificación por recorrido (mismo sequence_id en ntfy, nada de Termux si ntfy anda)
import bexo_ntfy  # noqa: E402
ver('id del recorrido: el seq= del link', b.secuencia_de(LINK) == 'rec-MOV-9', b.secuencia_de(LINK))
ver('sin seq=, sale del mov=', b.secuencia_de(LINK.replace('&seq=rec-MOV-9', '')) == 'rec-MOV-9')
ver('Mercantil de un reparto: "#2" → igual que el Apps Script', bexo_ntfy.secuencia('MOV-9#2') == 'rec-MOV-9-2')
enviados, termux = [], []
_tema, _enviar, _run = bexo_ntfy.tema, bexo_ntfy._enviar, b.subprocess.run
bexo_ntfy.tema = lambda: 'bexo-prueba'
bexo_ntfy.publicar.__globals__['_enviar'] = lambda c: enviados.append(c)
b.subprocess.run = lambda cmd, **k: termux.append(cmd)
bexo_ntfy.SECUENCIA = 'rec-MOV-9'
b.avisar('Binance: armando la orden…', 'x', 2)
b.avisar('Binance: ORDEN LISTA ✅', 'y', 4)
import time as _t  # noqa: E402
_t.sleep(0.2)
ver('los avisos del recorrido llevan el mismo id (ntfy reemplaza el anterior)',
    len(enviados) == 2 and all(c.get('sequence_id') == 'rec-MOV-9' for c in enviados), enviados)
ver('con ntfy no se suma la notificación de Termux', termux == [], termux)
bexo_ntfy.tema = lambda: ''
b.avisar('Binance: me frené', 'z', 4)
ver('sin ntfy, sí la de Termux', len(termux) == 1 and 'termux-notification' in termux[0][0], termux)
bexo_ntfy.tema, b.subprocess.run = _tema, _run
bexo_ntfy.publicar.__globals__['_enviar'] = _enviar

# 23/12: el panel abrió sin interruptores y con 2 métodos elegidos de antes (Banco de Venezuela + Mercantil)
_tocar, _nodos, _frenar, _tam = b.tocar, b.nodos, b.frenar, b.tamano_pantalla
b.tamano_pantalla = lambda: (1080, 2400)
b.frenar = lambda motivo, nombre='', ns=None: (_ for _ in ()).throw(b.Frenado(motivo))
toques = []
b.tocar = lambda que, x, y: toques.append(que)
sin = pantalla('Método(s) de pago', '(2 seleccionado/s)')
ver('sin interruptores: no frena, sigue', b.poner_interruptores(sin, b.INTERRUPTORES) is sin and not toques)
ver('primera vuelta sin interruptores: tampoco frena', b.poner_interruptor(sin, b.PRIMERA_VUELTA, False) is sin)


# 23/12, 11:39: Mercantil quedó de la orden anterior y se sumó a Pago Movil. Un panel de mentira que se porta como el
# teléfono: cada toque marca o desmarca, "Todo" borra, y la pantalla se dibuja en píxeles con los bordes medidos.
class Panel:
    ANCHO, ALTO = 1080, 2400
    BOTONES = ['Todo', 'Mercantil', 'Pago Movil', 'Banesco', 'Banco de Venezuela', 'Provincial']

    def __init__(self, marcados=(), oculto=0, etiqueta='bien', todo_falla=0, ciego=False, muertos=(), mudos=0,
                 mezcla=False, corrido=0, claro=False):
        self.m, self.oculto, self.etiqueta = set(marcados), oculto, etiqueta
        self.todo_falla, self.ciego, self.muertos, self.mudos = todo_falla, ciego, muertos, mudos
        self.mezcla, self.corrido, self.claro = mezcla, corrido, claro
        self.orden, self.toques = list(self.BOTONES), []

    def lugar(self, i):
        return (284, 795)[i % 2], 1091 + self.corrido + 115 * (i // 2)

    def nodos(self):
        cuantos = len(self.m) + self.oculto
        ns = [N('Método(s) de pago', 228, 974 + self.corrido, 'TextView', '', False, None)]
        if cuantos and self.etiqueta == 'bien':
            ns.append(N('(%d seleccionado/s)' % cuantos, 603, 974 + self.corrido, 'TextView', '', False, None))
        ns.append(N('Todo', 933, 972 + self.corrido, 'TextView', '', True, None))
        ns += [N(t, *self.lugar(i), 'Button', '', True, None) for i, t in enumerate(self.orden)]
        return ns + [N('País/región', 150, 1528 + self.corrido, 'TextView', '', False, None),
                     N('(1 seleccionado/s)', 500, 1528 + self.corrido, 'TextView', '', False, None),
                     N('Restablecer', 284, 2200, 'Button', '', True, None),
                     N('Confirmar', 795, 2200, 'Button', '', True, None)]

    def tocar(self, que, x, y):
        t = [t for i, t in enumerate(self.orden) if self.lugar(i) == (x, y)]
        assert t, 'tocó fuera de los botones: %s (%d, %d)' % (que, x, y)
        self.toques.append(t[0])
        if self.mudos:                      # el toque no agarró
            self.mudos -= 1
        elif t[0] == 'Todo':
            if self.todo_falla:
                self.todo_falla -= 1
            else:
                self.m, self.oculto = set(), 0
        elif t[0] not in self.muertos:
            self.m ^= {t[0]}
        if self.etiqueta == 'tarda':        # 17:21: la etiqueta avisa recién después de tocar algo
            self.etiqueta = 'bien'
        if self.mezcla:                     # la app pasa los marcados adelante
            self.orden = ['Todo'] + sorted(self.BOTONES[1:], key=lambda b_: b_ not in self.m)

    def foto(self, *a, **k):
        if self.ciego:
            return b''
        fondo, comun, marcado = ((255, 255, 255), (234, 236, 239), (30, 35, 41)) if self.claro else \
            ((32, 38, 48), (51, 59, 71), (234, 236, 239))
        d = bytearray(bytes(fondo + (255,)) * (self.ANCHO * self.ALTO))
        for i, t in enumerate(self.orden):
            x, y = self.lugar(i)
            si = t in self.m or (t == 'Todo' and not self.m)
            for lado in (-45, -44, -43, 42, 43, 44):
                ini = ((y + lado) * self.ANCHO + x - 242) * 4
                d[ini:ini + 484 * 4] = bytes((marcado if si else comun) + (255,)) * 484
        return b''.join(v.to_bytes(4, 'little') for v in (self.ANCHO, self.ALTO, 1, 0)) + bytes(d)


_bytes, _sleep, _adb = b.adb_bytes, b.time.sleep, b.adb
b.time.sleep = lambda s: None
PM = {'id': 'PagoMovil', 'nombre': 'Pago Movil'}


def elegir(metodo=PM, **k):
    p = Panel(**k)
    b.tocar, b.nodos, b.adb_bytes = p.tocar, p.nodos, p.foto
    try:
        b.poner_metodo(p.nodos(), metodo)
        return p, 'ok'
    except b.Frenado as e:
        return p, str(e)


for nombre, k in (
        ('ninguno elegido', {}),
        ('ya estaba Pago Movil: no lo toca', dict(marcados=['Pago Movil'])),
        ('11:39: Mercantil de antes, con etiqueta', dict(marcados=['Mercantil'])),
        ('11:39: Mercantil de antes y la etiqueta no avisa', dict(marcados=['Mercantil'], etiqueta='tarda')),
        ('Mercantil + Pago Movil juntos (la captura)', dict(marcados=['Mercantil', 'Pago Movil'])),
        ('Mercantil + Pago Movil y la etiqueta no avisa', dict(marcados=['Mercantil', 'Pago Movil'], etiqueta='tarda')),
        ('17:21: Pago Movil elegido sin que la etiqueta avise', dict(marcados=['Pago Movil'], etiqueta='tarda')),
        ('la etiqueta no avisa nunca', dict(marcados=['Mercantil'], etiqueta='nunca')),
        ('tres de antes', dict(marcados=['Mercantil', 'Banesco', 'Provincial'])),
        ('"Todo" no borra: los destilda uno por uno', dict(marcados=['Mercantil', 'Banesco'], todo_falla=9)),
        ('"Todo" no borra y Pago Movil ya estaba', dict(marcados=['Mercantil', 'Pago Movil'], todo_falla=9)),
        ('uno elegido que no se ve entre los botones', dict(oculto=1)),
        ('Pago Movil y otro que no se ve', dict(marcados=['Pago Movil'], oculto=1)),
        ('un toque que no agarra', dict(marcados=['Mercantil'], mudos=1)),
        ('la app reordena los botones', dict(marcados=['Banco de Venezuela'], mezcla=True)),
        ('modo claro', dict(marcados=['Mercantil'], claro=True)),
        ('sin poder ver la pantalla, Mercantil de antes', dict(marcados=['Mercantil'], ciego=True)),
        ('sin poder ver la pantalla, sin etiqueta', dict(marcados=['Mercantil'], ciego=True, etiqueta='tarda')),
        ('sin poder ver la pantalla, Pago Movil ya estaba', dict(marcados=['Pago Movil'], ciego=True))):
    p, r = elegir(**k)
    ver('método · ' + nombre, r == 'ok' and p.m == {'Pago Movil'} and not p.oculto, '%s %s' % (r, p.toques))
    if nombre.startswith('ya estaba'):
        ver('método · ya estaba: cero toques', p.toques == [])
p, r = elegir(merc, marcados=['Pago Movil'])
ver('método · al revés: quería Mercantil y estaba Pago Movil', r == 'ok' and p.m == {'Mercantil'}, p.toques)
for nombre, k in (('Mercantil no se deja destildar', dict(marcados=['Mercantil'], todo_falla=9, muertos=['Mercantil'])),
                  ('Pago Movil no se deja elegir', dict(muertos=['Pago Movil'])),
                  ('uno escondido que no se borra', dict(oculto=1, todo_falla=9)),
                  ('a ciegas y "Todo" no borra', dict(marcados=['Mercantil'], ciego=True, todo_falla=9))):
    p, r = elegir(**k)
    ver('método · frena sin confirmar: ' + nombre, 'No confirmé el filtro' in r, r)

# todas las combinaciones de marcados, con y sin etiqueta: termina SIEMPRE con uno solo, el correcto
import itertools  # noqa: E402
mal = [(c, e, z) for k in range(4) for c in itertools.combinations(Panel.BOTONES[1:], k)
       for e in ('bien', 'tarda', 'nunca') for z in (0, 9)
       for p, r in [elegir(marcados=c, etiqueta=e, todo_falla=z)] if r != 'ok' or p.m != {'Pago Movil'}]
ver('método · todas las combinaciones de hasta 3 marcados', not mal, mal[:3])

# la sección cortada abajo: baja hasta verla entera antes de tocar
p = Panel(marcados=['Banco de Venezuela'], corrido=850)
b.tocar, b.nodos, b.adb_bytes = p.tocar, p.nodos, p.foto


def _bajar(*a, **k):
    if a[:3] == ('shell', 'input', 'swipe'):
        p.corrido -= int(a[4]) - int(a[6])


b.adb = _bajar
b.poner_metodo(p.nodos(), PM)
ver('método · baja hasta ver toda la sección', p.m == {'Pago Movil'} and p.corrido < 600, (p.corrido, p.toques))
b.adb_bytes, b.time.sleep, b.adb = _bytes, _sleep, _adb
b.tocar, b.nodos, b.frenar, b.tamano_pantalla = _tocar, _nodos, _frenar, _tam

# 23/12: al armar, los datos de la cuenta destino quedan en el portapapeles (pedidos al Apps Script, no por ntfy)
import io, json as _json, tempfile as _tf  # noqa: E401,E402
_env = _tf.NamedTemporaryFile('w', delete=False)
_env.write('WEBAPP_URL=https://script.google.com/macros/s/X/exec\nORDENES_TOKEN=tok\n')
_env.close()
pedidos, copiado = [], []
class _R(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False
def _abrir(req, timeout=0):
    pedidos.append(_json.loads(req.data))
    return _R(_json.dumps({'ok': True, 'texto': '01020000000000004444\nAna Gil\n30000001\n0102 Venezuela\nTransfer'}).encode())
LP = 'https://c2c.binance.com/es-LA/adv?code=1&monto=5000&pago=PagoMovil&mov=MOV-9&parte=3&seq=rec-MOV-9-3'
ok = b.copiar_datos(LP, _env.name, _abrir, lambda cmd, **k: copiado.append((cmd, k.get('input'))))
ver('copia los datos del pago 3 al portapapeles', ok and pedidos[-1] == {'datosCuenta': 'MOV-9#3', 'token': 'tok'} and
    copiado[-1][0] == ['termux-clipboard-set'] and 'Ana Gil' in copiado[-1][1], (pedidos, copiado))
ver('sin mov= (link a mano) no pide nada', b.copiar_datos(LP.replace('&mov=MOV-9', ''), _env.name, _abrir) is False)
ver('si la planilla no responde, sigue sin copiar', b.copiar_datos(LP, _env.name, lambda *a, **k: (_ for _ in ()).throw(OSError('sin red'))) is False)
os.unlink(_env.name)

print('%d de %d bien' % (bien, n))
sys.exit(0 if bien == n else 1)
