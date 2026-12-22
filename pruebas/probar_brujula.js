#!/usr/bin/env node
/**
 * Pruebas del cálculo de la Brújula P2P (apps-script/20_DashboardP2P.gs) sin Google: corre el .gs en node con
 * Ordenes_P2P de mentira y revisa cada caso que alguna vez falló en producción.
 *   node pruebas/probar_brujula.js
 * Termina con "N de N bien" o dice qué caso falló y qué esperaba.
 */
const fs = require('fs');
const path = require('path');
const RAIZ = path.join(__dirname, '..');
const GS = fs.readFileSync(path.join(RAIZ, 'apps-script/20_DashboardP2P.gs'), 'utf8') + '\n' +
  fs.readFileSync(path.join(RAIZ, 'apps-script/22_RevisionBrujula.gs'), 'utf8') + '\n' +
  fs.readFileSync(path.join(RAIZ, 'apps-script/24_RemesasBrujula.gs'), 'utf8');
const HTML = fs.readFileSync(path.join(RAIZ, 'vps/dashboard_index.html'), 'utf8');

const H = ['Exchange', 'Orden', 'Creada', 'Cerrada', 'Tipo', 'Cripto', 'Cantidad', 'Moneda', 'Monto', 'Precio',
  'Método de pago', 'Contraparte', 'Estado', 'Comisión', 'Rol', 'Anuncio', 'Fuente', 'Ref API', 'Ref app'];
// ex, 'dd/MM/yyyy HH:mm', tipo, cripto, cantidad, moneda, monto, precio, estado, rol, anuncio
const F = (ex, f, tipo, cr, cant, mon, monto, precio, estado, rol, ad, fuente, refApi, orden) =>
  [ex, orden || '', f, '', tipo, cr, cant, mon, monto, precio, '', 'x', estado || 'Completada', '', rol || '', ad || '', fuente || 'api', refApi || '', ''];
const RealDate = Date;
const GUARDADO = [];
const AHORA = new RealDate(2026, 10, 17, 22, 21);   // 17/11/2026 22:21

function correr(filas, vivos, props, extra, okxVivos) {
  const pad = (n) => String(n).padStart(2, '0');
  const fmt = (d, f) => {
    if (f === 'H') return String(d.getHours());
    if (f === 'u') return String((d.getDay() + 6) % 7 + 1);
    return f.replace('yyyy', d.getFullYear()).replace('MM', pad(d.getMonth() + 1)).replace('dd', pad(d.getDate()))
      .replace('HH', pad(d.getHours())).replace('mm', pad(d.getMinutes()));
  };
  const ctx = {
    Utilities: { formatDate: (d, z, f) => fmt(d, f) },
    Session: { getScriptTimeZone: () => 'x' },
    SpreadsheetApp: { getActiveSpreadsheet: () => ({
      getSheetByName: (n) => n === 'Revision_Brujula' ? null : ({ getLastRow: () => filas.length + 1,
        getDataRange: () => ({ getValues: () => [H].concat(filas) }) }),
      insertSheet: () => ({ clearContents: () => {}, getRange: () => ({ setValues: (v) => { GUARDADO.push(v); } }) }) }) },
    PropertiesService: { getScriptProperties: () => ({ getProperty: (k) => (props || {})[k] || null }) },
    propsBot_: () => ({ getProperty: (k) => (props || {})[k] || null }),
    HOJA_ORDENES_P2P: 'Ordenes_P2P', CONFIG: { DASH_CICLO_DESDE: '03/11/2026' }, logError_: () => {},
    Date: class extends RealDate { constructor(...a) { super(...(a.length ? a : [AHORA.getTime()])); } static now() { return AHORA.getTime(); } }
  };
  const fn = new Function(...Object.keys(ctx), GS + (extra || '') + '\nreturn dashboardP2P_;');
  return fn(...Object.values(ctx))(vivos || {}, okxVivos || {});
}

const casos = [];
const caso = (nombre, f) => casos.push([nombre, f]);
const igual = (a, b, que) => { if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(que + ': esperaba ' + JSON.stringify(b) + ' y dio ' + JSON.stringify(a)); };
const fila = (r, ex, tipo, cr) => r.anuncios.filter((a) => a.ex === ex && a.tipo === tipo && (!cr || a.cripto === cr));

// Órdenes base: venta Binance con anuncio viejo (…6192) y nuevo (…7728), compra Binance, Bybit, OKX.
const base = [
  F('Binance', '17/11/2026 21:08', 'Venta', 'USDT', 68.19, 'UYU', 3000, 43.99, '', 'Anunciante', '7728'),
  F('Binance', '17/11/2026 18:47', 'Venta', 'USDT', 57.47, 'UYU', 2500, 43.5, '', 'Anunciante', '7728'),
  F('Binance', '16/11/2026 11:02', 'Venta', 'USDT', 55.43, 'UYU', 2411.39, 43.5, '', 'Anunciante', '6192'),
  F('Binance', '16/11/2026 16:00', 'Compra', 'USDT', 19.81, 'UYU', 818.22, 41.3, '', 'Anunciante', '9852'),
  F('Bybit', '17/11/2026 19:47', 'Compra', 'USDT', 9.73, 'UYU', 400, 41.1),
  F('Bybit', '16/11/2026 23:58', 'Venta', 'USDT', 11.37, 'UYU', 500, 43.99),
  F('OKX', '16/11/2026 12:10', 'Compra', 'USDT', 41.92, 'UYU', 1718.72, 41),
];

caso('17/11: el anuncio viejo de Binance no sale como "Revisar" (una fila por tipo)', () => {
  const r = correr(base, { 'Venta|USDT': { tipo: 'Venta', cripto: 'USDT', precio: 44.42, puesto: 43, total: 59, completo: true, mejor: 43.1, visible: true } });
  const v = fila(r, 'Binance', 'Venta');
  igual(v.length, 1, 'filas de venta Binance');
  igual([v[0].precio, v[0].fuente, v[0].accion !== 'Revisar'], [44.42, 'vivo', true], 'venta Binance');
});

caso('Binance no lo encuentra: dice "No sé", sin precio nuevo, con el de la última orden', () => {
  const r = correr(base, { 'Venta|USDT': { tipo: 'Venta', cripto: 'USDT', visible: false, revisados: 65 } });
  const v = fila(r, 'Binance', 'Venta')[0];
  igual([v.accion, v.nuevo, v.fuente, v.precio], ['No sé', null, 'orden', 43.99], 'venta Binance');
});

caso('Sin datos en vivo (VPS sin Binance): precio de la última orden, marcado como tal', () => {
  const r = correr(base, {});
  const v = fila(r, 'Binance', 'Venta')[0];
  igual([v.fuente, v.precio, v.vivo], ['orden', 43.99, false], 'venta Binance');
});

caso('Un grupo "no visible" sin órdenes esta semana no aparece (venta USDC)', () => {
  const r = correr(base, { 'Venta|USDC': { tipo: 'Venta', cripto: 'USDC', visible: false, revisados: 10 } });
  igual(fila(r, 'Binance', 'Venta', 'USDC').length, 0, 'filas venta USDC');
});

caso('Anuncio nuevo visible sin órdenes esta semana sí aparece', () => {
  const r = correr(base, { 'Compra|USDC': { tipo: 'Compra', cripto: 'USDC', precio: 40.4, puesto: 1, total: 4, completo: true, visible: true } });
  igual(fila(r, 'Binance', 'Compra', 'USDC').map((a) => a.precio), [40.4], 'compra USDC');
});

caso('Órdenes OKX sin moneda: lo que debés es un rango, no un número inventado', () => {
  const filas = base.concat([F('OKX', '17/11/2026 14:38', 'Venta', 'USDT', 22.73, '', '', ''), F('OKX', '16/11/2026 16:07', 'Compra', 'USDT', 21, '', '', '')]);
  const c = correr(filas, {}).ciclo;
  const r2 = (x) => Math.round(x * 100) / 100;
  igual([c.dudosas, r2(c.pendienteMax - c.pendiente), r2(c.pendiente - c.pendienteMin)], [2, 22.73, 21], 'rango');
});

caso('Sin órdenes sin moneda: un solo número', () => {
  const c = correr(base, {}).ciclo;
  igual([c.dudosas, c.pendienteMin === c.pendienteMax], [0, true], 'pendiente');
});

caso('Subida de Binance de hace más de 5 h: aviso rojo; sin dato todavía: no se marca', () => {
  const hace = (h) => String(AHORA.getTime() - h * 36e5);
  const r = correr(base, {}, { ORDENES_ULTIMA_SUBIDA: hace(26), ORDENES_ULTIMA_OKX: hace(1) });
  const s = {}; r.subidas.forEach((x) => { s[x.fuente] = x.atrasada; });
  igual([s.Binance, s.OKX, s.Bybit], [true, false, false], 'atrasadas');
  igual(r.avisos.some((a) => a.nivel === 'bad' && /Binance: la última subida/.test(a.texto)), true, 'aviso rojo');
});

caso('Días trabajados: solo cuentan los días con órdenes UYU completadas', () => {
  const c = correr(base, {}).ciclo;
  igual(c.diasTrabajados, 2, 'días trabajados (16 y 17/11)');
  igual(c.porDiaTrabajadoUSD > c.porDiaUSD, true, 'el promedio por día trabajado es mayor');
});

caso('Remesas: VES y COP se comparan contra lo comprado con ARS', () => {
  const filas = base.concat([
    F('Binance', '13/11/2026 19:54', 'Compra', 'USDT', 100, 'ARS', 166600, 1666, '', 'Tomador'),
    F('Binance', '14/11/2026 18:24', 'Venta', 'USDT', 80, 'VES', 85000, 1062, '', 'Tomador'),
    F('Binance', '17/11/2026 11:57', 'Venta', 'USDT', 20, 'COP', 64800, 3240, '', 'Tomador')]);
  const v = correr(filas, {}).vueltas.filter((x) => x.nombre === 'Remesas')[0];
  igual([v.vendido, v.repuesto, v.falta], [100, 100, 0], 'vuelta remesas');
});

caso('28/11: PEN y USD también son remesas (una sola vuelta, con el detalle por moneda)', () => {
  const filas = base.concat([
    F('Binance', '13/11/2026 19:54', 'Compra', 'USDT', 150, 'ARS', 249900, 1666, '', 'Tomador'),
    F('Binance', '14/11/2026 18:24', 'Venta', 'USDT', 80, 'VES', 85000, 1062, '', 'Tomador'),
    F('Bybit', '15/11/2026 14:48', 'Venta', 'USDT', 22.94, 'PEN', 80, 3.487, '', ''),
    F('Bybit', '16/11/2026 10:00', 'Venta', 'USDT', 34.65, 'USD', 35, 1.01, '', '')]);
  const vs = correr(filas, {}).vueltas;
  igual(vs.map((x) => x.nombre), ['Arbitraje UYU', 'Remesas'], 'vueltas');
  const v = vs[1];
  igual([v.cuenta, v.vendido, v.repuesto], ['ARS → VES, USD, PEN', 137.59, 150], 'remesas');
  igual(v.destinos.map((d) => d.moneda + ' ' + d.usdt), ['VES 80', 'USD 34.65', 'PEN 22.94'], 'destinos');
});

// Movimientos y Tasas de mentira para unir ventas en Bs con clientes (se pisan las funciones que leen las hojas).
const conClientes = (clientes, neta) => `
function dashLeerClientesRemesa_() { return ${JSON.stringify(clientes)}.map(function (c) { return { f: dashFecha_(c.f), ars: c.ars, nombre: c.nombre, fila: c.fila }; }); }
function dashLeerTasasNeta_() { return [{ f: new Date(2026, 9, 1), neta: ${neta} }]; }`;

caso('28/11: la venta en Bs que da pesos del cliente × tasa neta es remesa; la otra, con compra en VES, es arbitraje VES', () => {
  const filas = base.concat([
    F('Bybit', '13/11/2026 14:17', 'Compra', 'USDT', 68.61, 'ARS', 120000, 1749, '', ''),
    F('Bybit', '14/11/2026 11:01', 'Venta', 'USDT', 12.64, 'VES', 13800, 1092, '', ''),     // Aniusca: 23.800 × 0,575 = 13.685
    F('Bybit', '14/11/2026 12:07', 'Venta', 'USDT', 33.82, 'VES', 37000, 1094, '', ''),     // Dani: 63.700 × 0,575 = 36.628
    F('OKX', '15/11/2026 13:47', 'Compra', 'USDT', 49.52, 'VES', 50000, 1009.5, '', ''),    // captura de arbitraje en VES
    F('Bybit', '15/11/2026 17:57', 'Venta', 'USDT', 45.7, 'VES', 50000, 1094, '', '')]);
  const r = correr(filas, {}, {}, conClientes([
    { f: '14/11/2026 10:21', ars: 23800, nombre: 'Aniusca', fila: 12 },
    { f: '14/11/2026 11:52', ars: 63700, nombre: 'Dani', fila: 11 }], 0.575));
  const rem = r.vueltas.filter((x) => x.nombre === 'Remesas')[0], ves = r.vueltas.filter((x) => x.nombre === 'Arbitraje VES')[0];
  igual([rem.vendido, rem.repuesto, rem.clientes.unidos], [46.46, 68.61, 2], 'remesas');
  igual([ves.repuesto, ves.vendido], [49.52, 45.7], 'arbitraje VES');
  igual(r.sinUnir.n, 0, 'sin unir');
});

caso('28/11: una venta en Bs sin cliente y sin compras en VES cuenta como remesa y queda listada "sin unir" con su fila', () => {
  const filas = base.concat([F('Bybit', '14/11/2026 11:22', 'Venta', 'USDT', 53, 'VES', 58000, 1094.2, '', '')]);
  const r = correr(filas, {}, {}, conClientes([{ f: '14/11/2026 10:21', ars: 23800, nombre: 'Aniusca', fila: 12 }], 0.575));
  igual([r.sinUnir.n, r.sinUnir.usdt, r.sinUnir.filas], [1, 53, [filas.length + 1]], 'sin unir');
  igual(r.vueltas.filter((x) => x.nombre === 'Remesas')[0].vendido, 53, 'cuenta en remesas');
  igual(r.vueltas.some((x) => x.nombre === 'Arbitraje VES'), false, 'no es arbitraje sin compra en VES');
});

caso('28/11: el mismo cliente con dos comprobantes seguidos pagado con dos ventas (14/11, 2 × 150.000 ARS)', () => {
  const filas = base.concat([
    F('Bybit', '14/11/2026 20:02', 'Venta', 'USDT', 47.2, 'VES', 50300, 1065, '', ''),
    F('Bybit', '14/11/2026 20:04', 'Venta', 'USDT', 118.61, 'VES', 126700, 1068, '', '')]);
  const r = correr(filas, {}, {}, conClientes([
    { f: '14/11/2026 19:30', ars: 150000, nombre: 'Juan', fila: 40 }, { f: '14/11/2026 19:30', ars: 150000, nombre: 'Juan', fila: 41 }], 0.59));
  igual([r.sinUnir.n, r.vueltas.filter((x) => x.nombre === 'Remesas')[0].clientes.unidos], [0, 2], 'unidos');
});

caso('Últimas órdenes: las 10 más nuevas, de la más nueva a la más vieja', () => {
  const u = correr(base, {}).ultimasOrdenes;
  igual([u.length, u[0].fecha], [base.length, '17/11 21:08'], 'últimas órdenes');
});

caso('Las órdenes canceladas no cuentan en lo que debés', () => {
  const filas = base.concat([F('Binance', '17/11/2026 20:00', 'Venta', 'USDT', 500, 'UYU', 22000, 44, 'Cancelada', 'Anunciante', '7728')]);
  igual(correr(filas, {}).ciclo.pendiente, correr(base, {}).ciclo.pendiente, 'pendiente');
});

caso('Página: se apaga solo lo comprobado (Binance no listado o Bybit pausado; OKX nunca); Bitget sin verlo en el listado, apagado (john, 22/12)', () => {
  const m = HTML.match(/var apagado = function \(a\) \{ return ([^;]+); \};/);
  igual(m && m[1].trim(), "(a.ex === 'Binance' && a.accion === 'No sé') || a.estado === 'pausado' || (a.ex === 'Bitget' && a.estado !== 'activo')", 'condición de apagado');
});

const adsBybit = (hace, lista) => ({ BYBIT_ANUNCIOS: JSON.stringify({ cuando: AHORA.getTime() - hace * 36e5, lista }) });

caso('27/11: Bybit dice que la compra está pausada y la venta activa: la compra se apaga, la venta usa el precio del anuncio', () => {
  const r = correr(base, {}, adsBybit(0.2, [
    { id: '1', tipo: 'Compra', cripto: 'USDT', fiat: 'UYU', precio: 41.2, estado: 'pausado' },
    { id: '2', tipo: 'Venta', cripto: 'USDT', fiat: 'UYU', precio: 44.1, estado: 'activo' }]));
  const c = fila(r, 'Bybit', 'Compra')[0], v = fila(r, 'Bybit', 'Venta')[0];
  igual([c.estado, c.accion, c.nuevo], ['pausado', 'Pausado', null], 'compra Bybit');
  igual([v.estado, v.precio, v.fuente], ['activo', 44.1, 'anuncio'], 'venta Bybit');
});

caso('27/11: OKX en el listado público: la compra está (activa, con precio y puesto) y la venta no (apagada)', () => {
  const r = correr(base.concat([F('OKX', '15/11/2026 10:00', 'Venta', 'USDT', 20, 'UYU', 879.8, 43.99)]), {}, {}, '', {
    'Compra|USDT': { tipo: 'Compra', cripto: 'USDT', visible: true, precio: 41.3, puesto: 2, total: 9, mejor: 41.5 },
    'Venta|USDT': { tipo: 'Venta', cripto: 'USDT', visible: false, revisados: 12 } });
  const c = fila(r, 'OKX', 'Compra')[0], v = fila(r, 'OKX', 'Venta')[0];
  igual([c.estado, c.precio, c.puesto, c.total], ['activo', 41.3, 2, 9], 'compra OKX');
  igual(v && [v.estado, v.accion, v.nuevo], ['pausado', 'Pausado', null], 'venta OKX');
});

caso('Bybit: dato de más de 6 h u OKX: no se sabe, no se apaga', () => {
  const r = correr(base, {}, adsBybit(7, [{ id: '1', tipo: 'Compra', cripto: 'USDT', fiat: 'UYU', precio: 41.2, estado: 'pausado' }]));
  igual([fila(r, 'Bybit', 'Compra')[0].estado, fila(r, 'OKX', 'Compra')[0].estado], [null, null], 'estados');
});

caso('Bybit: anuncio activo sin órdenes esta semana también aparece', () => {
  const r = correr(base, {}, adsBybit(0.2, [{ id: '3', tipo: 'Compra', cripto: 'USDC', fiat: 'UYU', precio: 40.5, estado: 'activo' }]));
  const u = fila(r, 'Bybit', 'Compra', 'USDC')[0];
  igual(u && [u.estado, u.precio], ['activo', 40.5], 'compra USDC Bybit');
  igual(fila(r, 'Bybit', 'Compra', 'USDT')[0].estado, 'pausado', 'compra USDT sin anuncio activo');
});

const rev = (r, prueba) => r.revision.filter((x) => x.prueba === prueba)[0] || {};

caso('Revisión: datos sanos dan "ok" y el recálculo de lo que debés coincide', () => {
  const r = correr(base, {});
  igual(['Órdenes repetidas', 'OKX sin unir', 'Monto = cantidad × precio', 'Lo que debés (recálculo)'].map((p) => rev(r, p).estado),
    ['ok', 'ok', 'ok', 'ok'], 'estados');
  igual(GUARDADO.length > 0, true, 'guardó la hoja Revision_Brujula');
});

caso('Revisión: detecta la compra OKX repetida entre API y app (16/11) y dice la fila', () => {
  const filas = base.concat([F('OKX', '16/11/2026 16:07', 'Compra', 'USDT', 41.92, '', '', '', '', '', '', 'api', '1056')]);
  filas[6][16] = 'app';
  const x = rev(correr(filas, {}), 'OKX sin unir');
  igual([x.estado, /filas 9/.test(x.detalle)], ['mal', true], 'OKX sin unir');
});

caso('Revisión: detecta un n° de orden repetido', () => {
  const filas = base.concat([F('Binance', '17/11/2026 21:08', 'Venta', 'USDT', 68.19, 'UYU', 3000, 43.99, '', 'Anunciante', '7728', 'api', '', '229'),
    F('Binance', '17/11/2026 21:08', 'Venta', 'USDT', 68.19, 'UYU', 3000, 43.99, '', 'Anunciante', '7728', 'api', '', '229')]);
  igual(rev(correr(filas, {}), 'Órdenes repetidas').estado, 'mal', 'repetidas');
});

caso('Revisión: monto que no cierra con cantidad × precio', () => {
  const filas = base.concat([F('Bybit', '17/11/2026 10:00', 'Venta', 'USDT', 10, 'UYU', 900, 43.99)]);
  igual(rev(correr(filas, {}), 'Monto = cantidad × precio').estado, 'mal', 'monto');
});

// Clientes de remesas: Movimientos de mentira (Estado, Recibido, Nombre, Monto, Cuenta, Moneda).
function clientesBexo(movs) {
  const MH = ['Estado', 'Recibido', 'Nombre', 'Monto', 'Cuenta', 'Moneda'];
  const ctx = { SpreadsheetApp: { getActiveSpreadsheet: () => ({ getSheetByName: () => ({ getLastRow: () => movs.length + 1,
      getDataRange: () => ({ getValues: () => [MH].concat(movs) }) }) }) },
    Utilities: { formatDate: (d) => String(d.getDate()).padStart(2, '0') + '/' + String(d.getMonth() + 1).padStart(2, '0') },
    logError_: () => {}, PropertiesService: {}, propsBot_: () => ({}), HOJA_ORDENES_P2P: '', CONFIG: {} };
  return new Function(...Object.keys(ctx), GS + '\nreturn dashClientesBexo_;')(...Object.values(ctx))(AHORA, 'x');
}

caso('Clientes: quien manda cada ~5 días y hace 12 que no aparece sale en "les toca"; descartados y tus cuentas no cuentan', () => {
  const M = (est, dia, nom, monto, mon) => [est, dia + ' nov', nom, String(monto), 'LJ', mon || 'ARS'];
  const r = clientesBexo([
    M('CONTADO', 15, 'Bexo Regular', 20000), M('CONTADO', 16, 'Bexo Regular', 20000),   // al día (ritmo 5, hace 1)
    M('CONTADO', 10, 'Bexo Regular', 20000), M('CONTADO', 5, 'Bexo Regular', 20000),
    M('CONTADO', 5, 'Bexo Perdida', 50000), M('CONTADO', 5, 'Bexo Perdida', 50000),       // dos comprobantes el mismo día = 1 envío
    M('CONTADO', 1, 'Bexo Perdida', 40000), ['CONTADO', '27 oct', 'Bexo Perdida', '30000', 'LJ', 'ARS'],
    M('DESCARTADO', 16, 'Bexo Perdida', 99999), M('CONTADO', 16, 'Bexo John Ray UY 2024', 5000)]);
  igual(r.faltan.map((f) => [f.nombre, f.ritmo, f.hace, f.envios]), [['Perdida', 5, 12, 3]], 'faltan');
  igual(r.mes.clientes, 2, 'clientes del mes');
  igual(r.semana.reduce((a, b) => a + b, 0), 80000 + 100000 + 40000 + 30000, 'pesos por día de semana');
});

caso('Ganancias: vender 100 USDT a 41 y recomprar a 40 deja 2,5 USDT ese día; la compra sola no suma', () => {
  const filas = [F('Binance', '16/11/2026 10:00', 'Compra', 'USDT', 100, 'UYU', 4000, 40),
                 F('Binance', '17/11/2026 12:00', 'Venta', 'USDT', 100, 'UYU', 4100, 41)];
  const r = correr(filas, {}), g = r.ganancias;
  igual(Math.round(r.rutas.uyu.gananciaUSD * 10), Math.round(g.cicloPartes.uyu * 10), 'tarjeta UYU = parte UYU de Ganancias');
  const d = g.ultimos.filter((x) => x.f === '17/11')[0], d16 = g.ultimos.filter((x) => x.f === '16/11')[0];
  igual([d.uyu, d.total, d16.total, g.hoy, g.semanas[0].total, g.semanas[0].trabajados], [2.5, 2.5, 0, 2.5, 2.5, 2], 'ganancia');
});

caso('30/11: anuncio activo de Bybit en VES aparece (USDT/VES, sin sugerencia); uno pausado en VES no', () => {
  const r = correr(base, {}, adsBybit(0.2, [
    { id: '3', tipo: 'Venta', cripto: 'USDT', fiat: 'VES', precio: 1120, estado: 'activo' },
    { id: '4', tipo: 'Compra', cripto: 'USDT', fiat: 'ARS', precio: 1450, estado: 'pausado' }]));
  const v = r.anuncios.filter((a) => a.fiat === 'VES');
  igual(v.map((a) => [a.ex, a.tipo, a.precio, a.accion, a.estado, a.nuevo]), [['Bybit', 'Venta', 1120, 'Info', 'activo', null]], 'VES');
  igual(r.anuncios.filter((a) => a.fiat === 'ARS').length, 0, 'ARS pausado');
});

caso('30/11: OKX ETH/ARS visible en el listado aparece como activo en Argentina, con puesto y sin sugerencia', () => {
  const r = correr(base, {}, {}, '', { 'Compra|ETH|ARS': { tipo: 'Compra', cripto: 'ETH', visible: true, precio: 2870417, puesto: 1, total: 15, mejor: 2820254 } });
  const a = r.anuncios.filter((x) => x.fiat === 'ARS');
  igual(a.map((x) => [x.ex, x.tipo, x.cripto, x.precio, x.accion, x.puesto]), [['OKX', 'Compra', 'ETH', 2870417, 'Info', 1]], 'OKX ARS');
  igual(r.anuncios.filter((x) => x.ex === 'OKX' && x.cripto === 'ETH' && !x.fiat).length, 0, 'no se mezcla con UYU');
});

caso('Hito OKX: cuenta órdenes completadas de OKX en 30 días, días con 3+ y ritmo de la semana', () => {
  const filas = [];
  for (let i = 0; i < 3; i++) filas.push(F('OKX', '16/11/2026 1' + i + ':00', 'Venta', 'USDT', 10, 'UYU', 440, 44));
  filas.push(F('OKX', '15/11/2026 10:00', 'Compra', 'USDT', 10, 'UYU', 410, 41));
  filas.push(F('OKX', '15/11/2026 11:00', 'Compra', 'USDT', 10, 'UYU', 410, 41, 'Cancelada'));
  filas.push(F('OKX', '01/10/2026 11:00', 'Compra', 'USDT', 10, 'UYU', 410, 41));   // más de 30 días: no cuenta
  filas.push(F('Bybit', '16/11/2026 10:00', 'Compra', 'USDT', 10, 'UYU', 410, 41));
  const o = correr(filas, {}).okxComerciante;
  igual([o.ordenes, o.diasConOrden, o.diasParejos, o.canceladas, o.porDiaSemana, o.pedir], [4, 2, 1, 1, 0.6, '27/12'], 'okx');
});

caso('17/12 Hito OKX compra UYU: neto 6 meses = ventas − compras en UYU, como la app (915,45: vendé 584,55 o comprá 2415,45)', () => {
  const filas = [
    F('OKX', '20/05/2026 10:00', 'Venta', 'USDT', 300, 'UYU', 12000, 40),        // sale de la cuenta en 7 días
    F('OKX', '10/09/2026 10:00', 'Venta', 'USDT', 2821.2, 'UYU', 112848, 40),
    F('OKX', '01/10/2026 10:00', 'Compra', 'USDT', 2205.75, 'UYU', 88230, 40),
    F('OKX', '02/10/2026 10:00', 'Venta', 'USDT', 500, 'UYU', 20000, 40, 'Cancelada'),   // cancelada: no cuenta
    F('OKX', '03/10/2026 10:00', 'Venta', 'USDT', 500, 'ARS', 700000, 1400),             // otra moneda: no cuenta
    F('OKX', '10/05/2026 10:00', 'Venta', 'USDT', 500, 'UYU', 20000, 40),                // más de 6 meses: no cuenta
    F('Binance', '03/10/2026 10:00', 'Venta', 'USDT', 500, 'UYU', 20000, 40)
  ];
  const o = correr(filas, {}).okxNeto;
  igual([o.venta, o.compra, o.neto, o.vender, o.comprar, o.neto7, o.desde], [3121.2, 2205.75, 915.45, 584.55, 2415.45, 615.45, '17/05/2026'], 'neto');
});

caso('Solo arbitrás UYU, VES y ARS: una venta en BRL es remesa (caja), la ganancia sale del comprobante', () => {
  const filas = base.concat([F('OKX', '17/11/2026 13:16', 'Venta', 'USDT', 92, 'BRL', 500, 5.43)]);
  const r = correr(filas, {});
  const rem = r.vueltas.filter((x) => x.nombre === 'Remesas')[0];
  igual([r.vueltas.some((x) => x.nombre === 'Arbitraje BRL'), rem.destinos.map((d) => d.moneda)], [false, ['BRL']], 'BRL es remesa');
  igual(r.ganancias.ultimos[13].rem, 0, 'la venta que pagó la remesa no inventa ganancia');
});

caso('Remesa ARS → VES CONTADO en Movimientos: gana aunque no haya llegado ninguna orden', () => {
  // 190.000 ARS a las 15:00 del 17/11; Tasas de ese momento: USDT ARS 1733, tasa 0,618, neta 0,57.
  const extra = `
function dashLeerClientesRemesa_(d, a, mon) {
  return (mon || 'ARS') === 'ARS' ? [{ f: new Date(2026, 10, 17, 15), ars: 190000, nombre: 'Bexo Carlos', fila: 5, tasa: 0 },
    { f: new Date(2026, 10, 17, 16), ars: 9000, nombre: 'Bexo John Ray UY 2024', fila: 6, tasa: 0 }] : [];
}
function dashLeerTasasNeta_() { return [{ f: new Date(2026, 10, 17, 10), neta: 0.57, tasa: 0.618, usdtArs: 1733 }]; }`;
  const r = correr(base, {}, {}, extra);
  const esperado = Math.round(190000 / 1733 * (1 - 0.57 / 0.618) * 10) / 10;
  igual(Math.round(r.ganancias.ultimos[13].rem * 10) / 10, esperado, 'ganancia del día = ARS ÷ USDT ARS × (1 − neta ÷ tasa)');
  igual([r.ganancias.remesasCiclo.n, r.ganancias.sinTasa], [1, null], 'una remesa (la de John Ray no cuenta), sin faltantes');
});

caso('Remesa VES → ARS: los Bs ÷ tasa bruta suman a Ganancias (a la tasa neta) y la balanza cuenta pesos y Bs', () => {
  const filas = base.concat([F('Bybit', '13/11/2026 14:17', 'Compra', 'USDT', 68.61, 'ARS', 120000, 1749, '', '')]);
  const extra = `
function dashLeerClientesRemesa_(d, a, mon) {
  var l = (mon || 'ARS') === 'VES' ? [{ f: new Date(2026, 10, 16, 12), ars: 100000, nombre: 'Bexo Zule', fila: 2, tasa: 0.625 }]
    : [{ f: new Date(2026, 10, 15, 12), ars: 50000, nombre: 'Bexo Ana', fila: 3, tasa: 0 }, { f: new Date(2026, 10, 15, 13), ars: 9000, nombre: 'Bexo John Ray UY 2024', fila: 4, tasa: 0 }];
  return l;
}
function dashLeerTasasNeta_() { return [{ f: new Date(2026, 9, 1), neta: 0.575, tasa: 0.625 }]; }`;
  const r = correr(filas, {}, {}, extra);
  const cz = r.ganancias.revisar.cruzadas;
  igual(cz.map((x) => [x.bs, x.pesos, x.gan]), [[100000, 160000, 8]], 'cruzada: 160.000 ARS × (0,625/0,575 − 1) / 1749');
  const b = {}; r.cuentas.balanza.forEach((x) => { b[x.mon] = x; });
  igual([b.ARS.totalEntra, b.ARS.totalSale], [50000, 120000 + 160000], 'ARS: cliente (sin tu cuenta) − compra − pesos VES → ARS');
  igual([b.VES.totalEntra, b.VES.totalSale], [100000, 28750], 'VES: Bs recibidos − 50.000 × 0,575');
});

caso('01/12: el estado de Bybit de hace 2 h no se usa: un anuncio en EUR que apagaste no sale como activo', () => {
  const r = correr(base, {}, adsBybit(2, [{ id: '9', tipo: 'Venta', cripto: 'USDT', fiat: 'EUR', precio: 0.95, estado: 'activo' }]));
  igual(r.anuncios.filter((x) => x.fiat === 'EUR').length, 0, 'EUR');
  const r2 = correr(base, {}, adsBybit(0.2, [{ id: '9', tipo: 'Venta', cripto: 'USDT', fiat: 'EUR', precio: 0.95, estado: 'pausado' }]));
  igual(r2.anuncios.filter((x) => x.fiat === 'EUR').length, 0, 'EUR pausado');
});

caso('02/12: si el radar anda, Bybit usa el listado público: la API dice activo pero el radar no lo ve → apagado', () => {
  const ads = adsBybit(0.2, [{ id: '1', tipo: 'Compra', cripto: 'USDT', fiat: 'UYU', precio: 41.6, estado: 'activo' },
    { id: '2', tipo: 'Compra', cripto: 'USDT', fiat: 'VES', precio: 1035, estado: 'activo' }]);
  const filas = base.concat([F('Bybit', '17/11/2026 12:00', 'Compra', 'USDT', 10, 'UYU', 416, 41.6)]);
  const fn = (radar) => {
    return correr(filas, {}, ads, '\nvar __r = ' + JSON.stringify(radar) + ';\nvar __d = dashboardP2P_; dashboardP2P_ = function (a, b) { return __d(a, b, __r); };');
  };
  const r = fn({});
  const c = fila(r, 'Bybit', 'Compra', 'USDT').filter((x) => !x.fiat)[0];
  igual([c.estado, c.accion], ['pausado', 'Pausado'], 'UYU apagado por el radar');
  igual(r.anuncios.filter((x) => x.fiat === 'VES').length, 0, 'VES no sale');
  const r2 = fn({ 'Compra|USDT|VES': { visible: true, precio: 1040, puesto: 2, total: 9, mejor: 1050, haceMin: 1 } });
  igual(r2.anuncios.filter((x) => x.fiat === 'VES').map((x) => [x.ex, x.precio, x.puesto]), [['Bybit', 1040, 2]], 'VES visible en el radar');
});

caso('08/12: Bitget: sus órdenes UYU arman su renglón en "Qué anuncio mover" y aparece en las cargas', () => {
  const filas = base.concat([F('Bitget', '17/11/2026 20:00', 'Venta', 'USDT', 22.7, 'UYU', 1000, 44.05, '', '', '', 'api', '', 'B1')]);
  const r = correr(filas, {});
  const v = fila(r, 'Bitget', 'Venta');
  igual([v.length, v[0] && v[0].precio], [1, 44.05], 'renglón Bitget desde la orden');
  igual(r.cargadas.some((c) => c.ex === 'Bitget'), true, 'Bitget en las cargas');
});

caso('08/12: Bitget desde el radar: el anuncio UYU visible toma precio y puesto, y uno en VES sale abajo', () => {
  const filas = base.concat([F('Bitget', '17/11/2026 20:00', 'Venta', 'USDT', 22.7, 'UYU', 1000, 44.05, '', '', '', 'api', '', 'B1')]);
  const radar = { 'Venta|USDT|UYU': { visible: true, precio: 44.2, puesto: 3, total: 20, mejor: 44.9 },
    'Compra|USDT|VES': { visible: true, precio: 1030, puesto: 1, total: 8, mejor: 1030, haceMin: 2 } };
  const r = correr(filas, {}, {}, '\nvar __t = ' + JSON.stringify(radar) + ';\nvar __d = dashboardP2P_; dashboardP2P_ = function (a, b) { return __d(a, b, null, __t); };');
  const v = fila(r, 'Bitget', 'Venta', 'USDT').filter((x) => !x.fiat)[0];
  igual([v.estado, v.precio, v.puesto], ['activo', 44.2, 3], 'UYU Bitget');
  igual(r.anuncios.filter((x) => x.ex === 'Bitget' && x.fiat === 'VES').map((x) => x.precio), [1030], 'VES Bitget');
});

caso('11/12: la remesa usa TUS precios del día: pesos ÷ tu compra ARS − Bs ÷ tu venta VES (no el mercado)', () => {
  const filas = base.concat([F('OKX', '17/11/2026 11:30', 'Compra', 'USDT', 131.66, 'ARS', 230000, 1746.9),
    F('Bybit', '17/11/2026 14:00', 'Venta', 'USDT', 119.17, 'VES', 140501, 1179)]);
  const extra = `
function dashLeerClientesRemesa_(d, a, mon) {
  return (mon || 'ARS') === 'ARS' ? [{ f: new Date(2026, 10, 17, 13), ars: 230000, nombre: 'Bexo Mirielina', fila: 2, tasa: 0 }] : [];
}
function dashLeerTasasNeta_() { return [{ f: new Date(2026, 10, 17, 9), neta: 0.585, tasa: 0.6336, usdtArs: 1742.38 }]; }`;
  const r = correr(filas, {}, {}, extra);
  const pa = 230000 / 131.66, pv = 140501 / 119.17;
  igual(Math.round(r.ganancias.ultimos[13].rem * 10) / 10, Math.round((230000 / pa - 230000 * 0.585 / pv) * 10) / 10, 'ganancia con tus precios');
});

caso('19/12: misPrecios = promedio de tus órdenes de 24 h por moneda y punta (72 h si no hubo)', () => {
  const filas = base.concat([F('Bybit', '17/11/2026 14:00', 'Venta', 'USDT', 100, 'VES', 118900, 1189),
    F('Bybit', '17/11/2026 15:00', 'Venta', 'USDT', 50, 'VES', 59000, 1180),
    F('Bybit', '15/11/2026 15:00', 'Compra', 'USDT', 20, 'VES', 21000, 1050)]);
  const r = correr(filas);
  const v = r.misPrecios.VES.Venta;
  igual([v.precio, v.n, v.usdt, v.horas], [Math.round(177900 / 150 * 100) / 100, 2, 150, 24], 'venta VES 24 h');
  igual(r.misPrecios.VES.Compra.horas, 72, 'compra VES de hace 2 días');
  igual(r.misPrecios.ARS.Compra, undefined, 'sin órdenes ARS');
  igual([r.misPrecios.VES.ultVenta.precio, r.misPrecios.VES.ultCompra.precio], [1180, 1050], 'última venta y compra VES');
});

caso('21/12: zelleHistorial_ manda solo Binance completadas: conocidos sin apodos tapados y órdenes en USD', () => {
  const con = (f, contra) => { f[11] = contra; return f; };
  const filas = [con(F('Binance', '17/11/2026 10:00', 'Venta', 'USDT', 68, 'VES', 3000, 43, '', '', ''), 'ana'),
    con(F('Binance', '16/11/2026 10:00', 'Compra', 'USDT', 340, 'USD', 350, 1.03, '', 'Tomador', '77', 'export', '', '123'), 'ana'),
    con(F('Binance', '15/11/2026 10:00', 'Venta', 'USDT', 35, 'USD', 35, 1, '', 'Tomador', '88'), 'Can***'),
    con(F('Binance', '15/11/2026 11:00', 'Compra', 'USDT', 96, 'USD', 100, 1.04, 'Cancelada', '', ''), 'cha'),
    con(F('Bybit', '15/11/2026 12:00', 'Compra', 'USDT', 96, 'USD', 100, 1.04), 'otro')];
  const r = correr(filas, {}, {}, '\ndashboardP2P_ = zelleHistorial_;');
  igual(r.conocidos, { ana: [2, new RealDate(2026, 10, 17, 10).getTime()] }, 'conocidos');
  igual(r.ordenes.map((o) => [o.orden, o.tipo, o.monto, o.contra, o.rol, o.ad]),
    [['123', 'Compra', 350, 'ana', 'Tomador', '77'], ['', 'Venta', 35, 'Can***', 'Tomador', '88']], 'órdenes USD');
});

caso('21/12: un ciclo de más de 6 semanas suma todas sus ventas (antes cada lunes se caía una semana)', () => {
  const vieja = [F('Binance', '20/09/2026 12:00', 'Compra', 'USDT', 100, 'UYU', 4000, 40), F('Binance', '20/09/2026 15:00', 'Venta', 'USDT', 100, 'UYU', 4400, 44)];
  const filas = vieja.concat([F('Binance', '16/11/2026 12:00', 'Compra', 'USDT', 100, 'UYU', 4000, 40), F('Binance', '16/11/2026 15:00', 'Venta', 'USDT', 100, 'UYU', 4400, 44)]);
  const r = correr(filas, {}, {}, "\nCONFIG.DASH_CICLO_DESDE = '15/09/2026';");
  igual([r.ganancias.cicloPartes.uyu, r.ciclo.gananciaUSD, r.ganancias.cicloCompleto], [20, 20, true], 'las dos ventas, 10 cada una');
});

caso('21/12: cupo del mes y del año por cuenta, y lo facturado contra el tope anual', () => {
  const extra = `
function dashLeerMovsUY_() { return [['05/11/2026', 60000, 'Prex'], ['05/10/2026', 84000, 'Prex'], ['05/12/2025', 99999, 'Prex']].map(function (x) { return { f: dashFecha_(x[0]), monto: x[1], nombre: '', cta: x[2] }; }); }
CONFIG.REGISTRO_BEXO_ID = 'x';
SpreadsheetApp.openById = function () { return { getSheetByName: function () { return { getRange: function () { return { getDisplayValue: function () { return 'tope anual 2026: 1,000,000 / 1,600,000'; } }; } }; } }; };`;
  const c = correr(base, {}, {}, extra).cupo;
  igual(c.cuentas[0], { cta: 'Prex', usado: 60000, pct: 50, anual: 144000, pctAnual: 10 }, 'Prex');
  igual([c.limiteAnual, c.anualDesde, c.facturado], [1440000, '05/10', { anio: '2026', usado: 1000000, limite: 1600000, pct: 63 }], 'año');
});

// 22/12 Mirielina: pagó 350 USD por Zelle (compra de 336,53 USDT en USD) y john vendió USDT en ARS para darle los pesos.
const zelle = [F('Binance', '17/11/2026 13:00', 'Compra', 'USDT', 336.53, 'USD', 350, 1.04, '', 'Anunciante'),
  F('Binance', '17/11/2026 15:30', 'Venta', 'USDT', 184.6, 'ARS', 321000, 1738.9, '', 'Anunciante'),
  F('Binance', '17/11/2026 15:50', 'Venta', 'USDT', 115, 'ARS', 200000, 1739.1, '', 'Anunciante'),
  F('Binance', '17/11/2026 12:00', 'Compra', 'USDT', 57.01, 'ARS', 100000, 1754, '', 'Tomador')];

caso('22/12: Zelle → ARS: las ventas en ARS que pagan al cliente son remesa (no arbitraje ARS ni pérdida) y la compra en USD repone', () => {
  const filas = base.concat(zelle, [F('Binance', '14/11/2026 10:00', 'Venta', 'USDT', 10, 'ARS', 17600, 1760, '', 'Anunciante')]);
  const r = correr(filas, {}, {}, `function dashLeerClientesRemesa_() { return []; }`);
  const rem = r.vueltas.filter((x) => x.nombre === 'Remesas')[0], ars = r.vueltas.filter((x) => x.nombre === 'Arbitraje ARS')[0];
  igual(rem.destinos.map((d) => d.moneda + ' ' + d.usdt), ['ARS (Zelle) 299.6'], 'destino Zelle');
  igual([rem.vendido, rem.repuesto, rem.como], [299.6, 336.53, 'repusiste|con ARS y Zelle'], 'remesas');
  igual([ars.vendido, ars.repuesto], [10, 57.01], 'la venta ARS de otro día sigue siendo arbitraje (la compra ARS la cubre)');
  const g = r.ganancias;
  igual(g.revisar.zelle.map((z) => [z.usdt, z.pesos, z.vendido, z.ventas, z.gan]), [[336.5, 521000, 299.6, 2, 36.9]], 'cuenta Zelle');
  igual([g.ultimos[13].rem, g.ultimos[13].otros], [36.9, 0], 'el día: +36,9 en remesas, sin pérdida de arbitraje ARS');
  const b = {}; r.cuentas.balanza.forEach((x) => { b[x.mon] = x; });
  igual(b.ARS.sale.filter((x) => /Zelle/.test(x.que)).map((x) => x.monto), [521000], 'balanza: pesos al cliente');
});

caso('22/12: Zelle → ARS pagado con pesos de remesas: la ganancia sale de la columna ARS del comprobante; sin ella no suma', () => {
  const filas = base.concat([zelle[0], zelle[3]]);
  const mov = (pesos) => `function dashLeerClientesRemesa_(d, a, mon) {
  return mon === 'USD' ? [{ f: new Date(2026, 10, 17, 12), ars: 350, nombre: 'Bexo Mirielina', fila: 8, tasa: 0, pesos: ${pesos} }] : [];
}`;
  const z = correr(filas, {}, {}, mov(520000)).ganancias.revisar.zelle[0];
  igual([z.nombre, z.pesos, z.ventas, z.gan], ['Mirielina', 520000, 0, Math.round((336.53 - 520000 / 1754) * 10) / 10], 'con pesos');
  const r = correr(filas, {}, {}, mov(0));
  igual([r.ganancias.revisar.zelle[0].gan, r.ganancias.ultimos[13].rem], [null, 0], 'sin pesos no inventa ganancia');
});

caso('22/12: rangos de ganancias (hoy, 7 días, mes, ciclo) salen de los mismos días', () => {
  const r = correr(base);
  const g = r.ganancias;
  igual(g.rangos.map((x) => x.nombre), ['Hoy', '7 días', 'Mes', 'Ciclo'], 'nombres');
  igual(Math.round(g.rangos[0].total), Math.round(g.hoy), 'hoy');
  igual(Math.round(g.rangos[3].total), Math.round(g.ciclo), 'ciclo');
});

let bien = 0;
casos.forEach(([nombre, f]) => {
  try { f(); bien++; console.log('BIEN', nombre); } catch (e) { console.log('MAL ', nombre, '\n     ', e.message); }
});
console.log(bien + ' de ' + casos.length + ' bien');
process.exit(bien === casos.length ? 0 : 1);
