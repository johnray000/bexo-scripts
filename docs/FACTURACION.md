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

## Emitir en Zureo desde el VPS (`facturacion/zureo.py`)

Probado a mano el 12/12/2026 con las 6 facturas de noviembre (A-113 a A-118) y pasado al script.

| Comando | Qué hace |
|---|---|
| `zureo.py --emitir` | Lee la propuesta de la hoja (G1 y F:H) y la muestra. No emite nada. |
| `zureo.py --emitir --confirmar` | Emite cada factura de la propuesta, guarda el PDF en `~/facturas_zureo/AAAA`, lo sube a Drive (carpeta `FACTURACION AAAA`) y la anota en FACTURAS EMITIDAS con su número. |
| `zureo.py --emitir --confirmar --fecha 2026-12-16` | Igual, con otra fecha (por defecto el 16 del mes de la propuesta). |
| `zureo.py --sincronizar 2026-12` | Lee lo emitido en Zureo ese mes y anota lo que falte. La de Delivery Hero (la hacés vos desde el email) se anota como del mes anterior. |
| `zureo.py --pdf 136-141 --mes 2026-11` | Vuelve a bajar comprobantes ya emitidos (número interno de Zureo), los sube a Drive y los anota si faltan. |
| `zureo.py --emitidos 2026-11` | Solo lista lo emitido en Zureo ese mes. |

Cómo emite cada una (lo que se aprendió en el Facturador):

1. Abre `#/facturacion/facturador/`, cierra los carteles (certificado, novedades, "sesión activa en otro navegador").
2. Fecha en `comprobante-fecha`; artículo: escribe `001` y Enter; precio en `renglon-unitario` y sale del campo
   (si no sale, el precio no se toma); toca Agregar.
3. Contacto: lo busca en Zureo (sin importar tildes). Si existe, lo elige; si no, lo crea con el botón **+**
   (Nombres y Apellidos, sin cédula), confirma "Sí" y "CONSERVAR".
4. Revisa contacto, fecha y total. Si algo no coincide, **frena antes de generar** y no sigue con las demás.
5. Generar comprobante → "Sí". El cuadro de impresión se saltea; el comprobante se toma de la respuesta de
   Zureo (`getPrint`) y se pasa a PDF.

Necesita, además de lo de `zureo_instalar.sh`, `WEBAPP_URL` y `ORDENES_TOKEN` en el `.env` (los mismos de MiDinero)
y `apps-script/18_FacturasZureo.gs` subido (`apps-script/subir.sh`).

Zureo deja una sola sesión por usuario: mientras corre el script, si tenés Zureo abierto en el navegador te lo cierra
(y al revés).
