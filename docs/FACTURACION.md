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
| Resumen | H1 | Mes anterior, tope del mes, ya facturado (sin Delivery Hero), propuesta y total del mes. |
| Propuesta | F:H desde la fila 3 | Los clientes que más pagaron en el mes, cada uno por lo que pagó redondeado hacia arriba (a miles desde 10.000, a 500 por debajo), hasta llenar las facturas de AA2 sin pasar el tope (mes anterior + suba máxima). Si el mes queda por debajo del anterior, la última va a "Consumidor final" por la diferencia, sin pasar lo que pagaron los demás clientes. Si no falta nada dice "✓ Mes ya facturado". |
| Quién pagó en el mes | L:N | Suma por persona de todas las cuentas, con cantidad de movimientos. |
| Por mes y app | P:X | Lo cobrado por cuenta y por mes, Delivery Hero aparte, y lo facturado. Acá no se filtra nada más. |
| Mes anterior | AA1 | Lo facturado a clientes el mes anterior (fórmula). Es la base: el mes nuevo no baja de esto ni sube más que la suba máxima. |
| Facturas a clientes por mes | AA2 | 7 por defecto: con la de Delivery Hero son 8, dentro de las gratis de Zureo Lite. |
| Suba máxima | AA3 | 30%: cuánto puede pasar el total del mes al del mes anterior. |
| No son clientes | Z5:Z | Si el nombre o el detalle contiene alguno de estos textos, el movimiento no entra en la propuesta (sí en los totales): depósitos y cargas de RedPagos y Abitab, recargas, conversiones de moneda, reintegros de Uber, Buquebus, SUBE, devoluciones, transferencias propias y Delivery Hero. |
| Mismo cliente, otro nombre | AC:AD | Une a una persona que aparece escrita distinto según la cuenta (por ejemplo "APELLIDO APELLIDO, NOMBRE" en una cuenta y "Nombre Apellido" en otra). |

Delivery Hero se factura aparte, una vez por mes, como siempre.

### Qué se corrigió el 11/12/2026

- La lista "Quién pagó" leía `Movs UY` desde la fila 144. Como lo nuevo se agrega arriba, el rango se iba corriendo
  y dejaba afuera casi todo lo reciente. Ahora lee las columnas enteras.
- La propuesta vieja repartía lo cobrado entre los 7 clientes que más pagaron, con un máximo de 17.000 por factura,
  y el sobrante se amontonaba en los últimos: le proponía facturas enormes a clientes que habían pagado poco.
  Ahora cada cliente va por lo que pagó redondeado hacia arriba, en hasta 7 facturas, con el total del mes entre
  lo del mes anterior y un 30% más.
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
