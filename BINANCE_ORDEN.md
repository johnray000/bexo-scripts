# Pre-orden → app de Binance (detalle técnico)

> **Para usarlo hoy, leé primero `COMO_FUNCIONA.md`** (24/11). Este archivo es la historia y el detalle técnico;
> lo de compartir el link desde WhatsApp (`termux-url-opener`, `enviarLinkSolo_`) ya no se usa: el disparo es el
> botón "Armar en Binance" de la tarjeta en ntfy.

Rama: `recorrido-binance` (todavía sin merge a `main`; regla del proyecto: una rama, un solo merge al final, probado).

## Qué se quiere

Con los datos de una pre-orden (Apps Script `apps-script/11_PreOrden.gs` + `9_P2P.gs`, que ya elige el anuncio por API
vía el relay del VPS y valida método, límites y "no acepto terceros"), el teléfono recorre **solo** la app de Binance
hasta **un paso antes de colocar la orden**: el recorrido tilda la casilla de términos (si monto y método están
bien; john lo pidió el 15/11 17:14) y john toca "Realizar Orden" él mismo.

## Piezas

| Archivo | Qué hace |
|---|---|
| `binance_orden.py` | El recorrido. `python binance_orden.py "LINK"`. `--buscar [MONTO] [MÉTODO]` lista anuncios como la pre-orden; `--prueba [MONTO] [MÉTODO] [PUESTO]` elige uno y corre el recorrido (para probar sin pre-orden). Modos: `--grabar [SEG]` (60 s por defecto; graba mientras john hace el camino a mano, en una carpeta nueva `binance_grabacion_HHMMSS`; vibra largo al empezar, cortito por cada pantalla guardada y dos veces al terminar), `--pantalla NOMBRE`. |
| `okx_ordenes.py` | Funciones compartidas de ADB: `adb()`, `conectar()` (reintenta el 5555 ~30 s), `bloqueado()`, `tamano_pantalla()`. |
| `apps-script/9_P2P.gs` | El link del anuncio trae `&monto=<Bs>&pago=<método>` (línea con `LINK_ANUNCIO`). **Falta subirlo** (`sh ~/bexo-scripts/apps-script/subir.sh`). |
| `telefono/binance_orden.sh` | Lo que corre el botón: notificación + log en `~/binance_orden.log`. |
| `telefono/termux-url-opener` | Compartir el link → Termux → corre el recorrido (`telefono/binance_orden.sh`, log en `~/binance_orden.log`). **Falta instalarlo** en `~/bin/`. El Apps Script manda, después de la pre-orden, **un WhatsApp con solo el link** (`enviarLinkSolo_` en 11_PreOrden.gs): ese es el que se comparte (Termux solo lo toma directo si es un link y nada más). |
| `telefono/limpiar_telefono.py` | Libera espacio: menú con 7 grupos (pruebas y fallas en Descargas, capturas de pantalla recientes y viejas, fotos de WhatsApp recibidas y mandadas de más de 2 días, documentos de WhatsApp, tus archivos de Descargas de más de 30 días). Elegís números y escribís BORRAR. `--ver N` lista un grupo. Nunca borra los `*_entradas.csv` ni `okx_enlaces.txt`. Prueba: `pruebas/probar_limpiar_telefono.py`. |
| `apps-script/21_Ntfy.gs` | Avisos a la app **ntfy** (propiedad `NTFY_TOPIC` = contenido de `~/.bexo-ntfy`). Cada pre-orden va a ntfy como "💸 apodo · monto Bs · método", precio, reservas y botón **"Armar en Binance"** (POST del link al tema `NTFY_TOPIC-cmd`). Sin datos del cliente. Sin `NTFY_TOPIC`, manda el link solo por WhatsApp como antes. `probarNtfy()` para probar. |
| `apps-script/21_Ntfy.gs` (tarjeta) | **Así se aprueba (16/11):** por cada comprobante en ARS leído llega a ntfy una tarjeta recortada ("💸 Juan P. · 100.000 ARS → 59.000 Bs", banco · hora · ref …1234 · lectura %) con **✅ Armar en Binance** (GET a `?p2p=armar&id=…&k=`) y 🧾 Comprobante (Drive). Al tocar Armar, `armarDesdeNtfy_` elige el anuncio EN ESE MOMENTO (`textoAnuncio_`, frases, reservas), manda el link al tema `-cmd` y avisa qué eligió; doble toque bloqueado 90 s. El teléfono termina con aviso urgente "ORDEN LISTA ✅ · tocá Realizar Orden". Sin datos de más (ntfy.sh es público: john eligió ntfy.sh mostrando menos). `probarTarjetaNtfy()` manda la del último comprobante ARS. Prueba sin red: `node pruebas/probar_tarjeta_ntfy_appscript.js`. |
| `vps/relay_binance.py` (`POST /ntfy`) | 16/11: ntfy.sh devolvió **429 (cupo diario)** a Google: sus IPs son compartidas. El Apps Script publica ahora por el relay del VPS (`publicarNtfy_`, mismo `RELAY_TOKEN`, solo temas `bexo-…`; si el relay falla, directo). Actualizar el VPS: `sudo RAMA=recorrido-binance bash arreglar_relay.sh` (guarda copia, prueba y vuelve atrás si falla). Prueba sin red: `python3 pruebas/probar_relay_ntfy.py`. |
| Corrida 16/11 17:27 | La cadena entera anduvo (tarjeta → Apps Script → InverVictM + 2 reservas → teléfono), pero el teléfono se frenó: **la cortina quedó abierta** al tocar el botón de ntfy y `cmd statusbar collapse` no la cerró. Ahora `cerrar_cortina()`: collapse y, si sigue, Atrás (solo con la cortina al frente). Además Binance estaba en el **libro de órdenes** (no grabado): `reiniciar_binance()` (force-stop + inicio) una vez si la pantalla de Binance es desconocida, nunca con orden a medio armar. Tarjeta: nombre después de "BEXO" (máx. 22, con …) y un solo emoji (la etiqueta). |
| 17/11: método equivocado | El botón "Armar" pasaba a `textoAnuncio_` la columna CUENTA del comprobante (tu cuenta de cobro) en vez de la cuenta de destino del cliente, y `metodosParaCuenta_` caía casi siempre en Banco de Venezuela. Ahora `destinoDelCliente_` = lo mismo que la pre-orden (`cuentasDelCliente_` + `cuentaSugerida_`), calculado al tocar. La tarjeta y el aviso "Armando" muestran el destino recortado ("→ PM Banesco …4567 · la de siempre", o ⚠️ sin datos). |
| 23/12 17:09: no encontró a nadie | Bajó 15 pantallas (~75 s) buscando a TRADER_GOD_P2P, Tepagofast192 y Chuty2212. Ahora, con los filtros puestos, **pregunta a Binance dónde está cada uno** (`al_dia`, la misma búsqueda que la lista, ~1 s): si ninguno sigue, frena sin bajar ("pedí la pre-orden de nuevo"); si siguen, usa su precio de ahora y corta apenas lo pasa (margen 0,15 % en vez de 0,3 %). La primera pantalla se lee **quieta** (la app a veces muestra un instante la lista vieja y deslizar ahí se saltea las primeras tarjetas). Si no los vio pero Binance dice que siguen: sube, refresca y busca **una** vez más. Cada pantalla desliza 58 % (antes 50 %) y espera 0,6 s (antes 1,5 s); los detalles de anuncio y reservas se piden a la vez. Prueba: `pruebas/probar_binance_filtro.py`. |
| 23/12 17:27: elige en el momento | Se frenó otra vez porque Tepagofast192 ya no estaba (el link había quedado vencido; los anuncios duran minutos). **Cambio de enfoque:** el teléfono ya no caza solo a los 3 de la pre-orden. Con los filtros puestos lee la lista de Binance de ahora, revisa la descripción de los 6 mejores (a la vez, <1 s, mismo filtro de "solo titulares") y suma hasta 4 que sirvan (`frescos`, `con_frescos`). Los de la pre-orden van primero si están a menos de 0,5 % del mejor precio (como `9_P2P.gs`); después todos por precio. Toca el primero que aparezca arriba, así que casi nunca baja más de 1-2 pantallas. Si el link llega vencido (Rearmar, o se tardó en tocar Armar), elige de la lista de ahora en vez de frenar. El aviso dice "🆕 ELEGIDO EN EL MOMENTO" y ⚠️ si el precio es más de 1 % peor que el de la pre-orden. |
| 24/12: NO USAR | alex_p2p_2007 no aceptó terceros aunque su anuncio no lo decía. En la hoja **Filtro**, una fila con el **apodo** en la columna A y **NO USAR** en Tipo (columna D) hace que ese trader no se elija nunca: ni en la pre-orden (`esNoUsar_`, también si es de confianza; solo "Usar X" a mano lo fuerza) ni de reserva ni en el teléfono. El link lleva `&no=apodo,…` (los NO USAR + los que salteaste en esa orden) y `binance_orden.py` los saltea en `frescos` y en las reservas. Pruebas: `node pruebas/probar_reservas_appscript.js apps-script/9_P2P.gs`, `python3 pruebas/probar_binance_filtro.py`. |
| `bexo_ntfy.py` | Avisos a ntfy desde el teléfono (`publicar`), tema en `~/.bexo-ntfy`. `binance_orden.py` avisa ahí arranque, resultado (✅ / ⚠️ con prioridad alta) y frenos. |
| `telefono/escuchar_ntfy.py` | Escucha `NTFY_TOPIC-cmd` y, si llega un link de Binance de hace menos de 2 min, corre `binance_orden.py` (log en `~/binance_orden.log`). Dejarlo corriendo en una sesión de Termux con `termux-wake-lock`. |
| `pruebas/simular_binance.py` | Prueba sin teléfono contra las pantallas grabadas (16 casos + `que_es` de todas las pantallas + búsqueda de prueba + apodo ausente). Tiene que dar "16 de 16 casos bien". |

Pantallas grabadas (no en el repo: muestran saldos), en los archivos del proyecto `p2p/binance_app/grabacion/`:
`01` Seleccionar divisa · `02`/`03` panel Filtrar (embudo) · `04` lista P2P con filtros · `05`/`06` "Vender USDT" ·
`quiero_vender.xml` (hoja que abre el chip **Monto**, 15/11 02:13) · `seleccionar_activo.xml` (15/11 02:08) ·
de la grabación 15/11 15:27: `lista_ars_comprar.xml`, `filtrar.xml`, `lista_ves.xml`, `orden_wen2.xml` (la lista de
archivos y qué es cada uno está arriba de `pruebas/simular_binance.py`).

## Cómo trabaja (reescrito el 15/11 a la tarde)

Antes era una secuencia fija de pasos y cada diferencia con la grabación lo rompía. Ahora es un bucle: lee la
pantalla, `que_es()` dice cuál de las conocidas es (`PANTALLAS`) y hace **una** acción:

| Pantalla | Acción |
|---|---|
| Binance no está al frente | cierra la cortina; actividad de inicio → monkey → link `app.binance.com` |
| inicio (animado, no se lee) | toca P2P (por texto o por posición `BOTON_P2P`) |
| p2p | en orden: pestaña Vender (una vez) · moneda si no es VES · si el chip de método dice otro método (no "Pago" ni el tuyo) se frena · **embudo** hasta que el filtro quede verificado · todo listo → busca el apodo (hasta 10 pantallas) y toca SU Vender |
| filtrar (panel del embudo) | 1ª apertura: solo apaga "Solo anuncios comerciables" y confirma (la app descarta ese Confirmar). 2ª: deja `INTERRUPTORES` como deben (los tres apagados), comprobando cada toque, escribe el monto, baja hasta "Método de Pago" y elige el de la pre-orden (lee la etiqueta junto al título: "Todo", "(1 seleccionado/s)" o el nombre; si ya está ese método no lo toca, y si el toque lo desmarca —quedó en "Todo", 17/11 17:21— lo toca otra vez), y confirma. Si después los chips Monto y Pago no los muestran, se vuelve a abrir |
| monto (hoja "Quiero vender" del chip Monto) | no se usa: si quedó abierta, pone el monto y confirma, y después igual pasa por el embudo |
| divisa | toca VES |
| activo | BACK (no se elige nada: USDT ya está). Si el chip de activo no dice USDT, se frena y pide ponerlo a mano |
| cartel | Cerrar / Omitir / OK |
| orden vieja abierta | BACK |
| desconocida | una vuelta de espera; si sigue, **se frena** y guarda captura para grabarla |

Si repite la misma acción 3 veces sin avanzar, o pasan 30 vueltas, se frena. La fila de filtros se ubica por
posición (la fila debajo de la pestaña Vender: activo · monto · pago), no por resource-id.

**Orden ("Vender USDT"):** solo toca "En VES" (si el campo está en USDT), el campo del monto (si no dice el monto)
y, si monto y método están bien, la casilla de términos (la única CheckBox; comprueba que quedó tildada).
La fila del método no se toca: si no es el tuyo, avisa y deja la casilla para john. **Seguridad:** desde que toca el Vender del anunciante,
`tocar()` solo acepta toques marcados como permitidos y además rechaza cualquier texto `PROHIBIDO` (vender,
confirmar, realizar, aceptar, haz clic, todo…). Nunca coloca la orden.

## Lo que ya se sabe (no repetir)

- **La app NO abre anuncios, perfiles ni P2P por link.** Probados 25 (c2c/p2p/app.binance.com, `adv?code=`,
  `p2p/adv`, `adDetail`, `advertiserDetail`, `bnc://…`): solo `app.binance.com` y `bnc://app.binance.com` abren la app,
  y todos muestran "Este enlace no funciona". **Ir siempre por la lista.**
- El chip **Monto** de la lista abre la hoja **"Quiero vender"** (no "Filtrar"). Es lo que frenaba la corrida de las 02:13.
- **Ruta elegida por john: el filtro general (embudo)**, no el chip Monto. Al abrirlo vienen prendidos "Solo anuncios
  comerciables" y "Solo comerciantes Verificados"; "Pro" viene apagado. john apaga **los tres** (15/11 15:27). Con
  comerciables apagado aparecen anuncios "Restringido" (no se pueden tomar).
- El embudo **a veces no abre al primer toque**, y **la primera vez que se confirma el filtro la app lo descarta**: hay
  que volver a entrar y confirmar de nuevo. Por eso: 1ª apertura solo apaga "comerciables" y confirma; después se
  carga todo, y se abre hasta una apertura sin cambios (verificación).
- **Corrida 15/11 15:56**: llegó sola hasta la lista (VES, 5,000, interruptores verificados) pero no encontró a
  CloudMoneySolutions en 10 pantallas: **sin filtro de método la lista es muy larga**. Falta elegir el método (john: se
  elige en la segunda apertura, "el o los métodos"): pantalla no grabada.
- Los interruptores traen `checked` en el xml. La barra de abajo (P2P · Órdenes · Anuncios) **no siempre sale** en el
  xml: la lista se reconoce por Comprar + Vender + Rápido / Comercio por bloques.
- La fila de filtros a veces trae casillas "Pro" y/o "Nuevo usuario" después de Pago (en ARS y en VES); se toman
  solo las tres primeras (activo · monto · pago).
- **El chip "Pago" no se toca**: en la orden el método vino solo en Pago Movil (wen2, 15:27). La lista de métodos no está
  grabada. Si el chip quedó en otro método, el recorrido se frena y pide sacarlo a mano.
- El xml de una grabación se guarda unos instantes antes que su png: pueden no coincidir del todo.
- Paquete `com.binance.dev`; actividad de inicio `com.eaas.launcher.activities.main.MainActivity`; P2P es
  `com.binance.c2c.main.FiatMainActivity`. `am start -a MAIN -c LAUNCHER <paquete>` NO la abre.
- El atributo `selected` viene siempre en false: no sirve para saber qué pestaña está activa.
- En `nodos()` solo se miran nodos del paquete de Binance: si no, lo que imprime Termux (el apodo) da falsos positivos.
- ADB: el 5555 se activa con wifi (botón RECONECTAR / `telefono/adb_reconectar.sh`) y **sigue andando con datos
  móviles**; al cambiar de red se reinicia y rechaza unos segundos (por eso los reintentos). Después de reiniciar el
  teléfono hay que pasar una vez por un wifi. No hace falta root ni Shizuku.
- john prefiere comandos de a uno, numerados, con una línea que diga qué hacen (sin `&&` ni `;`).

## Pendiente, en orden

1. ~~Grabar el embudo~~ (hecho 15:27). Corrida 15:56: llegó a la lista con todo bien, pero no encontró a
   CloudMoneySolutions (anuncio de la madrugada) bajando 10 pantallas.
1b. ~~Método de Pago en el panel Filtrar~~ (grabación 16:34): está abajo de todo; botones con el nombre. El xml
   **no marca cuál está elegido**: solo aparece "(1 seleccionado/s)" junto al título. Al reabrir el panel el método
   vuelve a "Todo" (aunque la lista diga Pago Movil) y el orden de los botones cambia. El recorrido: en la 2ª vuelta
   baja hasta ahí, si no hay ninguno elegido toca el de la pre-orden y comprueba "(1 seleccionado/s)"; si hay uno
   elegido y la lista ya decía ese método, no lo toca (tocarlo lo desmarcaría); si no, se frena. La prueba final es
   el chip "Pago" de la lista.
1d. Corrida 16:40 (`--prueba 5000`, risteran29 a 1070,30): embudo y método perfectos (chips 5,000 · Pago Movil),
   pero no lo encontró: la lista terminó en 1058–1055, o sea que el gesto rápido (0,5 s) se salteó tarjetas por inercia.
   Ahora baja despacio (1,5 s, media pantalla), anota quién vio en cada pantalla y se frena si ya pasó su precio.
1e. Corrida 16:55: todo bien (la lista ya se recorre bien), pero el anuncio elegido ya no estaba al llegar (~80 s).
   **Reservas**: el Apps Script (`conAlternativas_` en 9_P2P.gs) agrega hasta 2 anuncios de OTRO trader que pasan
   los mismos filtros (conocido o descripción sin frases), en el link como `&alt=adNo,adNo` y en el mensaje
   ("🔁 Reservas: …"). El teléfono (`armar_candidatos`, `buscar_en_lista`) toma el elegido o, si no está, la mejor
   reserva que vea; si su precio es más de 1 % peor (o no sabe el del original) avisa con ⚠️ y vibra largo.
   Prueba sin Google: `node pruebas/probar_reservas_appscript.js apps-script/9_P2P.gs`.
1f. **Velocidad**: 18:01 `preOrdenDePrueba` OK por WhatsApp (Luis_Perez + reservas MERIDIUSS, CARI7), pero al llegar a
   la lista (18:04) ninguno de los tres estaba: el recorrido tarda ~75 s (abrir ~20, 1ª vuelta ~10, 2ª ~25, lista ~5)
   más lo que tarda john en copiar el link. Hecho: retomar Binance donde quedó (monkey primero), esperas de 0,8 s
   (antes 1,5), borrar el campo en una sola llamada. Pendiente: probar "Guardar filtro para el próximo uso" (si guarda
   interruptores y método, alcanzaría con cambiar el monto: ~30 s menos) y lanzar sin copiar (Compartir → Termux, o
   que el teléfono lea la notificación de WhatsApp y arranque solo).
   18:12 (`--prueba`): OK pero 75 s; 12 s perdidos en el inicio animado (lectura colgada 8 s). Hecho: en la
   pantalla principal (MainActivity) lectura de 3 s y P2P por posición; no toca la pestaña si las tarjetas ya dicen
   Vender; interruptores con una sola lectura; teclado sin lectura intermedia.
1g. **Corrida 17:10 (`--prueba 5000`): recorrido completo OK** (IbelsExchange, 5000, Pago Movil) en ~80 s. Después:
   la casilla la tilda el recorrido.
1h. Corrida 17:45: al tocar Vender de una reserva salió el cartel "El precio del anuncio se ha actualizado… Entendido"
   (FiatPlaceSellOrderActivity). Ahora (como lo hace john): Entendido → atrás a la lista → arrastre hacia abajo para
   refrescar → buscar de nuevo con 2 % de margen de precio (hasta 2 veces). El aviso de 1 % se calcula con el precio
   que muestra la orden ("Precio Bs …"), y también avisa si el elegido bajó más de 1 % desde la pre-orden.
1i. **Corrida 17:55 (`--prueba 5000`): recorrido completo OK con casilla** (Ari18, 5000, Pago Movil, casilla
   tildada, ~75 s). Ojo: `--prueba` no filtra frases (Ari18 dice "SOLO TITULARES"); en producción filtra el Apps Script.
   **Siguiente: subir el Apps Script y probar con `preOrdenDePrueba`.**
1c. **Pre-orden de prueba**: `preOrdenDePrueba()` en `apps-script/9_P2P.gs` (correr a mano desde el editor, después de
   `subir.sh`). Busca como una pre-orden real para `MONTO_PRUEBA_VES` y manda por WhatsApp usuario, monto, método y
   el comando para Termux. No toca Movimientos ni NEXT.
2. Probar en el teléfono el recorrido completo con un adNo vigente:
   `python ~/bexo-scripts/binance_orden.py "https://c2c.binance.com/es-LA/adv?code=<adNo>&monto=<Bs>&pago=PagoMovil"`.
   Si se frena: deja `binance_*.png` y `.xml` en Descargas.
3. Subir el Apps Script (`subir.sh`) para que el link traiga monto y método.
4. Instalar el botón Compartir: `mkdir -p ~/bin`, `cp ~/bexo-scripts/telefono/termux-url-opener ~/bin/`,
   `chmod +x ~/bin/termux-url-opener` (revisar antes que no exista otro `termux-url-opener`).
5. ~~Compartir desde WhatsApp~~: WhatsApp no tiene "Compartir" para mensajes (solo reenviar). Reemplazado por **ntfy**
   (botón "Armar en Binance" en la notificación de la pre-orden → `escuchar_ntfy.py`). Probado el 15/11 18:51 que el
   botón http de ntfy llega a Termux. Pruebas sin red: `node pruebas/probar_ntfy_appscript.js`,
   `python3 pruebas/probar_ntfy_telefono.py`.
6. Merge de `recorrido-binance` a `main` y en el teléfono `git -C ~/bexo-scripts checkout main`.

## Rearmar y FIN (17/11)

- La tarjeta del comprobante deja el botón "✅ Armar en Binance" después de tocarlo (sirve para volver a armar; 90 s
  de bloqueo contra el doble toque).
- Al teléfono el link va con `mov=<ID de Movimientos>` y `fin=<dirección del Apps Script>`. El aviso final del
  recorrido ("ORDEN LISTA" o "me frené") trae dos botones (`bexo_ntfy.botones_orden`):
  - **🔁 Rearmar**: vuelve a mandar el mismo link al tema de comandos; el teléfono arma la orden otra vez.
  - **✅ FIN**: lo mismo que Confirmar en la página de la pre-orden (`finDesdeNtfy_` → `confirmarPreOrdenWeb`):
    CONTADO, APROBADA, cuenta en Destino y un uso más en la Agenda, con la cuenta usada para armar.
- "Realizar Orden" sigue siendo tuyo.
