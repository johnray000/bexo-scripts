# Cómo funciona hoy (24/11/2026)

Guía corta para retomar. El teléfono y el VPS usan siempre `main` (ver CLAUDE.md). El detalle técnico del recorrido
está en `BINANCE_ORDEN.md`; esto es lo que hay que saber para usarlo.

## 0. Últimos cambios (lo más nuevo arriba)

- **29/12/2026 · El capture al cliente (Mercantil):** cuando Mercantil muestra el pago **exitoso** después de tu
  huella (Tpago o transferencia), el teléfono saca la captura y se la manda al cliente por WhatsApp (sección 6d).
  Con la pantalla roja ("Algo ha salido mal…") o un cartel de error no le manda nada: el aviso te lo dice y la
  pantalla queda en Descargas. Binance: desde el 30/12, sección 6e.

- **23/12/2026 · Responder audios:** si el audio que transcribís con ✍️ es de un cliente, la misma notificación trae
  la respuesta armada (cotización, alias, disponibilidad) y **📤 Enviar**, como un mensaje escrito. Un audio ya no
  cuenta como comprobante en el intake (sección 6c).

- **10/12/2026 · Estado_Bot (PR 141):** lo que el bot recuerda (hasta dónde subió cada exchange y cuenta UY, estados
  de WhatsApp, memoria del intake, cuenta elegida en una pre-orden) está en la hoja oculta **Estado_Bot**. En
  Propiedades del script quedan solo claves y configuración. Clave nueva sin el editor: `cargarClaveDesdeHoja` (0_Config.gs).
- **10/12/2026 · Notas de voz (PR 139):** reaccioná con ✍️ a un audio y te llega transcripto a ntfy (sección 6c).

## 1. Un comprobante, de punta a punta

```
Cliente manda la foto por WhatsApp
  → WAHA (VPS) → Apps Script guarda en Movimientos y lee el comprobante a los 90 s
  → ntfy: TARJETA  "💸 Nombre · 70.000 ARS → 40.950 Bs"  + "→ PM Banesco …4567 · la de siempre"
        [✅ Armar en Binance]  [💬 Ok fino | 💬 Pedir cuenta]  [🧾 Comprobante]
        si la cuenta del cliente es Pago Móvil:  [✅ Binance]  [📲 PM Mercantil]  [💬 Ok fino]
        si es una cuenta (transferencia):        [✅ Binance]  [🏦 Transf Mercantil]  [💬 Ok fino]
        tocar la notificación abre la PÁGINA de la pre-orden: comprobante, cambiar la cuenta y los mismos botones
        (16/12: la pre-orden ya no llega por WhatsApp, solo esta tarjeta. Para volver a recibirla por WhatsApp:
         PREORDEN_POR_WHATSAPP = true en 11_PreOrden.gs. Los Bs van siempre redondeados ARRIBA a la centena:
         11.984 → 12.000, 11.384 → 11.400; así salen en la tarjeta, la página, Binance y Mercantil)
  → tocás ✅ Armar en Binance   (o 📲 Mercantil: ver la sección 6)
  → Apps Script elige el anuncio en ese momento y avisa "⌛ Armando · anunciante · Bs" (precio, método, reservas)
  → el teléfono (escuchar_ntfy.py) recibe el link y corre binance_orden.py: abre Binance, filtra, busca el
    anuncio, completa monto y método y tilda la casilla
  → ntfy: "ORDEN LISTA ✅ · tocá Realizar Orden"   o   "me frené ⚠️ (motivo)"
        [🔁 Rearmar]  [✅ FIN]
  → vos tocás "Realizar Orden" en Binance (y liberás con tu huella)
  → tocás ✅ FIN → el comprobante pasa a CONTADO en Movimientos
```

| Botón | Dónde | Qué hace |
|---|---|---|
| ✅ Armar en Binance | tarjeta | Dispara el recorrido. Queda visible: sirve para reintentar (90 s de bloqueo contra el doble toque). |
| 💬 Ok fino | tarjeta | Le manda al cliente "Ok fino te aviso apenas tenga el capturé". Una vez por operación. |
| 💬 Pedir cuenta | tarjeta, si el cliente no tiene cuenta en la Agenda | "Ok fino…" (si no lo dijiste) + "Confírmame a qué cuenta". |
| 📲 PM Mercantil / 🏦 Transf Mercantil | tarjeta, si la cuenta del cliente es Pago Móvil o una cuenta de 20 dígitos | Paga por Mercantil los Bs de la tarjeta a esa cuenta, hasta tu huella (secciones 6 y 6a). 10 min de bloqueo contra el doble toque. |
| 🧾 Comprobante | tarjeta (sin Pago Móvil) | Abre la foto en Drive. Con Pago Móvil, la foto está en la página (tocando la notificación). |
| eliminar | página de la pre-orden, en cada cuenta | Dos toques ("¿seguro? tocá de nuevo"): la saca de la Agenda de ese cliente (si nadie más la usa, borra la fila). Para PM o cuentas que ya no usan. |
| 👉 Usar esta | página de la pre-orden | Deja la cuenta marcada (o la que pegaste, tal cual te llegó; se guarda en la Agenda) para **esa** operación. Desde ahí la usan ✅ Binance, 📲 Mercantil y FIN, en la página y en la tarjeta (la línea dice "elegida por vos"). |
| ✅ Binance / 📲 Mercantil | página de la pre-orden | Lo mismo que en la tarjeta, pero antes guardan la cuenta marcada o pegada. |
| 🔁 Rearmar | aviso final | Vuelve a mandar la misma orden al teléfono. Para cuando se frenó o no llegaste a Realizar Orden. |
| 🔁 Reintentar | aviso "Mercantil: me frené" | Vuelve a armar el mismo pago móvil (se frenó antes de tu huella: la plata no salió). |
| ✅ FIN | aviso final | Igual que "Confirmar" en la página de la pre-orden: CONTADO, APROBADA, cuenta en Destino y un uso más en la Agenda. Tocalo solo con la venta hecha. |

Lo que nunca hace solo: tocar **Realizar Orden** ni liberar (eso pide tu huella).

## 2. Qué tiene que estar andando en el teléfono

- **El que escucha ntfy** (`telefono/escuchar_ntfy.py`). Lo arranca solo `alerta.sh` cada 15 min
  (`telefono/escuchar.sh vigilar`). A mano: `sh ~/bexo-scripts/telefono/escuchar.sh` (dice si ya estaba).
  Sin él, tocar "Armar" no hace nada en el teléfono. Log: `~/escuchar_ntfy.log`; el del recorrido: `~/binance_orden.log`.
- **ADB** (la Depuración inalámbrica). Después de reiniciar el teléfono Android la apaga: aparece la notificación
  fija con **RECONECTAR** (`adb_reconectar.sh`). Sin ADB el recorrido no puede tocar la pantalla.
- **El código al día**: `sh ~/bexo-scripts/actualizar.sh` (pasa a `main`, baja lo último y sube el Apps Script).
- `~/.bexo-ntfy` con el tema de ntfy (nunca va al repo: es público).

## 3. El intake (lo que escriben los clientes antes del comprobante)

- Con cada mensaje de un cliente, a los **75 s** (cuando la tanda de 60 s se cerró) un activador de una sola vez
  (`intakePorMensaje`, igual que la lectura de 90 s) mira qué pidió y lo anota en la hoja **Intake**.
- Si la respuesta sugerida trae **tasa, cálculo, alias o disponibilidad**, llega a ntfy como borrador con
  **📤 Enviar** (un solo uso; nada sale sin tu toque). Usa tus frases: "Si tengo disponibilidad", "0.585",
  "15.600 bs", "Puedes transferir a este alias", y para más de **250.000 pesos** dos alias + "Envía mitad y mitad".
- **Cotizaciones** (`pedidoDeCalculo_` y `calcularIntake_` en `22_Intake.gs`): una sola cuenta,
  monto × tasa = Bs → Bs ÷ tu tasa neta = pesos. El monto puede venir en pesos, Bs, dólares o euros; la tasa del
  dólar es la que diga el cliente ("40$ a 1000bs", "a tasa 1000", "a razón de 1000", "x 1000", "1000 bs el dólar")
  o la que nombre ("BCV"/"oficial", "euro" o "USDT"/"Binance"). Si no dice ninguna, le responde dos: "X pesos a tasa
  BCV" (dólar oficial) y "Y pesos a tasa USDT" (tu precio de USDT en Binance, columna USDT VES de la hoja Tasas). Con dólares, euros o Bs que quiere enviar calcula aunque no
  pregunte "cuánto". El borrador muestra la cuenta (🧮) y la hoja Intake la guarda en la columna **Cuenta**.
  Va con **revisar** (sin número si la tasa no es creíble) cuando la tasa del cliente está a menos de la mitad o a
  más de 2,5 veces el BCV, o cuando nombra una tasa en pesos que no es la tuya ("a 0.60").
- Lo dudoso queda a mano: incidentes, divisiones, Colombia/Brasil, ruta inversa (Bs allá → pesos acá, por ejemplo
  "pasar a pesos 190mil Bs").
- Tasas: la neta de la hoja Tasas; BCV y euro de ve.dolarapi.com → Yadio → `TASA_BCV`/`TASA_EURO` de la config →
  la última buena guardada (72 h). `probarTasasIntake()` en el editor muestra cada fuente.
- Alias de cobro: el orden del dashboard (`CUENTAS_PAUSADAS = ['APB']`, `CUENTAS_AL_FINAL = ['BBJ']` en `5_Dashboard.gs`).
- `processBuffer` (cada 12 h) no tiene nada que ver con el intake: dejalo como está.
- Propiedad `INTAKE_MODO`: `borrador` (por defecto), `registro` (solo la hoja) o `apagado`.
- Tus mensajes: para que el intake sepa si ya contestaste, WAHA tiene que mandarlos (evento `message.any`).
  `ssh <vps> python3 - aplicar < ~/bexo-scripts/vps/webhook_tus_mensajes.py` (sin `aplicar` solo muestra cómo está;
  `volver` lo deshace). doPost ignora un mensaje repetido por su id.
- **Cuánto acierta**: los lunes a las 9, `resumenIntake` (23_IntakeVivo.gs) manda a ntfy los últimos 7 días
  (sugerido vs lo que contestaste en 30 min: acierta / faltó / sobró, y qué quedó a mano) y la lista de **cálculos
  que el bot no hizo o hizo distinto** que vos. El activador se instala solo; también se puede correr en el editor.
  Esa lista es para sumar cada caso a `pruebas/intake_casos.json` (sin datos de clientes): así un error real no
  vuelve. Necesita tus mensajes registrados.
- **Importante**: subí a Apps Script siempre desde la rama que tiene todo. Del 18 al 24/11 el intake estuvo apagado
  porque se subió desde `main` sin él; desde el 26/11 está todo en `main`.

Diseño completo y números de tus chats: documento "Bexo · Diseño del intake de WhatsApp" (Claude Docs).

### Comprobante a tu nombre sin CBU

Algunos comprobantes (Cuenta DNI, por ejemplo) muestran "John Ray Angulo" pero no el CBU, el CVU ni el alias. Antes
quedaban en REVISAR y no salía la pre-orden. Ahora `cuentaSupuesta_` (4_LeerComprobantes.gs) deduce la cuenta: primero
el alias que le pasaste a ese cliente por WhatsApp en las últimas 12 h, y si no hay, la cuenta de su último envío
CONTADO (hasta 120 días). La tarjeta de ntfy avisa "⚠️ No dice a qué cuenta: supuse CDJ (la de su último envío)".

### Foto con datos de pago

Hay clientes que, junto con la transferencia en pesos, mandan la foto de un Pago Móvil viejo con "a esta" para
decirte a dónde va la plata. Esa foto no es un pago a vos. `completarVes_` (13_CuentasVes.gs) la reconoce cuando
los Bs fueron a una cuenta que no es tuya y además la fecha del comprobante es de otro día, o el mismo cliente
mandó un comprobante en pesos 3 h antes o después. Entonces los datos (teléfono, cédula, banco) van a la Agenda
como si los hubiera escrito, la pre-orden los propone, la fila queda DESCARTADO y te llega un aviso a ntfy.
Si no se leen completos, queda como antes: Cuenta TERCERO en REVISAR.

## 4. Si algo falla

| Pasa | Qué hacer |
|---|---|
| Toqué Armar y el teléfono no hace nada | `sh ~/bexo-scripts/telefono/escuchar.sh` (¿estaba escuchando?) y mirar ADB (notificación RECONECTAR). Después 🔁 Rearmar o Armar de nuevo. |
| "me frené ⚠️" | El motivo está en el aviso y guardó captura + xml en Descargas (`binance_*.png/.xml`). Mandalos si es una pantalla nueva. 🔁 Rearmar para reintentar. |
| "No hay anuncios…" | No había anuncio con ese método y monto en ese momento: esperar y Armar de nuevo. |
| La tarjeta dice "⚠️ Sin datos de cuenta" | El cliente no tiene cuenta en la Agenda: el recorrido busca con todos los métodos. Usá 💬 Pedir cuenta. |
| No llegan tarjetas | `probarNtfy()` / `probarTarjetaNtfy()` en el editor de Apps Script (¡no tocar Ok fino en la prueba: le escribe al cliente real!). |
| Probar el recorrido sin comprobante | `python ~/bexo-scripts/binance_orden.py --prueba 5000` |

## 5. Subir cambios

1. En el teléfono: `git -C ~/bexo-scripts pull`
2. Apps Script: `bash ~/bexo-scripts/apps-script/subir.sh` (sube y publica la versión nueva del /exec)

Lo del teléfono (`binance_orden.py`, `bexo_ntfy.py`) toma efecto con el `pull`: cada orden corre el código de nuevo.

## 5b. Qué cuenta va con cada comprobante (y cuándo se divide)

`24_Reparto.gs` lee la **conversación** de la operación (hoja Intake: lo del cliente y lo tuyo, con dónde va cada
foto), no un mensaje suelto. Se recalcula con cada tanda nueva y, si cambia, la tarjeta llega de nuevo. Casos del
historial:

| Lo que pasa en el chat | Qué hace |
|---|---|
| foto + cuenta A … tu capture … foto + cuenta B (El Panita, Dayana) | cada comprobante con la suya |
| dos fotos seguidas y una cuenta | las dos con esa cuenta |
| la cuenta antes de la foto | es de ese comprobante |
| "Mejor para esta cuenta pana disculpa" + otra cuenta (Alex) | gana la nueva ("Disculpa la hora" no cuenta) |
| vos: "Está bloqueada, que mande otra" | avisa "Pediste otra cuenta y todavía no llegó"; cuando llega, es esa |
| "16mil para esa… / Los otros 80 mil para esta" (Gustavo), "60.000 a esta…" (Riki) | divide con el monto de antes de cada cuenta |
| dos cuentas reenviadas una abajo de la otra, sin renglón en blanco, con "30.000 pesos a esta" / "20.000 pesos a esta" (Riki, 16/12) | separa las dos cuentas y divide 30 + 20 mil |
| "…vas a pasar 9 mil / Lo demás a este último" (El Panita) | monto después de la cuenta; "lo demás" se lleva el resto |
| "A esa 20$ … Y a esta los 10$" (Silvany) | en dólares: en proporción (2/3 y 1/3) |
| "Son 50 mil… / Son 100 pesos…" con 150 mil de total (Alida) | "100" = 100 mil |
| "mitad y mitad" + dos cuentas | mitad y mitad |
| dos cuentas sin ningún monto (Nathaly) | tarjeta normal con "Mandó 2 cuentas sin montos: … Elegí en la página" |
| montos que no cierran con el comprobante | tarjeta normal con el porqué |
| "120 usdt a mi cuenta / Y el resto a mi viejo / Ramón … por favor", sin datos (15/12) | busca las cuentas nombradas: "a mi cuenta" es la suya; "mi viejo/mamá/hermana…" + nombre se busca en sus cuentas y en tu **AGENDA** de Registro Bexo (primero las del mismo grupo, con su nombre y el apellido del cliente). "120 usdt" = 120 × tu USDT VES en Bs para él; el resto del total × tu tasa neta para el otro |
| dos transferencias de la misma operación que se divide | una sola operación: la primera tarjeta lleva el total (350.000 ARS, 2 comprobantes) y un pago por cuenta (🏦 Transf 1 / 2); la otra dice "va con la de 16:47" y no paga nada. Confirmar/FIN de la primera confirma las dos |
| nombra una cuenta que no está en ninguna agenda | tarjeta con "no tengo la cuenta de su hermana Lucía en la Agenda: pedile los datos"; cuando los manda, es esa |

Dividida, la tarjeta trae **📲 Pago 1 / 📲 Pago 2** (Mercantil; "✅ Bin N" si es transferencia) y Ok fino. El
"pago hecho" del primero dice "Falta el pago 2" sin FIN; el del último trae FIN. En la página: cada pago con
**📲 Mercantil N / ✅ Binance N**, y **✖ No dividir** (no se vuelve a dividir solo). Si no lo leyó bien, pegá el
reparto en "Otra cuenta: pegá los datos". Confirmar/FIN: Destino con todas las cuentas.

Para revisarlo contra el historial: `node pruebas/probar_reparto_appscript.js` (casos armados con datos inventados).

## 6. Pago móvil por Mercantil

Desde la tarjeta: **📲 Mercantil**. El Apps Script le manda al teléfono solo `mercantil <id>` (por ntfy no viaja
ningún dato del cliente); `escuchar_ntfy.py` le pide a la planilla los datos de ese Pago Móvil (la cuenta de la
Agenda, la misma de la línea "→ PM …") y los Bs (ARS × tasa neta, enteros), y corre `mercantil_pago.py`.
Avisos: "revisado ✅ · poné tu huella", después "pago hecho ✅ · ref" con **✅ FIN**, o "me frené ⚠️" con
**🔁 Reintentar**. Cuando Mercantil anda mal (01/12): siempre la abre desde cero; si no carga o dice "error
iniciando sesión", cierra el cartel, pide la huella de nuevo y, si sigue, cierra y abre la app (hasta 2 veces).
Entre pantallas espera hasta 45 s (ruedita) y, si el toque no entró, vuelve a tocar. No cambia el wifi por datos:
la Depuración inalámbrica (ADB) necesita el wifi. Un comprobante ya pagado no se vuelve a pagar (`~/.mercantil_pagados`). Log: `~/mercantil_pago.log`.

A mano, con los datos que quieras:
`python ~/bexo-scripts/mercantil_pago.py --telefono 04XXXXXXXXX --cedula NNNNNNNN --banco 01XX --monto NNNN`
abre Mercantil (vos ponés la huella para entrar), lee el saldo de las cuentas corrientes, elige la que alcanza,
llena Tpago, revisa "Verifica tu operación", toca Aceptar e "Identificación Biométrica", y la plata sale recién
con **tu huella**. Si algo no coincide, se frena y guarda la pantalla en Descargas (`mercantil_*.xml`). Issue #82.
Para grabar pantallas de cualquier app: `python ~/bexo-scripts/telefono/grabar_app.py nombre 180`.
Para grabar una venta de Binance entera (orden, chat, foto, liberar): `python ~/bexo-scripts/telefono/grabar_venta.py`, con la
orden ya creada. Se corta con TERMINAR en la notificación y deja `Descargas/grabacion_venta_HHMMSS.tgz` para mandar.

## 6d. El capture al cliente (29/12)

Después de tu huella, `mercantil_pago.py` y `mercantil_transferencia.py` esperan la pantalla final:
- **"Tu Tpago fue exitoso" / transferencia exitosa** y ningún texto de error (espera 1 s y vuelve a mirar):
  `capture_cliente.py` saca la captura (queda en Descargas, `mercantil_capture_HHMMSS.png`) y la manda a la planilla
  con `ORDENES_TOKEN` (de `~/.subir-ordenes.env`); `captureClienteWeb_` (29_CaptureCliente.gs) la manda por WAHA al
  teléfono del cliente de ese comprobante. Una vez por comprobante (o por pago, en un reparto). El aviso "pago hecho
  ✅" dice "📤 Capture enviado al cliente" o por qué no salió ("⚠️ No le mandé el capture…": mandalo vos).
- **Pantalla roja** ("Algo ha salido mal… Intenta realizar esta operación más tarde", que igual muestra monto y
  beneficiario) o el cartel **"La cuenta a debitar no es válida"**: al cliente no le llega nada. Aviso "Mercantil
  mostró un error ⚠️" con la pantalla guardada en Descargas (`mercantil_error_pago_*.png`).
- Un pago a mano (sin comprobante) no manda nada. La foto nunca pasa por ntfy.
- Probar que WAHA deja mandar fotos: `probarCaptureCliente` (29_CaptureCliente.gs) te manda a vos un cuadrado verde.
- Pruebas sin teléfono: `python3 pruebas/probar_capture_cliente.py` y `node pruebas/probar_capture_cliente_appscript.js`.

## 6e. El capture de Binance al cliente (30/12)

`capture_binance.py`, manejado por `escuchar_ntfy.py`. Binance no da el chat por API: la imagen se baja de la pantalla.
1. Armás desde la tarjeta y tocás Realizar Orden. Cuando la orden aparece en la API: "👀 Orden realizada"; si a los 3 min
   no aparece: "❓ ¿Realizaste la orden?".
2. **Marcaron pagado**: baja la imagen del chat (la orden está en "En curso", se llega directo), la planilla lee si es un
   comprobante por esos Bs y te avisa "📷 Capture bajado · falta liberar". Te deja en el chat, donde está Pago recibido. Al cliente
   todavía no le manda nada. Si a los 5 min no hay imagen, la pide una vez (`MENSAJE`, `PEDIR_A_LOS_S`).
3. **Liberaste con tu huella**: la manda al cliente sin tocar la pantalla. Si la planilla no contesta, pregunta en qué quedó
   y solo la repite si no había salido (nunca dos veces a ciegas); insiste 45 min, cada vez más espaciado, y si no puede confirmarlo, lo dice. Si no la tenía (liberaste antes), la busca ahí.
   Si no coincide: "📤 Mandar igual". Cancelada: nada, y botón Rearmar.
   **Podés adelantarte siempre**: liberar o mandar el capture vos. Una foto tuya en el chat del cliente, desde que se creó la
   orden, que sea un comprobante por esos Bs cierra la venta ("ya se lo mandaste vos"). Si no se puede leer, pregunta. El
   botón "✅ Ya lo mandé" la cierra a mano. Las fotos se ven por el webhook; a WhatsApp se le pregunta solo antes de mandar.
4. **Venta en VES hecha a mano**: al marcarla pagada pregunta de qué cliente es, con hasta 3 botones (comprobantes de las
   últimas 12 h con los Bs más parecidos, `clientesParaVenta_` en 29_CaptureCliente.gs). Sin tocar nada, no manda nada.

**Llega al chat desde cualquier pantalla de Binance** (`ir_al_chat`), por dos caminos: la lista de Órdenes (si Completadas no
trae la última, va a En curso, refresca y vuelve) o la pestaña Chat, por el nombre del trader. Sin liberar empieza por
Órdenes; ya liberada, por Chat. Siempre comprueba que el chat sea de esos Bs. Va solo hasta 2 veces por etapa; con el botón,
siempre. No interrumpe una liberación, una orden sin realizar ni algo que estés escribiendo. La lista de Órdenes, la de
Chats y la orden completada no están grabadas: si no llega, deja `grabacion_chat_*.tgz` en Descargas.
Ver qué pasó: `python ~/bexo-scripts/capture_binance.py --estado`. Reintentar la última: `… --ultima`.

Nunca toca "Pago recibido" ni "Confirmar liberación". Si estás en otra app no te saca: avisa con "📷 Buscar capture".
Log: `~/capture_binance.log`. Prueba sin teléfono: `python3 pruebas/probar_capture_binance.py`.

## 6a. Transferencias por Mercantil (🏦 Transf Mercantil)

`mercantil_transferencia.py`, sobre el mismo recorrido del pago móvil (entra con tu huella, lee los saldos, llega hasta
tu huella). Reglas: solo se transfiere desde la cuenta **\*1238**; si no alcanza, primero pasa lo que falta (+3 %,
redondeado a 100 Bs) desde la otra cuenta "entre cuentas propias" (con tu huella) y después transfiere. El tipo sale
de la cuenta: **0105…** = terceros Mercantil (cuenta + cédula); cualquier otra = otros bancos (cuenta + cédula + nombre).

A mano (con `--ensayo` llega a "Verifica tu operación" y se frena **sin** tocar Aceptar):
`python ~/bexo-scripts/mercantil_transferencia.py --cuenta 0105XXXXXXXXXXXXXXXX --cedula NNNNNNNN --monto NNNN --ensayo`
`python ~/bexo-scripts/mercantil_transferencia.py --cuenta 01XXXXXXXXXXXXXXXXXX --cedula NNNNNNNN --nombre "Nombre Apellido" --monto NNNN --ensayo`
`python ~/bexo-scripts/mercantil_transferencia.py --propias --monto NNNN --ensayo`

Grabado el 15/12 (dos grabaciones): el menú, "A mis cuentas Mercantil" completo (entre propias, Aceptar sale sin
huella), y en terceros y otros bancos la lista de beneficiarios ("Agregar": nunca usa uno guardado), la hoja de la
cuenta y la cédula (y el nombre en otros bancos), la del monto y "Verifica tu operación" (muestra la cuenta solo con
sus últimos 4; terceros, la cédula; otros bancos, el nombre). Falta ver lo que sale después de Aceptar en terceros y
otros bancos (se espera la huella, como en Tpago). Si Mercantil dice "no podemos procesar tu operación", cierra el
cartel, reintenta y si sigue se frena. Ante la duda se frena y guarda la pantalla en Descargas
(`mercantil_transf_*.xml`). Desde la tarjeta: **🏦 Transf Mercantil** (en un reparto, 🏦 Transf N): el teléfono pide los datos a la planilla
(cuenta, cédula, titular de la Agenda) y corre este recorrido. Simulación: `python3 pruebas/simular_mercantil_transferencia.py`.

## 6a2. Cotejar Mercantil con las remesas

Botón **"Leer Mercantil"** en la Brújula (pide confirmación en un cartel, y una franja dice en qué anda hasta que llega) (o "🔁 Cotejar de nuevo" en su aviso de ntfy): el teléfono
(`escuchar_ntfy.py` → `mercantil_movimientos.py`) entra a Mercantil con tu huella, lee los movimientos nuevos de
cada cuenta y los manda a la planilla. La primera vez lee 7 días; después, hasta el día del último movimiento anotado
(marcado en `~/.mercantil_ultimo.json`; con `--dias N` relee). La Brújula
muestra cuánto tenés, la cuenta de cada día (los últimos 10) y sus movimientos uno por uno, con quién fue y cuánto quedó. `27_CotejoMercantil.gs` los anota en la hoja "Movs Mercantil" y
explica cada uno: remesa (mismo monto y día que un pago hecho desde el teléfono, o monto aproximado = pesos × tasa neta),
venta o compra P2P en VES (monto exacto), comisión o entre tus cuentas. Lo que queda "Sin explicar" es lo que hay que
mirar a mano. El resumen aparece en la Brújula y en ntfy. La app muestra solo los últimos ~30 movimientos de cada cuenta: si no
alcanzan para llegar a lo último anotado, el recorrido busca lo que falta con la lupa, un día por vez y por separado
ingresos y egresos. En la Brújula, **"Otros días"** busca además los días que elijas (hasta 7 por vez, unos 3
minutos por día). De cada entrada nueva abre el detalle y anota en la hoja referencia, hora de Uruguay y, si el banco lo
dice, quién la mandó (Ordenante, Cédula, Banco y Cuenta origen). A mano: `python ~/bexo-scripts/mercantil_movimientos.py --probar`
(lee y muestra, sin mandar). Pruebas: `node pruebas/probar_cotejo_mercantil_appscript.js` y
`python3 pruebas/probar_mercantil_movimientos.py`.

## 6b. Herramientas sueltas

- `python ~/bexo-scripts/telefono/reenviar_tarjeta.py`: vuelve a mandar la tarjeta del último comprobante en ARS sin
  confirmar, con los botones de ahora (si la deslizaste, no llegó o salió antes de una actualización).

- `telefono/limpiar_telefono.py`: libera espacio (pruebas, capturas, fotos y documentos viejos de WhatsApp). Menú
  por números y confirmación con BORRAR; `--ver N` lista un grupo.
- `vps/exportar_chats_waha.py`: baja los chats de clientes de WAHA (para las pruebas del intake; el archivo tiene
  datos de clientes y nunca va al repo).

## 6c. Notas de voz (solo las que elegís)

- Todo audio que llega (cliente o contacto común, por ejemplo Marcos) se guarda callado en Drive, carpeta
  **Audios WhatsApp**, y en la hoja **Audios** como `GUARDADO`. No avisa ni gasta nada.
- Para pasarlo a texto: desde tu WhatsApp le reaccionás al audio con ✍️ (o 📝). A los ~10 s llega a ntfy
  "🎙️ Nombre · 1:42" con un resumen (si es largo, con 👉 lo que tenés que hacer) y el texto completo, más
  **🎧 Escuchar**. El texto queda en la hoja Audios (`LISTO`). Las otras reacciones no hacen nada.
- Si es cliente del Directorio, el texto pasa por el mismo armado de respuesta que un mensaje escrito: la
  notificación suma "— Respuesta —" con la cuenta (🧮) y lo que le mandarías (→), y el botón **📤 Enviar**.
  Nada sale sin tu toque. Queda en la hoja Intake con 🎙️ adelante. De alguien que no es cliente, solo el texto.
- Un audio no cuenta como foto: en el Buffer queda como `[audio]` y el intake no sugiere "Ok fino…" por él.
- Transcribe Whisper en Groq (propiedad `GROQ_KEY`); resume DeepSeek. Código: `25_NotasDeVoz.gs` y
  `respuestaAudioIntake_` (23_IntakeVivo.gs).
- WAHA tiene que mandar las reacciones: `ssh <vps> python3 - aplicar < ~/bexo-scripts/vps/webhook_reacciones.py`.
- Los audios que nunca pediste se borran de Drive a los 30 días (la fila queda como `BORRADO`).
- Probar sin WhatsApp: `probarUltimoAudio` (25_NotasDeVoz.gs) transcribe el último audio guardado.

## 7. Pruebas (antes de pedir una prueba en el teléfono)

```
python3 pruebas/simular_binance.py <carpeta con las pantallas grabadas>   # recorrido: 21 de 21
node pruebas/probar_tarjeta_ntfy_appscript.js                             # tarjeta, Armar, FIN: 28 de 28
node pruebas/probar_intake_appscript.js [chats_waha.json.gz]              # intake: casos + repetición con tus chats
node pruebas/probar_intake_vivo_appscript.js                              # hoja Intake, borradores, activador: 29 de 29
python3 pruebas/probar_ntfy_telefono.py                                   # teléfono: escuchar, Rearmar/FIN: 13 de 13
python3 pruebas/probar_limpiar_telefono.py                                # limpiador: 12 de 12
```

## 8. Lo que se hizo del 15 al 24/11

- 15/11: recorrido reescrito como bucle que reconoce pantallas; embudo de filtros; casilla de términos; reservas.
- 16/11: ntfy en vez de compartir desde WhatsApp; tarjeta del comprobante con "Armar"; relay del VPS (429 de ntfy).
- 17/11: método desde la cuenta del cliente (no tu cuenta de cobro); cortina y libro de órdenes; intake (diseño,
  análisis de 831 conversaciones + 5.839 mensajes de WAHA, clasificador nuevo, cálculo, borradores, hoja Intake);
  dashboard APB pausada / BBJ al final; tasas BCV con respaldo; método del filtro que se desmarcaba (17:21);
  Pedir cuenta; Rearmar y FIN.
- 19/11: limpiador del teléfono.
- 24/11: merge de `main` (alarma de ventas pagadas, hora de Binance); `escuchar.sh` lo deja corriendo solo; esta guía.

## 9. Pendiente (Issues de GitHub)

Lo pendiente vive en los **Issues** del repo (github.com/johnray000/bexo-scripts/issues): cada uno con su lista de
pasos. Para anotar algo nuevo: app de GitHub → bexo-scripts → Issues → New, o decíselo a Claude ("anotalo como issue").
El repo es público: nada de datos de clientes en los issues.

- #54 Recorrido más rápido (que la oferta no se vaya antes del click): primero medir cada etapa.
- #55 Pop-ups y mensajes que se atraviesan: cada uno se graba y se agrega, sin adivinar.
- #56 Varias órdenes para una misma operación ("Falta otra…").
- #57 Intake: confirmar que tus mensajes llegan (`message.any`).
- #58 Automatizar "Realizar Orden" (liberar sigue siendo con tu huella).
- Merge a `main` al final, con todo probado.

Estado al 24/11: el recorrido completo anda bien (`--prueba 5000 PagoMovil`) cuando no se atraviesa ningún pop-up.
