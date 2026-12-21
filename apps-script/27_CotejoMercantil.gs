/**
 * 27_CotejoMercantil.gs — ¿Cuadra lo que entró en Mercantil con lo que salió para remesas? (21/12, pedido de john)
 *
 * El teléfono (mercantil_movimientos.py) lee los movimientos de la app de Mercantil y los manda por doPost:
 *   {movsMercantil: [{f: 'dd/MM/yyyy[ HH:mm]', monto: ±Bs, desc, ref, cuenta: '*1234'}], pagados: [{mov, ref}],
 *    saldos: {'*1234': Bs}, token}
 * pagados = ~/.mercantil_pagados del teléfono (comprobante → referencia de los pagos hechos desde ahí).
 *
 * Los anota en la hoja "Movs Mercantil" (sin duplicar: cuenta + referencia + monto) y explica cada uno:
 *   salida de una cuenta y entrada del mismo monto en la OTRA cuenta tuya (misma referencia, o hasta 30 min de
 *     diferencia; sin hora, el mismo día) → Entre tus cuentas. Pasa cuando recargás la cuenta de las transferencias
 *     (mercantil_transferencia.py recarga la *1238 desde la otra). No es plata que entró ni que salió: no suma en
 *     "entró" ni en "salió" (21/12, pedido de john: tiene 2 cuentas en Mercantil).
 *   salida con la referencia de un pago hecho desde el teléfono → Remesa (con el cliente y los pesos)
 *   entrada igual (±1 Bs) a una VENTA P2P en VES de esas horas → Venta P2P
 *   salida igual (±1 Bs) a una COMPRA P2P en VES de esas horas → Compra P2P
 *   salida ≈ pesos de un CONTADO × tasa neta (±3%, de 2 h antes a 48 h después) → Remesa (probable)
 *   texto de comisión / impuesto / entre tus cuentas → Comisión / Entre tus cuentas
 *   el resto → Sin explicar (lo que hay que mirar a mano)
 * El resumen (entró, salió en remesas, en compras, sin explicar) queda en Estado_Bot (COTEJO_MERCANTIL), lo muestra
 * la Brújula y vuelve al teléfono para la notificación de ntfy.
 */
var HOJA_MOVS_MERCANTIL = 'Movs Mercantil';
var ENC_MOVS_MERCANTIL = ['Fecha', 'Cuenta', 'Monto Bs', 'Descripción', 'Referencia', 'Qué es', 'Detalle', 'Leído'];
var COTEJO_TOLERANCIA_BS = 1;          // P2P: el depósito es exacto al monto de la orden
var COTEJO_TOLERANCIA_REMESA = 0.03;   // remesa sin referencia: pesos × tasa neta, redondeado
var COTEJO_P2P_ANTES_MS = 3 * 36e5, COTEJO_P2P_DESPUES_MS = 24 * 36e5;
var COTEJO_PROPIAS_MS = 30 * 6e4;
var COTEJO_REM_ANTES_MS = 2 * 36e5, COTEJO_REM_DESPUES_MS = 48 * 36e5;
var COTEJO_COMISION = /comisi|cargo|impuesto|igtf|itf\b|mantenimiento|iva\b/i;
var COTEJO_PROPIAS = /propia|mis cuentas|entre cuentas|traspaso/i;

function recibirMovsMercantil_(data) {
  var salida = function (obj) {
    return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
  };
  var token = propsBot_().getProperty('ORDENES_TOKEN');
  if (!token || data.token !== token) return salida({ error: 'no autorizado' });
  var lock = LockService.getScriptLock();
  try {
    lock.waitLock(30000);
    var movs = (data.movsMercantil || []).map(cotejoMov_).filter(function (m) { return m.f && m.monto; });
    var nuevos = cotejoGuardar_(movs);
    var r = cotejarMercantil_(cotejoLeerHoja_(), data.pagados || [], data.saldos || {});
    r.nuevos = nuevos;
    propsBot_().setProperty('COTEJO_MERCANTIL', JSON.stringify(r));
    r.ok = true;
    return salida(r);
  } catch (e) {
    logError_('recibirMovsMercantil_', e.message || e);
    return salida({ error: String(e.message || e) });
  } finally {
    lock.releaseLock();
  }
}

/** Lo que muestra la Brújula: el último cotejo (o null si nunca se corrió). */
function cotejoMercantilGuardado_() {
  try {
    var t = propsBot_().getProperty('COTEJO_MERCANTIL');
    return t ? JSON.parse(t) : null;
  } catch (e) {
    return null;
  }
}

/** Un movimiento como llega del teléfono → {f: Date, conHora, monto, desc, ref, cuenta}. */
function cotejoMov_(m) {
  var s = String(m.f || ''), x = s.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})(?:\s+(\d{1,2}):(\d{2}))?/);
  var f = x ? new Date(+x[3], +x[2] - 1, +x[1], +(x[4] || 12), +(x[5] || 0)) : (m.f instanceof Date ? m.f : null);
  return { f: f, conHora: !!(x && x[4]) || m.conHora === true, monto: Number(m.monto) || 0, desc: String(m.desc || ''),
           ref: String(m.ref || '').replace(/^'/, ''), cuenta: String(m.cuenta || '') };
}

function cotejoClave_(m) {
  return [m.cuenta, m.ref || (m.f ? m.f.toDateString() + ' ' + m.desc : ''), Math.round(m.monto * 100)].join('|');
}

function hojaMovsMercantil_() {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var sh = ss.getSheetByName(HOJA_MOVS_MERCANTIL);
  if (!sh) {
    sh = ss.insertSheet(HOJA_MOVS_MERCANTIL);
    sh.getRange(1, 1, 1, ENC_MOVS_MERCANTIL.length).setValues([ENC_MOVS_MERCANTIL]).setFontWeight('bold');
    sh.setFrozenRows(1);
    sh.getRange('A:A').setNumberFormat('dd/MM/yyyy HH:mm');
    sh.getRange('C:C').setNumberFormat('#,##0.00');
    sh.getRange('E:E').setNumberFormat('@');
    sh.getRange('H:H').setNumberFormat('dd/MM HH:mm');
  }
  return sh;
}

/** Agrega los que no estaban. Devuelve cuántos eran nuevos. */
function cotejoGuardar_(movs) {
  var sh = hojaMovsMercantil_();
  var ya = {};
  cotejoLeerHoja_().forEach(function (m) { ya[cotejoClave_(m)] = 1; });
  var ahora = new Date();
  var filas = movs.filter(function (m) {
    var k = cotejoClave_(m);
    if (ya[k]) return false;
    ya[k] = 1;
    return true;
  }).map(function (m) {
    return [m.f, m.cuenta, m.monto, m.desc, m.ref ? "'" + m.ref : '', '', '', ahora];
  });
  if (filas.length) sh.getRange(sh.getLastRow() + 1, 1, filas.length, ENC_MOVS_MERCANTIL.length).setValues(filas);
  return filas.length;
}

function cotejoLeerHoja_() {
  var sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(HOJA_MOVS_MERCANTIL);
  if (!sh || sh.getLastRow() < 2) return [];
  return sh.getRange(2, 1, sh.getLastRow() - 1, ENC_MOVS_MERCANTIL.length).getValues().map(function (r, i) {
    var f = r[0] instanceof Date ? r[0] : dashFecha_(r[0]);
    return { f: f, conHora: !!(f && (f.getHours() !== 12 || f.getMinutes() !== 0)), cuenta: String(r[1] || ''),
             monto: dashNum_(r[2]), desc: String(r[3] || ''), ref: String(r[4] || '').replace(/^'/, ''), fila: i + 2 };
  }).filter(function (m) { return m.f && m.monto; });
}

/** Últimos dígitos iguales (la app puede mostrar la referencia entera o recortada). */
function cotejoMismaRef_(a, b) {
  a = String(a || '').replace(/\D/g, '');
  b = String(b || '').replace(/\D/g, '');
  if (a.length < 4 || b.length < 4) return false;
  var n = Math.min(a.length, b.length, 8);
  return a.slice(-n) === b.slice(-n);
}

/** ¿f cae en la ventana [base - antes, base + despues]? Si el movimiento no tiene hora, se mira el día entero. */
function cotejoEnVentana_(mov, base, antes, despues) {
  var d = mov.f - base;
  if (!mov.conHora) return d >= -antes - 12 * 36e5 && d <= despues + 12 * 36e5;
  return d >= -antes && d <= despues;
}

/**
 * El cruce. movs = los de la hoja; pagados = [{mov, ref}] del teléfono; saldos = {cuenta: Bs}.
 * Escribe "Qué es" y "Detalle" en la hoja y devuelve el resumen.
 */
function cotejarMercantil_(movs, pagados, saldos, fuentes) {
  fuentes = fuentes || {};
  var ords = (fuentes.ordenes || dashLeerOrdenes_()).filter(function (o) {
    return o.estado === 'Completada' && o.mon === 'VES' && o.monto > 0;
  });
  var tasas = fuentes.tasas || dashLeerTasasNeta_() || [];
  var desdeMs = movs.reduce(function (min, m) { return Math.min(min, m.f.getTime()); }, Infinity);
  var desde = isFinite(desdeMs) ? new Date(desdeMs) : new Date();
  var clientes = (fuentes.clientes || cotejoClientes_(desde)) || [];
  var porId = {};
  clientes.forEach(function (c) { if (c.id) porId[c.id] = c; });
  var usadas = {}, usadosCli = {};
  var zona = fuentes.zona || Session.getScriptTimeZone();
  var hora = function (f) { return Utilities.formatDate(f, zona, 'dd/MM HH:mm'); };

  var lista = movs.slice().sort(function (a, b) { return a.f - b.f; });
  // 1) referencias de los pagos hechos desde el teléfono (lo más seguro, va primero)
  lista.forEach(function (m) {
    if (m.monto >= 0 || !m.ref) return;
    var p = (pagados || []).filter(function (x) { return cotejoMismaRef_(x.ref, m.ref); })[0];
    if (!p) return;
    var id = String(p.mov || '').split('#')[0], c = porId[id];
    if (c) usadosCli[c.id] = 1;
    m.que = 'Remesa';
    m.detalle = (c ? c.nombre + ' · ' + fmtEntero_(c.ars) + ' ARS' : id) + ' (pagada desde el teléfono)';
  });
  // 1b) entre tus cuentas: una salida y una entrada del mismo monto en cuentas distintas, juntas en el tiempo
  lista.forEach(function (m) {
    if (m.que || m.monto >= 0) return;
    var cand = lista.filter(function (x) {
      if (x.que || x.monto <= 0 || x.cuenta === m.cuenta || Math.abs(x.monto + m.monto) > 0.009) return false;
      if (m.ref && x.ref && cotejoMismaRef_(m.ref, x.ref)) return true;
      if (m.conHora && x.conHora) return Math.abs(x.f - m.f) <= COTEJO_PROPIAS_MS;
      return x.f.toDateString() === m.f.toDateString();
    }).sort(function (a, b) { return Math.abs(a.f - m.f) - Math.abs(b.f - m.f); });
    if (!cand.length) return;
    var x = cand[0];
    m.que = x.que = 'Entre tus cuentas';
    m.detalle = 'pasó a ' + x.cuenta;
    x.detalle = 'vino de ' + m.cuenta;
  });
  // 2) P2P en VES: monto exacto, la orden más cercana en el tiempo
  lista.forEach(function (m) {
    if (m.que) return;
    var tipo = m.monto > 0 ? 'Venta' : 'Compra', bs = Math.abs(m.monto);
    var cand = ords.filter(function (o, i) {
      o._i = i;
      return !usadas[i] && o.tipo === tipo && Math.abs(o.monto - bs) <= COTEJO_TOLERANCIA_BS &&
             cotejoEnVentana_(m, o.f, COTEJO_P2P_ANTES_MS, COTEJO_P2P_DESPUES_MS);
    }).sort(function (a, b) { return Math.abs(m.f - a.f) - Math.abs(m.f - b.f); });
    if (!cand.length) return;
    var o = cand[0];
    usadas[o._i] = 1;
    m.que = tipo + ' P2P';
    m.detalle = o.ex + ' ' + hora(o.f) + ' · ' + dashR_(o.cant) + ' ' + o.cripto + (o.contra ? ' · ' + o.contra : '');
  });
  // 3) remesas sin referencia: pesos del CONTADO × tasa neta de ese momento
  lista.forEach(function (m) {
    if (m.que || m.monto >= 0) return;
    var bs = -m.monto;
    var cand = clientes.filter(function (c) {
      if (usadosCli[c.id || c.fila]) return false;
      var esperado = c.ars * dashNetaEn_(tasas, c.f);
      return esperado > 0 && Math.abs(bs - esperado) / esperado <= COTEJO_TOLERANCIA_REMESA &&
             cotejoEnVentana_(m, c.f, COTEJO_REM_ANTES_MS, COTEJO_REM_DESPUES_MS);
    }).sort(function (a, b) { return Math.abs(m.f - a.f) - Math.abs(m.f - b.f); });
    if (!cand.length) return;
    var c = cand[0];
    usadosCli[c.id || c.fila] = 1;
    m.que = 'Remesa (probable)';
    m.detalle = c.nombre + ' · ' + fmtEntero_(c.ars) + ' ARS del ' + hora(c.f) + ' (por monto: sin referencia)';
  });
  // 4) por el texto del banco
  lista.forEach(function (m) {
    if (m.que) return;
    if (COTEJO_PROPIAS.test(m.desc)) { m.que = 'Entre tus cuentas'; m.detalle = 'por el texto (no vi la otra punta)'; }
    else if (m.monto < 0 && COTEJO_COMISION.test(m.desc)) m.que = 'Comisión';
    else m.que = 'Sin explicar';
    m.detalle = m.detalle || '';
  });

  if (!fuentes.sinEscribir) cotejoEscribir_(lista);

  var suma = function (f) { return lista.filter(f).reduce(function (s, m) { return s + m.monto; }, 0); };
  var de = function (que) { return function (m) { return m.que === que; }; };
  var sinExp = lista.filter(de('Sin explicar'));
  var r = {
    hora: hora(new Date()),
    desde: lista.length ? Utilities.formatDate(lista[0].f, zona, 'dd/MM') : '',
    hasta: lista.length ? Utilities.formatDate(lista[lista.length - 1].f, zona, 'dd/MM') : '',
    movimientos: lista.length,
    entro: Math.round(suma(function (m) { return m.monto > 0 && m.que !== 'Entre tus cuentas'; })),
    salio: Math.round(-suma(function (m) { return m.monto < 0 && m.que !== 'Entre tus cuentas'; })),
    entradas: { ventasP2P: Math.round(suma(de('Venta P2P'))),
                otras: Math.round(suma(function (m) { return m.monto > 0 && m.que === 'Sin explicar'; })) },
    salidas: { remesas: Math.round(-suma(de('Remesa'))), remesasProbables: Math.round(-suma(de('Remesa (probable)'))),
               comprasP2P: Math.round(-suma(de('Compra P2P'))), comisiones: Math.round(-suma(de('Comisión'))),
               propias: Math.round(-suma(function (m) { return m.monto < 0 && m.que === 'Entre tus cuentas'; })),   // aparte: no suma en "salió"
               sinExplicar: Math.round(-suma(function (m) { return m.monto < 0 && m.que === 'Sin explicar'; })) },
    nRemesas: lista.filter(function (m) { return /^Remesa/.test(m.que); }).length,
    sinExplicar: sinExp.slice(-15).reverse().map(function (m) {
      return { f: hora(m.f), monto: dashR_(m.monto, 2), desc: m.desc.slice(0, 60), cuenta: m.cuenta };
    }),
    nSinExplicar: sinExp.length,
    saldos: saldos || {},
    cuentas: cotejoPorCuenta_(lista)
  };
  r.neto = Math.round(r.entro - r.salio);
  return r;
}

/** Por cuenta: {'*1238': {entro, salio, propiasEntro, propiasSalio, n}} (entró/salió sin contar lo de entre tus cuentas). */
function cotejoPorCuenta_(lista) {
  var r = {};
  lista.forEach(function (m) {
    var c = r[m.cuenta] = r[m.cuenta] || { entro: 0, salio: 0, propiasEntro: 0, propiasSalio: 0, n: 0 };
    var propia = m.que === 'Entre tus cuentas';
    c.n++;
    if (m.monto > 0) c[propia ? 'propiasEntro' : 'entro'] += m.monto;
    else c[propia ? 'propiasSalio' : 'salio'] -= m.monto;
  });
  Object.keys(r).forEach(function (k) { ['entro', 'salio', 'propiasEntro', 'propiasSalio'].forEach(function (x) { r[k][x] = Math.round(r[k][x]); }); });
  return r;
}

function cotejoEscribir_(lista) {
  var sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(HOJA_MOVS_MERCANTIL);
  if (!sh) return;
  lista.forEach(function (m) {
    if (m.fila) sh.getRange(m.fila, 6, 1, 2).setValues([[m.que, m.detalle || '']]);
  });
}

/** CONTADO en ARS desde 2 días antes del primer movimiento: [{id, f, ars, nombre, fila}]. */
function cotejoClientes_(desde) {
  var lista = dashLeerClientesRemesa_(desde, new Date(), 'ARS');
  if (!lista) return null;
  try {
    var v = hojaMovimientos_().getDataRange().getValues();
    lista.forEach(function (c) { c.id = String(v[c.fila - 1][C.ID - 1] || ''); });
  } catch (e) {
    logError_('cotejoClientes_', e.message || e);
  }
  return lista;
}
