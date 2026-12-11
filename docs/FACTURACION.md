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
| Resumen | H1 | Total a facturar, ya facturado (sin Delivery Hero), lo que falta y lo cobrado de clientes. Avisa si el total pasa lo cobrado. |
| Propuesta | F:H desde la fila 3 | El total del mes (AA1) menos lo ya facturado, repartido entre los clientes que más pagaron en el mes, en proporción a lo que pagó cada uno y redondeado a cientos. Ninguna factura pasa lo que ese cliente pagó. Si los primeros no alcanzan, la última va a "Consumidor final" por lo que pagaron los demás. Si no falta nada dice "✓ Mes ya facturado". |
| Quién pagó en el mes | L:N | Suma por persona de todas las cuentas, con cantidad de movimientos. |
| Por mes y app | P:X | Lo cobrado por cuenta y por mes, Delivery Hero aparte, y lo facturado. Acá no se filtra nada más. |
| Total a facturar | AA1 | Por defecto, lo facturado a clientes el mes anterior (fórmula); se puede escribir encima. Es el estimado acordado con la contadora: e-tickets a consumidor final, sin cédula ni RUT. |
| Facturas a clientes por mes | AA2 | 7 por defecto: con la de Delivery Hero son 8, dentro de las gratis de Zureo Lite. |
| No son clientes | Z4:Z | Si el nombre o el detalle contiene alguno de estos textos, el movimiento no entra en la propuesta (sí en los totales): depósitos y cargas de RedPagos y Abitab, recargas, conversiones de moneda, reintegros de Uber, Buquebus, SUBE, devoluciones, transferencias propias y Delivery Hero. |
| Mismo cliente, otro nombre | AC:AD | Une a una persona que aparece escrita distinto según la cuenta (por ejemplo "APELLIDO APELLIDO, NOMBRE" en una cuenta y "Nombre Apellido" en otra). |

Delivery Hero se factura aparte, una vez por mes, como siempre.

### Qué se corrigió el 11/12/2026

- La lista "Quién pagó" leía `Movs UY` desde la fila 144. Como lo nuevo se agrega arriba, el rango se iba corriendo
  y dejaba afuera casi todo lo reciente. Ahora lee las columnas enteras.
- La propuesta vieja repartía lo cobrado entre los 7 clientes que más pagaron, con un máximo de 17.000 por factura,
  y el sobrante se amontonaba en los últimos: le proponía facturas enormes a clientes que habían pagado poco.
  Ahora el total del mes es un número que elegís (AA1) y se reparte en pocas facturas entre los que más pagaron,
  sin pasar lo que pagó cada uno.
- Los depósitos sin nombre (los "DEPOSITO RPAGOS…"), las cargas y las transferencias propias ya no entran en la
  propuesta.

### Pendiente de confirmar con la contadora

- Ya consultado: el total es un estimado en e-tickets a consumidor final, sin cédula ni RUT, totalizado en 8 a 10
  comprobantes por mes.
- Qué hacer si el año va a pasar el tope del Literal E (cambio de régimen), mirando C1 cada mes.

## Automatizar la emisión en Zureo (por hacer)

Se usa Zureo Lite desde la web. Zureo no publica una API para emitir comprobantes, así que el plan es un recorrido
en el VPS con Playwright, como `midinero.py`:

1. Leer la propuesta de `Facturar UY` (columnas F:H del mes elegido).
2. Abrir Zureo, ir a nueva venta / e-ticket, cargar cliente, concepto y monto.
3. Llegar hasta la pantalla de confirmación y avisar. **Nunca emite solo: el último toque es tuyo.**
4. Después de emitir, anotar la factura en FACTURAS EMITIDAS (fecha, monto, nombre, mes).

Paso 1, ya hecho: `facturacion/zureo.py --explorar` (lo instala y corre `vps/zureo_instalar.sh`). Entra con tu
usuario, guarda cada pantalla y abre las secciones de ventas o facturas sin tocar nada que emita. Con esas pantallas
se arma el recorrido. Preguntas que responde: ¿cómo se elige consumidor final? ¿qué campos tiene el e-ticket?
¿qué pide al confirmar? ¿cuántos comprobantes gratis quedan en el mes?
Antes de nada, preguntarle a Zureo (comercial@zureo.com) si tienen API o importación masiva de ventas: si la
tienen, el recorrido sobra.
