// ==========================================
// 21_Ntfy.gs — Avisos a la app ntfy (con sonido, prioridad y botones) en vez de WhatsApp para lo que es tuyo.
//
// Propiedad del script: NTFY_TOPIC = el mismo nombre que ~/.bexo-ntfy en el teléfono (bexo-…). Sin ella, no hace nada.
// Temas en ntfy.sh:
//   NTFY_TOPIC         → lo que ves en la app ntfy (pre-órdenes, avances y resultados del teléfono).
//   NTFY_TOPIC + -cmd  → comandos para el teléfono: lo escucha telefono/escuchar_ntfy.py. El botón
//                        "Armar en Binance" manda ahí el link del anuncio y el teléfono arma la orden (nunca la coloca).
//                        "📲 Mercantil" manda "mercantil <id>" (sin datos): el teléfono le pide los datos al Apps Script
//                        (doPost {pagoMovil}, con ORDENES_TOKEN) y arma el pago móvil hasta tu huella.
// ntfy.sh es un servidor público: el nombre del tema es la única protección. Nunca va un dato del cliente.
// Google NO publica directo en ntfy.sh: sus IPs son compartidas y ntfy.sh corta por cupo diario (429, 16/11). Va por
// el relay del VPS (POST /ntfy, vps/relay_binance.py), que publica con la IP propia del VPS.
// ==========================================
var NTFY_URL = 'https://ntfy.sh';

/** Publica un JSON de ntfy (topic, title, message, …) por el relay del VPS; si el relay no anda, directo. */
function publicarNtfy_(cuerpo) {
  var payload = JSON.stringify(cuerpo), r;
  try {
    var token = propsBot_().getProperty('RELAY_TOKEN');
    r = UrlFetchApp.fetch(RELAY_URL + '/ntfy?token=' + encodeURIComponent(token),
                          { method: 'post', contentType: 'application/json', payload: payload, muteHttpExceptions: true });
    if (r.getResponseCode() === 200) return true;
    logError_('NTFY', 'relay ' + r.getResponseCode() + ' ' + r.getContentText().slice(0, 200));
  } catch (e) {
    logError_('NTFY', 'relay ' + (e.message || e));
  }
  r = UrlFetchApp.fetch(NTFY_URL, { method: 'post', contentType: 'application/json', payload: payload,
                                    muteHttpExceptions: true });   // último recurso (puede dar 429)
  if (r.getResponseCode() < 300) return true;
  logError_('NTFY', r.getResponseCode() + ' ' + r.getContentText().slice(0, 200));
  return false;
}

function ntfyActivo_() {
  return !!CONFIG.NTFY_TOPIC;
}

/**
 * Publica en NTFY_TOPIC. opciones: { prioridad: 1-5 (3 normal, 4 alta), tags: ['moneybag'], acciones: [...] (máximo 3),
 * click: link que se abre al tocar la notificación, secuencia: id para reemplazar la anterior con el mismo id }. Devuelve true si ntfy lo aceptó.
 */
function avisarNtfy_(titulo, texto, opciones) {
  if (!ntfyActivo_()) return false;
  opciones = opciones || {};
  try {
    var cuerpo = { topic: CONFIG.NTFY_TOPIC, title: titulo, message: texto,
                   priority: opciones.prioridad || 3, tags: opciones.tags || [],
                   actions: (opciones.acciones || []).slice(0, 3) };
    if (opciones.click) cuerpo.click = opciones.click;
    // 20/12: misma secuencia = ntfy reemplaza la notificación anterior en vez de sumar otra
    if (opciones.secuencia) cuerpo.sequence_id = String(opciones.secuencia).replace(/[^A-Za-z0-9_-]/g, '').slice(0, 64);
    return publicarNtfy_(cuerpo);
  } catch (e) {
    logError_('NTFY', e.message || e);
    return false;
  }
}

/**
 * 21/12 (john: "demasiadas notificaciones"): el id de UN recorrido (Binance o Mercantil) de un comprobante. Todos sus
 * avisos (los de acá y los del teléfono, bexo_ntfy.secuencia) lo llevan y ntfy reemplaza el anterior: arranca,
 * avanza y termina (✅ o ⚠️ con sus botones) en una sola notificación.
 */
function secuenciaRecorrido_(id, parte) {
  return ('rec-' + id + (parte ? '-' + parte : '')).replace(/[^A-Za-z0-9_-]/g, '').slice(0, 64);
}

/** Botón "Armar en Binance": manda el link al tema de comandos; el teléfono lo escucha y arma la orden. */
function botonArmarNtfy_(link) {
  return { action: 'http', label: 'Armar en Binance', url: NTFY_URL + '/' + CONFIG.NTFY_TOPIC + '-cmd',
           method: 'POST', body: link, clear: false };
}

/** Un parámetro del link del anuncio (monto, pago, alt). '' si no está. */
function parametroLink_(link, nombre) {
  var m = String(link).match(new RegExp('[?&]' + nombre + '=([^&]*)'));
  return m ? decodeURIComponent(m[1]) : '';
}

/**
 * La pre-orden en ntfy: "💸 apodo · monto Bs · método", precio, reservas y el botón para armarla en el teléfono.
 * a: { apodo, precio } del anuncio elegido; lineaReservas: la de lineaAlternativas_ (9_P2P.gs) o ''.
 */
function avisarPreOrdenNtfy_(link, a, lineaReservas, prueba) {
  if (!link || !a) return false;
  var titulo = (prueba ? 'PRUEBA · ' : '') + a.apodo + ' · ' + parametroLink_(link, 'monto') + ' Bs · ' +
               parametroLink_(link, 'pago');
  var texto = ['Precio ' + a.precio, lineaReservas || 'Sin reservas',
               'Tocá "Armar en Binance": el teléfono arma la orden y tilda la casilla; Realizar Orden lo tocás vos.']
              .join('\n');
  return avisarNtfy_(titulo, texto, { prioridad: 4, tags: [prueba ? 'test_tube' : 'moneybag'],
                                      acciones: [botonArmarNtfy_(link)] });
}

/** Prueba manual desde el editor: manda un aviso simple (sin botón) para ver que llega a la app. */
function probarNtfy() {
  Logger.log(ntfyActivo_() ? (avisarNtfy_('Prueba desde Google', 'Si ves esto, el Apps Script llega a ntfy.')
                              ? 'Enviado a ntfy.' : 'ntfy NO lo aceptó: mirá Errores.')
                           : 'Falta la propiedad NTFY_TOPIC (el contenido de ~/.bexo-ntfy en el teléfono).');
}

// ---- Tarjeta por comprobante: revisás y aprobás desde la notificación ----
// Cuando un comprobante en ARS queda leído, llega a ntfy: nombre corto, monto, Bs estimados, banco, hora, últimos 4 de
// la referencia y % de lectura (ntfy.sh es público: nada de titular, teléfono ni cuenta completa).
// "✅ Armar en Binance" llama al Apps Script (doGet ?p2p=armar), que elige el anuncio EN ESE MOMENTO (frases, reservas)
// y manda el link al teléfono (tema -cmd). Así el anuncio está fresco cuando aprobás.
var ARMAR_BLOQUEO_S = 90;   // un segundo toque del mismo botón dentro de este tiempo no busca otra vez

var MAX_NOMBRE_TARJETA = 22;   // más largo rompe el título de la notificación

/** El nombre del contacto sin el prefijo "BEXO" ("BEXO Juan Pérez García" → "Juan Pérez García"), cortado con "…". */
function nombreTarjeta_(nombre) {
  var t = String(nombre || '').replace(/^\s*bexo\b[\s\-_:.·|]*/i, '').replace(/\s+/g, ' ').trim() || '?';
  return t.length > MAX_NOMBRE_TARJETA ? t.slice(0, MAX_NOMBRE_TARJETA - 1).trim() + '…' : t;
}

/** Últimos 4 caracteres de la referencia ("…1234"), o '' si no hay. */
function finReferencia_(ref) {
  var r = String(ref || '').replace(/\s/g, '');
  return r ? '…' + r.slice(-4) : '';
}

/** "1.234.567" sin decimales, con punto de miles (para el título de la tarjeta). */
function fmtEntero_(n) {
  return String(Math.round(Number(n) || 0)).replace(/\B(?=(\d{3})+(?!\d))/g, '.');
}

/**
 * La cuenta de destino del cliente, IGUAL que la pre-orden (11_PreOrden.gs): la que mandó en las últimas
 * HORAS_DATOS_RECIENTES, si no la del titular que nombró en el chat, si no la de siempre. De ella sale el método
 * (metodosParaCuenta_). 17/11: el botón usaba la columna CUENTA del comprobante (tu cuenta de cobro) y caía casi
 * siempre en Banco de Venezuela.
 */
function destinoDelCliente_(nombre, id) {
  var agenda = leerAgenda_();
  var ctas = cuentasDelCliente_(nombre, agenda);
  var elegida = cuentaElegida_(id, agenda);   // 11_PreOrden.gs: la que marcaste en la página ("Usar esta")
  var deEste = elegida ? null : cuentaDelComprobante_(id);   // 24_Reparto.gs: la que mandó para ESTE comprobante
  var sug = elegida ? { cuenta: elegida, motivo: 'elegida' } : deEste ? { cuenta: deEste, motivo: 'reciente' }
          : cuentaSugerida_(nombre, ctas);
  var todas = (ctas.reciente ? [ctas.reciente] : []).concat(ctas.otras);
  sug.otras = todas.filter(function (c) { return !sug.cuenta || c.clave !== sug.cuenta.clave; }).length;
  return sug;
}

/** "→ PM Banesco …4567 · la de siempre" (recortado: ntfy.sh es público). */
function lineaDestino_(sug) {
  var c = sug && sug.cuenta;
  if (!c) return '⚠️ Sin datos de cuenta: busca con todos los métodos';
  var motivo = { reciente: 'mandó ahora', siempre: 'la de siempre', elegida: 'elegida por vos', reparto: 'parte del reparto',
                 nombre: 'pidió a ' + String(c.titular || '').split(/\s+/)[0] }[sug.motivo] || '';
  var otras = sug.otras > 0 ? ' · +' + sug.otras + ' cuenta' + (sug.otras === 1 ? '' : 's') : '';
  return '→ ' + (c.tipo === 'PM' ? 'PM' : 'Transf') + ' ' + (BANCOS_VE[c.banco] || c.banco || '') + ' …' +
         String(c.numero || '').slice(-4) + (motivo ? ' · ' + motivo : '') + otras;
}

function urlArmar_(id, parte) {
  var base = propsBot_().getProperty('WEBAPP_URL') || ScriptApp.getService().getUrl();
  return base + '?p2p=armar&id=' + encodeURIComponent(id) + (parte ? '&parte=' + parte : '') + '&k=' + claveNext_();
}

function urlPagarPm_(id, parte) {
  var base = propsBot_().getProperty('WEBAPP_URL') || ScriptApp.getService().getUrl();
  return base + '?p2p=pm&id=' + encodeURIComponent(id) + (parte ? '&parte=' + parte : '') + '&k=' + claveNext_();
}

function urlFin_(id) {
  var base = propsBot_().getProperty('WEBAPP_URL') || ScriptApp.getService().getUrl();
  return base + '?p2p=fin&id=' + encodeURIComponent(id) + '&k=' + claveNext_();
}

/**
 * Botón "✅ FIN" del aviso final del recorrido: lo mismo que Confirmar en la página de la pre-orden (CONTADO,
 * APROBADA, cuenta en Destino y un uso más en la Agenda), con la cuenta que se usó para armar.
 */
function finDesdeNtfy_(id) {
  try {
    var f = filaPorId_(hojaMovimientos_(), id);
    if (!f) { avisarNtfy_('No encontré el comprobante', String(id), { prioridad: 4, tags: ['warning'] }); return 'no encontrado'; }
    var nombre = String(f.datos[C.NOMBRE - 1] || f.datos[C.TELEFONO - 1]), monto = Number(f.datos[C.MONTO - 1]) || 0;
    var sug = destinoDelCliente_(nombre, id);
    try {
      confirmarPreOrdenWeb(claveNext_(), id, monto, sug.cuenta ? sug.cuenta.clave : '', '');
    } catch (e) {
      if (/Ya estaba confirmada/.test(e.message || e)) {
        avisarNtfy_('Ya estaba en CONTADO · ' + nombreTarjeta_(nombre), String(id),
                    { prioridad: 2, tags: ['white_check_mark'], secuencia: 'comp-' + id });
        return 'ya estaba';
      }
      throw e;
    }
    try { cerrarOperacionIntake_(f.datos[C.TELEFONO - 1]); } catch (e) { logError_('NTFY_FIN_INTAKE', e.message || e); }   // 23_IntakeVivo.gs
    avisarNtfy_('Contado · ' + nombreTarjeta_(nombre) + ' · ' + fmtEntero_(monto) + ' ARS',
                ultimoDestino_ || lineaDestino_(sug),
                { prioridad: 2, tags: ['white_check_mark'], secuencia: 'comp-' + id });   // 21/12: la tarjeta pasa a "Contado"
    return 'contado';
  } catch (e) {
    logError_('NTFY_FIN', id + ' | ' + (e.message || e));
    avisarNtfy_('Error en FIN', String(e.message || e).slice(0, 200), { prioridad: 4, tags: ['warning'] });
    return 'error';
  }
}

/**
 * Tarjeta del comprobante en ntfy. n: { id, nombre, monto (ARS), institucion, ref, hora, confianza, driveId }.
 * tasa: tasa neta (Bs por ARS). Devuelve true si ntfy la aceptó (false si ntfy no está configurado).
 */
function avisarComprobanteNtfy_(n, tasa, prueba) {
  if (!ntfyActivo_() || !n || !n.id) return false;
  if (!prueba) tasa = tasaComprobante_(n.id, tasa);   // 21/12: la de cuando llegó (9_P2P.gs), no la de ahora
  if (!prueba) CacheService.getScriptCache().put('TARJETA_' + n.id, '1', 21600);   // 24_Reparto.gs: ya salió, reenviar si llega la cuenta
  // 20/12 (Juan Mora: 4 tarjetas por 2 comprobantes): si la tarjeta se reenvía porque cambió la cuenta o el reparto,
  // reemplaza a la anterior del mismo comprobante en vez de sumarse
  var sec = (prueba ? 'prueba-' : 'comp-') + n.id;
  var titulo = (prueba ? 'PRUEBA · ' : '') + nombreTarjeta_(n.nombre) + ' · ' + fmtEntero_(n.monto) + ' ARS → ' +
               fmtEntero_(bsAEnviar_(n.monto, tasa)) + ' Bs';
  var conf = Number(n.confianza);
  var detalle = [n.institucion, n.hora, finReferencia_(n.ref) && 'ref ' + finReferencia_(n.ref),
                 conf > 0 ? 'lectura ' + Math.round(conf <= 1 ? conf * 100 : conf) + ' %' : '']
                .filter(String).join(' · ');
  // el comprobante no mostraba a qué cuenta fue: se dedujo (4_LeerComprobantes.gs, cuentaSupuesta_)
  if (n.supuesta) detalle += (detalle ? '\n' : '') + '⚠️ No dice a qué cuenta: supuse ' + n.cuenta + ' (' + n.supuesta + ')';
  var sinCuenta = false, merc = null, rep = null;
  try {
    rep = repartoDe_(n.id);                                     // 24_Reparto.gs: lo que dice la conversación
  } catch (e) {
    logError_('NTFY_REPARTO', e.message || e);
  }
  if (rep && rep.con) {
    // misma operación que otro comprobante que lleva el reparto: acá no se paga nada
    var horaCon = horaComprobante_(rep.con);                    // 24_Reparto.gs
    var accJ = [{ action: 'http', label: '💬 Ok fino', url: urlIntake_('okfino', n.id), method: 'GET', clear: false }];
    if (n.driveId) accJ.push({ action: 'view', label: '🧾 Comprobante', url: 'https://drive.google.com/file/d/' + n.driveId + '/view' });
    return avisarNtfy_(titulo.replace(/ → .*$/, ' · va con la de ' + horaCon),
                       (detalle ? detalle + '\n' : '') + 'Misma operación: se paga entera desde la tarjeta de ' + horaCon + '.',
                       { prioridad: 3, tags: [prueba ? 'test_tube' : 'link'], acciones: accJ, click: linkPreOrden_(n.id), secuencia: sec });
  }
  if (rep && rep.partes) {
    if (rep.junto) {                                            // la operación entera: este y los que van con él
      var totalOp = rep.partes.reduce(function (s, p) { return s + p.ars; }, 0);
      titulo = (prueba ? 'PRUEBA · ' : '') + nombreTarjeta_(n.nombre) + ' · ' + fmtEntero_(totalOp) + ' ARS (' +
               (rep.junto.length + 1) + ' comprobantes) → ' + fmtEntero_(bsAEnviar_(totalOp, tasa)) + ' Bs';
      detalle = (detalle ? detalle + '\n' : '') + 'Junta este con ' + rep.junto.map(horaComprobante_).join(', ') + ' (misma operación).';
    }
    // dividida: un botón por pago (hasta 2; con más, desde la página) y Ok fino
    var acc = rep.partes.slice(0, 2).map(function (p) {
      return pagaMercantil_(p.cuenta) ? botonMercantil_(p.cuenta, n.id, p.n)
                                      : { action: 'http', label: '✅ Bin ' + p.n, url: urlArmar_(n.id, p.n), method: 'GET', clear: false };
    });
    acc.push({ action: 'http', label: '💬 Ok fino', url: urlIntake_('okfino', n.id), method: 'GET', clear: false });
    detalle = (detalle ? detalle + '\n' : '') + 'Dividido en ' + rep.partes.length + ':\n' +
              rep.partes.map(lineaParte_).join('\n') + (rep.partes.length > 2 ? '\nLos pagos 3 en adelante: al terminar cada uno, tocá ▶ en su aviso (o desde la página).' : '');
    return avisarNtfy_(titulo.replace(' → ', ' ÷ ' + rep.partes.length + ' → '), detalle,
                       { prioridad: 4, tags: [prueba ? 'test_tube' : 'moneybag'], acciones: acc, click: linkPreOrden_(n.id),
                         secuencia: sec });
  }
  try {
    var sug = destinoDelCliente_(n.nombre, n.id);
    sinCuenta = !sug.cuenta;
    merc = pagaMercantil_(sug.cuenta) ? sug.cuenta : null;
    detalle = (detalle ? detalle + '\n' : '') + lineaDestino_(sug);
  } catch (e) {
    logError_('NTFY_DESTINO', e.message || e);
  }
  if (rep && rep.error) detalle += '\n⚠️ No pude dividir: ' + rep.error;
  if (rep && rep.dudosa) detalle += rep.cambio ? '\n⚠️ Pediste otra cuenta y todavía no llegó'
                                               : '\n⚠️ Mandó ' + rep.dudosa.length + ' cuentas sin montos: ' +
                                                 rep.dudosa.map(cortaCuenta_).join(' / ') + '. Elegí en la página';
  // clear: false → el botón queda y sirve para volver a armar (con 90 s de bloqueo contra el doble toque).
  // ntfy muestra hasta 3 botones: si Mercantil la paga van "✅ Binance" y "📲 PM Mercantil" o "🏦 Transf Mercantil"
  // (15/12: Pago Móvil o transferencia a una cuenta). Tocar la notificación abre la página de la pre-orden.
  var acciones = merc ? [{ action: 'http', label: '✅ Binance', url: urlArmar_(n.id), method: 'GET', clear: false },
                         botonMercantil_(merc, n.id)]
                      : [{ action: 'http', label: '✅ Armar en Binance', url: urlArmar_(n.id), method: 'GET', clear: false }];
  // 23_IntakeVivo.gs: sin datos de cuenta, el botón además pregunta "Confírmame a qué cuenta" (lo que hacés vos)
  acciones.push(sinCuenta ? { action: 'http', label: '💬 Pedir cuenta', url: urlIntake_('cuenta', n.id), method: 'GET', clear: false }
                          : { action: 'http', label: '💬 Ok fino', url: urlIntake_('okfino', n.id), method: 'GET', clear: false });
  var drive = n.driveId ? 'https://drive.google.com/file/d/' + n.driveId + '/view' : '';
  if (drive && acciones.length < 3) acciones.push({ action: 'view', label: '🧾 Comprobante', url: drive });
  // un solo emoji: el de la etiqueta (ntfy lo pone delante del título)
  return avisarNtfy_(titulo, detalle || 'Comprobante leído',
                     { prioridad: 4, tags: [prueba ? 'test_tube' : 'moneybag'], acciones: acciones,
                       click: n.id ? linkPreOrden_(n.id) : drive, secuencia: sec });
}

/**
 * El comprobante en ARS MÁS RECIENTE de Movimientos (por fecha de Recibido, no por posición: las filas nuevas entran
 * arriba). soloPendientes: solo los que siguen en LEIDO (sin Confirmar). Devuelve el objeto de la tarjeta o null.
 */
function ultimoComprobanteArs_(soloPendientes) {
  return ultimosComprobantesArs_(soloPendientes, 1)[0] || null;
}

/** Los cuantos comprobantes en ARS más recientes (el más nuevo primero), con las mismas reglas. */
function ultimosComprobantesArs_(soloPendientes, cuantos) {
  var datos = hojaMovimientos_().getDataRange().getValues(), lista = [];
  for (var i = 1; i < datos.length; i++) {
    var d = datos[i];
    if (String(d[C.MONEDA - 1]).trim().toUpperCase() !== 'ARS' || !(Number(d[C.MONTO - 1]) > 0) || !d[C.ID - 1]) continue;
    if (soloPendientes && String(d[C.ESTADO - 1]).trim() !== E_LEID) continue;
    var f = d[C.RECIBIDO - 1] instanceof Date ? d[C.RECIBIDO - 1].getTime() : 0;
    lista.push({ t: f, id: String(d[C.ID - 1]), nombre: String(d[C.NOMBRE - 1] || d[C.TELEFONO - 1]), monto: Number(d[C.MONTO - 1]),
                 institucion: String(d[C.INSTITUCION - 1] || ''), ref: d[C.REFERENCIA - 1], confianza: d[C.CONFIANZA - 1],
                 driveId: String(d[C.DRIVE_ID - 1] || ''),
                 hora: f ? Utilities.formatDate(d[C.RECIBIDO - 1], Session.getScriptTimeZone(), 'HH:mm') : '' });
  }
  return lista.sort(function (a, b) { return b.t - a.t; }).slice(0, cuantos || 1)
    .map(function (x) { delete x.t; return x; });
}

/**
 * Prueba manual desde el editor: manda la tarjeta (🧪) del comprobante en ARS más reciente de Movimientos. Si tocás
 * "Armar en Binance", el teléfono arma una orden de verdad por ese monto (Realizar Orden lo tocás vos o no).
 */
function probarTarjetaNtfy() {
  var n = ultimoComprobanteArs_(false);
  if (!n) { Logger.log('No hay comprobantes en ARS en Movimientos.'); return; }
  Logger.log(avisarComprobanteNtfy_(n, tasaNetaActual_(), true) ? 'Tarjeta enviada: ' + n.nombre + ' · ' + n.id
                                                                 : 'No se envió (¿falta NTFY_TOPIC?)');
}

/**
 * Para correr a mano desde el editor: vuelve a mandar a ntfy la tarjeta (de verdad, sin 🧪) del comprobante en ARS
 * más reciente que sigue sin confirmar (LEIDO). Sirve cuando la tarjeta no llegó o el anuncio ya no está: el botón
 * "✅ Armar en Binance" elige el anuncio en el momento en que lo tocás.
 */
function reenviarTarjetaPendiente() {
  var n = ultimoComprobanteArs_(true);
  if (!n) { Logger.log('No hay comprobantes en ARS sin confirmar.'); return; }
  Logger.log(avisarComprobanteNtfy_(n, tasaNetaActual_(), false) ? 'Tarjeta reenviada: ' + n.nombre + ' · ' + n.hora
                                                                  : 'No se envió (mirá Debug_Errores, NTFY)');
}

/**
 * Lo mismo que reenviarTarjetaPendiente, desde el teléfono (telefono/reenviar_tarjeta.py, doPost con ORDENES_TOKEN).
 * data.cuantas (1 a 5): las últimas N sin confirmar (la más vieja primero, así la más nueva queda arriba).
 * Devuelve { ok, msg } para mostrarlo en Termux.
 */
function reenviarTarjetaWeb_(data) {
  var salida = function (obj) {
    return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
  };
  var token = propsBot_().getProperty('ORDENES_TOKEN');
  if (!token || data.token !== token) return salida({ error: 'no autorizado' });
  try {
    var cuantas = Math.max(1, Math.min(5, Number(data.cuantas) || 1));
    var lista = ultimosComprobantesArs_(true, cuantas).reverse();
    if (!lista.length) return salida({ ok: false, msg: 'No hay comprobantes en ARS sin confirmar.' });
    var tasa = tasaNetaActual_(), malas = 0;
    var lineas = lista.map(function (n) {
      // lo calculado se vuelve a calcular (con lo último de la charla); lo que decidiste vos en la página, no
      try { if (!esTuya_(n.id)) CacheService.getScriptCache().remove('REPARTO_' + n.id); } catch (e) { /* sin caché */ }
      var ok = avisarComprobanteNtfy_(n, tasa, false);
      if (!ok) malas++;
      return (ok ? '' : '(no salió) ') + nombreTarjeta_(n.nombre) + ' · ' + fmtEntero_(n.monto) + ' ARS · ' + n.hora;
    });
    if (malas === lista.length) return salida({ ok: false, msg: 'ntfy no la aceptó (mirá Debug_Errores, NTFY)' });
    return salida({ ok: !malas, msg: (lista.length === 1 ? 'Tarjeta reenviada: ' : 'Tarjetas reenviadas:\n') + lineas.join('\n') });
  } catch (e) {
    logError_('NTFY_REENVIAR', e.message || e);
    return salida({ error: String(e.message || e) });
  }
}

/** Manda un link al tema de comandos (lo escucha telefono/escuchar_ntfy.py). */
function mandarAlTelefono_(link) {
  return publicarNtfy_({ topic: CONFIG.NTFY_TOPIC + '-cmd', message: link });
}

/**
 * El botón "✅ Armar en Binance" (doGet ?p2p=armar&id=…&k=…): busca el comprobante, elige el anuncio ahora (misma
 * lógica que la pre-orden: textoAnuncio_ → prepararOrdenP2P_) y manda el link al teléfono. Avisa en ntfy qué eligió.
 */
function armarDesdeNtfy_(id, parte) {
  parte = Number(parte) || 0;
  var sec = secuenciaRecorrido_(id, parte);   // 21/12: todo este recorrido en UNA notificación                                 // 24_Reparto.gs: solo esa parte del reparto
  var cache = CacheService.getScriptCache();
  if (cache.get('ARMAR_' + id + (parte ? '_' + parte : ''))) return 'ya estaba armando';
  cache.put('ARMAR_' + id + (parte ? '_' + parte : ''), '1', ARMAR_BLOQUEO_S);
  try {
    var f = filaPorId_(hojaMovimientos_(), id);
    if (!f) {
      avisarNtfy_('No encontré el comprobante', String(id), { secuencia: sec, prioridad: 4, tags: ['warning'] });
      return 'no encontrado';
    }
    var d = f.datos;
    var nombre = String(d[C.NOMBRE - 1] || d[C.TELEFONO - 1]), monto = Number(d[C.MONTO - 1]) || 0;
    if (String(d[C.MONEDA - 1]).trim().toUpperCase() !== 'ARS' || !(monto > 0)) {
      avisarNtfy_('No es un comprobante en ARS', nombreTarjeta_(nombre), { secuencia: sec, prioridad: 4, tags: ['warning'] });
      return 'no ARS';
    }
    var sug = destinoDelCliente_(nombre, id);                 // la cuenta del cliente (o la que elegiste en la página)
    var junto = parte ? null : repartoDe_(id);
    if (junto && junto.con) {
      avisarNtfy_('No lo armo · ' + nombreTarjeta_(nombre), 'Va junto con la de ' + horaComprobante_(junto.con) + ': armalo desde esa tarjeta',
                  { secuencia: sec, prioridad: 4, tags: ['warning'] });
      return 'junto';
    }
    if (parte) {
      var pa = parteReparto_(id, parte);
      if (!pa) {
        avisarNtfy_('No encontré el pago ' + parte + ' · ' + nombreTarjeta_(nombre), 'Mirá la página de la pre-orden',
                    { secuencia: sec, prioridad: 4, tags: ['warning'] });
        return 'sin parte';
      }
      sug = { cuenta: pa.cuenta, motivo: 'reparto' };
      monto = pa.ars;
    }
    var saltados = [];   // 21/12: los que salteaste en la página de este comprobante (11_PreOrden.gs)
    try { saltados = JSON.parse(propsBot_().getProperty('SALTADOS_' + id) || '[]'); } catch (e) { saltados = []; }
    var texto = textoAnuncio_(monto, nombre, sug.cuenta, false, saltados, tasaComprobante_(id));
    var link = linkAnuncioDe_(texto);
    if (!link) {
      avisarNtfy_('Sin anuncio · ' + nombreTarjeta_(nombre), String(texto).slice(0, 300), { secuencia: sec, prioridad: 4, tags: ['warning'] });
      return 'sin anuncio';
    }
    // al teléfono va con el id y el botón FIN, para los avisos finales del recorrido ("🔁 Rearmar" / "✅ FIN")
    if (!mandarAlTelefono_(link + (link.indexOf('?') === -1 ? '?' : '&') + 'mov=' + encodeURIComponent(id) +
                           '&fin=' + encodeURIComponent(urlFin_(id)) + '&seq=' + sec + (parte ? '&parte=' + parte : ''))) {
      avisarNtfy_('No pude avisarle al teléfono', 'ntfy no aceptó el comando', { secuencia: sec, prioridad: 4, tags: ['warning'] });
      return 'ntfy falló';
    }
    var u = JSON.parse(propsBot_().getProperty('P2P_ULTIMA') || '{}');
    var reservas = String(texto).split('\n').filter(function (l) { return l.indexOf('🔁') === 0; })[0] || 'Sin reservas';
    var confianza = String(texto).split('\n').filter(function (l) { return l.indexOf('⭐') === 0; })[0] || '';
    avisarNtfy_('Armando' + (parte ? ' pago ' + parte : '') + ' · ' + (u.apodo || '?') + ' · ' + parametroLink_(link, 'monto') + ' Bs',
                'Precio ' + (u.precio || '?') + ' · ' + parametroLink_(link, 'pago') + '\n' + (confianza ? confianza + '\n' : '') +
                lineaDestino_(sug) + '\n' + reservas,
                { secuencia: sec, prioridad: 2, tags: ['hourglass'] });
    return 'ok';
  } catch (e) {
    logError_('NTFY_ARMAR', id + ' | ' + (e.message || e));
    avisarNtfy_('Error al armar', String(e.message || e).slice(0, 200), { secuencia: sec, prioridad: 4, tags: ['warning'] });
    return 'error';
  }
}

// ==========================================
// PAGO MÓVIL POR MERCANTIL (botón "📲 Mercantil" de la tarjeta; el recorrido es mercantil_pago.py en el teléfono)
// ==========================================
var PM_BLOQUEO_S = 600;   // 10 min: un segundo toque no arma otro pago (desde el teléfono, "🔁 Reintentar" sí)

/** La cuenta sugerida del cliente es un Pago Móvil (lo paga mercantil_pago.py). */
function esPagoMovil_(sug) {
  return !!(sug && sug.cuenta && sug.cuenta.tipo === 'PM');
}

/** Mercantil la paga: Pago Móvil, o transferencia a una cuenta de 20 dígitos (mercantil_transferencia.py, 15/12). */
function pagaMercantil_(cuenta) {
  return !!cuenta && (cuenta.tipo === 'PM' || (cuenta.tipo === 'TRANSF' && /^01\d{18}$/.test(String(cuenta.numero || ''))));
}

/** El botón de Mercantil según la cuenta: "📲 PM Mercantil" o "🏦 Transf Mercantil" (en un reparto, "📲 PM 1"…). */
function botonMercantil_(cuenta, id, parte) {
  var pm = cuenta.tipo === 'PM';
  var label = parte ? (pm ? '📲 PM ' : '🏦 Transf ') + parte : (pm ? '📲 PM Mercantil' : '🏦 Transf Mercantil');
  return { action: 'http', label: label, url: urlPagarPm_(id, parte), method: 'GET', clear: false };
}

/** Bs a pagar: monto en ARS × tasa neta, redondeado arriba a la centena (igual que el monto del link de Binance). */
function montoBsPm_(montoArs, id) {
  return bsAEnviar_(montoArs, id ? tasaComprobante_(id) : tasaNetaActual_());
}

/** El comprobante en ARS y su Pago Móvil, o { error } con el motivo. */
function pagoMovilDe_(id, parte) {
  var f = filaPorId_(hojaMovimientos_(), id);
  if (!f) return { error: 'No encontré el comprobante ' + id };
  var d = f.datos, nombre = String(d[C.NOMBRE - 1] || d[C.TELEFONO - 1]), monto = Number(d[C.MONTO - 1]) || 0;
  if (String(d[C.MONEDA - 1]).trim().toUpperCase() !== 'ARS' || !(monto > 0)) {
    return { error: 'No es un comprobante en ARS', nombre: nombre };
  }
  var sug = destinoDelCliente_(nombre, id), partes = 0;
  var junto = parte ? null : repartoDe_(id);
  if (junto && junto.con) return { error: 'Va junto con la de ' + horaComprobante_(junto.con) + ': pagala desde esa tarjeta', nombre: nombre };
  if (parte) {                                                 // 24_Reparto.gs
    var r = repartoDe_(id);
    var pa = r && r.partes && r.partes[parte - 1];
    if (!pa) return { error: 'No encontré el pago ' + parte + ' del reparto', nombre: nombre };
    sug = { cuenta: pa.cuenta, motivo: 'reparto' };
    monto = pa.ars;
    partes = r.partes.length;
  }
  if (!pagaMercantil_(sug && sug.cuenta)) {
    return { error: sug && sug.cuenta ? 'Esa cuenta no la puedo pagar por Mercantil' : 'No tengo los datos de cuenta del cliente',
             nombre: nombre, sug: sug };
  }
  return { nombre: nombre, montoArs: monto, bs: montoBsPm_(monto, id), sug: sug, partes: partes };
}

/**
 * El botón "📲 Mercantil" (doGet ?p2p=pm&id=…&k=…): le manda al teléfono "mercantil <id>" (sin datos del cliente:
 * ntfy.sh es público) y avisa qué va a pagar. El teléfono pide los datos con datosPagoMovil_.
 */
function pagarPmDesdeNtfy_(id, parte) {
  parte = Number(parte) || 0;
  var sec = secuenciaRecorrido_(id, parte);   // 21/12: todo este recorrido en UNA notificación
  var cache = CacheService.getScriptCache(), llave = 'PAGARPM_' + id + (parte ? '_' + parte : '');
  try {
    var p = pagoMovilDe_(id, parte);
    // 18/12: el segundo toque se frena solo si es a la MISMA cuenta. Si cambió (llegó la tarjeta nueva con los datos
    // que mandó el cliente), va: el teléfono igual no paga dos veces el mismo comprobante (~/.mercantil_pagados).
    var destino = !p.error && p.sug && p.sug.cuenta ? String(p.sug.cuenta.clave || p.sug.cuenta.numero) : '';
    var antes = cache.get(llave);
    if (antes && (antes === '1' || antes === destino)) {
      avisarNtfy_('Mercantil: ya lo mandé al teléfono', 'Hace menos de 10 min, a la misma cuenta. Si se frenó, usá "🔁 Reintentar" de su aviso.',
                  { prioridad: 3, tags: ['hourglass'] });
      return 'ya estaba';
    }
    if (p.error) {
      avisarNtfy_('Mercantil: no lo armo · ' + nombreTarjeta_(p.nombre || id), p.error + (p.sug ? '\n' + lineaDestino_(p.sug) : ''),
                  { secuencia: sec, prioridad: 4, tags: ['warning'] });
      return 'no';
    }
    if (!mandarAlTelefono_('mercantil ' + id + (parte ? '#' + parte : ''))) {
      avisarNtfy_('No pude avisarle al teléfono', 'ntfy no aceptó el comando', { secuencia: sec, prioridad: 4, tags: ['warning'] });
      return 'ntfy falló';
    }
    cache.put(llave, destino || '1', PM_BLOQUEO_S);
    avisarNtfy_('Mercantil' + (parte ? ' pago ' + parte + ' de ' + p.partes : '') + ' · ' + nombreTarjeta_(p.nombre) + ' · ' + fmtEntero_(p.bs) + ' Bs',
                fmtEntero_(p.montoArs) + ' ARS · ' + lineaDestino_(p.sug) + '\nEl teléfono arma el pago: la plata sale con tu huella.',
                { secuencia: sec, prioridad: 2, tags: ['hourglass'] });
    return 'ok';
  } catch (e) {
    logError_('NTFY_PM', id + ' | ' + (e.message || e));
    avisarNtfy_('Error al armar el pago por Mercantil', String(e.message || e).slice(0, 200), { secuencia: sec, prioridad: 4, tags: ['warning'] });
    return 'error';
  }
}

/**
 * 23/12: doPost {datosCuenta: "MOV-…" o "MOV-…#2", token}: los datos de la cuenta destino en líneas (como COPIAR de la
 * página), para que binance_orden.py los deje en el portapapeles al armar la orden. Por el Apps Script, nunca por ntfy.
 */
function datosCuentaWeb_(data) {
  var salida = function (obj) {
    return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
  };
  var token = propsBot_().getProperty('ORDENES_TOKEN');
  if (!token || data.token !== token) return salida({ error: 'no autorizado' });
  try {
    var pedido = String(data.datosCuenta).split('#'), id = pedido[0], parte = Number(pedido[1]) || 0;
    var c = null;
    if (parte) {
      var pa = parteReparto_(id, parte);                      // 24_Reparto.gs
      c = pa && pa.cuenta;
    } else {
      var f = filaPorId_(hojaMovimientos_(), id);
      if (f) c = destinoDelCliente_(String(f.datos[C.NOMBRE - 1] || f.datos[C.TELEFONO - 1]), id).cuenta;
    }
    if (!c) return salida({ error: 'sin cuenta' });
    return salida({ ok: true, texto: lineasCuenta_(c).join('\n') });
  } catch (e) {
    logError_('DATOS_CUENTA', e.message || e);
    return salida({ error: String(e.message || e) });
  }
}

/**
 * Lo llama doPost cuando el teléfono manda {pagoMovil: id, token}: los datos para mercantil_pago.py. Viajan por el
 * Apps Script (con ORDENES_TOKEN) y no por ntfy.
 */
function datosPagoMovil_(data) {
  var salida = function (obj) {
    return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
  };
  var token = propsBot_().getProperty('ORDENES_TOKEN');
  if (!token || data.token !== token) return salida({ error: 'no autorizado' });
  try {
    var pedido = String(data.pagoMovil).split('#'), id = pedido[0], parte = Number(pedido[1]) || 0;   // "MOV-…#2"
    var p = pagoMovilDe_(id, parte);
    if (p.error) return salida({ error: p.error });
    var c = p.sug.cuenta;
    var d = { ok: true, id: id, nombre: nombreTarjeta_(p.nombre), tipo: c.tipo, partes: p.partes,
              cedula: String(c.cedula).replace(/\D/g, '').replace(/^0+/, ''), banco: c.banco, monto: p.bs, fin: urlFin_(id) };
    if (c.tipo === 'PM') d.telefono = c.numero;
    else { d.cuenta = c.numero; d.titular = camposCuenta_(c)[4]; }   // mercantil_transferencia.py (sin frases como titular)
    return salida(d);
  } catch (e) {
    logError_('PM_DATOS', e.message || e);
    return salida({ error: String(e.message || e) });
  }
}
