// ==========================================
// MÓDULO 29: EL CAPTURE DEL PAGO AL CLIENTE (29/12, pedido de john)
// ==========================================
// Cuando Mercantil muestra el pago EXITOSO después de tu huella, el teléfono (mercantil_pago.py /
// mercantil_transferencia.py → capture_cliente.py) saca la captura y la manda acá con ORDENES_TOKEN:
//   doPost { captureCliente: 'MOV-…' (o 'MOV-…#2' en un reparto), imagen: base64 PNG, origen, token }
// y esto se la manda por WAHA al teléfono del cliente de ese comprobante. Con la pantalla roja de error el teléfono
// no manda nada. Una sola vez por comprobante (o por pago, en un reparto).
// 30/12: si el teléfono se queda sin respuesta (planilla lenta), pregunta { captureCliente, consultar: true } y recién
// reintenta si acá no hay nada empezado. En la caché: '1' = enviado · 'E<ms>' = enviando · 'D<ms>' = WAHA no contestó
// · 'M' = se lo mandó john a mano.
// 30/12 (john): si el capture ya se lo mandó él, no se repite. Con monto y desde (cuándo se creó la orden) se leen las
// fotos que él mandó a ese chat: es el capture si es un comprobante por esos Bs. Si no se puede leer, 'quiza' (el teléfono
// le pregunta). Las fotos llegan por el webhook (anotarFotoTuya_), sin consultarle nada al VPS; al chat se le pregunta una
// sola vez, justo antes de mandar.
//
// Prueba: probarCaptureCliente (29_CaptureCliente.gs) te manda a VOS (MI_TELEFONO) un cuadradito verde por el mismo
// camino. Si te llega, WAHA deja mandar fotos y el capture le va a llegar a los clientes.

var CAPTURE_REPETIDO_SEG = 6 * 3600;
// cuadradito verde de 96×96 para la prueba (no es de nadie)
var CAPTURE_PRUEBA_PNG = 'iVBORw0KGgoAAAANSUhEUgAAAGAAAABgCAIAAABt+uBvAAAAjklEQVR42u3QMQ0AAAgDsClBE8IQjQNOriZV0NQ0hygQJEiQIEGCBAlCkCBBggQJEiQIQYIECRIkSJAgBAkSJEiQIEGCBCFIkCBBggQJEoQgQYIECRIkSBCCBAkSJEiQIEGCECRIkCBBggQJQpAgQYIECRIkCEGCBAkSJEiQIEEIEiRIkCBBggQhSJCgPwuJ8CoO0y7WhwAAAABJRU5ErkJggg==';

function captureClienteWeb_(data) {
  var salida = function (obj) {
    return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
  };
  var token = propsBot_().getProperty('ORDENES_TOKEN');
  if (!token || data.token !== token) return salida({ error: 'no autorizado' });
  try {
    if (data.candidatos) return salida({ ok: true, clientes: clientesParaVenta_(Number(data.candidatos) || 0) });
    if (data.revisar) return salida(revisarCapture_(String(data.imagen || ''), Number(data.monto) || 0));
    var mov = String(data.captureCliente || ''), id = mov.split('#')[0];
    var clave = 'capt_' + mov.slice(0, 200), cache = CacheService.getScriptCache();
    var monto = Number(data.monto) || 0, desde = Number(data.desde) || 0;
    if (data.consultar) {
      var est = estadoCapture_(clave, id);
      if (est === 'nada' && monto && desde) est = captureAMano_(mov, telDeMov_(id), monto, desde, false) || 'nada';
      return salida({ ok: true, estado: est });
    }
    if (cache.get(clave) === '1') return salida({ ok: true, estado: 'ya enviado' });
    if (cache.get(clave) === 'M' && data.denuevo !== true) return salida({ ok: true, estado: 'a mano' });
    var f = filaPorId_(hojaMovimientos_(), id);
    if (!f) return salida({ error: 'no encontré el comprobante ' + id });
    var tel = String(f.datos[C.TELEFONO - 1] || '').replace(/\D/g, '');
    if (!tel) return salida({ error: 'el comprobante no tiene teléfono' });
    if (monto && desde && data.denuevo !== true && estadoCapture_(clave, id) === 'nada') {
      var aMano;
      try { aMano = captureAMano_(mov, tel, monto, desde, true); }
      catch (e) { return salida({ error: 'WhatsApp no contesta' }); }                  // no se mandó nada: se reintenta
      if (aMano) return salida({ ok: aMano === 'a mano', estado: aMano });
    }
    var ocupado = reservarCapture_(clave, id, data.denuevo === true);
    if (ocupado) return salida(ocupado === 'enviado' ? { ok: true, estado: 'ya enviado' } : { ok: false, estado: ocupado });
    var r;
    try {
      r = mandarImagenWaha_(tel, String(data.imagen || ''), 'capture.png');
    } catch (e) {                                                  // WAHA no contestó: puede haberla mandado igual
      cache.put(clave, 'D' + Date.now(), CAPTURE_REPETIDO_SEG);
      logError_('CAPTURE_CLIENTE', id + ' | WAHA no contestó: ' + (e.message || e));
      return salida({ ok: false, estado: 'duda' });
    }
    if (!r.ok) {
      cache.remove(clave);
      logError_('CAPTURE_CLIENTE', id + ' | ' + r.error);
      return salida({ error: r.error });
    }
    cache.put(clave, '1', CAPTURE_REPETIDO_SEG);
    anotarFotoDelBot_(tel, r.id);
    return salida({ ok: true, estado: 'enviado' });
  } catch (e) {
    logError_('CAPTURE_CLIENTE', e.message || e);
    return salida({ error: String(e.message || e) });
  }
}

var CAPTURE_CORRIDA_MS = 7 * 60e3;   // Google corta a los 6 min: un "enviando" más viejo quedó a medias

/** 'enviado' | 'enviando' | 'duda' (pudo haberle llegado o no) | 'nada' (no se mandó). */
function estadoCapture_(clave, id) {
  var cache = CacheService.getScriptCache(), x = String(cache.get(clave) || '');
  if (!x) return 'nada';
  if (x === '1') return 'enviado';
  if (x === 'M') return 'a mano';
  var desde = Number(x.slice(1));
  if (x.charAt(0) === 'E' && Date.now() - desde < CAPTURE_CORRIDA_MS) return 'enviando';
  if (!captureEnElChat_(id, desde)) return 'duda';
  cache.put(clave, '1', CAPTURE_REPETIDO_SEG);
  return 'enviado';
}

/** Marca "enviando" antes de mandar, de a uno: dos pedidos a la vez no le mandan la foto dos veces. '' si te toca. */
function reservarCapture_(clave, id, deNuevo) {
  var lock = LockService.getUserLock();                            // no el del script: ese lo usa el intake
  lock.waitLock(20000);
  try {
    var e = estadoCapture_(clave, id);
    if (e !== 'nada' && !((e === 'duda' || e === 'a mano') && deNuevo)) return e;
    CacheService.getScriptCache().put(clave, 'E' + Date.now(), CAPTURE_REPETIDO_SEG);
    return '';
  } finally { lock.releaseLock(); }
}

/** ¿WhatsApp muestra una foto nuestra en el chat del cliente, de cuando se mandó? Si no se puede saber, false. */
function captureEnElChat_(id, desdeMs) {
  try {
    var f = filaPorId_(hojaMovimientos_(), id), tel = f ? String(f.datos[C.TELEFONO - 1] || '').replace(/\D/g, '') : '';
    if (!tel) return false;
    var desde = Math.floor(desdeMs / 1000) - 5;
    var ms = escGet_('/api/default/chats/' + encodeURIComponent(tel + '@c.us') +                       // Escaner.gs
                     '/messages?limit=30&downloadMedia=false&filter.fromMe=true&filter.timestamp.gte=' + desde) || [];
    return ms.some(function (m) { return m.fromMe && m.hasMedia && m.timestamp >= desde && m.timestamp <= desde + 400; });
  } catch (e) { return false; }
}

function telDeMov_(id) {
  var f = filaPorId_(hojaMovimientos_(), id);
  return f ? String(f.datos[C.TELEFONO - 1] || '').replace(/\D/g, '') : '';
}

// --- las fotos que mandaste vos a un cliente ---
/** 'true_549…@c.us_3EB0AB…' → '3EB0AB…' (WAHA no escribe el id siempre igual) */
function idCorto_(id) {
  var p = String(id || '').split('_').filter(function (x) { return x.length > 5 && x.indexOf('@') === -1; });
  return p.length ? p[p.length - 1] : '';
}

function listaCache_(clave) {
  try { return JSON.parse(CacheService.getScriptCache().get(clave) || '[]'); } catch (e) { return []; }
}

function sumarACache_(clave, x) {
  CacheService.getScriptCache().put(clave, JSON.stringify(listaCache_(clave).concat([x]).slice(-15)), CAPTURE_REPETIDO_SEG);
}

/** doPost → registrarMensajeTuyo_ (23_IntakeVivo.gs): una foto que salió de tu WhatsApp (también las que manda el bot). */
function anotarFotoTuya_(payload) {
  var tel = telefonoChat_(payload);
  if (!tel || tel.length < 8 || !esComprobanteMedia_(payload)) return;                  // audios y videos, no
  sumarACache_('mias_' + tel.slice(-8), { id: String(payload.id || ''), ts: Number(payload.timestamp) || Math.floor(Date.now() / 1000),
                                          url: (payload.media || {}).url || '' });
}

function anotarFotoDelBot_(tel, id) {
  try { sumarACache_('bot_' + tel.slice(-8), { id: idCorto_(id), ms: Date.now() }); } catch (e) {}
}

/**
 * ¿Ya le mandaste vos el capture de ESTE pago? 'a mano' (una foto tuya, desde que se creó la orden, es un comprobante por
 * esos Bs), 'quiza' (hay una foto tuya que no se pudo leer) o ''. Una foto cuenta para una sola venta.
 * mirarChat: además le pregunta a WhatsApp, por si el webhook se cortó; si WhatsApp no contesta, tira error.
 */
function captureAMano_(mov, tel, monto, desde, mirarChat) {
  if (!tel) return '';
  var cache = CacheService.getScriptCache(), fin = tel.slice(-8), bot = listaCache_('bot_' + fin), fotos = {};
  if (mirarChat) {
    var ms = [];
    try {
      ms = escGet_('/api/default/chats/' + encodeURIComponent(tel + '@c.us') +
                   '/messages?limit=20&downloadMedia=false&filter.fromMe=true&filter.timestamp.gte=' + Math.floor(desde)) || [];
    } catch (e) { if (!/WAHA 4\d\d/.test(e.message || e)) throw e; }                    // 4xx: ese chat no se deja leer así
    ms.forEach(function (m) { if (m.fromMe && esComprobanteMedia_(m)) fotos[idCorto_(m.id)] = { id: m.id, ts: Number(m.timestamp), url: '' }; });
  }
  listaCache_('mias_' + fin).forEach(function (f) { fotos[idCorto_(f.id)] = f; });
  var claves = Object.keys(fotos).filter(function (k) {
    var f = fotos[k], de = cache.get('usada_' + k);
    return f.ts >= desde && (!de || de === mov) &&
      !bot.some(function (b) { return b.id ? b.id === k : Math.abs(b.ms / 1000 - f.ts) < 90; });
  }).sort(function (a, b) { return fotos[b].ts - fotos[a].ts; }).slice(0, 3);
  var dudosa = false;
  for (var i = 0; i < claves.length; i++) {
    var k = claves[i], leido = cache.get('leida_' + k);
    if (leido === null) {
      leido = leerFotoTuya_(tel, fotos[k]);
      cache.put('leida_' + k, leido, leido === '?' ? 300 : CAPTURE_REPETIDO_SEG);
    }
    if (leido === '?') { dudosa = true; continue; }
    if (leido === 'N' || Math.abs(Number(leido) - monto) > 1) continue;
    cache.put('usada_' + k, mov, CAPTURE_REPETIDO_SEG);
    cache.put('capt_' + mov.slice(0, 200), 'M', CAPTURE_REPETIDO_SEG);
    return 'a mano';
  }
  return dudosa ? 'quiza' : '';
}

/** El monto del comprobante que se ve en la foto, 'N' si no es un comprobante, '?' si no se pudo leer. */
function leerFotoTuya_(tel, f) {
  try {
    var url = f.url;
    if (!url) {
      var m = escGet_('/api/default/chats/' + encodeURIComponent(tel + '@c.us') + '/messages/' + encodeURIComponent(f.id) + '?downloadMedia=true');
      url = ((m || {}).media || {}).url;
    }
    if (!url) return '?';
    var r = UrlFetchApp.fetch(url, { headers: { 'X-Api-Key': WAHA_API_KEY }, muteHttpExceptions: true });
    if (r.getResponseCode() !== 200) return '?';
    var p = leerComprobante_(Utilities.base64Encode(r.getBlob().getBytes()));
    if (!p) return '?';
    if (!p.es_comprobante) return 'N';
    return Number(p.monto) > 0 ? String(Number(p.monto)) : '?';
  } catch (e) { return '?'; }
}

var CAPTURE_CANDIDATOS_HORAS = 12;

/**
 * Venta de Binance hecha a mano por esos Bs: ¿de qué cliente puede ser? Los comprobantes en ARS de las últimas 12 h a
 * los que no se les mandó capture, los de Bs más parecidos primero (hasta 3). Solo sugiere: elige john.
 */
function clientesParaVenta_(bs) {
  var d = hojaMovimientos_().getDataRange().getValues(), cache = CacheService.getScriptCache();
  var desde = Date.now() - CAPTURE_CANDIDATOS_HORAS * 3600e3, lista = [];
  for (var i = 1; i < d.length; i++) {
    var f = d[i], id = String(f[C.ID - 1] || ''), rec = f[C.RECIBIDO - 1], est = f[C.ESTADO - 1];
    if (!id || !(rec instanceof Date) || rec.getTime() < desde || est === E_DESC || est === E_DUPL) continue;
    if (String(f[C.MONEDA - 1]).trim().toUpperCase() !== 'ARS' || !(Number(f[C.MONTO - 1]) > 0)) continue;
    if (!String(f[C.TELEFONO - 1] || '').replace(/\D/g, '')) continue;
    if (cache.get('capt_' + id)) continue;
    lista.push({ id: id, nombre: nombreTarjeta_(f[C.NOMBRE - 1] || f[C.TELEFONO - 1]), ars: Number(f[C.MONTO - 1]), rec: rec });
  }
  lista.sort(function (a, b) { return b.rec - a.rec; });
  lista = lista.slice(0, 40);
  lista.forEach(function (x) { x.bs = bsAEnviar_(x.ars, tasaComprobante_(x.id)); });     // 9_P2P.gs
  lista.sort(function (a, b) { return Math.abs(a.bs - bs) - Math.abs(b.bs - bs) || b.rec - a.rec; });
  return lista.slice(0, 3).map(function (x) {
    return { id: x.id, nombre: x.nombre, bs: x.bs, hora: Utilities.formatDate(x.rec, Session.getScriptTimeZone(), 'HH:mm'),
             fin: urlFin_(x.id) };
  });
}

/** ¿La imagen que mandó el trader por el chat de Binance es un comprobante por esos Bs? No manda nada. */
function revisarCapture_(base64, monto) {
  var p = base64 ? leerComprobante_(base64) : null;                 // 4_LeerComprobantes.gs
  if (!p) return { error: 'no pude leerlo' };
  if (!p.es_comprobante) return { error: 'no es un comprobante' };
  var leido = Number(p.monto) || 0;
  if (!leido) return { error: 'no se ve el monto' };
  if (Math.abs(leido - monto) > 1) return { error: 'el capture dice Bs ' + leido + ' y la orden es de Bs ' + monto };
  return { ok: true };
}

/** Manda una foto (PNG o JPG en base64) por WAHA. { ok: true } o { ok: false, error: 'en palabras' }. */
function mandarImagenWaha_(tel, base64, nombre) {
  if (!base64 || base64.length < 100) return { ok: false, error: 'la foto llegó vacía' };
  var jpg = base64.slice(0, 4) === '/9j/';                          // el de Binance es JPG; el de Mercantil, PNG
  if (jpg) nombre = 'capture.jpg';
  var r = UrlFetchApp.fetch(WAHA_URL + '/api/sendImage', {
    method: 'post', contentType: 'application/json', muteHttpExceptions: true,
    headers: { 'X-Api-Key': WAHA_API_KEY },
    payload: JSON.stringify({ session: 'default', chatId: tel + '@c.us',
                              file: { mimetype: jpg ? 'image/jpeg' : 'image/png', filename: nombre || 'capture.png', data: base64 } })
  });
  var c = r.getResponseCode();
  if (c >= 200 && c < 300) {
    var id = '';
    try { var j = JSON.parse(r.getContentText()), x = j.id || (j.key || {}).id || ''; id = typeof x === 'object' ? x._serialized || x.id || '' : x; } catch (e) {}
    return { ok: true, id: id };
  }
  var txt = r.getContentText().slice(0, 300);
  if (/plus/i.test(txt)) return { ok: false, error: 'WAHA no deja mandar fotos en esta versión (' + c + ')' };
  return { ok: false, error: 'WAHA no lo aceptó (' + c + ' ' + txt.slice(0, 120) + ')' };
}

/** Prueba: te manda a vos (MI_TELEFONO) un cuadradito verde por el mismo camino que el capture. */
function probarCaptureCliente() {
  var r = mandarImagenWaha_(String(MI_TELEFONO).replace(/\D/g, ''), CAPTURE_PRUEBA_PNG, 'prueba.png');
  Logger.log(r.ok ? '✅ WAHA mandó la foto: fijate en tu WhatsApp (un cuadrado verde).' : '❌ ' + r.error);
  return r;
}
