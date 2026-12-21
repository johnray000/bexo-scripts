/**
 * 27_CotejoMercantil.gs — ¿Cuadra lo que entró en Mercantil con lo que salió para remesas? (21/12, pedido de john)
 *
 * El teléfono (mercantil_movimientos.py) lee los movimientos de las cuentas de Mercantil y los manda por doPost:
 *   {movsMercantil: [{f: 'dd/MM/yyyy', monto: ±Bs, desc, cuenta: '*1234'}], desde: 'dd/MM/yyyy', saldos: {'*1234': Bs},
 *    pagados: [{mov, ref, f: 'dd/MM/yyyy HH:mm', monto}], token}
 * pagados = ~/.mercantil_pagados (los pagos hechos desde el teléfono). La lista de la app no trae hora ni referencia.
 *
 * Los anota en la hoja "Movs Mercantil" sin duplicar y explica cada uno, en este orden:
 *   texto de comisión → Comisión
 *   mismo monto y día que un pago hecho desde el teléfono → Remesa (con el cliente y los pesos)
 *   sale de una cuenta y entra lo mismo en la OTRA el mismo día → Entre tus cuentas: no suma en "entró" ni "salió"
 *     (solo se puede transferir a otros bancos desde una, y se recarga desde la otra)
 *   mismo monto (±1 Bs) que una venta (entrada) o compra (salida) P2P en VES de esos días → Venta P2P / Compra P2P
 *   salida ≈ pesos de un CONTADO × tasa neta (±3%) → Remesa (probable)
 *   el resto → Sin explicar (lo que hay que mirar a mano)
 * El banco anota lo del fin de semana el día hábil siguiente: por eso se acepta hasta COTEJO_DIAS_BANCO después.
 * El resumen queda en Estado_Bot (COTEJO_MERCANTIL), lo muestra la Brújula y vuelve al teléfono para el aviso de ntfy.
 */
var HOJA_MOVS_MERCANTIL = 'Movs Mercantil';
var ENC_MOVS_MERCANTIL = ['Fecha', 'Cuenta', 'Monto Bs', 'Descripción', 'Referencia', 'Qué es', 'Detalle', 'Leído'];
var COTEJO_TOLERANCIA_BS = 1;          // P2P: el depósito es exacto al monto de la orden
var COTEJO_TOLERANCIA_REMESA = 0.03;   // remesa sin referencia: pesos × tasa neta, redondeado
var COTEJO_P2P_ANTES_MS = 3 * 36e5, COTEJO_P2P_DESPUES_MS = 24 * 36e5;
var COTEJO_DIAS_BANCO = 4;
var COTEJO_PROPIAS_MS = 30 * 6e4;
var COTEJO_REM_ANTES_MS = 2 * 36e5, COTEJO_REM_DESPUES_MS = 48 * 36e5;
var COTEJO_COMISION = /comisi|impuesto|\bigtf\b|\bitf\b|mantenimiento|\biva\b/i;
var COTEJO_OTRO_BANCO = /c[aá]mara|interbancari|m[oó]vil/i;   // nunca es entre tus cuentas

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
    // Solo el período leído ahora: en la hoja se van juntando los de antes.
    var desde = dashFecha_(data.desde);
    var periodo = cotejoLeerHoja_().filter(function (m) { return !desde || m.f >= desde; });
    var r = cotejarMercantil_(periodo, data.pagados || [], data.saldos || {});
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
  return [m.cuenta, m.ref || (m.f ? Utilities.formatDate(m.f, Session.getScriptTimeZone(), 'yyyyMMdd') + ' ' + m.desc : ''), Math.round(m.monto * 100)].join('|');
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

/**
 * Agrega los que no estaban y devuelve cuántos. Puede haber varios iguales el mismo día (dos comisiones del mismo monto):
 * se comparan las cantidades, si la app muestra 3 iguales y en la hoja hay 2, falta 1.
 */
function cotejoNuevos_(movs, enHoja) {
  var ya = {};
  enHoja.forEach(function (m) { var k = cotejoClave_(m); ya[k] = (ya[k] || 0) + 1; });
  return movs.filter(function (m) {
    var k = cotejoClave_(m);
    if (ya[k] > 0) { ya[k]--; return false; }
    return true;
  });
}

function cotejoGuardar_(movs) {
  var sh = hojaMovsMercantil_(), ahora = new Date();
  var filas = cotejoNuevos_(movs, cotejoLeerHoja_()).map(function (m) {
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

/** ¿f cae en la ventana [base - antes, base + despues]? Sin hora: del mismo día a COTEJO_DIAS_BANCO después. */
function cotejoEnVentana_(mov, base, antes, despues) {
  var d = mov.f - base;
  if (!mov.conHora) {   // las 2 h: en Venezuela puede ser todavía el día anterior
    var b = new Date(base.getTime() - 2 * 36e5), m = mov.f;
    var dias = Math.round((new Date(m.getFullYear(), m.getMonth(), m.getDate()) - new Date(b.getFullYear(), b.getMonth(), b.getDate())) / 864e5);
    return dias >= 0 && dias <= COTEJO_DIAS_BANCO;
  }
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

  var dia = function (m) { return Utilities.formatDate(m.f, zona, m.conHora ? 'dd/MM HH:mm' : 'dd/MM'); };

  var lista = movs.slice().sort(function (a, b) { return a.f - b.f; });
  // 1) comisiones (van primero: su monto chico no tiene que confundirse con otra cosa)
  lista.forEach(function (m) {
    if (m.monto < 0 && COTEJO_COMISION.test(m.desc)) m.que = 'Comisión';
  });
  // 2) pagos hechos desde el teléfono: referencia si la hay; si no, el monto en esos días. Los de antes del 21/12 no
  // tienen el monto guardado: se calcula con los pesos del comprobante (en un reparto no se sabe cuánto fue cada parte).
  (pagados || []).forEach(function (p) {
    var id = String(p.mov || '').split('#')[0], c = porId[id], f = dashFecha_(p.f), bs = Number(p.monto) || 0, tol = 0.01;
    if (!bs && c && f && String(p.mov).indexOf('#') < 0) {
      bs = c.ars * dashNetaEn_(tasas, f);
      tol = bs * COTEJO_TOLERANCIA_REMESA;
    }
    var dif = function (m) { return Math.abs(-m.monto - bs); };
    var m = lista.filter(function (m) {
      if (m.que || m.monto >= 0) return false;
      if (m.ref && cotejoMismaRef_(p.ref, m.ref)) return true;
      return !m.ref && f && bs > 0 && dif(m) <= tol && cotejoEnVentana_(m, f, COTEJO_REM_ANTES_MS, COTEJO_REM_DESPUES_MS);
    }).sort(function (a, b) { return dif(a) - dif(b) || a.f - b.f; })[0];
    if (!m) return;
    if (c) usadosCli[c.id] = 1;
    m.que = 'Remesa';
    m.detalle = (c ? c.nombre + ' · ' + fmtEntero_(c.ars) + ' ARS' : id) + ' (pagada desde el teléfono)';
  });
  // 3) entre tus cuentas: una salida y una entrada del mismo monto en cuentas distintas, juntas en el tiempo
  lista.forEach(function (m) {
    if (m.que || m.monto >= 0 || COTEJO_OTRO_BANCO.test(m.desc)) return;
    var cand = lista.filter(function (x) {
      if (x.que || COTEJO_OTRO_BANCO.test(x.desc) || x.monto <= 0 || x.cuenta === m.cuenta || Math.abs(x.monto + m.monto) > 0.009) return false;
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
  // 4) P2P en VES: monto exacto, la orden más cercana en el tiempo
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
  // 5) remesas pagadas a mano: pesos del CONTADO × tasa neta. Se asignan primero las que más se parecen.
  var pares = [];
  lista.forEach(function (m) {
    if (m.que || m.monto >= 0) return;
    clientes.forEach(function (c) {
      var esperado = c.ars * dashNetaEn_(tasas, c.f), dif = Math.abs(-m.monto - esperado) / esperado;
      if (esperado > 0 && dif <= COTEJO_TOLERANCIA_REMESA && cotejoEnVentana_(m, c.f, COTEJO_REM_ANTES_MS, COTEJO_REM_DESPUES_MS))
        pares.push({ m: m, c: c, dif: dif });
    });
  });
  pares.sort(function (a, b) { return a.dif - b.dif; }).forEach(function (x) {
    var m = x.m, c = x.c;
    if (m.que || usadosCli[c.id || c.fila]) return;
    usadosCli[c.id || c.fila] = 1;
    m.que = 'Remesa (probable)';
    m.detalle = c.nombre + ' · ' + fmtEntero_(c.ars) + ' ARS del ' + hora(c.f) + ' (por monto aproximado)';
  });
  lista.forEach(function (m) {
    m.que = m.que || 'Sin explicar';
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
      return { f: dia(m), monto: dashR_(m.monto, 2), desc: m.desc.slice(0, 60), cuenta: m.cuenta };
    }),
    nSinExplicar: sinExp.length,
    saldos: saldos || {},
    cuentas: cotejoPorCuenta_(lista)
  };
  r.neto = Math.round(r.entro - r.salio);
  // Lo que había antes del primer movimiento leído: el saldo de ahora menos todo lo que se movió.
  var ctas = Object.keys(r.saldos);
  if (ctas.length) {
    r.ahora = Math.round(ctas.reduce(function (s, k) { return s + Number(r.saldos[k]); }, 0));
    r.antes = Math.round(ctas.reduce(function (s, k) { return s + Number(r.saldos[k]); }, 0) - suma(function () { return true; }));
  }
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
  if (!sh || sh.getLastRow() < 2) return;
  var rango = sh.getRange(2, 6, sh.getLastRow() - 1, 2), v = rango.getValues();   // de una vez: fila por fila tarda
  lista.forEach(function (m) { if (m.fila) v[m.fila - 2] = [m.que, m.detalle || '']; });
  rango.setValues(v);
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
