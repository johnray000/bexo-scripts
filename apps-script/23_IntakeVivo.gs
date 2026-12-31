// ==========================================
// MÓDULO 23: INTAKE EN VIVO — registra cada tanda y te propone la respuesta en ntfy
//
// - Con cada mensaje de un cliente, doPost (2_Recepcion) llama a agendarIntake_: un activador de una sola vez
//   (como la lectura de 90 s) corre intakePorMensaje a los 75 s y evalúa las tandas del Buffer que ya se cerraron
//   (60 s sin mensajes nuevos). processBuffer (cada 12 h) no tiene nada que ver.
//   doPost llama a registrarMensajeTuyo_ con cada mensaje tuyo.
// - Todo queda en la hoja Intake (cliente y vos), para comparar lo sugerido con lo que contestaste.
// - Si la sugerencia trae tasa, cálculo, alias o disponibilidad, llega a ntfy como borrador con "📤 Enviar".
//   Nada sale sin tu toque. La foto no genera borrador: la tarjeta del comprobante trae "💬 Ok fino".
// - Columna Cuenta: cómo entendió la cotización ("40 $ × 1.000 (tasa del cliente) = 40.000 Bs → 69.000 pesos").
// - Lunes 9 h: resumenIntake manda a ntfy los aciertos y los cálculos que no coincidieron con los tuyos.
// - Propiedad INTAKE_MODO: 'borrador' (por defecto), 'registro' (solo la hoja) o 'apagado'.
// Usa: respuestaIntake_, tasasIntake_, FRASES_JOHN (22), sendWhatsAppMessage_ (3), avisarNtfy_, nombreTarjeta_ (21),
//      claveNext_ (9), filaPorId_, hojaMovimientos_, C (4), DIR_SHEET (1).
// Pruebas: node pruebas/probar_intake_vivo_appscript.js
// ==========================================

var INTAKE_HOJA = 'Intake';
var INTAKE_ENCABEZADOS = ['Fecha', 'Teléfono', 'Nombre', 'Quién', 'Texto', 'Foto', 'Intenciones', 'Sugerido', 'Tipos', 'A mano', 'Cuenta'];
var INTAKE_SUGERENCIA_SEG = 6 * 3600;            // el botón "Enviar" sirve 6 h
var INTAKE_TIPOS_BORRADOR = ['tasa', 'calculo', 'alias', 'disponible'];
var INTAKE_BORRADOR_MAX_MIN = 10;   // una tanda más vieja (p. ej. el Buffer atrasado) se registra pero no genera borrador

function modoIntake_() {
  return String(propsBot_().getProperty('INTAKE_MODO') || 'borrador').toLowerCase();
}

function hojaIntake_() {
  var ss = SpreadsheetApp.getActiveSpreadsheet(), sh = ss.getSheetByName(INTAKE_HOJA);
  if (!sh) {
    sh = ss.insertSheet(INTAKE_HOJA);
    sh.appendRow(INTAKE_ENCABEZADOS);
    sh.getRange(1, 1, 1, INTAKE_ENCABEZADOS.length).setFontWeight('bold');
    sh.setFrozenRows(1);
  } else if (sh.getLastColumn() < INTAKE_ENCABEZADOS.length) {          // hoja vieja: suma la columna Cuenta
    try { sh.getRange(1, INTAKE_ENCABEZADOS.length).setValue(INTAKE_ENCABEZADOS[INTAKE_ENCABEZADOS.length - 1]).setFontWeight('bold'); } catch (e) {}
  }
  return sh;
}

// ---------- estado de cada chat (lo que ya dijiste) ----------
var INTAKE_CIERRE_CAPTURA_MIN = 60;   // tu capture + 1 h sin otro capture ni "Falta…" = operación cerrada

function estadoChat_(tel) {
  var est;
  try { est = JSON.parse(propsBot_().getProperty('IK_' + tel) || '{}'); } catch (e) { est = {}; }
  // Cierre por silencio: tu último capture es de esta operación (posterior a su inicio), pasó 1 h y no hubo un
  // "Falta…" tuyo después. En tus chats, 9 de cada 10 captures que siguen a otro llegan dentro de los 45 min.
  var inicio = Math.max(est.enProceso || 0, est.foto || 0);
  if (inicio && est.ultCaptura >= inicio && Date.now() - est.ultCaptura > INTAKE_CIERRE_CAPTURA_MIN * 60e3 &&
      !((est.ultFalta || 0) > est.ultCaptura)) {
    est.enProceso = 0; est.foto = 0;
  }
  return est;
}
function guardarEstadoChat_(tel, est) {
  propsBot_().setProperty('IK_' + tel, JSON.stringify(est));
  limpiarPropiedadesSiToca_();   // 6_Mantenimiento.gs: borra de Estado_Bot los IK_ de chats quietos hace 2 días
}

// Tus despedidas: un mensaje tuyo que EMPIEZA con una de estas cierra la operación, aunque siga ("Listo, un abrazo!
// 🙌🏼 y mañana te paso lo otro"). Sin importar emojis, mayúsculas, tildes ni signos. "Listo" solo o "listo, ahí te
// mando…" no cierran. Sacadas de tus chats (ago-nov): Listo mí pana 85 veces, Listo un abrazo 77, que estes 13, Quedó 5.
var FRASES_CIERRE = [
  'Listo mí pana 👍🏼',
  'Listo que estes muy bien! 👍🏻',
  'Quedó Listo, saludos! 👋🏻',
  'Listo, un abrazo! 🙌🏼'
];

function soloLetrasIntake_(t) {
  return normIntake_(t).replace(/[^a-z0-9ñ ]/g, ' ').replace(/\s+/g, ' ').trim();
}

function esDespedidaIntake_(texto) {
  var t = soloLetrasIntake_(texto);
  return !!t && FRASES_CIERRE.some(function (f) { var p = soloLetrasIntake_(f); return t === p || t.indexOf(p + ' ') === 0; });
}

/** Qué fue tu mensaje (las mismas categorías que la repetición de pruebas). */
function tipoTuyo_(texto, media) {
  var t = normIntake_(texto);
  if (!t) return media ? 'foto' : '';
  if (/te aviso apenas tenga/.test(t)) return 'en_proceso';
  if (esDespedidaIntake_(texto)) return 'cierre';
  if (/^falta\b/.test(t)) return 'falta';
  if (/^0[.,]\d{2,3}$/.test(t)) return 'tasa';
  if (/^[\d.,]+ ?(mil )?(pesos|bs|bolivares|dolares|\$)/.test(t)) return 'calculo';
  if (/^john\.|alias/.test(t)) return 'alias';
  if (/disponibilidad|^si dale/.test(t)) return 'disponible';
  if (/^(hola|buen ?dia|buen[oa]s|bien dia|que tal)/.test(t)) return 'saludo';
  return 'otro';
}

/** Número del chat en un mensaje tuyo (el destinatario, no vos). */
function telefonoChat_(payload) {
  var d = payload._data || {}, info = d.Info || d.info || {}, key = d.key || {};
  var cands = [info.Chat, info.RecipientAlt, payload.to, payload.from, key.remoteJid, key.remoteJidAlt];
  for (var i = 0; i < cands.length; i++) {
    var c = String(cands[i] || '');
    if (c.indexOf('@s.whatsapp.net') !== -1 || c.indexOf('@c.us') !== -1) {
      var n = c.replace(/@.*/, '').replace(/\D/g, '');
      if (n && n !== String(MI_TELEFONO)) return n;
    }
  }
  for (var j = 0; j < cands.length; j++) {
    var lid = String(cands[j] || '');
    if (lid.indexOf('@lid') !== -1 && typeof numeroDeLid_ === 'function') { var pn = numeroDeLid_(lid); if (pn) return pn; }
  }
  return '';
}

/** Nombre del Directorio para ese teléfono (últimos 8 dígitos), o '' si no es cliente. Se guarda 10 min. */
function clienteDelDirectorio_(tel) {
  var cache = CacheService.getScriptCache(), k = 'ik_dir_' + tel, c = cache.get(k);
  if (c !== null) return c;
  var nombre = '', sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(DIR_SHEET);
  if (sh) {
    var datos = sh.getDataRange().getValues(), fin = String(tel).replace(/\D/g, '').slice(-8);
    for (var i = 1; i < datos.length && fin.length === 8; i++) {
      if (String(datos[i][0]).replace(/\D/g, '').slice(-8) === fin) { nombre = String(datos[i][1]); break; }
    }
  }
  cache.put(k, nombre, 600);
  return nombre;
}

/** doPost → cada mensaje tuyo. Solo chats de clientes. */
function registrarMensajeTuyo_(payload) {
  if (payload.hasMedia === true) {              // ¿es el capture de una venta? (29_CaptureCliente.gs)
    try { anotarFotoTuya_(payload); } catch (e) { logError_('CAPTURE_CLIENTE', e.message || e); }
  }
  if (modoIntake_() === 'apagado') return;
  var tel = telefonoChat_(payload);
  if (!tel) return;
  var nombre = clienteDelDirectorio_(tel);
  if (!nombre) return;
  var texto = payload.body || '', media = payload.hasMedia === true, tipo = tipoTuyo_(texto, media), ahora = Date.now();
  var est = estadoChat_(tel);
  est.ultJohn = ahora;
  if (tipo === 'saludo') est.ultSaludo = ahora; else est.ultRespuesta = ahora;
  if (tipo === 'en_proceso') { est.enProceso = ahora; est.foto = 0; }
  // cierres: tu despedida (ya), tu capture + 1 h de silencio (ver estadoChat_) o FIN
  if (tipo === 'cierre') { est.enProceso = 0; est.foto = 0; }
  if (media) est.ultCaptura = ahora;
  if (tipo === 'falta') est.ultFalta = ahora;
  guardarEstadoChat_(tel, est);
  hojaIntake_().appendRow([new Date(), tel, nombre, 'vos', texto || (media ? '[foto]' : ''), media, '', '', tipo, '']);
  // "bloqueada, que mande otra" cambia la cuenta del comprobante (24_Reparto.gs)
  if (!media) { try { revisarOperacionesDe_(tel); } catch (e) { logError_('REPARTO', e.message || e); } }
}

var INTAKE_ESPERA_SEG = 75;   // la tanda se cierra a los 60 s (WINDOW_SEC) sin mensajes nuevos

/** doPost → mensaje de un cliente. Rápido: solo agenda (si no hay ya uno en camino). */
function agendarIntake_(segundos) {
  try {
    if (modoIntake_() === 'apagado') return;
    var props = propsBot_();
    var mios = ScriptApp.getProjectTriggers().filter(function (t) { return t.getHandlerFunction() === 'intakePorMensaje'; });
    // 26/11: un activador que disparó contra una versión sin esta función quedó colgado y bloqueó el intake
    // 3 horas. Uno con más de 5 min ya debió correr: se borra y se agenda de nuevo.
    var agendado = Number(props.getProperty('IK_AGENDADO')) || 0;
    if (mios.length && Date.now() - agendado > 5 * 60e3) {
      mios.forEach(function (t) { ScriptApp.deleteTrigger(t); });
      logError_('INTAKE_AGENDAR', 'Activador colgado (' + Math.round((Date.now() - agendado) / 60e3) + ' min): se agenda de nuevo');
      mios = [];
    }
    if (!mios.length) {
      ScriptApp.newTrigger('intakePorMensaje').timeBased().after((segundos || INTAKE_ESPERA_SEG) * 1000).create();
      props.setProperty('IK_AGENDADO', String(Date.now()));
    }
  } catch (e) {
    logError_('INTAKE_AGENDAR', e.message || e);
  }
}

/** La corre el activador de una sola vez. Evalúa cada tanda cerrada una sola vez; si queda alguna abierta, se reagenda. */
function intakePorMensaje() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'intakePorMensaje') ScriptApp.deleteTrigger(t);
  });
  var sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(BUFFER_SHEET);
  if (!sh) return;
  var datos = sh.getDataRange().getValues(), ahora = Date.now(), cache = CacheService.getScriptCache(), abierta = 0;
  for (var i = 1; i < datos.length; i++) {
    var f = datos[i], fecha = new Date(f[3]), edad = (ahora - fecha.getTime()) / 1000;
    if (String(f[7]).toUpperCase() !== 'TRUE' || !(edad >= 0) || edad > 3600) continue;   // clientes, última hora
    if (edad <= WINDOW_SEC) { abierta = Math.max(abierta, WINDOW_SEC - edad); continue; }   // todavía puede crecer
    var clave = 'ikev_' + f[0] + '_' + fecha.getTime();
    if (cache.get(clave)) continue;
    cache.put(clave, '1', 21600);
    try { registrarTandaIntake_(String(f[0]), String(f[1]), String(f[2]), String(f[6]).toUpperCase() === 'TRUE', true, fecha); }
    catch (e) { logError_('INTAKE_TANDA', e.message || e); }
  }
  if (abierta) agendarIntake_(Math.ceil(abierta) + 15);
  try { asegurarResumenSemanalIntake_(); } catch (e) { logError_('INTAKE_SEMANAL', e.message || e); }
}

/** Lo que el armado de respuesta necesita saber del chat: tasas, hora, si ya saludaste, si hay operación en curso. */
function ctxIntake_(est) {
  var ahora = Date.now(), H = 3600e3;
  return {
    tasas: tasasIntake_(), hora: Number(Utilities.formatDate(new Date(), 'GMT-3', 'H')),
    yaSaludo: ahora - (est.ultSaludo || 0) < 6 * H || ahora - (est.ultJohn || 0) < 2 * H,
    enProceso: ahora - (est.enProceso || 0) < 12 * H,
    fotoPendiente: ahora - (est.foto || 0) < 3 * H
  };
}

/**
 * Audio transcripto (25_NotasDeVoz.gs, cuando le reaccionás con ✍️): el texto pasa por el mismo armado de respuesta
 * que un mensaje escrito. Queda en la hoja Intake como "cliente" con 🎙️ adelante. Como el ✍️ lo pediste vos, no se
 * frena por "ya contestaste" ni por audio viejo. Devuelve {r, id}: id es para el botón "📤 Enviar" (null si no hay
 * nada para mandar o INTAKE_MODO no es 'borrador'), o null si no es cliente o el intake está apagado.
 */
function respuestaAudioIntake_(tel, nombre, texto) {
  var modo = modoIntake_();
  tel = String(tel || '').replace(/\D/g, '');
  if (modo === 'apagado' || !tel || !clienteDelDirectorio_(tel)) return null;
  var r = respuestaIntake_(texto, false, ctxIntake_(estadoChat_(tel)));
  hojaIntake_().appendRow([new Date(), tel, nombre, 'cliente', '🎙️ ' + texto, false, r.intenciones.join(' '),
                           r.mensajes.join(' | '), r.tipos.join(' '), r.manual ? (r.motivo || 'sí') : '', r.explica || '']);
  var id = modo === 'borrador' && r.mensajes.length ? guardarSugerenciaIntake_(tel, nombre, r) : null;
  return { r: r, id: id };
}

/** Una tanda del cliente que se cerró (la llama intakePorMensaje). */
function registrarTandaIntake_(tel, nombre, texto, media, esCliente, fecha) {
  var modo = modoIntake_();
  if (modo === 'apagado' || !esCliente) return null;
  var ahora = Date.now(), est = estadoChat_(tel), ctx = ctxIntake_(est);
  var r = respuestaIntake_(texto, media, ctx);
  if (media && !ctx.enProceso) { est.foto = ahora; guardarEstadoChat_(tel, est); }
  hojaIntake_().appendRow([fecha || new Date(), tel, nombre, 'cliente', texto, !!media, r.intenciones.join(' '),
                           r.mensajes.join(' | '), r.tipos.join(' '), r.manual ? (r.motivo || 'sí') : '', r.explica || '']);
  // 24_Reparto.gs: qué cuenta va con cada comprobante (una, corrección o reparto); reenvía la tarjeta si cambió
  try { revisarOperacionesDe_(tel); } catch (e) { logError_('REPARTO', e.message || e); }
  // ¿ya contestaste vos (algo más que un saludo) mientras la tanda esperaba? entonces no hace falta borrador
  var yaContestaste = (est.ultRespuesta || 0) > new Date(fecha || 0).getTime();
  var vieja = fecha && ahora - new Date(fecha).getTime() > INTAKE_BORRADOR_MAX_MIN * 60e3;
  // también avisa una cotización que quedó para revisar (tasa rara del cliente), aunque no haya nada para mandar
  var util = r.tipos.some(function (t) { return INTAKE_TIPOS_BORRADOR.indexOf(t) !== -1; }) || (r.pedido && r.explica);
  if (modo === 'borrador' && !yaContestaste && !vieja && util) {
    avisarBorradorIntake_(tel, nombre, texto, r);
  }
  return r;
}

/** Texto del cliente para ntfy, sin datos completos: los números largos quedan tapados. */
function textoCortoIntake_(t) {
  var s = String(t || '').replace(/\[mensaje sin texto\]/gi, '📷').replace(/\s*\n\s*/g, ' / ')
    .replace(/\d[\d\s.\-]{5,}\d/g, '•••');
  return s.length > 140 ? s.slice(0, 139) + '…' : s;
}

function urlIntake_(accion, id) {
  var base = propsBot_().getProperty('WEBAPP_URL') || ScriptApp.getService().getUrl();
  return base + '?intake=' + accion + '&id=' + encodeURIComponent(id) + '&k=' + claveNext_();
}

/** Guarda lo sugerido para el botón "📤 Enviar" (6 h, un solo uso). Devuelve el id. */
function guardarSugerenciaIntake_(tel, nombre, r) {
  var id = 'IK' + Date.now().toString(36) + Math.floor(Math.random() * 1e4).toString(36);
  CacheService.getScriptCache().put('iksug_' + id, JSON.stringify({ tel: tel, nombre: nombre, mensajes: r.mensajes, tipos: r.tipos }),
                                    INTAKE_SUGERENCIA_SEG);
  return id;
}

function avisarBorradorIntake_(tel, nombre, texto, r) {
  var id = guardarSugerenciaIntake_(tel, nombre, r);
  // la cuenta que hizo ("40 $ × 1.000 (tasa del cliente) = 40.000 Bs → 69.000 pesos") va a la vista, no al cliente
  var cuerpo = textoCortoIntake_(texto) + (r.explica ? '\n🧮 ' + r.explica : '') +
               (r.manual && r.motivo ? '\n⚠️ ' + r.motivo : '') +
               (r.mensajes.length ? '\n→ ' + r.mensajes.join('\n→ ') : '');
  return avisarNtfy_(nombreTarjeta_(nombre) + (r.manual ? ' · revisar' : ''), cuerpo,
                     { prioridad: 3, tags: ['speech_balloon'],
                       acciones: r.mensajes.length ? [{ action: 'http', label: '📤 Enviar', url: urlIntake_('enviar', id), method: 'GET', clear: true }] : [] });
}

/** Botón "📤 Enviar": manda los mensajes sugeridos por WhatsApp. Un solo uso. */
function enviarSugerenciaIntake_(id) {
  var cache = CacheService.getScriptCache(), k = 'iksug_' + id, s = cache.get(k);
  if (!s) return 'vencida o ya enviada';
  cache.remove(k);
  var sug = JSON.parse(s);
  sug.mensajes.forEach(function (m, i) { if (i) Utilities.sleep(700); sendWhatsAppMessage_(sug.tel, m); });
  var est = estadoChat_(sug.tel);
  est.ultJohn = est.ultRespuesta = Date.now();
  if (sug.tipos.indexOf('saludo') !== -1) est.ultSaludo = est.ultJohn;
  guardarEstadoChat_(sug.tel, est);
  return 'enviado';
}

/** Botón "✅ FIN": la operación de ese cliente queda cerrada para el intake. */
function cerrarOperacionIntake_(tel) {
  tel = String(tel || '').replace(/\D/g, '');
  if (!tel) return;
  var est = estadoChat_(tel);
  est.enProceso = 0; est.foto = 0;
  guardarEstadoChat_(tel, est);
}

/** Botón "💬 Ok fino" de la tarjeta del comprobante. id = ID de Movimientos. No se repite en la misma operación.
 *  pedirCuenta: botón "💬 Pedir cuenta" (sin datos en la Agenda): además manda "Confírmame a qué cuenta", una vez. */
function okFinoIntake_(id, pedirCuenta) {
  var f = filaPorId_(hojaMovimientos_(), id);
  if (!f) return 'no encontrado';
  var tel = String(f.datos[C.TELEFONO - 1] || '').replace(/\D/g, '');
  if (!tel) return 'sin teléfono';
  var est = estadoChat_(tel), ahora = Date.now(), dicho = ahora - (est.enProceso || 0) < 12 * 3600e3;
  var pedir = pedirCuenta && !(ahora - (est.pidioCuenta || 0) < 12 * 3600e3);
  if (dicho && !pedir) return 'ya estaba dicho';
  if (!dicho) sendWhatsAppMessage_(tel, FRASES_JOHN.en_proceso);
  if (pedir) { if (!dicho) Utilities.sleep(700); sendWhatsAppMessage_(tel, FRASES_JOHN.confirma_cuenta); est.pidioCuenta = ahora; }
  if (!dicho) { est.enProceso = ahora; est.foto = 0; }
  est.ultJohn = est.ultRespuesta = ahora;
  guardarEstadoChat_(tel, est);
  return 'enviado';
}

/** Ruta del doGet (9_P2P): ?intake=enviar|okfino&id=…&k=… */
function rutaIntake_(p) {
  var id = String(p.id || '');
  var r = p.intake === 'enviar' ? enviarSugerenciaIntake_(id)
        : p.intake === 'okfino' ? okFinoIntake_(id, false)
        : p.intake === 'cuenta' ? okFinoIntake_(id, true) : 'acción desconocida';
  return ContentService.createTextOutput(r);
}

// ---------- cuánto acierta (hoja Intake) ----------
var INTAKE_TIPOS_MEDIDOS = ['saludo', 'disponible', 'tasa', 'calculo', 'alias', 'en_proceso'];

/**
 * Compara lo sugerido para cada tanda del cliente con lo que contestaste vos en los 30 min siguientes (filas "vos"),
 * igual que la repetición de pruebas. filas = la hoja Intake (con encabezado). Devuelve los números.
 */
function medirIntake_(filas, dias, ahora) {
  ahora = ahora || Date.now();
  var desde = ahora - dias * 86400e3, r = { tandas: 0, vos: 0, aMano: {}, sinRespuesta: 0, tipos: {}, calculos: [] };
  INTAKE_TIPOS_MEDIDOS.forEach(function (t) { r.tipos[t] = { ok: 0, falto: 0, sobro: 0 }; });
  var fecha = function (v) { return v instanceof Date ? v.getTime() : fechaIntake_(v); };
  var datos = filas.slice(1).filter(function (f) { return fecha(f[0]) >= desde; });
  datos.forEach(function (f, i) {
    if (f[3] === 'vos') { r.vos++; return; }
    if (f[3] !== 'cliente') return;
    r.tandas++;
    if (f[9]) r.aMano[f[9]] = (r.aMano[f[9]] || 0) + 1;
    var t0 = fecha(f[0]), tuyos = {}, hubo = false, tuCalculo = '';
    for (var j = i + 1; j < datos.length; j++) {
      var g = datos[j];
      if (String(g[1]) !== String(f[1])) continue;
      if (fecha(g[0]) - t0 > 30 * 60e3) break;
      if (g[3] === 'cliente') break;                 // el cliente volvió a escribir: lo que sigue es otra tanda
      if (g[3] === 'vos') { hubo = true; tuyos[g[8]] = true; if (g[8] === 'calculo' && !tuCalculo) tuCalculo = String(g[4]); }
    }
    if (!hubo) { r.sinRespuesta++; return; }        // sin tu respuesta registrada no se puede comparar
    var sug = String(f[8] || '').split(' ');
    INTAKE_TIPOS_MEDIDOS.forEach(function (t) {
      var s = sug.indexOf(t) !== -1, v = !!tuyos[t];
      if (s && v) r.tipos[t].ok++; else if (v) r.tipos[t].falto++; else if (s) r.tipos[t].sobro++;
    });
    // cálculos: los que hiciste vos y el bot no, o con otro número (±3 %). Cada uno es un caso para las pruebas.
    if (tuCalculo) {
      var calcs = String(f[7] || '').split(' | ').filter(function (m) { return /^[\d.,]+ ?(pesos|bs)/i.test(m); });
      var sugerido = calcs.join(' / ');                     // BCV y euro: vale si coincide con cualquiera
      if (!calcs.some(function (c) { return mismoCalculoIntake_(c, tuCalculo); })) {
        r.calculos.push({ fecha: f[0], nombre: String(f[2] || ''), texto: String(f[4] || ''), bot: sugerido, vos: tuCalculo, cuenta: String(f[10] || '') });
      }
    }
  });
  return r;
}

/** "69.000 pesos" y "69.200 pesos argentinos": misma moneda y a menos de 3 %. */
function mismoCalculoIntake_(a, b) {
  var n = function (s) { return Number((String(s).match(/\d[\d.]*(,\d+)?/) || ['0'])[0].replace(/\./g, '').replace(',', '.')); };
  var u = function (s) { return /^[\d.,\s]+(mil )?(bs|bolivares)/i.test(String(s).trim()) ? 'bs' : 'pesos'; };
  var x = n(a), y = n(b);
  return u(a) === u(b) && y > 0 && Math.abs(x - y) / y <= 0.03;
}

/** "26/11/2026 14:39:03" (como lo muestra la hoja) → ms. */
function fechaIntake_(v) {
  var m = String(v).match(/(\d{1,2})\/(\d{1,2})\/(\d{4})\s+(\d{1,2}):(\d{2})(?::(\d{2}))?/);
  if (!m) { var d = new Date(v).getTime(); return isNaN(d) ? 0 : d; }
  return new Date(+m[3], +m[2] - 1, +m[1], +m[4], +m[5], +(m[6] || 0)).getTime();
}

function textoMedicionIntake_(r, dias) {
  var l = [r.tandas + ' tandas de clientes en ' + dias + ' días · ' + r.vos + ' mensajes tuyos registrados'];
  if (!r.vos) l.push('⚠️ No llegan tus mensajes: sin eso no se puede medir (vps/webhook_tus_mensajes.py aplicar).');
  else {
    l.push('Respuesta · acierta / faltó / sobró:');
    INTAKE_TIPOS_MEDIDOS.forEach(function (t) {
      var e = r.tipos[t];
      if (e.ok + e.falto + e.sobro) l.push('  ' + t + ': ' + e.ok + ' / ' + e.falto + ' / ' + e.sobro);
    });
    if (r.sinRespuesta) l.push(r.sinRespuesta + ' tandas sin respuesta tuya en 30 min (no cuentan)');
  }
  var m = Object.keys(r.aMano);
  if (m.length) l.push('A mano: ' + m.map(function (k) { return k + ' ' + r.aMano[k]; }).join(' · '));
  if (r.calculos && r.calculos.length) {
    l.push('', '🧮 Cálculos que el bot no hizo o hizo distinto (' + r.calculos.length + '). Pasale esta lista a Claude para sumarlos a las pruebas:');
    r.calculos.slice(0, 8).forEach(function (c) {
      l.push('• "' + textoCortoIntake_(c.texto) + '" → bot: ' + (c.bot || 'nada') + ' · vos: ' + c.vos);
    });
    if (r.calculos.length > 8) l.push('… y ' + (r.calculos.length - 8) + ' más (hoja Intake)');
  } else if (r.vos) l.push('🧮 Todos los cálculos coincidieron con los tuyos.');
  return l.join('\n');
}

/** Activador semanal (lunes 9 h) de resumenIntake. Se instala solo la primera vez que corre el intake. */
function asegurarResumenSemanalIntake_() {
  var props = propsBot_();
  if (props.getProperty('IK_RESUMEN_SEMANAL')) return;
  var hay = ScriptApp.getProjectTriggers().some(function (t) { return t.getHandlerFunction() === 'resumenIntake'; });
  if (!hay) ScriptApp.newTrigger('resumenIntake').timeBased().onWeekDay(ScriptApp.WeekDay.MONDAY).atHour(9).create();
  props.setProperty('IK_RESUMEN_SEMANAL', '1');
}

/** Lunes 9 h (activador) o desde el editor: manda a ntfy cómo viene el intake en los últimos 7 días. */
function resumenIntake() {
  var dias = 7, r = medirIntake_(hojaIntake_().getDataRange().getValues(), dias);
  var texto = textoMedicionIntake_(r, dias);
  Logger.log(texto);
  avisarNtfy_('Intake · últimos ' + dias + ' días', texto, { prioridad: 2, tags: ['bar_chart'] });
  return texto;
}
