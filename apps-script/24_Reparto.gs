// ==========================================
// REPARTO: UN COMPROBANTE PARA DOS (O MÁS) CUENTAS
// ==========================================
// 03/12 (Alida): "Son 50 mil pesos para este pago móvil / Provincial: 0108 / Teléfono: 0424… / CI: …
//                 Son 100 pesos para este pago móvil: / 0102 / 0424… / …"  (los 100 son 100 mil: el total era 150 mil)
//
// - doPost → registrarDatosPago_ (10_AgendaCuentas.gs) → anotarReparto_: junta los mensajes del cliente de la última
//   hora (REPARTO_TXT_<cliente>); si con eso hay 2 o más cuentas, las guarda todas en la Agenda.
// - Con el comprobante (al armar la tarjeta, o enseguida si el comprobante llegó antes) se lee contra su total:
//   REPARTO_<id> = { partes: [{ clave, ars }] } o { error } si los montos no cierran con el comprobante.
// - La tarjeta sale dividida: un botón por pago ("📲 Pago 1" por Mercantil si es Pago Móvil, "✅ Bin 1" si es
//   transferencia). La página de la pre-orden muestra cada parte con sus botones y "✖ No dividir".
// - FIN / Confirmar: Destino queda con las dos cuentas y cada una suma un uso; se borran el reparto y los mensajes
//   juntados (la próxima operación del cliente arranca de cero).

var REPARTO_HORAS = 6;          // un comprobante de hasta 6 h atrás recibe el reparto
var REPARTO_JUNTAR_MIN = 60;    // mensajes del mismo cliente con menos de 60 min entre sí se leen juntos

/** "50 mil" → 50000, "50.000" → 50000, "100" → 100, "1,5 mil" → 1500. null si no es un número. */
function numeroMonto_(num, mil) {
  var s = String(num).trim();
  var v;
  if (/^\d{1,3}([.,]\d{3})+$/.test(s)) v = Number(s.replace(/[.,]/g, ''));
  else v = Number(s.replace(',', '.'));
  if (!(v > 0)) return null;
  return mil ? Math.round(v * 1000) : v;
}

/**
 * El monto en pesos que dice una línea ("Son 50 mil pesos para este pago móvil", "100 mil a esta", "$ 30.000"),
 * o null. No toma teléfonos, cédulas ni códigos de banco: el número tiene que venir con mil/k/pesos/$/ars al lado,
 * o la línea tiene que empezar con "son"/"para"/"envia"/"manda".
 */
function montoDeLinea_(linea) {
  var l = sinTildes_(String(linea || '')).toLowerCase();
  var re = /(\$\s*)?(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)\s*(mil\b|k\b|lucas\b)?\s*(pesos|ars|\$)?/g, m;
  while ((m = re.exec(l))) {
    var digitos = m[2].replace(/\D/g, '');
    if (digitos.length >= 7 || /^01\d{2}$/.test(m[2])) continue;          // teléfono, cédula o banco
    var despues = l.slice(m.index + m[0].length);
    var conMarca = m[1] || m[3] || m[4] || /^\s*(para|a|al|pa)\b/.test(despues);   // "30.000 para María"
    if (!m[1] && !m[3] && !m[4] && digitos.length < 3) conMarca = false;             // "2 para…" no es un monto
    var empieza = /^\s*(son|para|envia|enviale|manda|mandale|pasa|pasale)\b/.test(l);
    if (!conMarca && !empieza) continue;
    var v = numeroMonto_(m[2], !!m[3]);
    if (v) return v;
  }
  return null;
}

/** "el resto a…", "lo demás para…": empieza una parte que se lleva lo que falta. */
function esResto_(linea) {
  return /\b(el resto|lo demas|lo que queda|lo que sobra|la diferencia)\b/.test(sinTildes_(String(linea || '')).toLowerCase());
}

/** Corta el texto en trozos: cada uno con su monto (o null) y su cuenta (o null). modo: 'antes' | 'despues'. */
function trozosReparto_(lineas, modo) {
  var trozos = [], actual = null;
  var cerrar = function () { if (actual) trozos.push(actual); actual = null; };
  lineas.forEach(function (l) {
    var v = montoDeLinea_(l);
    if (modo === 'antes') {
      if (v || esResto_(l)) { cerrar(); actual = { ars: v, texto: l, resto: !v }; }
      else if (actual) actual.texto += '\n' + l;
      else trozos.push({ ars: null, texto: l });                        // lo que vino antes del primer monto
    } else {
      actual = actual || { ars: null, texto: '' };
      actual.texto += (actual.texto ? '\n' : '') + l;
      if (v) { actual.ars = v; cerrar(); }
    }
  });
  if (actual) trozos.push(actual);
  return trozos.map(function (t) { return { ars: t.ars, cuenta: leerDatosPago_(t.texto), resto: t.resto }; });
}

/**
 * Las partes de un mensaje con 2 o más cuentas: [{ ars, cuenta }] (ars puede ser null si no lo dijo), o null si el
 * mensaje no reparte. Prueba "monto y después la cuenta" y "cuenta y después el monto"; "mitad y mitad" sin montos.
 */
function leerReparto_(texto) {
  var lineas = String(texto || '').split(/\n/).map(function (l) { return l.trim(); }).filter(String);
  var modos = ['antes', 'despues'];
  for (var i = 0; i < modos.length; i++) {
    var t = trozosReparto_(lineas, modos[i]);
    // "Necesito enviar 150 mil a dos personas" (el total, antes de las cuentas) no es una parte: se saltea lo que
    // no tiene cuenta antes de la primera parte (o después de la última, si el monto va después de la cuenta)
    var ini = 0, fin = t.length;
    while (ini < fin && !t[ini].cuenta) ini++;
    while (fin > ini && !t[fin - 1].cuenta) fin--;
    t = modos[i] === 'antes' ? t.slice(ini) : t.slice(0, fin);
    var conCuenta = t.filter(function (x) { return x.cuenta; });
    var sueltos = t.filter(function (x) { return !x.cuenta && (x.ars || x.resto); });   // monto sin cuenta: no es este modo
    var claves = {};
    conCuenta.forEach(function (x) { claves[x.cuenta.clave] = 1; });
    var mitad = /mitad|partes iguales|cada un[oa]/.test(sinTildes_(texto));
    if (conCuenta.length >= 2 && Object.keys(claves).length === conCuenta.length && !sueltos.length &&
        (mitad || conCuenta.some(function (x) { return x.ars; }))) {
      var igual = mitad && !conCuenta.some(function (x) { return x.ars; });
      return conCuenta.map(function (x) { return { ars: x.ars, cuenta: x.cuenta, igual: igual }; });
    }
  }
  // "mitad y mitad" / "partes iguales": cuentas separadas por renglones en blanco, sin montos
  if (/mitad|partes iguales|cada un[oa]/i.test(sinTildes_(texto))) {
    var bloques = String(texto).split(/\n\s*\n/).map(leerDatosPago_).filter(Boolean);
    if (bloques.length >= 2) return bloques.map(function (c) { return { ars: null, cuenta: c, igual: true }; });
  }
  return null;
}

/**
 * Ajusta las partes al total del comprobante: "100" con un total de 150.000 son 100 mil; la que no dijo monto se
 * lleva lo que falta; "mitad" reparte igual. Devuelve { partes: [{ ars, cuenta }] } o { error } si no cierra.
 */
function ajustarReparto_(partes, total) {
  var fmt = function (v) { return fmtEntero_(v); };
  if (partes[0].igual) {
    var cada = Math.round(total / partes.length);
    return { partes: partes.map(function (p, i) {
      return { ars: i < partes.length - 1 ? cada : total - cada * (partes.length - 1), cuenta: p.cuenta };
    }) };
  }
  var vals = partes.map(function (p) { return p.ars; });
  var suma = function (a) { return a.reduce(function (s, v) { return s + (v || 0); }, 0); };
  var probar = function (a) {
    var faltan = a.filter(function (v) { return !v; }).length;
    if (faltan === 1 && total - suma(a) > 0) a = a.map(function (v) { return v || total - suma(a); });
    return !a.some(function (v) { return !v; }) && Math.abs(suma(a) - total) < 1 ? a : null;
  };
  var ok = probar(vals.slice()) ||
           probar(vals.map(function (v) { return v && v < 1000 ? v * 1000 : v; }));   // "100 pesos" = 100 mil
  if (!ok) {
    return { error: 'Las partes suman ' + vals.map(function (v) { return v ? fmt(v) : '?'; }).join(' + ') +
                    ' y el comprobante es de ' + fmt(total) + ' ARS' };
  }
  return { partes: partes.map(function (p, i) { return { ars: ok[i], cuenta: p.cuenta }; }) };
}

/**
 * La llama registrarDatosPago_ con cada mensaje de un cliente. Junta los mensajes de la última hora que traen datos,
 * montos o "mitad / el resto / dos personas" (muchas veces el reparto viene en varios mensajes). Si con eso hay 2 o
 * más cuentas: las guarda en la Agenda y, si el cliente ya tiene un comprobante sin confirmar, le arma el reparto y
 * reenvía la tarjeta dividida (solo si cambió).
 */
function anotarReparto_(cliente, texto) {
  texto = String(texto || '');
  var relevante = leerDatosPago_(texto) || texto.split(/\n/).some(montoDeLinea_) ||
                  /mitad|el resto|lo demas|dos personas|dos cuentas|partes|dividi|cada un[oa]/.test(sinTildes_(texto));
  if (!relevante) return false;
  var props = PropertiesService.getScriptProperties(), ahora = Date.now();
  var buf = JSON.parse(props.getProperty('REPARTO_TXT_' + cliente) || 'null');
  if (!buf || ahora - buf.ult > REPARTO_JUNTAR_MIN * 60000) buf = { t: ahora, ult: ahora, texto: '' };
  buf.texto = (buf.texto ? buf.texto + '\n\n' : '') + texto;
  buf.ult = ahora;
  props.setProperty('REPARTO_TXT_' + cliente, JSON.stringify(buf).slice(0, 8000));
  var partes = leerReparto_(buf.texto);
  if (!partes) return false;
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(5000)) { logError_('REPARTO', 'Ocupado, no se guardó el reparto de ' + cliente); return false; }
  try {
    partes.forEach(function (p) { guardarCuenta_(cliente, p.cuenta, 'mensaje'); });
  } finally { lock.releaseLock(); }
  var n = comprobantePendienteDe_(cliente);
  if (n) {
    var antes = props.getProperty('REPARTO_' + n.id);
    if (antes && JSON.parse(antes).no) return true;           // ya dijiste "No dividir" para esta operación
    var ahoraRep = guardarRepartoDe_(n.id, partes, n.monto);
    if (ahoraRep !== antes) avisarComprobanteNtfy_(n, tasaNetaActual_(), false);   // la tarjeta otra vez, dividida
  }
  return true;
}

/** Ajusta las partes al total y lo guarda en REPARTO_<id>. Devuelve lo guardado (JSON). */
function guardarRepartoDe_(id, partes, total) {
  var aj = ajustarReparto_(partes, total);
  var json = JSON.stringify(aj.error ? { error: aj.error }
                                     : { partes: aj.partes.map(function (p) { return { clave: p.cuenta.clave, ars: p.ars }; }) });
  PropertiesService.getScriptProperties().setProperty('REPARTO_' + id, json);
  return json;
}

/** El comprobante en ARS más reciente del cliente que sigue sin confirmar (LEIDO), de las últimas REPARTO_HORAS. */
function comprobantePendienteDe_(cliente) {
  var datos = hojaMovimientos_().getDataRange().getValues();
  var limite = Date.now() - REPARTO_HORAS * 3600000, mejor = null, fMejor = -1;
  for (var i = 1; i < datos.length; i++) {
    var d = datos[i];
    if (String(d[C.NOMBRE - 1] || d[C.TELEFONO - 1]) !== cliente || String(d[C.ESTADO - 1]).trim() !== E_LEID) continue;
    if (String(d[C.MONEDA - 1]).trim().toUpperCase() !== 'ARS' || !(Number(d[C.MONTO - 1]) > 0) || !d[C.ID - 1]) continue;
    var f = d[C.RECIBIDO - 1] instanceof Date ? d[C.RECIBIDO - 1].getTime() : 0;
    if (f < limite || f <= fMejor) continue;
    fMejor = f;
    mejor = { id: String(d[C.ID - 1]), nombre: cliente, monto: Number(d[C.MONTO - 1]),
              institucion: String(d[C.INSTITUCION - 1] || ''), ref: d[C.REFERENCIA - 1], confianza: d[C.CONFIANZA - 1],
              driveId: String(d[C.DRIVE_ID - 1] || ''),
              hora: Utilities.formatDate(d[C.RECIBIDO - 1], Session.getScriptTimeZone(), 'HH:mm') };
  }
  return mejor;
}

/**
 * El reparto de una operación: { partes: [{ n, cuenta, ars, bs }] }, { error } o null si no se divide.
 * Si todavía no estaba armado y el cliente mandó un reparto en las últimas REPARTO_HORAS, lo arma con el total.
 */
function repartoDe_(id, cliente, total, agenda) {
  if (!id) return null;
  var props = PropertiesService.getScriptProperties();
  var guardado = props.getProperty('REPARTO_' + id);
  if (!guardado && cliente && total > 0) {
    var txt = JSON.parse(props.getProperty('REPARTO_TXT_' + cliente) || 'null');
    if (!txt || Date.now() - txt.ult > REPARTO_HORAS * 3600000) return null;
    var partes = leerReparto_(txt.texto);
    if (!partes) return null;
    guardado = guardarRepartoDe_(id, partes, total);
  }
  if (!guardado) return null;
  var r = JSON.parse(guardado);
  if (r.no) return null;                                      // "✖ No dividir"
  if (r.error) return { error: r.error };
  agenda = agenda || leerAgenda_();
  var tasa = tasaNetaActual_();
  var partesOk = r.partes.map(function (p, i) {
    var c = agenda.filter(function (x) { return x.clave === p.clave; })[0];
    return c ? { n: i + 1, cuenta: c, ars: p.ars, bs: Math.round(p.ars * tasa) } : null;
  });
  if (partesOk.some(function (p) { return !p; })) return { error: 'Una cuenta del reparto ya no está en la Agenda' };
  return { partes: partesOk };
}

/** Una parte del reparto (n desde 1), o null. */
function parteReparto_(id, cliente, total, n) {
  var r = repartoDe_(id, cliente, total);
  return r && r.partes && r.partes[n - 1] || null;
}

/** "1) 50.000 ARS = 29.500 Bs → PM Provincial …1723" */
function lineaParte_(p) {
  var c = p.cuenta;
  return p.n + ') ' + fmtEntero_(p.ars) + ' ARS = ' + fmtEntero_(p.bs) + ' Bs → ' + (c.tipo === 'PM' ? 'PM ' : 'Transf ') +
         (BANCOS_VE[c.banco] || c.banco) + ' …' + String(c.numero).slice(-4);
}

/** Para la columna Destino al confirmar: "50.000 ARS → PM 0108 … | 100.000 ARS → PM 0102 …". */
function textoReparto_(r) {
  return r.partes.map(function (p) { return fmtEntero_(p.ars) + ' ARS → ' + textoCuenta_(p.cuenta); }).join(' | ');
}

/** Botón "✖ No dividir" de la página: la operación vuelve a una sola cuenta. */
function quitarRepartoWeb(k, id) {
  if (k !== claveNext_()) throw new Error('No autorizado');
  PropertiesService.getScriptProperties().setProperty('REPARTO_' + id, JSON.stringify({ no: true }));   // no se vuelve a armar solo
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

/** El bloque de la página con las partes (o el aviso si los montos no cierran). '' si no se divide. */
function htmlReparto_(id, cliente, total) {
  var r = repartoDe_(id, cliente, total);
  if (!r) return '';
  var esc = escHtml_;
  if (r.error) return '<div class="c"><p class="av">⚠️ Mandó varias cuentas pero no pude dividir: ' + esc(r.error) +
                      '. Elegí la cuenta abajo o hacelo a mano.</p></div>';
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
