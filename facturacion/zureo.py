#!/usr/bin/env python3
"""Zureo Lite (web) desde el VPS: primer paso para emitir solo las facturas que propone la hoja Facturar UY.

Por ahora SOLO EXPLORA: entra con tu usuario, guarda cada pantalla y abre (sin tocar nada que emita) las secciones
de ventas o facturas, para armar el recorrido sin adivinar pantallas. Nunca toca Emitir, Confirmar, Guardar,
Grabar, Enviar, Aceptar ni Firmar.

  python3 zureo.py --explorar          # guarda todo en ~/zureo_explorar
  python3 zureo.py --explorar --tunel  # igual, saliendo por el túnel del teléfono (si Zureo no deja entrar desde el VPS)

Lee ZUREO_URL (la dirección donde entrás a Zureo Lite), ZUREO_USUARIO y ZUREO_CLAVE de /etc/subir-ordenes.env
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
from midinero import NAVEGADOR, limpio, pedir_codigo, proxy_telefono, resumen, tapar, visibles  # noqa: E402

PERFIL = os.path.expanduser('~/.zureo_perfil')
EXPLORAR = os.path.expanduser('~/zureo_explorar')
# Secciones que se abren para mirar (menú o enlaces con estos textos).
SECCIONES = re.compile(r'venta|factur|ticket|comprobante|nuevo|nueva|emitir', re.I)
# Lo que nunca se toca: cualquier botón que pueda emitir, guardar o mandar algo.
PROHIBIDO = re.compile(r'emitir|confirmar|guardar|grabar|enviar|aceptar|firmar|finalizar|cobrar|imprimir|eliminar|borrar|anular',
                       re.I)


def guardar(page, n, nombre):
    base = os.path.join(EXPLORAR, '%02d_%s' % (n, nombre))
    page.screenshot(path=base + '.png', full_page=True)
    html = re.sub(r'(type="password"[^>]*value=")[^"]*', r'\1***', page.content())
    with open(base + '.html', 'w') as fh:
        fh.write(html)
    texto = re.sub(r'\s+', ' ', page.inner_text('body') or '').strip()
    print('\n[%02d %s]\n  %s\n  texto: %s' % (n, nombre, resumen(page), texto[:400]), flush=True)


def login(page, cfg):
    """Escribe usuario y contraseña si la página los pide."""
    claves = []
    for _ in range(10):
        claves = visibles(page, 'input[type=password]')
        if claves:
            break
        time.sleep(2)
    if not claves:
        return
    usuario = [e for e in visibles(page, 'input') if (e.get_attribute('type') or 'text') in ('email', 'text')]
    if usuario:
        usuario[0].fill(cfg['ZUREO_USUARIO'])
    claves[0].fill(cfg['ZUREO_CLAVE'])
    boton = [b for b in visibles(page, 'button, input[type=submit]')
             if re.search(r'ingres|entrar|iniciar|login|acceder', (b.inner_text() or b.get_attribute('value') or ''), re.I)]
    if boton:
        boton[0].click()
    else:
        claves[0].press('Enter')
    page.wait_for_load_state('networkidle', timeout=60000)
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


def explorar(tunel):
    from playwright.sync_api import sync_playwright
    cfg = leer_env()
    for k in ('ZUREO_URL', 'ZUREO_USUARIO', 'ZUREO_CLAVE'):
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
        page.goto(cfg['ZUREO_URL'], wait_until='networkidle', timeout=60000)
        guardar(page, 1, 'entrada')
        login(page, cfg)
        guardar(page, 2, 'despues_login')
        if visibles(page, 'input[type=password]') or pedir_codigo(page):
            guardar(page, 3, 'despues_codigo')
        inicio = page.url
        secciones = enlaces_de_secciones(page)
        print('\nSecciones de ventas o facturas que encontré: %s' % (', '.join(secciones) or 'ninguna'))
        n = 4
        for texto in secciones[:6]:
            try:
                page.get_by_text(texto, exact=True).first.click(timeout=10000)
                page.wait_for_load_state('networkidle', timeout=30000)
                time.sleep(3)
                guardar(page, n, re.sub(r'\W+', '_', texto.lower())[:30])
                n += 1
                for sub in enlaces_de_secciones(page):   # un nivel más (por ejemplo "Nuevo e-Ticket"), sin emitir
                    if sub in secciones:
                        continue
                    try:
                        page.get_by_text(sub, exact=True).first.click(timeout=8000)
                        page.wait_for_load_state('networkidle', timeout=30000)
                        time.sleep(3)
                        guardar(page, n, re.sub(r'\W+', '_', sub.lower())[:30])
                        n += 1
                    except Exception as e:
                        print('  No pude abrir "%s": %s' % (sub, str(e)[:120]))
                    break
            except Exception as e:
                print('  No pude abrir "%s": %s' % (texto, str(e)[:120]))
            page.goto(inicio, wait_until='networkidle', timeout=60000)
        nav.close()

    with open(os.path.join(EXPLORAR, 'datos_web.json'), 'w') as fh:
        json.dump(respuestas, fh, ensure_ascii=False, indent=1)
    print('\nRespuestas de datos de la web: %d (en datos_web.json)' % len(respuestas))
    print('Todo en %s. Copiá desde [01 entrada] hasta acá y pasáselo a Claude.' % EXPLORAR)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--explorar', action='store_true', help='entra y guarda las pantallas (no emite nada)')
    ap.add_argument('--tunel', action='store_true', help='salir por el túnel del teléfono')
    a = ap.parse_args()
    if not a.explorar:
        ap.error('por ahora solo existe --explorar: el recorrido se arma con lo que se vea ahí')
    explorar(a.tunel)


if __name__ == '__main__':
    main()
