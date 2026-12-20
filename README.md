# bexo-scripts


> **¿Perdido? Empezá por `COMO_FUNCIONA.md`**: el flujo comprobante → ntfy → Armar en Binance → FIN, qué tiene que
> estar andando en el teléfono, el intake y qué hacer si algo falla.

Scripts que corren en el teléfono (Termux). Sin claves: la key de Binance vive solo en
`~/.subir-ordenes.env` del teléfono.

- `subir_ordenes.py`: lee las órdenes P2P de Binance (solo lectura) y las manda al Apps Script.
- `bybit_ordenes.py`: lo mismo para Bybit (API P2P, key de solo lectura en `BYBIT_KEY`/`BYBIT_SECRET`); las manda a la
  hoja Ordenes_P2P con Exchange = Bybit y se unen por número de orden con las del export. `--probar` no sube nada.
- `telefono/subir.sh`: lo corre Termux cada 4 horas; antes baja la última versión de este repo. Corre los dos
  (Bybit solo si está `BYBIT_KEY` en el .env).

Log en el teléfono: `tail -5 ~/subir.log`
- `alerta_compras.py`: alarma (notificación + pitidos, sin voz) por las órdenes de tus anuncios de Binance y Bybit: compra abierta
  (pitidos cada 5 min hasta que pagues) y venta nueva (un ding-ding al 75%; si en 10 min no tocaste YA ME ENTERÉ,
  uno más al máximo y nada más) y venta pagada (escalera de notas,
  mismo esquema); revisa Binance y Bybit (si está BYBIT_KEY) cada 2 min, las dos con su lista EN VIVO de órdenes
  sin terminar (Binance: `agent/orderMatch/listOrders`; si falla, sigue con el historial). Si la orden es en el anuncio de
  otro (la tomaste vos), solo suena cuando te pagaron y tenés que liberar; la notificación dice "Tu anuncio" o "Anuncio de otro". `telefono/alerta.sh` la arranca si no está corriendo (Termux lo corre cada 15 min).
  Log: `tail -5 ~/alerta.log`
- `bybit_contraparte.py`: con cada orden nueva de Bybit la alarma manda además por ntfy una tarjeta (sin voz) con la ficha de la
  contraparte: semáforo 🔴🟡🟢 y negativos en el título; positivos, antigüedad, últimos 30 días y cuántas veces operó
  con vos abajo (si le subieron los negativos desde la última vez, lo dice). Botón 👎 VER NEGATIVOS abre su perfil en la web.
  Se acuerda de todos en `~/.bybit_contrapartes.json`: `python bybit_contraparte.py` los lista, `--buscar apodo` busca,
  `--probar` muestra la ficha de tu última contraparte. La API de Bybit da cuántos negativos, no el texto.
- `facturacion/prex.py`: lee las entradas de plata de Prex (lista de Movimientos + detalle de cada una) por ADB.
  La huella la ponés vos; solo lee. `--probar` las muestra y las guarda en Descargas/prex_entradas.csv.
  `--pantalla NOMBRE` guarda la pantalla de cualquier app en Descargas y vibra al terminar.
- `facturacion/itau.py`: lo mismo para la cuenta CC Pesos de Itaú (pestaña entradas; abre cada una para el ordenante).
- `facturacion/ocablue.py`: lo mismo para la Cuenta pesos de OCA Blue (Ver movimientos; abre cada entrada para el ordenante).
- `facturacion/mercadopago.py`: lo mismo para Mercado Pago (Tu dinero → Ver todos; lee nombre y hora de la lista).
  `telefono/movs_uy.sh` corre una de estas apps por botón (lunes, miércoles y viernes, de a una).
  Qué se hace con esos movimientos (la hoja Facturar UY): `docs/FACTURACION.md`.
- `facturacion/zureo.py --explorar`: entra a Zureo Lite desde el VPS y guarda las pantallas (no emite nada).
  Lo instala `vps/zureo_instalar.sh`. Es el primer paso para emitir las facturas de Facturar UY.
- `telefono/adb_reconectar.sh`: después de reiniciar, alerta.sh pone la notificación "ADB desconectado" con RECONECTAR; abre la Depuración inalámbrica, se conecta y deja fijo el 5555. También como acceso directo (Termux:Widget, `~/.shortcuts`).
- `facturacion/midinero.py`: MiDinero desde su web, en el VPS (la app no deja leer la pantalla). Playwright + Chromium;
  `--explorar` guarda cada pantalla y los datos de la web. Necesita MIDINERO_EMAIL y MIDINERO_CLAVE en el .env.
  MiDinero bloquea IPs de fuera de Uruguay: el VPS sale por `telefono/tunel_vps.sh` (SSH del teléfono al VPS que deja
  un proxy SOCKS en 127.0.0.1:1080 del VPS; lo levanta alerta.sh cada 15 min si está VPS_SSH en el .env). Log: `~/tunel.log`.
- `apps-script/`: el código del Apps Script del bot (INTAKE WZP GOOGLE). Se sube a Google con
  `sh ~/bexo-scripts/apps-script/subir.sh` (usa clasp; instalación y uso en `apps-script/LEEME.md`).
- `telefono/consumo.sh`: qué está consumiendo el teléfono ahora (procesador, RAM por app, temperatura, disco,
  wake locks y cada script de Termux con hace cuánto corre). Mira una vez y termina: no deja nada corriendo.
  Con ADB ve todo el teléfono; sin ADB solo Termux. `consumo.sh notif` además deja el resumen en una notificación
  (para el acceso directo de Termux:Widget). Último informe: `cat ~/consumo_ultimo.txt`.
- `telefono/liberar.sh`: notificación fija con el botón LIBERAR (la pone alerta.sh): cierra OKX, Instagram, Telegram y Abitab ID (más las de
  `~/.liberar_extra`) y avisa cuánta RAM liberó. A Abitab además le saca el permiso de correr en segundo plano. Usa ADB.
- `apps-script/22_Intake.gs`: etapa 1 del intake (solo calcula, no manda nada): intenciones de cada tanda del cliente,
  cálculo pesos ↔ Bs y dólares a tasa BCV/euro (Yadio, o TASA_BCV/TASA_EURO de la config), alias de cobro según el
  dashboard (más de 250.000 pesos: dos alias, "mitad y mitad") y la respuesta que darías vos, con tus frases.
  Pruebas: `node pruebas/probar_intake_appscript.js [chats_waha.json.gz]` — casos públicos inventados y, con el
  archivo de WAHA, repetición contra lo que contestaste vos. `probarTasasIntake()` en el editor muestra qué devuelve Yadio.
- `apps-script/23_IntakeVivo.gs`: el intake en vivo. Cada tanda cerrada del cliente y cada mensaje tuyo van a la hoja
  Intake; si la respuesta sugerida trae tasa, cálculo, alias o disponibilidad te llega a ntfy con "📤 Enviar" (un solo uso;
  nada sale sin tu toque). La tarjeta del comprobante trae "💬 Ok fino" (una vez por operación). Propiedad INTAKE_MODO:
  borrador (por defecto) / registro / apagado. Pruebas: `node pruebas/probar_intake_vivo_appscript.js`.
- `vps/exportar_chats_waha.py`: baja de WAHA los chats de clientes ("Bexo …") con tus mensajes, los de ellos y las citas,
  para armar las pruebas del intake. Solo lee. Se corre desde el teléfono y el archivo vuelve a Descargas:
  `ssh <vps> python3 - < ~/bexo-scripts/vps/exportar_chats_waha.py > ~/storage/downloads/chats_waha.json.gz`.
  El archivo tiene datos de clientes: nunca va al repo.
- `vps/dashboard_p2p.py` + `vps/dashboard_index.html`: la Brújula P2P (tablero P2P) (márgenes punta a punta, qué anuncio mover,
  rutas, horas, cupos UYU, ventas sin depósito). Servidor de librería estándar en el VPS, puerto 8090, con usuario y clave;
  cada 10 min pide los números al Apps Script (`apps-script/20_DashboardP2P.gs`, `?dash=1&k=DASH_TOKEN`).
  Se instala o actualiza con `sudo bash dashboard_instalar.sh`. Log: `journalctl -u dashboard-p2p -n 20`.
- `binance_orden.py` (estado y pendientes en `BINANCE_ORDEN.md`): arma en la app de Binance la orden de una pre-orden y **se frena antes de colocarla**. Recibe el
  link "Abrir en Binance" (trae adNo, monto en Bs y método), revisa ese anuncio en Binance (límites, método), abre
  P2P → Vender → USDT → VES, pone monto y método en los filtros, busca el apodo, toca su Vender y en "Vender USDT"
  escribe los Bs y elige tu método. La casilla de términos y "Realizar Orden" no las toca nunca. La app no abre
  anuncios por link: va siempre por la lista. `--grabar` guarda cada pantalla mientras hacés el recorrido a mano
  (para ajustar los toques). Log: `tail -20 ~/binance_orden.log`; capturas en Descargas (`binance_*`).
