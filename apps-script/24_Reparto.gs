// ==========================================
// QUÉ CUENTA VA CON CADA COMPROBANTE (y cuándo se divide)
// ==========================================
// Se lee la CONVERSACIÓN de la operación (hoja Intake: tandas del cliente y tus mensajes, con "[Mensaje sin texto]"
// donde va cada foto), no un mensaje suelto. Casos reales del historial (03/12):
//   - varias operaciones seguidas: foto + cuenta A, foto + cuenta B → cada comprobante con la suya (El Panita, Dayana)
//   - corrección: "Mejor para esta cuenta pana disculpa" (Alex) / vos: "Está cuenta está bloqueada, que mande otra"
//   - división: "16mil para esa cuenta… / Los otros 80 mil para esta" (Gustavo), "60.000 a esta…" (Riki),
//     "A este pago móvil vas a pasar 9 mil… / Lo demás a este último" (El Panita), "A esa puedes pasar 20$ … /
//     Y a esta los 10$" (Silvany), "Son 50 mil … / Son 100 pesos …" con un total de 150 mil (Alida)
//   - dos cuentas sin montos → dudosa: la tarjeta avisa y elegís en la página
//
// Resultado por comprobante, guardado en REPARTO_<id> (se reenvía la tarjeta solo si cambia):
//   { tipo: 'una', cuenta } | { tipo: 'reparto', partes: [{ cuenta, ars }] } | { tipo: 'dudosa', cuentas }
//   | { tipo: 'error', error, cuentas } | { tipo: 'no' } ("✖ No dividir")
// Se recalcula con cada tanda nueva del cliente o tuya (registrarTandaIntake_ / registrarMensajeTuyo_).

var REPARTO_HORAS = 8;          // conversación que se mira hacia atrás
var REPARTO_FOTO_MIN = 15;      // una foto y un comprobante con menos de esto entre sí son el mismo

// ---------- montos ----------

/** "50 mil" → 50000, "50.000" → 50000, "100" → 100, "1,5 mil" → 1500. null si no es un número. */
function numeroMonto_(num, mil) {
  var s = String(num).trim(), v;
  if (/^\d{1,3}([.,]\d{3})+$/.test(s)) v = Number(s.replace(/[.,]/g, ''));
  else v = Number(s.replace(',', '.'));
  if (!(v > 0)) return null;
  return mil ? Math.round(v * 1000) : v;
}

/**
 * El monto que dice una línea: { valor, unidad: 'ars'|'usd'|'bs' } o { resto: true } ("lo demás", "el resto",
 * "los otros") o null. No toma teléfonos, cédulas ni códigos de banco: el número tiene que venir con mil/k/pesos/$/
 * bs/usd al lado, con "para/a" después ("30.000 para María", "20.000 a esta") o después de "son/pasa/manda…".
 */
function montoDeLinea_(linea) {
  var l = sinTildes_(String(linea || '')).toLowerCase();
  var re = /(\$\s*)?(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)\s*(mil\b|k\b|lucas\b)?\s*(pesos|ars|\$|usd|dolares|dolar|verdes|bss?\b|bolivares|bolos)?/g, m;
  while ((m = re.exec(l))) {
    var digitos = m[2].replace(/\D/g, '');
    if (digitos.length >= 7 || /^0[14]\d{2}$/.test(m[2])) continue;            // teléfono, cédula o banco
    var despues = l.slice(m.index + m[0].length);
    var marca = m[1] || m[3] || m[4];
    var porContexto = /^\s*(para|a|al|pa)\b/.test(despues) && digitos.length >= 3;
    var verbo = /\b(son|para|pasar|pasa|pasale|pasame|manda|mandale|mandar|envia|enviale|enviar|los|las)\s*$/.test(l.slice(0, m.index));
    if (!marca && !porContexto && !verbo) continue;
    var v = numeroMonto_(m[2], !!m[3]);
    if (!v) continue;
    var u = m[4] || '';
    var unidad = /usd|dolar|verdes/.test(u) || (u === '$' && !m[1] && v < 1000) ? 'usd'
               : /^bs|bolivares|bolos/.test(u) ? 'bs' : 'ars';
    return { valor: v, unidad: unidad };
  }
  if (/\b(el resto|lo demas|lo que queda|lo que sobra|la diferencia|los otros|las otras|lo otro)\b/.test(l)) return { resto: true };
  return null;
}

function esMitad_(t) { return /\bmitad\b|partes iguales|cada un[oa]\b/.test(sinTildes_(String(t || '')).toLowerCase()); }

/**
 * Corrección del cliente ("Mejor para esta cuenta", "me equivoqué", "en vez de esa") o tuya ("está bloqueada", "que
 * mande otra", "que te pasen los números de cuenta"). Un "disculpa" solo no es corrección ("Disculpa la hora").
 */
function esCorreccion_(t, tuyo) {
  var l = sinTildes_(String(t || '')).toLowerCase();
  if (tuyo) return /bloquead|que mande otra|mandame otra|pasame otra|otra cuenta|numeros? de cuenta|no (me )?(deja|acepta) (enviar|pasar|transferir)|limite/.test(l);
  return /\bmejor\b.*\b(a|para|en|esta|este|esa|ese)\b|\ben vez de\b|equivoqu|\bcorrijo\b|\bno,? (a )?esa\b|\b(otra|esta otra) cuenta\b|\bcambi(a|ala|alo|o) (la|de) cuenta\b/.test(l);
}

// ---------- la conversación ----------

/**
 * Eventos en orden a partir de las filas de Intake ([fecha, tel, nombre, quién, texto, foto]): cada tanda del cliente
 * se abre en fotos ("[Mensaje sin texto]") y textos, en el orden en que vinieron. { t, yo, foto, texto, i }.
 */
function eventosDeIntake_(filas) {
  var ev = [];
  filas.forEach(function (f) {
    var t = fechaIntake_(f[0]), yo = String(f[3]) === 'vos', texto = String(f[4] || ''), foto = f[5] === true || f[5] === 'TRUE';
    if (yo) { ev.push({ t: t, yo: true, foto: foto, texto: texto }); return; }
    var buf = [], conMarca = /\[mensaje sin texto\]/i.test(texto);
    if (foto && !conMarca) ev.push({ t: t, yo: false, foto: true, texto: '' });   // foto con texto al pie
    texto.split('\n').forEach(function (l) {
      if (/^\s*\[mensaje sin texto\]\s*$/i.test(l)) {
        if (buf.join('').trim()) ev.push({ t: t, yo: false, foto: false, texto: buf.join('\n') });
        buf = [];
        ev.push({ t: t, yo: false, foto: true, texto: '' });
      } else buf.push(l);
    });
    if (buf.join('').trim()) ev.push({ t: t, yo: false, foto: false, texto: buf.join('\n') });
  });
  ev.forEach(function (e, i) { e.i = i; });
  return ev;
}

/**
 * Las piezas de un mensaje del cliente, en orden: { k: 'A', cuenta } (datos de una cuenta), { k: 'M', valor, unidad }
 * o { k: 'M', resto }, { k: 'C' } (corrección). Las cuentas se buscan en bloques de renglones sin montos; un bloque
 * con dos cuentas separadas por un renglón en blanco da dos.
 */
function piezasDeMensaje_(texto) {
  var piezas = [], bloque = [];
  var cerrarBloque = function () {
    if (bloque.join('').trim()) {
      var partes = bloque.join('\n').split(/\n\s*\n/).map(leerDatosPago_).filter(Boolean);
      var una = leerDatosPago_(bloque.join('\n'));
      (partes.length >= 2 ? partes : una ? [una] : []).forEach(function (c) { piezas.push({ k: 'A', cuenta: c }); });
    }
    bloque = [];
  };
  String(texto || '').split('\n').forEach(function (l) {
    var m = montoDeLinea_(l), c = esCorreccion_(l, false);
    if (!m && !c) { bloque.push(l); return; }
    cerrarBloque();
    var enLinea = leerDatosPago_(l);                              // "30.000 para María 0102 0414… 123…"
    if (c) piezas.push({ k: 'C', cliente: true });
    if (m) piezas.push({ k: 'M', valor: m.valor, unidad: m.unidad, resto: !!m.resto });
    if (enLinea) piezas.push({ k: 'A', cuenta: enLinea });
  });
  cerrarBloque();
  return piezas;
}

/**
 * Reparte la conversación entre los comprobantes. fotos: { índice del evento → id del comprobante } (solo las fotos que
 * son comprobantes). Devuelve { id → { piezas, mitad } }:
 * - cada comprobante se queda con lo que llega después de su foto hasta la foto del siguiente;
 * - fotos seguidas sin nada entre medio son la misma operación (comparten lo que viene después);
 * - una cuenta mandada ANTES de la foto (y después de la operación anterior) es de ese comprobante si después no
 *   llega otra;
 * - tu capture cierra la operación (lo que llegue después ya no es de ese comprobante).
 */
function segmentosConversacion_(eventos, fotos) {
  var segs = [], actual = null, previas = [];
  eventos.forEach(function (e) {
    if (e.foto && !e.yo && fotos[e.i]) {
      if (actual && !actual.cerrado && !actual.piezas.length) actual.ids.push(fotos[e.i]);   // otra foto, misma operación
      else { actual = { ids: [fotos[e.i]], piezas: [], previas: previas, mitad: false }; segs.push(actual); previas = []; }
      return;
    }
    if (e.yo) {
      // tu capture cierra la operación: lo que mande después es para el próximo comprobante, salvo que le pidas
      // otra cuenta ("bloqueada, que mande otra"), que la reabre
      if (e.foto && actual) actual.cerrado = true;
      else if (actual && esCorreccion_(e.texto, true)) { actual.cerrado = false; actual.piezas.push({ k: 'C' }); }
      return;
    }
    if (e.foto) return;
    var p = piezasDeMensaje_(e.texto);
    if (actual && !actual.cerrado) {
      actual.piezas = actual.piezas.concat(p);
      if (esMitad_(e.texto)) actual.mitad = true;
    } else {
      previas = previas.concat(p.filter(function (x) { return x.k === 'A'; }));
    }
  });
  var r = {};
  segs.forEach(function (s) {
    var piezas = s.piezas.some(function (x) { return x.k === 'A'; }) ? s.piezas
               : s.previas.slice(-1).concat(s.piezas);
    s.ids.forEach(function (id) { r[id] = { piezas: piezas, mitad: s.mitad }; });
  });
  return r;
}

/**
 * De las piezas de un comprobante: { tipo: 'una', cuenta } | { tipo: 'varias', partes: [{ cuenta, monto }], mitad }
 * | { tipo: 'dudosa', cuentas } | null (no mandó cuenta). Las correcciones borran las cuentas de antes; una cuenta
 * repetida cuenta una vez; cada cuenta se queda con el monto de al lado (antes o después, lo que cierre mejor).
 */
function resolverPiezas_(piezas, mitad) {
  var p = [], pedidas = [];
  piezas.forEach(function (x) {
    if (x.k === 'C') {                                         // corrección: lo de antes no va…
      var siguen = piezas.slice(piezas.indexOf(x) + 1).some(function (y) { return y.k === 'A'; });
      if (x.cliente && !siguen) return;                         // …si después manda otra cuenta (si no, era un "perdón")
      var previas = p.filter(function (y) { return y.k === 'A'; }).map(function (y) { return y.cuenta; });
      if (previas.length) pedidas = previas;                    // dos mensajes seguidos ("bloqueada" / "que mande otra")
      p = [];
      return;
    }
    if (x.k === 'A' && p.some(function (y) { return y.k === 'A' && y.cuenta.clave === x.cuenta.clave; })) return;   // repetida
    p.push(x);
  });
  var cuentas = p.filter(function (x) { return x.k === 'A'; });
  if (!cuentas.length) return pedidas.length ? { tipo: 'dudosa', cuentas: pedidas, motivo: 'cambio' } : null;
  if (cuentas.length === 1) return { tipo: 'una', cuenta: cuentas[0].cuenta };
  // monto antes de cada cuenta vs monto después: el que deje más cuentas con monto (empate: antes)
  var asignar = function (modo) {
    var usados = {};
    return cuentas.map(function (a, ia) {
      var pos = p.indexOf(a), desde = ia ? p.indexOf(cuentas[ia - 1]) : -1;
      var hasta = ia < cuentas.length - 1 ? p.indexOf(cuentas[ia + 1]) : p.length;
      var cand = modo === 'antes' ? p.slice(desde + 1, pos).reverse() : p.slice(pos + 1, hasta);
      var m = cand.filter(function (x) { return x.k === 'M' && !usados[p.indexOf(x)]; })[0];
      if (m) usados[p.indexOf(m)] = 1;
      return m || null;
    });
  };
  var cuantos = function (a) { return a.filter(function (m) { return m && !m.resto; }).length * 2 + a.filter(Boolean).length; };
  var antes = asignar('antes'), despues = asignar('despues');
  var elegido = cuantos(despues) > cuantos(antes) ? despues : antes;
  if (!elegido.some(Boolean)) {
    return mitad ? { tipo: 'varias', mitad: true, partes: cuentas.map(function (a) { return { cuenta: a.cuenta, monto: null }; }) }
                 : { tipo: 'dudosa', cuentas: cuentas.map(function (a) { return a.cuenta; }) };
  }
  return { tipo: 'varias', partes: cuentas.map(function (a, i) { return { cuenta: a.cuenta, monto: elegido[i] }; }) };
}

/**
 * Las partes en ARS para el total del comprobante: "100" con 150 mil de total son 100 mil; "lo demás" (o la única
 * sin monto) se lleva lo que falta; montos en Bs se pasan con la tasa; en $ se reparte en proporción.
 * { partes: [{ cuenta, ars }] } o { error }.
 */
function ajustarReparto_(r, total, tasa) {
  var partes = r.partes, n = partes.length;
  var proporcion = function (pesos) {
    var tot = pesos.reduce(function (s, v) { return s + v; }, 0), acum = 0;
    return pesos.map(function (v, i) { var a = i < n - 1 ? Math.round(total * v / tot) : total - acum; acum += a; return a; });
  };
  if (r.mitad) return { partes: proporcion(partes.map(function () { return 1; })).map(function (a, i) { return { cuenta: partes[i].cuenta, ars: a }; }) };
  var vals = partes.map(function (p) { return p.monto && !p.monto.resto ? { v: p.monto.valor, u: p.monto.unidad } : null; });
  var suma = function (a) { return a.reduce(function (s, v) { return s + (v || 0); }, 0); };
  var cerrar = function (a) {                         // a: ARS o null; la única que falta se lleva el resto
    var faltan = a.filter(function (v) { return v === null; }).length;
    if (faltan === 1 && total - suma(a) > 0) a = a.map(function (v) { return v === null ? total - suma(a) : v; });
    return a.every(function (v) { return v > 0; }) && Math.abs(suma(a) - total) < Math.max(1, total * 0.002) ? a.map(Math.round) : null;
  };
  var enArs = function (x, mil) {
    if (!x) return null;
    if (x.u === 'bs') return tasa > 0 ? x.v / tasa : -1;
    if (x.u === 'usd') return -1;
    return mil && x.v < 1000 ? x.v * 1000 : x.v;
  };
  var ok = cerrar(vals.map(function (x) { return enArs(x, false); })) ||
           cerrar(vals.map(function (x) { return enArs(x, true); }));            // "100 pesos" = 100 mil
  if (ok && Math.abs(suma(ok) - total) >= 1) ok[n - 1] += total - suma(ok);       // redondeo de Bs → ARS
  if (!ok && vals.every(Boolean) && vals.every(function (x) { return x.u === 'usd'; })) {
    ok = proporcion(vals.map(function (x) { return x.v; }));                     // "20$ a esta y 10$ a esta"
  }
  if (!ok) {
    return { error: 'mandó ' + n + ' cuentas con ' + vals.map(function (x) {
      return x ? fmtEntero_(x.v) + (x.u === 'usd' ? ' $' : x.u === 'bs' ? ' Bs' : '') : '?';
    }).join(' + ') + ' y el comprobante es de ' + fmtEntero_(total) + ' ARS' };
  }
  return { partes: partes.map(function (p, i) { return { cuenta: p.cuenta, ars: ok[i] }; }) };
}

/** Todo junto, sin planilla: eventos + fotos de comprobantes + montos → { id → resultado }. */
function analizarEventos_(eventos, fotos, montos, tasa) {
  var segs = segmentosConversacion_(eventos, fotos), r = {};
  Object.keys(segs).forEach(function (id) {
    var x = resolverPiezas_(segs[id].piezas, segs[id].mitad);
    if (!x) return;
    if (x.tipo === 'varias') {
      var aj = ajustarReparto_(x, montos[id], tasa);
      x = aj.error ? { tipo: 'error', error: aj.error, cuentas: x.partes.map(function (p) { return p.cuenta; }) }
                   : { tipo: 'reparto', partes: aj.partes };
    }
    r[id] = x;
  });
  return r;
}

// ---------- dónde se guarda ----------
// Lo calculado va a la caché (6 h; si se pierde, se vuelve a calcular). Lo que decidiste vos ("No dividir" o un
// reparto pegado en la página) va a Propiedades, para que no lo pise el cálculo. Confirmar o Deshacer borra las dos.

function leerOp_(id) {
  var g = PropertiesService.getScriptProperties().getProperty('REPARTO_' + id) ||
          CacheService.getScriptCache().get('REPARTO_' + id);
  return g ? JSON.parse(g) : null;
}

function guardarOp_(id, x, tuyo) {
  if (tuyo) PropertiesService.getScriptProperties().setProperty('REPARTO_' + id, JSON.stringify(x));
  else CacheService.getScriptCache().put('REPARTO_' + id, JSON.stringify(x), 21600);
}

function borrarOp_(id) {
  PropertiesService.getScriptProperties().deleteProperty('REPARTO_' + id);
  try { CacheService.getScriptCache().remove('REPARTO_' + id); } catch (e) { /* caché sin remove en pruebas */ }
}

function esTuya_(id) {
  return !!PropertiesService.getScriptProperties().getProperty('REPARTO_' + id);
}

// ---------- con la planilla ----------

/** Filas de Intake del teléfono de las últimas REPARTO_HORAS, en orden. */
function filasIntakeDe_(tel) {
  var sh = hojaIntake_();
  if (sh.getLastRow() < 2) return [];
  var limite = Date.now() - REPARTO_HORAS * 3600000, t = String(tel);
  return sh.getRange(2, 1, sh.getLastRow() - 1, 6).getValues().filter(function (f) {
    return String(f[1]) === t && fechaIntake_(f[0]) > limite;
  }).sort(function (a, b) { return fechaIntake_(a[0]) - fechaIntake_(b[0]); });
}

/** Comprobantes en ARS del teléfono de las últimas REPARTO_HORAS (para ubicar sus fotos en la conversación). */
function comprobantesDe_(tel) {
  var datos = hojaMovimientos_().getDataRange().getValues(), limite = Date.now() - REPARTO_HORAS * 3600000, r = [];
  for (var i = 1; i < datos.length; i++) {
    var d = datos[i];
    if (String(d[C.TELEFONO - 1]) !== String(tel) || !d[C.ID - 1]) continue;
    if (String(d[C.MONEDA - 1]).trim().toUpperCase() !== 'ARS' || !(Number(d[C.MONTO - 1]) > 0)) continue;
    var f = d[C.RECIBIDO - 1] instanceof Date ? d[C.RECIBIDO - 1].getTime() : 0;
    if (f < limite) continue;
    r.push({ id: String(d[C.ID - 1]), t: f, estado: String(d[C.ESTADO - 1]).trim(), nombre: String(d[C.NOMBRE - 1] || tel),
             monto: Number(d[C.MONTO - 1]), institucion: String(d[C.INSTITUCION - 1] || ''), ref: d[C.REFERENCIA - 1],
             confianza: d[C.CONFIANZA - 1], driveId: String(d[C.DRIVE_ID - 1] || ''),
             hora: Utilities.formatDate(d[C.RECIBIDO - 1], Session.getScriptTimeZone(), 'HH:mm') });
  }
  return r.sort(function (a, b) { return a.t - b.t; });
}

/** { índice de evento → id } emparejando cada comprobante con la foto del cliente más cercana en el tiempo. */
function fotosDeComprobantes_(eventos, comps) {
  var fotos = {}, usadas = {};
  comps.forEach(function (c) {
    var mejor = null;
    eventos.forEach(function (e) {
      if (!e.foto || e.yo || usadas[e.i]) return;
      var d = Math.abs(e.t - c.t);
      if (d <= REPARTO_FOTO_MIN * 60000 && (!mejor || d < mejor.d)) mejor = { e: e, d: d };
    });
    if (mejor) { fotos[mejor.e.i] = c.id; usadas[mejor.e.i] = 1; }
  });
  return fotos;
}

/** Calcula lo de cada comprobante del teléfono: { id → resultado (ver arriba) }. */
function analizarTelefono_(tel) {
  var comps = comprobantesDe_(tel);
  if (!comps.length) return {};
  var ev = eventosDeIntake_(filasIntakeDe_(tel)), montos = {};
  comps.forEach(function (c) { montos[c.id] = c.monto; });
  return analizarEventos_(ev, fotosDeComprobantes_(ev, comps), montos, tasaNetaActual_());
}

/**
 * Con cada tanda nueva (del cliente o tuya): recalcula los comprobantes sin confirmar del teléfono y, si a alguno le
 * cambió la cuenta o el reparto, lo guarda y reenvía su tarjeta. Las cuentas nuevas quedan en la Agenda.
 */
function revisarOperacionesDe_(tel) {
  var comps = comprobantesDe_(tel).filter(function (c) { return c.estado === E_LEID; });
  if (!comps.length) return 0;
  var res = analizarTelefono_(tel), props = PropertiesService.getScriptProperties(), reenviadas = 0;
  comps.forEach(function (c) {
    if (esTuya_(c.id)) return;                                 // "No dividir" o reparto pegado: decidiste vos
    var x = res[c.id];
    if (!x) return;
    var antes = leerOp_(c.id), json = JSON.stringify(x);
    if (antes && JSON.stringify(antes) === json) return;
    guardarOp_(c.id, x, false);
    guardarCuentasDe_(c.nombre, x);
    if (props.getProperty('CTA_ELEGIDA_' + c.id)) return;      // elegiste la cuenta en la página: la tarjeta no cambia
    // la tarjeta otra vez solo si cambia lo que ya mostraba (si recién ahora llegó la cuenta y es una sola, no hace falta)
    if (!antes && x.tipo === 'una') return;
    avisarComprobanteNtfy_(c, tasaNetaActual_(), false);
    reenviadas++;
  });
  return reenviadas;
}

function guardarCuentasDe_(cliente, x) {
  var cuentas = x.cuenta ? [x.cuenta] : (x.partes || []).map(function (p) { return p.cuenta; }).concat(x.cuentas || []);
  if (!cuentas.length) return;
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(5000)) return;
  try { cuentas.forEach(function (c) { guardarCuenta_(cliente, c, 'mensaje'); }); } finally { lock.releaseLock(); }
}

/** Lo guardado para el comprobante; si no hay nada, lo calcula (al armar la tarjeta). null si no se sabe. */
function operacionDe_(id) {
  if (!id) return null;
  var g = leerOp_(id);
  if (g) return g;
  try {
    var f = filaPorId_(hojaMovimientos_(), id);
    var tel = f && f.datos[C.TELEFONO - 1];
    if (!tel) return null;
    var x = analizarTelefono_(tel)[id];
    if (!x) return null;
    guardarOp_(id, x, false);
    guardarCuentasDe_(String(f.datos[C.NOMBRE - 1] || tel), x);
    return x;
  } catch (e) {
    logError_('REPARTO', id + ' | ' + (e.message || e));
    return null;
  }
}

/** La cuenta que el cliente mandó para ESTE comprobante (o null): la usa destinoDelCliente_. */
function cuentaDelComprobante_(id) {
  var x = operacionDe_(id);
  return x && x.tipo === 'una' ? x.cuenta : null;
}

/**
 * El reparto de una operación para la tarjeta, la página, Mercantil y Binance:
 * { partes: [{ n, cuenta, ars, bs }] }, { error }, { dudosa: [cuentas] } o null si no se divide.
 */
function repartoDe_(id) {
  var x = operacionDe_(id);
  if (!x) return null;
  if (x.tipo === 'error') return { error: x.error };
  if (x.tipo === 'dudosa') return { dudosa: x.cuentas, cambio: x.motivo === 'cambio' };
  if (x.tipo !== 'reparto') return null;
  var tasa = tasaNetaActual_();
  return { partes: x.partes.map(function (p, i) { return { n: i + 1, cuenta: p.cuenta, ars: p.ars, bs: Math.round(p.ars * tasa) }; }) };
}

/** Una parte del reparto (n desde 1), o null. */
function parteReparto_(id, n) {
  var r = repartoDe_(id);
  return r && r.partes && r.partes[n - 1] || null;
}

/** Pegaste un mensaje en la página: si reparte, se divide la operación. Devuelve el resultado guardado o null. */
function repartoPegado_(id, texto, total) {
  var x = resolverPiezas_(piezasDeMensaje_(texto), esMitad_(texto));
  if (!x || x.tipo === 'una') return null;
  if (x.tipo === 'dudosa') return { tipo: 'error', error: 'veo ' + x.cuentas.length + ' cuentas pero ningún monto' };
  var aj = ajustarReparto_(x, total, tasaNetaActual_());
  var r = aj.error ? { tipo: 'error', error: aj.error, cuentas: x.partes.map(function (p) { return p.cuenta; }) }
                   : { tipo: 'reparto', partes: aj.partes };
  if (!aj.error) guardarOp_(id, r, true);
  return r;
}

function cortaCuenta_(c) {
  return (c.tipo === 'PM' ? 'PM ' : 'Transf ') + (BANCOS_VE[c.banco] || c.banco) + ' …' + String(c.numero).slice(-4);
}

/** "1) 50.000 ARS = 28.250 Bs → PM Provincial …1723" */
function lineaParte_(p) {
  return p.n + ') ' + fmtEntero_(p.ars) + ' ARS = ' + fmtEntero_(p.bs) + ' Bs → ' + cortaCuenta_(p.cuenta);
}

/** Para la columna Destino al confirmar: "50.000 ARS → PM 0108 … | 100.000 ARS → PM 0102 …". */
function textoReparto_(r) {
  return r.partes.map(function (p) { return fmtEntero_(p.ars) + ' ARS → ' + textoCuenta_(p.cuenta); }).join(' | ');
}

/** Botón "✖ No dividir" de la página: la operación vuelve a una sola cuenta y no se vuelve a dividir sola. */
function quitarRepartoWeb(k, id) {
  if (k !== claveNext_()) throw new Error('No autorizado');
  guardarOp_(id, { tipo: 'no' }, true);
  return { ok: true, msg: 'Listo: ya no se divide. Recargá la página.' };
}

/** Botones de cada parte en la página: accion = 'mercantil' | 'binance'. */
function parteWeb(k, id, n, accion) {
  if (k !== claveNext_()) throw new Error('No autorizado');
  var r = accion === 'mercantil' ? pagarPmDesdeNtfy_(id, n) : armarDesdeNtfy_(id, n);
  var ok = r === 'ok';
  return { ok: ok, msg: 'Pago ' + n + ': ' + (ok ? (accion === 'mercantil' ? 'pagando por Mercantil' : 'armando en Binance') +
                                                   ', mirá el teléfono.'
                                                 : r === 'ya estaba' || r === 'ya estaba armando' ? 'ya lo mandé recién.'
                                                 : 'no se armó (' + r + '), mirá el aviso en ntfy.') };
}

/** El bloque de la página con las partes (o el aviso si no se pudo dividir). '' si no se divide. */
function htmlReparto_(id) {
  var r = repartoDe_(id);
  if (!r) return '';
  var esc = escHtml_;
  if (r.error) return '<div class="c"><p class="av">⚠️ No pude dividir: ' + esc(r.error) + '. Elegí la cuenta abajo o ' +
                      'pegá el reparto en "Otra cuenta".</p></div>';
  if (r.dudosa) return '<div class="c"><p class="av">⚠️ ' + (r.cambio
      ? 'Pediste otra cuenta y todavía no llegó (la de antes: ' + r.dudosa.map(cortaCuenta_).map(esc).join(', ') + ').'
      : 'Mandó ' + r.dudosa.length + ' cuentas sin decir cuánto a cada una (' + r.dudosa.map(cortaCuenta_).map(esc).join(', ') +
        '). Elegí una abajo, o pegá en "Otra cuenta" el reparto con los montos.') + '</p></div>';
  return '<div class="c out"><p class="t">DIVIDIDO EN ' + r.partes.length + ' PAGOS</p>' +
    r.partes.map(function (p) {
      return '<div class="dt" style="display:block"><p style="margin:4px 0;font-size:20px"><b>' + p.n + ') ' +
        fmtEntero_(p.bs) + ' Bs</b> <span class="s">(' + fmtEntero_(p.ars) + ' ARS)</span></p>' + bloqueDatos_(lineasCuenta_(p.cuenta)) +
        '<div class="row">' + (p.cuenta.tipo === 'PM'
          ? '<button type="button" class="b bm" onclick="parte(this,' + p.n + ',\'mercantil\')">📲 Mercantil ' + p.n + '</button>' : '') +
        '<button type="button" class="b bn" onclick="parte(this,' + p.n + ',\'binance\')">✅ Binance ' + p.n + '</button></div>' +
        '</div>';
    }).join('') +
    '<p id="rp" class="ok"></p><button type="button" class="b b2" onclick="noDividir(this)">✖ No dividir</button></div>';
}
