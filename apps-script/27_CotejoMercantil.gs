/**
 * 27_CotejoMercantil.gs — ¿Cuadra lo que entró en Mercantil con lo que salió para remesas? (21/12, pedido de john)
 *
 * El teléfono (mercantil_movimientos.py) lee los movimientos de las cuentas de Mercantil y los manda por doPost:
 *   {movsMercantil: [{f: 'dd/MM/yyyy', monto: ±Bs, desc, cuenta: '*1234'}], desde: 'dd/MM/yyyy', saldos: {'*1234': Bs},
 *    pagados: [{mov, ref, f: 'dd/MM/yyyy HH:mm', monto}], token}
 * pagados = ~/.mercantil_pagados (los pagos hechos desde el teléfono). La lista de la app no trae hora ni referencia; de las
 * entradas el teléfono abre el detalle y suma {ref, horaReal, ordenante, cedula, banco, cuentaOrigen, detalleBanco} (columnas
 * "Hora real" en adelante, las usa 28_PagadoresBybit.gs). El banco fecha el lunes lo del fin de semana también ahí: si la
 * venta P2P muestra que fue antes, se corrige el día.
 * completos: [{cuenta, de, a}] = días buscados enteros con la lupa; faltan: [{cuenta, f}] = días que no se pudieron ver.
 *
 * Los anota en la hoja "Movs Mercantil" sin duplicar y explica cada uno, en este orden:
 *   texto de comisión → Comisión · "Devolucion…" → Devolución
 *   mismo monto y día que un pago hecho desde el teléfono → Remesa (con el cliente y los pesos)
 *   sale de una cuenta y entra lo mismo en la OTRA el mismo día → Entre tus cuentas: no suma en "entró" ni "salió"
 *     (solo se puede transferir a otros bancos desde una, y se recarga desde la otra). "Transferencia de fondos via
 *     internet" es siempre entre tus cuentas, aunque no se vea la otra punta: a otra persona es "Pago a terceros".
 *   mismo monto (±1 Bs) que una venta (entrada) o compra (salida) P2P en VES de esos días → Venta P2P / Compra P2P
 *   entrada = Bs de un CONTADO en VES (±1 Bs) → Cliente VES > ARS: te mandó Bs a tu cuenta y le diste pesos
 *   salida ≈ pesos de un CONTADO × tasa neta (±3%) → Remesa (probable)
 *   el resto → Sin explicar (lo que hay que mirar a mano)
 * El banco anota lo del fin de semana el día hábil siguiente: por eso se acepta hasta COTEJO_DIAS_BANCO después.
 * "Hoy" y el histórico por día (cotejoPorDia_, últimos COTEJO_DIAS días): con cuánto arrancaste, qué entró, qué salió y
 * cuánto quedó, por el día real de cada orden o pago (el lunes el banco fecha ese día todo lo del fin de semana).
 * El resumen queda en Estado_Bot (COTEJO_MERCANTIL), lo muestra la Brújula y vuelve al teléfono para el aviso de ntfy.
 */
var HOJA_MOVS_MERCANTIL = 'Movs Mercantil';
var ENC_MOVS_MERCANTIL = ['Fecha', 'Cuenta', 'Monto Bs', 'Descripción', 'Referencia', 'Qué es', 'Detalle', 'Leído',
                           'Hora real', 'Ordenante', 'Cédula', 'Banco origen', 'Cuenta origen', 'Texto detalle'];
var COTEJO_COL_REF = 5, COTEJO_COL_HORA = 9;
var COTEJO_TOLERANCIA_BS = 1;          // P2P: el depósito es exacto al monto de la orden
var COTEJO_TOLERANCIA_REMESA = 0.03;   // remesa sin referencia: pesos × tasa neta, redondeado
var COTEJO_P2P_ANTES_MS = 3 * 36e5, COTEJO_P2P_DESPUES_MS = 24 * 36e5;
var COTEJO_DIAS = 30;                  // el histórico de la Brújula
var COTEJO_DIAS_BANCO = 4;
var COTEJO_MAX_LISTA = 200;            // movimientos con detalle que guarda para la Brújula
var COTEJO_PROPIAS_MS = 30 * 6e4;
var COTEJO_REM_ANTES_MS = 2 * 36e5, COTEJO_REM_DESPUES_MS = 48 * 36e5;
var COTEJO_COMISION = /comisi|impuesto|\bigtf\b|\bitf\b|mantenimiento|canal sms|\biva\b/i;
var COTEJO_PROPIA = /^transferencia de fondos/i, COTEJO_DEVOLUCION = /^devoluci[oó]n/i;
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
    var completos = (data.completos || []).map(function (c) { return { cuenta: c.cuenta, de: dashFecha_(c.de).getTime(), a: dashFecha_(c.a).getTime() }; });
    var g = cotejoGuardar_(movs, completos);
    (data.faltan || []).forEach(function (x) { var d = dashFecha_(x.f).getTime(); g.tramos.push({ cuenta: x.cuenta, de: d, a: d }); });
    var hoy = new Date(), desde = new Date(hoy.getFullYear(), hoy.getMonth(), hoy.getDate() - COTEJO_DIAS);
    var periodo = cotejoLeerHoja_().filter(function (m) { return m.f >= desde; });
    // Los huecos (días que la app ya no mostraba) se recuerdan: esos días no tienen un total confiable.
    var antes = cotejoMercantilGuardado_() || {};
    var tramos = (antes.tramos || []).filter(function (t) { return new Date(t.a) >= desde && !cotejoCubierto_(t, completos); }).concat(g.tramos);
    // Desde qué día del banco se vio entera cada cuenta con la lupa: sin esto, el día más viejo anotado queda como incompleto.
    var enteras = antes.enteras || {};
    completos.forEach(function (c) { enteras[c.cuenta] = Math.min(c.de, enteras[c.cuenta] || Infinity); });
    var r = cotejarMercantil_(periodo, data.pagados || [], data.saldos || {}, { tramos: tramos, enteras: enteras });
    r.enteras = enteras;
    r.nuevos = g.nuevos;
    r.huecos = data.faltan && data.faltan.length ? [] : g.tramos.map(function (t) { return t.cuenta; });   // el teléfono ya dice qué días faltan
    r.tramos = tramos;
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

/** ¿Los días del hueco ya se buscaron enteros con la lupa? */
function cotejoCubierto_(t, completos) {
  var cero = function (ms) { var f = new Date(Number(ms)); return new Date(f.getFullYear(), f.getMonth(), f.getDate()).getTime(); };
  return completos.some(function (c) { return c.cuenta === t.cuenta && c.de <= cero(t.de) && c.a >= cero(t.a); });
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
           ref: String(m.ref || '').replace(/^'/, ''), cuenta: String(m.cuenta || ''), horaReal: dashFecha_(m.horaReal),
           ordenante: String(m.ordenante || ''), cedula: String(m.cedula || ''), banco: String(m.banco || ''),
           cuentaOrigen: String(m.cuentaOrigen || ''), detalleBanco: String(m.detalleBanco || '') };
}

/** Las columnas del detalle, desde "Hora real". */
function cotejoColsDetalle_(m) {
  var texto = function (t) { return t ? "'" + t : ''; };
  return [m.horaReal || '', texto(m.ordenante), texto(m.cedula), texto(m.banco), texto(m.cuentaOrigen), texto(m.detalleBanco)];
}

/** Sin la referencia: una fila anotada antes de leer su detalle no la tiene. */
function cotejoClave_(m) {
  return [m.cuenta, (m.f ? Utilities.formatDate(m.f, Session.getScriptTimeZone(), 'yyyyMMdd') + ' ' + m.desc : ''), Math.round(m.monto * 100)].join('|');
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
    sh.getRange('I:I').setNumberFormat('dd/MM/yyyy HH:mm');
  } else if (String(sh.getRange(1, COTEJO_COL_HORA).getValue()) !== ENC_MOVS_MERCANTIL[COTEJO_COL_HORA - 1]) {   // la hoja de antes del detalle
    sh.getRange(1, 1, 1, ENC_MOVS_MERCANTIL.length).setValues([ENC_MOVS_MERCANTIL]).setFontWeight('bold');
    sh.getRange('I:I').setNumberFormat('dd/MM/yyyy HH:mm');
  }
  return sh;
}

/** De lo más nuevo a lo más viejo, como la app: por día del banco (los días viejos se pueden buscar después) y, en el mismo
 *  día, cada lectura se agrega abajo y adentro viene en el orden de la app. */
function cotejoOrden_(a, b) {
  var dia = function (m) { return new Date(m.f.getFullYear(), m.f.getMonth(), m.f.getDate()).getTime(); };
  return dia(b) - dia(a) || (b.leido || 0) - (a.leido || 0) || (a.fila || 0) - (b.fila || 0);
}

/**
 * Los que faltan anotar: {nuevos, tramos}. Puede haber iguales el mismo día (dos comisiones del mismo monto) y la app
 * muestra solo los últimos ~30 de cada cuenta: se busca dónde la lista nueva engancha con lo ya anotado y lo de arriba es
 * lo nuevo. Si no engancha (el banco reordenó), se comparan cantidades. Si ninguno estaba, puede faltar algo en el
 * medio: va en tramos, {cuenta, de, a} = desde lo último anotado hasta lo más viejo de ahora. Con la lupa (completos) no
 * falta nada en los días buscados; si se buscaron días viejos sueltos, el hueco es hasta lo primero que ya estaba.
 */
function cotejoNuevos_(movs, enHoja, completos) {
  completos = completos || [];
  var nuevos = [], tramos = [], cuentas = {};
  movs.forEach(function (m) { (cuentas[m.cuenta] = cuentas[m.cuenta] || []).push(m); });
  Object.keys(cuentas).forEach(function (cta) {
    var lista = cuentas[cta], ya = enHoja.filter(function (m) { return m.cuenta === cta; }).sort(cotejoOrden_);
    if (!ya.length) { nuevos = nuevos.concat(lista); return; }
    var k1 = lista.map(cotejoClave_), k2 = ya.map(cotejoClave_);
    for (var p = 0; p < k1.length; p++) {
      if (k1.slice(p).every(function (k, i) { return i >= k2.length || k === k2[i]; })) break;
    }
    if (p < k1.length) { nuevos = nuevos.concat(lista.slice(0, p), lista.slice(p + k2.length)); return; }
    var hay = {};
    k2.forEach(function (k) { hay[k] = (hay[k] || 0) + 1; });
    var faltan = lista.filter(function (m, i) { if (hay[k1[i]] > 0) { hay[k1[i]]--; return false; } return true; });
    if (faltan.length === lista.length && !completos.some(function (c) { return c.cuenta === cta; })) tramos.push({ cuenta: cta, de: ya[0].f.getTime(), a: lista[lista.length - 1].f.getTime() });
    nuevos = nuevos.concat(faltan);
  });
  completos.forEach(function (c) {
    var fechas = enHoja.filter(function (m) { return m.cuenta === c.cuenta; }).map(function (m) { return m.f.getTime(); });
    var primera = fechas.length ? Math.min.apply(null, fechas) : 0;
    if (primera > c.a + 2 * 864e5) tramos.push({ cuenta: c.cuenta, de: c.a, a: primera });
  });
  return { nuevos: nuevos, tramos: tramos };
}

/**
 * El detalle leído va a las filas nuevas y a las ya anotadas que no lo tenían. Entre iguales (mismo día, texto y monto) da lo
 * mismo cuál es cuál, pero cada referencia va una sola vez. Devuelve [{fila, m}] = las ya anotadas para completar.
 */
function cotejoRepartirDetalle_(movs, nuevos, enHoja) {
  var completar = [], grupos = {};
  movs.forEach(function (m) { if (m.ref) (grupos[cotejoClave_(m)] = grupos[cotejoClave_(m)] || []).push(m); });
  var pasar = function (de, a) {
    ['ref', 'horaReal', 'ordenante', 'cedula', 'banco', 'cuentaOrigen', 'detalleBanco'].forEach(function (k) { a[k] = de ? de[k] : ''; });
  };
  Object.keys(grupos).forEach(function (k) {
    var es = function (m) { return cotejoClave_(m) === k; };
    var viejas = enHoja.filter(es).sort(cotejoOrden_), refs = viejas.map(function (m) { return m.ref; });
    var libres = grupos[k].filter(function (m) { return refs.indexOf(m.ref) < 0; }).map(function (m) { var c = {}; pasar(m, c); return c; });
    nuevos.filter(es).forEach(function (m) { pasar(libres.shift(), m); });
    viejas.forEach(function (m) {
      if (m.ref || !libres.length) return;
      completar.push({ fila: m.fila, m: libres.shift() });
    });
  });
  return completar;
}

function cotejoGuardar_(movs, completos) {
  var sh = hojaMovsMercantil_(), ahora = new Date(), enHoja = cotejoLeerHoja_(), r = cotejoNuevos_(movs, enHoja, completos);
  cotejoRepartirDetalle_(movs, r.nuevos, enHoja).forEach(function (x) {
    sh.getRange(x.fila, COTEJO_COL_REF).setValue("'" + x.m.ref);
    sh.getRange(x.fila, COTEJO_COL_HORA, 1, 6).setValues([cotejoColsDetalle_(x.m)]);
  });
  var filas = r.nuevos.map(function (m) {
    return [m.f, m.cuenta, m.monto, m.desc, m.ref ? "'" + m.ref : '', '', '', ahora].concat(cotejoColsDetalle_(m));
  });
  if (filas.length) sh.getRange(sh.getLastRow() + 1, 1, filas.length, ENC_MOVS_MERCANTIL.length).setValues(filas);
  return { nuevos: filas.length, tramos: r.tramos };
}

function cotejoLeerHoja_() {
  var sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(HOJA_MOVS_MERCANTIL);
  if (!sh || sh.getLastRow() < 2) return [];
  return sh.getRange(2, 1, sh.getLastRow() - 1, ENC_MOVS_MERCANTIL.length).getValues().map(function (r, i) {
    var f = r[0] instanceof Date ? r[0] : dashFecha_(r[0]);
    return { f: f, conHora: !!(f && (f.getHours() !== 12 || f.getMinutes() !== 0)), cuenta: String(r[1] || ''),
             monto: dashNum_(r[2]), desc: String(r[3] || ''), ref: String(r[4] || '').replace(/^'/, ''), fila: i + 2,
             leido: r[7] instanceof Date ? r[7].getTime() : 0, horaReal: dashFecha_(r[COTEJO_COL_HORA - 1]) };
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

/** Cuánto hay entre el movimiento y la orden. Con la hora del detalle sirve para elegir entre órdenes del mismo monto; el día puede
 *  ser hasta COTEJO_DIAS_BANCO anterior al que dice el banco (fin de semana). {ms, dias = cuántos días antes fue}. */
function cotejoDistancia_(m, f) {
  if (!m.horaReal) return { ms: Math.abs(m.f - f), dias: 0 };
  var mejor = null;
  for (var d = 0; d <= COTEJO_DIAS_BANCO; d++) {
    var ms = Math.abs(m.horaReal.getTime() - d * 864e5 - f);
    if (!mejor || ms < mejor.ms) mejor = { ms: ms, dias: d };
  }
  return mejor.ms <= COTEJO_P2P_ANTES_MS ? mejor : { ms: mejor.ms, dias: 0 };
}

/**
 * El cruce. movs = los de la hoja; pagados = [{mov, ref}] del teléfono; saldos = {cuenta: Bs}.
 * Escribe "Qué es" y "Detalle" en la hoja y devuelve el resumen.
 */
function cotejarMercantil_(movs, pagados, saldos, fuentes) {
  fuentes = fuentes || {};
  var ords = (fuentes.ordenes || dashLeerOrdenes_()).filter(function (o) {
    return (o.estado === 'Completada' || (o.estado === 'En curso' && o.tipo === 'Venta')) && o.mon === 'VES' && o.monto > 0;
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
    else if (m.monto > 0 && COTEJO_DEVOLUCION.test(m.desc)) { m.que = 'Devolución'; m.detalle = 'un pago que el banco te devolvió'; }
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
    m.real = f;
    m.quien = c ? cotejoNombre_(c.nombre) : id;
    m.extra = c ? fmtEntero_(c.ars) + ' ARS' : '';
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
    m.par = x;
    x.par = m;
  });
  lista.forEach(function (m) {
    if (!m.que && COTEJO_PROPIA.test(m.desc)) { m.que = 'Entre tus cuentas'; m.detalle = 'la otra punta no está en lo leído'; }
  });
  // 4) P2P en VES: monto exacto, la orden más cercana en el tiempo
  lista.forEach(function (m) {
    if (m.que) return;
    var tipo = m.monto > 0 ? 'Venta' : 'Compra', bs = Math.abs(m.monto);
    var cand = ords.filter(function (o, i) {
      o._i = i;
      return !usadas[i] && o.tipo === tipo && Math.abs(o.monto - bs) <= COTEJO_TOLERANCIA_BS &&
             cotejoEnVentana_(m, o.f, COTEJO_P2P_ANTES_MS, COTEJO_P2P_DESPUES_MS);
    }).sort(function (a, b) { return cotejoDistancia_(m, a.f).ms - cotejoDistancia_(m, b.f).ms; });
    if (!cand.length) return;
    var o = cand[0], dist = cotejoDistancia_(m, o.f);
    if (dist.dias) m.horaNueva = new Date(m.horaReal.getFullYear(), m.horaReal.getMonth(), m.horaReal.getDate() - dist.dias,
                                          m.horaReal.getHours(), m.horaReal.getMinutes());
    usadas[o._i] = 1;
    m.que = tipo + ' P2P';
    m.real = o.f;
    m.quien = (o.contra ? o.contra + ' en ' : '') + o.ex;
    m.extra = String(dashR_(o.cant)).replace('.', ',') + ' ' + o.cripto;
    m.detalle = o.ex + ' ' + hora(o.f) + ' · ' + dashR_(o.cant) + ' ' + o.cripto + (o.contra ? ' · ' + o.contra : '');
  });
  // 5) clientes VES > ARS: te mandaron Bs. El comprobante trae el monto exacto y suele llegar después que la plata.
  var cruzadas = fuentes.cruzadas || dashLeerClientesRemesa_(desde, new Date(), 'VES') || [], usadasVes = {};
  lista.forEach(function (m) {
    if (m.que || m.monto <= 0) return;
    var c = cruzadas.filter(function (c) {
      return !usadasVes[c.fila] && Math.abs(c.ars - m.monto) <= COTEJO_TOLERANCIA_BS && [0, 1].some(function (d) {
        return cotejoEnVentana_(m, new Date(c.f.getTime() - d * 864e5), COTEJO_P2P_DESPUES_MS, COTEJO_P2P_DESPUES_MS);
      });
    }).sort(function (a, b) { return Math.abs(m.f - a.f) - Math.abs(m.f - b.f); })[0];
    if (!c) return;
    usadasVes[c.fila] = 1;
    m.que = 'Cliente VES > ARS';
    m.real = c.f;
    m.quien = cotejoNombre_(c.nombre);
    m.extra = 'te mandó Bs para recibir pesos';
    m.detalle = c.nombre + ' · ' + m.extra;
  });
  // 6) remesas pagadas a mano: pesos del CONTADO × tasa neta. Se asignan primero las que más se parecen.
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
    m.real = c.f;
    m.quien = cotejoNombre_(c.nombre);
    m.extra = fmtEntero_(c.ars) + ' ARS, por monto parecido';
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
                otras: Math.round(suma(function (m) { return m.monto > 0 && m.que === 'Sin explicar'; })),
                clientes: Math.round(suma(de('Cliente VES > ARS'))),
                devoluciones: Math.round(suma(de('Devolución'))) },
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
  var pd = cotejoPorDia_(lista, r.saldos, fuentes.tramos || [], fuentes.ahora || new Date(), hora, fuentes.enteras || {});
  r.hoy = pd && pd.hoy;
  r.dias = pd ? pd.dias : [];
  return r;
}

function cotejoNombre_(t) { return String(t || '').replace(/^Bexo\s+/i, ''); }

/**
 * El día real de cada movimiento (m.dia, ms de las 0:00). El de la orden o el pago si se conoce, nunca después de la
 * fecha del banco. Una comisión va con el pago que tiene debajo. El resto, por lo que lo rodea en la lista (está en orden)
 * o por su otra punta si es entre tus cuentas.
 */
function cotejoDias_(lista) {
  var cero = function (f) { return new Date(f.getFullYear(), f.getMonth(), f.getDate()).getTime(); };
  var porCta = {};
  lista.forEach(function (m) {
    m.banco = cero(m.f);
    m.dia = m.real ? Math.min(cero(m.real), m.banco) : undefined;
    (porCta[m.cuenta] = porCta[m.cuenta] || []).push(m);
  });
  var ctas = Object.keys(porCta);
  ctas.forEach(function (k) { porCta[k].sort(cotejoOrden_); });
  var vecino = function (l, i, paso) {
    for (var j = i + paso; j >= 0 && j < l.length; j += paso) if (l[j].dia !== undefined) return l[j].dia;
  };
  for (var vuelta = 0; vuelta < 5; vuelta++) {
    ctas.forEach(function (k) {
      var l = porCta[k];
      l.forEach(function (m, i) {
        if (m.dia !== undefined) return;
        var arriba = vecino(l, i, -1), abajo = vecino(l, i, 1);
        if (m.que === 'Comisión' && l[i + 1]) { m.dia = l[i + 1].dia; m.pago = l[i + 1]; return; }
        if (abajo !== undefined && abajo === m.banco) m.dia = m.banco;                       // no puede ser antes
        else if (abajo !== undefined && arriba === abajo) m.dia = abajo;
        else if (m.par && m.par.dia !== undefined) m.dia = m.par.dia;
        else if (vuelta >= 3) m.dia = arriba !== undefined ? Math.min(m.banco, arriba) : m.banco;   // lo mejor que se puede
      });
    });
  }
  lista.forEach(function (m) { if (m.dia === undefined) m.dia = m.banco; });
  return porCta;
}

/**
 * {hoy, dias}, o null si no hay saldos. dias: del más nuevo al más viejo, {dia, inicio, fin, entro, ventas, nVentas, remesas,
 * nRemesas, compras, clientes, devoluciones, comisiones, propias, sinExplicar, completo, lista}. lista = sus movimientos, del más
 * nuevo al más viejo: {hora, que, quien, extra, monto, com (comisión de ese pago), quedo (saldo después)}. fin = saldo de ahora menos lo que se movió después.
 * completo = false si de alguna cuenta no se vio el día entero (la app muestra los últimos ~30 y no se buscó con la lupa): ahí inicio y fin van en null.
 */
function cotejoPorDia_(lista, saldos, tramos, ahora, hora, enteras) {
  var ctas = Object.keys(saldos || {});
  if (!ctas.length) return null;
  var porCta = cotejoDias_(lista), hoy0 = new Date(ahora.getFullYear(), ahora.getMonth(), ahora.getDate()).getTime();
  // Desde qué día se vio entero: el siguiente al movimiento más viejo de cada cuenta, o al último hueco.
  var entero = 0;
  ctas.forEach(function (k) {
    var l = porCta[k] || [];
    if (!l.length) return;
    var vieja = l[l.length - 1];
    var e = new Date(enteras[k]);   // buscado entero desde un lunes: ese día el banco anota también el sábado y el domingo
    var desdeE = e.getDay() === 1 ? new Date(e.getFullYear(), e.getMonth(), e.getDate() - 2).getTime() : enteras[k];
    entero = Math.max(entero, enteras[k] <= vieja.banco ? desdeE : vieja.dia + 1);
  });
  (tramos || []).forEach(function (t) { entero = Math.max(entero, Number(t.a) + 1); });
  var porDia = {};
  porDia[hoy0] = [];
  lista.forEach(function (m) { (porDia[m.dia] = porDia[m.dia] || []).push(m); });
  var bs = ctas.reduce(function (s, k) { return s + Number(saldos[k]); }, 0);
  var resumen = function (dia) {
    var l = porDia[dia], fin = bs;
    var suma = function (f) { return Math.round(Math.abs(l.filter(f).reduce(function (s, m) { return s + m.monto; }, 0))); };
    var es = function (que) { return function (m) { return m.que === que; }; };
    var remesa = function (m) { return /^Remesa/.test(m.que); }, afuera = function (m) { return m.que !== 'Entre tus cuentas'; };
    bs -= l.reduce(function (s, m) { return s + (ctas.indexOf(m.cuenta) >= 0 ? m.monto : 0); }, 0);
    var completo = dia >= entero;
    var r = {
      dia: hora(new Date(dia + 12 * 36e5)).slice(0, 5), completo: completo,
      inicio: completo ? Math.round(bs) : null, fin: completo || dia === hoy0 ? Math.round(fin) : null,
      entro: suma(function (m) { return m.monto > 0 && afuera(m); }),
      ventas: suma(es('Venta P2P')), nVentas: l.filter(es('Venta P2P')).length,
      salio: suma(function (m) { return m.monto < 0 && afuera(m); }),
      remesas: suma(remesa), nRemesas: l.filter(remesa).length, compras: suma(es('Compra P2P')),
      clientes: suma(es('Cliente VES > ARS')), devoluciones: suma(es('Devolución')), comisiones: suma(es('Comisión')),
      propias: suma(function (m) { return m.monto < 0 && !afuera(m); }),
      sinExplicar: l.filter(es('Sin explicar')).length
    };
    r.lista = cotejoListaDia_(l, r, hora);
    return r;
  };
  var dias = Object.keys(porDia).map(Number).sort(function (a, b) { return b - a; }).map(resumen);
  // Todo va en una celda de Estado_Bot (hasta 50.000 letras): con muchos movimientos, los días más viejos van sin lista.
  var quedan = COTEJO_MAX_LISTA;
  dias.forEach(function (d) {
    quedan -= d.lista.length;
    if (quedan < 0) d.lista = [];
  });
  var hoy = dias[0];
  return { hoy: hoy, dias: dias.slice(1) };
}

/** Los movimientos de un día para mostrar. Los pases entre tus cuentas y las comisiones no van sueltos (la comisión, en su pago). */
function cotejoListaDia_(l, dia, hora) {
  var filas = l.filter(function (m) { return m.que !== 'Entre tus cuentas' && !(m.que === 'Comisión' && m.pago && l.indexOf(m.pago) >= 0 && m.pago.que !== 'Entre tus cuentas'); });
  var cuando = function (m) { return m.real || m.horaReal; };
  // En cada cuenta manda el orden del banco (una compra se paga minutos después de la hora de su orden); las dos cuentas se
  // intercalan por hora.
  var porCta = {}, orden = [];
  filas.sort(cotejoOrden_).forEach(function (m) { (porCta[m.cuenta] = porCta[m.cuenta] || []).push(m); });
  while (orden.length < filas.length) {
    var lado = Object.keys(porCta).filter(function (k) { return porCta[k].length; }).sort(function (a, b) {
      return (cuando(porCta[b][0]) || Infinity) - (cuando(porCta[a][0]) || Infinity) || 0;
    })[0];
    orden.push(porCta[lado].shift());
  }
  filas = orden;
  var salida = filas.map(function (m) {
    var com = m.que === 'Comisión' ? 0 : l.reduce(function (s, x) { return s + (x.que === 'Comisión' && x.pago === m ? x.monto : 0); }, 0);
    var x = { monto: dashR_(m.monto, 2), que: m.que, quien: m.quien || m.desc.slice(0, 60), extra: m.extra || (m.que === 'Sin explicar' ? 'cuenta ' + m.cuenta : ''), hora: cuando(m) ? hora(cuando(m)).slice(6) : '' };
    if (com) x.com = dashR_(com, 2);
    return x;
  });
  if (dia.inicio === null) return salida;
  var bs = dia.fin;
  salida.forEach(function (x) { x.quedo = Math.round(bs); bs -= x.monto + (x.com || 0); });
  if (Math.abs(bs - dia.inicio) > 5) salida.forEach(function (x) { delete x.quedo; });   // un pase con la otra punta en otro día: no cierra
  return salida;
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
  lista.forEach(function (m) { if (m.fila && m.horaNueva) sh.getRange(m.fila, COTEJO_COL_HORA).setValue(m.horaNueva); });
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
