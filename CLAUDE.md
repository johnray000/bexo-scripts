# bexo-scripts

Todo lo que mueve el negocio de john: comprobantes por WhatsApp, órdenes P2P (Binance, Bybit, OKX, Bitget),
la Brújula P2P y el intake de clientes. El radar de spreads vive en otro repo (`johnray000/radar-p2p`).

## Dónde corre cada cosa

| Carpeta | Corre en | Cómo se actualiza |
|---|---|---|
| `apps-script/` | Google Apps Script (planilla "WZP INTAKE docker google cloud") | `sh ~/bexo-scripts/actualizar.sh` en el teléfono |
| `telefono/`, `*.py` de la raíz | Teléfono (Termux + ADB) | el mismo `actualizar.sh` (los scripts leen de `~/bexo-scripts`) |
| `vps/dashboard_*`, `vps/zelle_confianza.py`, `vps/revisar_brujula.py` | VPS, servicio `dashboard-p2p` (Brújula P2P, puerto 8091) | `curl -fsSL https://raw.githubusercontent.com/johnray000/bexo-scripts/main/vps/actualizar_brujula.sh \| sudo bash` |
| `vps/` (resto) | VPS (WAHA, relay, cron) | cada script dice cómo se instala |

## VPS: acceso y memoria (revisión 15/12)

- **La Brújula (8091) y el radar (8095) se abren SOLO por Tailscale:** `http://100.116.121.75:8091` (Brújula) y
  `:8095` (radar). El 15/12 se borró la regla de firewall `tablero-p2p`: no volver a abrir el puerto a internet.
  Abiertos a internet quedan SSH, WAHA (8080) y `relay-binance` (8082), porque los usa el Apps Script.
- Clave de la Brújula: `sudo grep -E "USUARIO|CLAVE" /etc/dashboard-p2p.env` (nunca copiarla al repo).
- Memoria (e2-micro, 954 MB): ~300 MB disponibles. WAHA ~220 MB (GOWS), radar ~54 MB, Brújula ~8-13 MB, relay ~10 MB,
  Docker ~60 MB. Justo pero sano. Las alarmas (`alerta_compras.py`) corren en el teléfono: no dependen del radar ni de
  la Brújula. Detalle completo en `docs/CONTEXTO.md` de `johnray000/radar-p2p`.

## Reglas

- **El teléfono y el VPS usan siempre `main`.** Las ramas son solo para trabajar. Cuando algo está listo
  para que john lo pruebe, se mergea a `main` ese día y se le pasa un único comando (`actualizar.sh` o
  `actualizar_brujula.sh`). Nunca pedirle que cambie de rama ni que instale desde otra rama.
- El repo es público: ningún dato privado en el código (van en Propiedades del script, ver `apps-script/0_Config.gs`).
- Comandos para john: numerados, uno por bloque, con una línea de qué hace, sin `&&` ni `;`.
- Textos en español rioplatense. john no quiere avisos de error que no sepa qué hacer con ellos.

## Para seguir leyendo

- `COMO_FUNCIONA.md`: el recorrido de un comprobante, los botones y qué tiene que estar andando.
- `docs/FACTURACION.md`: la facturación de Uruguay (Movs UY → hoja Facturar UY) y el plan para emitir en Zureo.
- `pruebas/BRUJULA_REVISION.md`: cómo revisar los números de la Brújula (`node pruebas/probar_brujula.js`).
- `apps-script/LEEME.md`: clasp y `subir.sh`.
