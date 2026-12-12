#!/usr/bin/env python3
"""Zureo Lite (web) desde el VPS: primer paso para emitir solo las facturas que propone la hoja Facturar UY.

Por ahora SOLO EXPLORA: entra con tu usuario, guarda cada pantalla y abre (sin tocar nada que emita) las secciones
de ventas o facturas, para armar el recorrido sin adivinar pantallas. Nunca toca Emitir, Confirmar, Guardar,
Grabar, Enviar, Aceptar ni Firmar.

  python3 zureo.py --explorar          # guarda todo en ~/zureo_explorar
  python3 zureo.py --emitidos 2026-11   # lista lo emitido en Zureo en noviembre (para comparar con la hoja)
  python3 zureo.py --explorar --tunel  # igual, saliendo por el túnel del teléfono (si Zureo no deja entrar desde el VPS)

Lee ZUREO_URL (la dirección donde entrás a Zureo Lite), ZUREO_EMPRESA (código de empresa), ZUREO_USUARIO y
ZUREO_CLAVE de /etc/subir-ordenes.env
(o ~/.subir-ordenes.env). Lo instala y lo corre vps/zureo_instalar.sh.

El recorrido completo (próximo paso, ver docs/FACTURACION.md): leer la propuesta de Facturar UY, cargar cada
e-ticket hasta la pantalla de confirmación y avisar. El último toque es tuyo.
"""
import argparse
import json
import os
import re
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from subir_ordenes import leer_env  # noqa: E402
from midinero import NAVEGADOR, limpio, proxy_telefono, resumen, tapar, visibles  # noqa: E402

PERFIL = os.path.expanduser('~/.zureo_perfil')
EXPLORAR = os.path.expanduser('~/zureo_explorar')
# Secciones que se abren para mirar (menú o enlaces con estos textos).
SECCIONES = re.compile(r'venta|factur|ticket|comprobante|informe|nuevo|nueva|emitir', re.I)
# Lo que nunca se toca: cualquier botón que pueda emitir, guardar o mandar algo.
PROHIBIDO = re.compile(r'emitir|confirmar|guardar|grabar|enviar|aceptar|firmar|finalizar|cobrar|imprimir|eliminar|borrar|anular|renovar|tienda',
                       re.I)


def guardar(page, n, nombre):
    base = os.path.join(EXPLORAR, '%02d_%s' % (n, nombre))
    page.screenshot(path=base + '.png', full_page=True)
    html = re.sub(r'(type="password"[^>]*value=")[^"]*', r'\1***', page.content())
    with open(base + '.html', 'w') as fh:
        fh.write(html)
    texto = re.sub(r'\s+', ' ', page.inner_text('body') or '').strip()
    print('\n[%02d %s]\n  %s\n  texto: %s' % (n, nombre, resumen(page), texto[:400]), flush=True)


# Carteles que aparecen al entrar: solo se cierran botones de cartel (dentro de una ventanita) con estos textos.
CERRAR_CARTEL = re.compile(r'^(aceptar|cerrar|entendido|ok|continuar|no, gracias|ahora no|recordar m[aá]s tarde|×|x)$', re.I)
# Este se toca aunque no esté dentro de un cartel reconocido (es el aviso de renovar el certificado digital).
MAS_TARDE = re.compile(r'^recordar m[aá]s tarde$', re.I)
CARTELES = '[role=dialog], [role=alertdialog], .modal.show, .modal.in, .swal2-popup, .ui-dialog, .mat-dialog-container'


def _texto(e):
    return re.sub(r'\s+', ' ', (e.inner_text() or e.get_attribute('aria-label') or '')).strip()


def ocultar_carteles(page):
    """Saca de la pantalla (solo en este navegador) los carteles que quedaron. No le avisa nada a Zureo."""
    return page.evaluate("""() => {
        const c = document.querySelectorAll('.modal, .modal-backdrop, [uib-modal-window], [uib-modal-backdrop]');
        c.forEach(e => e.remove());
        document.body.classList.remove('modal-open');
        document.body.style.overflow = '';
        return c.length;
    }""")


def cerrar_carteles(page):
    """Cierra los carteles de aviso (por ejemplo el del certificado, con "Recordar más tarde").

    Toca solo botones de cierre del cartel de más arriba, con un clic directo (sin depender de que nada lo tape).
    Si después de 3 intentos sigue habiendo carteles, los saca de la pantalla de este navegador para poder mirar
    lo que hay abajo. Nunca toca "Renovar" ni nada que mande datos.
    """
    for _ in range(3):
        carteles = visibles(page, CARTELES)
        if not carteles:
            return
        arriba = carteles[-1]
        botones = [b for b in arriba.query_selector_all('button, a, [role=button], .close') if b.is_visible()]
        cierre = [b for b in botones if CERRAR_CARTEL.match(_texto(b)) or 'close' in (b.get_attribute('class') or '')]
        if not cierre:
            print('  Hay un cartel sin botón de cierre conocido: %s | botones: %s'
                  % (re.sub(r'\s+', ' ', arriba.inner_text() or '')[:120],
                     ', '.join(_texto(b) for b in botones if _texto(b)) or '-'), flush=True)
            break
        try:
            cierre[0].evaluate('e => e.click()')
            print('  Toco "%s" en un cartel' % (_texto(cierre[0]) or 'x'), flush=True)
        except Exception as e:
            print('  No pude tocar el botón del cartel: %s' % str(e)[:100], flush=True)
            break
        time.sleep(2)
    n = ocultar_carteles(page)
    if n:
        print('  Saqué de la pantalla %d cartel(es) que no se cerraban (en Zureo no cambia nada)' % n, flush=True)


def escribir(page, selector, valor):
    campos = visibles(page, selector)
    if campos:
        campos[0].fill(valor)
    return bool(campos)


def login(page, cfg):
    """Escribe código de empresa, usuario y contraseña (campos dominio, username y password de Zureo Lite)."""
    claves = []
    for _ in range(10):
        if '#/login' not in page.url:   # la sesión quedó guardada: ya está adentro
            return
        claves = visibles(page, 'input[type=password]')
        if claves:
            break
        time.sleep(2)
    if not claves:
        return
    escribir(page, 'input[name=dominio]', cfg['ZUREO_EMPRESA'])
    if not escribir(page, 'input[name=username]', cfg['ZUREO_USUARIO']):
        otros = [e for e in visibles(page, 'input') if (e.get_attribute('type') or 'text') in ('email', 'text')
                 and e.get_attribute('name') != 'dominio']
        if otros:
            otros[0].fill(cfg['ZUREO_USUARIO'])
    claves[0].fill(cfg['ZUREO_CLAVE'])
    boton = [b for b in visibles(page, 'button, input[type=submit]')
             if re.search(r'ingres|entrar|iniciar|login|acceder', (b.inner_text() or b.get_attribute('value') or ''), re.I)]
    if boton:
        boton[0].click()
    else:
        claves[0].press('Enter')
    try:
        page.wait_for_load_state('networkidle', timeout=20000)
    except Exception:
        pass
    time.sleep(3)


def enlaces_de_secciones(page):
    """Textos de menú y enlaces que llevan a ventas o facturas, sin repetir y sin nada prohibido."""
    vistos, salida = set(), []
    for e in visibles(page, 'a, [role=menuitem], [role=link], nav li, .menu li'):
        texto = re.sub(r'\s+', ' ', (e.inner_text() or '')).strip()
        if not texto or len(texto) > 40 or texto.lower() in vistos:
            continue
        if SECCIONES.search(texto) and not PROHIBIDO.search(texto):
            vistos.add(texto.lower())
            salida.append(texto)
    return salida


PRIORIDAD = ['cfeemitidos', 'diarioventas', 'resumenmensualventas', 'facturador', 'gestorcfe']
CONSULTAR = re.compile(r'^(consultar|buscar|filtrar|ver|aplicar)$', re.I)


def consultar_mes(page):
    """En un informe: pone desde el 1 del mes pasado hasta hoy y toca Consultar (solo muestra datos)."""
    import datetime
    hoy = datetime.date.today()
    desde = (hoy.replace(day=1) - datetime.timedelta(days=1)).replace(day=1)
    fechas = visibles(page, 'input[type=date]')
    if len(fechas) >= 2:
        fechas[0].fill(desde.isoformat())
        fechas[1].fill(hoy.isoformat())
        print('  Fechas: %s a %s' % (desde.strftime('%d/%m/%Y'), hoy.strftime('%d/%m/%Y')), flush=True)
    for b in visibles(page, 'button, a, [role=button], input[type=submit]'):
        if CONSULTAR.match(_texto(b) or (b.get_attribute('value') or '')):
            b.evaluate('e => e.click()')
            print('  Toco "%s"' % (_texto(b) or b.get_attribute('value')), flush=True)
            try:
                page.wait_for_load_state('networkidle', timeout=20000)
            except Exception:
                pass
            time.sleep(4)
            break
    else:
        print('  (no encontré botón para consultar)', flush=True)


def mostrar_datos(nuevas):
    """Qué datos trajo la web en esa pantalla: dirección, cantidad de filas, campos y un ejemplo."""
    for r in nuevas:
        d = r['datos']
        filas = d if isinstance(d, list) else next((v for v in d.values() if isinstance(v, list)), None) \
            if isinstance(d, dict) else None
        if not filas:
            continue
        ejemplo = filas[0]
        campos = ', '.join(list(ejemplo.keys())[:30]) if isinstance(ejemplo, dict) else type(ejemplo).__name__
        print('  datos: %s %s → %d filas\n    campos: %s\n    ejemplo: %s'
              % (r['metodo'], limpio(r['url'].split('?')[0]), len(filas), campos,
                 json.dumps(ejemplo, ensure_ascii=False)[:500]), flush=True)


def ir(page, url):
    """Abre una dirección sin esperar a que la página quede del todo quieta (Zureo sigue pidiendo datos de fondo)."""
    page.goto(url, wait_until='domcontentloaded', timeout=45000)
    try:
        page.wait_for_load_state('networkidle', timeout=15000)
    except Exception:
        pass
    time.sleep(2)


def una_sola_vez():
    """Si ya hay otra exploración corriendo (comparten el perfil del navegador), no arranca otra."""
    import fcntl
    candado = open(os.path.expanduser('~/.zureo.lock'), 'w')
    try:
        fcntl.flock(candado, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise SystemExit('Ya hay una exploración de Zureo corriendo. Esperá a que termine o frenala con: pkill -f zureo.py')
    return candado


def explorar(tunel):
    from playwright.sync_api import sync_playwright
    cfg = leer_env()
    for k in ('ZUREO_URL', 'ZUREO_EMPRESA', 'ZUREO_USUARIO', 'ZUREO_CLAVE'):
        if not cfg.get(k):
            raise SystemExit('Falta %s en el .env (lo pide vps/zureo_instalar.sh)' % k)
    shutil.rmtree(EXPLORAR, ignore_errors=True)
    os.makedirs(EXPLORAR)
    respuestas = []

    def al_responder(r):
        if 'json' in (r.headers.get('content-type') or '') and r.request.resource_type in ('xhr', 'fetch'):
            try:
                cuerpo = r.request.post_data
                try:
                    cuerpo = tapar(json.loads(cuerpo)) if cuerpo else None
                except ValueError:
                    pass
                respuestas.append({'url': r.url, 'estado': r.status, 'metodo': r.request.method, 'envio': cuerpo,
                                   'datos': tapar(r.json())})
            except Exception:
                pass

    with sync_playwright() as p:
        extra = {'proxy': proxy_telefono()} if tunel else {}
        nav = p.chromium.launch_persistent_context(PERFIL, headless=True, locale='es-UY',
                                                   timezone_id='America/Montevideo',
                                                   viewport={'width': 1280, 'height': 900},
                                                   user_agent=NAVEGADOR, **extra)
        page = nav.pages[0] if nav.pages else nav.new_page()
        page.on('response', al_responder)
        page.on('framenavigated', lambda f: f == f.page.main_frame and print('  → %s' % limpio(f.url), flush=True))
        ir(page, cfg['ZUREO_URL'])
        time.sleep(3)
        guardar(page, 1, 'entrada')
        login(page, cfg)
        time.sleep(3)
        guardar(page, 2, 'despues_login')
        if visibles(page, 'input[type=password]'):
            texto = re.sub(r'\s+', ' ', page.inner_text('body') or '')
            error = re.search(r'(usuario[^.]*incorrect[^.]*|c[oó]digo de empresa[^.]*)', texto, re.I)
            nav.close()
            raise SystemExit('\nNo pude entrar a Zureo%s. Revisá ZUREO_EMPRESA, ZUREO_USUARIO y ZUREO_CLAVE en '
                             '~/.subir-ordenes.env (o borrá esas líneas y corré de nuevo el instalador).'
                             % (': "%s"' % error.group(1).strip() if error else ''))
        cerrar_carteles(page)
        guardar(page, 3, 'inicio')
        enlaces = page.eval_on_selector_all('a[href]', """els => els.map(e =>
            [(e.innerText || e.getAttribute('title') || '').replace(/\\s+/g, ' ').trim(), e.getAttribute('href')])""")
        rutas, vistas = [], set()
        for texto, href in enlaces:
            if not href or '#/' not in href or href in vistas:
                continue
            vistas.add(href)
            rutas.append((texto, href))
        print('\nMenú de Zureo (texto → dirección):')
        for texto, href in rutas:
            print('  %s → %s' % (texto or '-', href))
        base = page.url.split('#')[0]
        # Primero lo que sirve para comparar con la hoja y para emitir; después el resto.
        mirar = []
        for clave in PRIORIDAD:
            mirar += [(t, h) for t, h in rutas if clave in h.lower() and (t, h) not in mirar]
        print('\nVoy a mirar: %s' % (', '.join(t or h for t, h in mirar) or 'nada'))
        n = 4
        for texto, href in mirar:
            try:
                antes = len(respuestas)
                ir(page, href if href.startswith('http') else base + href[href.index('#'):])
                time.sleep(3)
                cerrar_carteles(page)
                if '/informes/' in href:
                    consultar_mes(page)
                guardar(page, n, re.sub(r'\W+', '_', (texto or href).lower())[:30])
                mostrar_datos(respuestas[antes:])
                n += 1
            except Exception as e:
                print('  No pude abrir "%s": %s' % (texto or href, str(e)[:120]))
        nav.close()

    with open(os.path.join(EXPLORAR, 'datos_web.json'), 'w') as fh:
        json.dump(respuestas, fh, ensure_ascii=False, indent=1)
    print('\nRespuestas de datos de la web: %d (en datos_web.json)' % len(respuestas))
    print('Todo en %s. Copiá desde [01 entrada] hasta acá y pasáselo a Claude.' % EXPLORAR)


FILA = re.compile(r'(\d{2}/\d{2}/\d{4})(?: \d{2}:\d{2})?\s+(e[TF][^\n$]*?[A-Z]+-\d+)\s+(.*?)\s+\$\s*([\d.]+,\d{2})'
                  r'(?:\s+\$\s*[\d.]+,\d{2}){0,3}', re.S)


def leer_ventas(page, desde, hasta):
    """Listado de ventas de Zureo entre dos fechas: [(fecha, comprobante, contacto, importe total)]. Solo lee."""
    ir(page, page.url.split('#')[0] + '#/informes/informes/diarioventas')
    cerrar_carteles(page)
    for _ in range(10):   # espera el formulario del informe
        fechas = visibles(page, 'input[type=date]')
        if len(fechas) >= 2:
            break
        time.sleep(1.5)
    print('  Campos de fecha encontrados: %d' % len(fechas), flush=True)
    if len(fechas) >= 2:
        fechas[0].fill(desde.isoformat())
        fechas[1].fill(hasta.isoformat())
        time.sleep(1)
    for b in visibles(page, 'button, a, [role=button], input[type=submit]'):
        if CONSULTAR.match(_texto(b) or (b.get_attribute('value') or '')):
            b.evaluate('e => e.click()')
            print('  Toco "Consultar" (%s a %s)' % (desde.strftime('%d/%m/%Y'), hasta.strftime('%d/%m/%Y')), flush=True)
            break
    else:
        print('  No encontré el botón Consultar', flush=True)
    for _ in range(15):   # espera hasta 30 s a que aparezcan comprobantes en la grilla
        time.sleep(2)
        if re.search(r'e[TF]\S* \S+ [A-Z]+-\d+', page.inner_text('body') or ''):
            break
    filas = []
    for tr in page.query_selector_all('tr.dx-data-row, tbody tr'):   # la grilla, celda por celda
        celdas = [re.sub(r'\s+', ' ', td.inner_text() or '').strip() for td in tr.query_selector_all('td')]
        celdas = [c for c in celdas if c]
        if len(celdas) >= 4 and re.match(r'\d{2}/\d{2}/\d{4}', celdas[0]) and re.search(r'[A-Z]+-\d+', celdas[1]):
            filas.append((celdas[0][:10], celdas[1], celdas[2], celdas[-1]))
    texto = page.inner_text('body') or ''
    if not filas:   # si la grilla no tiene esa forma, se lee del texto de la página
        filas = [(f, c.strip(), n.strip(), '$ ' + t) for f, c, n, t in FILA.findall(texto)]
    if not filas:   # para ver qué pasó sin la captura
        i = texto.find('LISTADO DE VENTAS')
        print('  Lo que muestra la pantalla:\n  %s' % re.sub(r'\s+', ' ', texto[i if i >= 0 else 0:])[:900], flush=True)
        print('  Campos de fecha: %s' % [(e.get_attribute('name'), e.input_value()) for e in visibles(page, 'input')][:8])
    return filas


def emitidos(mes, tunel):
    """Muestra los comprobantes emitidos en Zureo en un mes (AAAA-MM), para comparar con la hoja. No emite nada."""
    import datetime
    from playwright.sync_api import sync_playwright
    cfg = leer_env()
    anio, m = (int(x) for x in mes.split('-'))
    desde = datetime.date(anio, m, 1)
    hasta = (desde.replace(day=28) + datetime.timedelta(days=4)).replace(day=1) - datetime.timedelta(days=1)
    os.makedirs(EXPLORAR, exist_ok=True)
    with sync_playwright() as p:
        extra = {'proxy': proxy_telefono()} if tunel else {}
        nav = p.chromium.launch_persistent_context(PERFIL, headless=True, locale='es-UY',
                                                   timezone_id='America/Montevideo',
                                                   viewport={'width': 1280, 'height': 900},
                                                   user_agent=NAVEGADOR, **extra)
        page = nav.pages[0] if nav.pages else nav.new_page()
        ir(page, cfg['ZUREO_URL'])
        login(page, cfg)
        time.sleep(3)
        if visibles(page, 'input[type=password]'):
            nav.close()
            raise SystemExit('No pude entrar a Zureo: revisá ZUREO_EMPRESA, ZUREO_USUARIO y ZUREO_CLAVE.')
        cerrar_carteles(page)
        filas = leer_ventas(page, desde, hasta)
        page.screenshot(path=os.path.join(EXPLORAR, 'ventas_%s.png' % mes), full_page=True)
        nav.close()
    print('\nComprobantes en Zureo del %s al %s: %d' % (desde.strftime('%d/%m/%Y'), hasta.strftime('%d/%m/%Y'), len(filas)))
    for f, c, n, t in filas:
        print('  %s  %-16s  %-34s  %s' % (f, c, n[:34], t))
    if not filas:
        print('  (no encontré filas: mirá %s/ventas_%s.png)' % (EXPLORAR, mes))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--explorar', action='store_true', help='entra y guarda las pantallas (no emite nada)')
    ap.add_argument('--emitidos', metavar='AAAA-MM', help='muestra lo emitido en Zureo ese mes (no emite nada)')
    ap.add_argument('--tunel', action='store_true', help='salir por el túnel del teléfono')
    a = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)   # que cada línea llegue al log en el momento
    candado = una_sola_vez()  # noqa: F841 (se mantiene abierto mientras corre)
    if a.emitidos:
        emitidos(a.emitidos, a.tunel)
    elif a.explorar:
        explorar(a.tunel)
    else:
        ap.error('usá --explorar o --emitidos AAAA-MM')


if __name__ == '__main__':
    main()
