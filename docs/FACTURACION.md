# Facturación Uruguay

Cómo se arma la facturación mensual de Uruguay, de dónde sale cada número y qué falta automatizar.
Se armó la madrugada del 12/11/2026 en la sesión https://claude.ai/code/session_01HC3zwsCwqv31WGd1JBPd55
y se corrigió el 11/12/2026.

## El recorrido de la plata

1. **Los lectores juntan lo cobrado.** `facturacion/prex.py`, `itau.py`, `ocablue.py` y `mercadopago.py` leen las
   entradas desde el teléfono por ADB (botón de lunes, miércoles y viernes, `telefono/movs_uy.sh`).
   `facturacion/midinero.py` lee MiDinero desde el VPS. Todos mandan lo leído a `apps-script/17_MovimientosUY.gs`.
2. **El Apps Script anota en la hoja `Movs UY`** de la planilla Registro BEXO: fecha, monto, nombre, cuenta, hora,
   referencia, detalle y cuándo se leyó. No duplica (cuenta + referencia) y lo nuevo va arriba.
3. **La hoja `Facturar UY` arma la propuesta** con fórmulas sobre `Movs UY`.
4. **Vos emitís las facturas** (hoy a mano) y las anotás en `FACTURAS EMITIDAS` de la misma hoja.

## La hoja `Facturar UY`

| Bloque | Celdas | Qué hace |
|---|---|---|
| Tope anual | C1 | Un número fijo dentro de la fórmula (la suma de las facturas 2026 de la hoja vieja `Facturas UY`, del 15/01 al 12/10) más todo lo anotado en FACTURAS EMITIDAS con mes 2026, contra el tope anual del Literal E. |
| Facturas emitidas | A:D | Lo cargás vos. En `mes` va el mes que cubre la factura, no el día que la emitís. |
| Mes a facturar | G1 | Cambiás el mes y todo se recalcula. |
| Resumen | H1 | Cobrado de clientes en el mes, ya facturado (sin Delivery Hero) y lo que falta. |
| Propuesta | F:H desde la fila 3 | Una factura por cliente: lo que te pagó en el mes × PARTE QUE SE FACTURA (AA1), menos lo que ya le facturaste ese mes. Si no falta nada dice "✓ Mes ya facturado". |
| Quién pagó en el mes | L:N | Suma por persona de todas las cuentas, con cantidad de movimientos. |
| Por mes y app | P:X | Lo cobrado por cuenta y por mes, Delivery Hero aparte, y lo facturado. Acá no se filtra nada más. |
| Parte que se factura | AA1 | 100% = se factura todo lo cobrado. Si la contadora dice que en las remesas solo se factura la comisión, va ese porcentaje. |
| No son clientes | Z4:Z | Si el nombre o el detalle contiene alguno de estos textos, el movimiento no entra en la propuesta (sí en los totales): depósitos y cargas de RedPagos y Abitab, recargas, conversiones de moneda, reintegros de Uber, Buquebus, SUBE, devoluciones, transferencias propias y Delivery Hero. |
| Mismo cliente, otro nombre | AC:AD | Une a una persona que aparece escrita distinto según la cuenta (por ejemplo "APELLIDO APELLIDO, NOMBRE" en una cuenta y "Nombre Apellido" en otra). |

Delivery Hero se factura aparte, una vez por mes, como siempre.

### Qué se corrigió el 11/12/2026

- La lista "Quién pagó" leía `Movs UY` desde la fila 144. Como lo nuevo se agrega arriba, el rango se iba corriendo
  y dejaba afuera casi todo lo reciente. Ahora lee las columnas enteras.
- La propuesta vieja repartía lo cobrado entre los 7 clientes que más pagaron, con un máximo de 17.000 por factura,
  y el sobrante se amontonaba en los últimos: le proponía facturas enormes a clientes que habían pagado poco.
  Ahora cada cliente se factura por lo que pagó.
- Los depósitos sin nombre (los "DEPOSITO RPAGOS…"), las cargas y las transferencias propias ya no entran en la
  propuesta.

### Pendiente de confirmar con la contadora

- Si en las remesas se factura todo lo cobrado o solo la comisión (celda AA1).
- Si los pagos chicos de consumidores finales pueden ir en e-tickets sin identificar al cliente.
- Qué hacer si el año va a pasar el tope del Literal E (cambio de régimen), mirando C1 cada mes.

## Automatizar la emisión en Zureo (por hacer)

Zureo no publica una API para emitir comprobantes. Tiene la web (Zureo GO / Lite) y la app de Android
(`zureo.com.zappcontainer`). El plan es un recorrido como los de los bancos y Binance:

1. Leer la propuesta de `Facturar UY` (columnas F:H del mes elegido).
2. Abrir Zureo, ir a nueva venta / e-ticket, cargar cliente, concepto y monto.
3. Llegar hasta la pantalla de confirmación y avisar. **Nunca emite solo: el último toque es tuyo.**
4. Después de emitir, anotar la factura en FACTURAS EMITIDAS (fecha, monto, nombre, mes).

Antes de escribir código hay que grabar el camino a mano con `telefono/grabar_app.py` (app) o con una exploración
tipo `midinero.py --explorar` (web). Preguntas que responde la grabación: ¿qué versión de Zureo usás? ¿la app deja
leer la pantalla? ¿cómo se elige consumidor final o un cliente con documento? ¿qué pide al confirmar?
Antes de nada, preguntarle a Zureo (comercial@zureo.com) si tienen API o importación masiva de ventas: si la
tienen, el recorrido sobra.
