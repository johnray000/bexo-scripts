// ==========================================
// 25_NotasDeVoz.gs — Transcribir solo los audios que vos elegís
// ==========================================
// 1. Llega un audio de quien sea (cliente o contacto común): doPost llama a guardarAudio_ y queda en Drive
//    (carpeta "Audios WhatsApp") y en la hoja Audios como GUARDADO. No avisa nada ni gasta nada.
// 2. Le reaccionás al audio con ✍️ (o 📝) desde tu WhatsApp: doPost llama a pedirTranscripcion_, la fila pasa a
//    PEDIDO y se agenda procesarAudiosPedidos para dentro de unos segundos.
// 3. procesarAudiosPedidos: Whisper (Groq) lo pasa a texto, DeepSeek arma un resumen corto y llega a ntfy.
//    El texto completo queda en la hoja Audios.
// 4. Si es cliente del Directorio, el texto pasa por el mismo armado de respuesta que un mensaje escrito
//    (respuestaAudioIntake_, 23_IntakeVivo.gs): la misma notificación trae la respuesta y "📤 Enviar".
//    Nada sale sin tu toque. Queda en la hoja Intake con 🎙️ adelante.
//
// Hace falta: la propiedad GROQ_KEY (console.groq.com → API Keys) y que WAHA mande el evento
// message.reaction (vps/webhook_reacciones.py). Para probar sin WhatsApp: probarUltimoAudio().

var AUDIOS_SHEET = 'Audios';
var AUDIOS_CARPETA = 'Audios WhatsApp';
var AUDIOS_EMOJIS = ['✍', '📝'];          // ✍️ llega con o sin el "variation selector": se compara sin él
var AUDIOS_DIAS_GUARDADOS = 30;            // los audios que nunca pediste se borran de Drive después de esto
var AUDIOS_ESPERA_SEG = 10;
// Groq por defecto (gratis: hasta 8 h de audio por día). Si algún día Groq cambia, se pasa a otro servicio con la
// misma forma (OpenAI, por ejemplo) cargando las propiedades TRANSCRIBIR_URL y TRANSCRIBIR_MODELO, sin tocar el código.
var GROQ_URL = CONFIG.TRANSCRIBIR_URL || 'https://api.groq.com/openai/v1/audio/transcriptions';
var GROQ_MODELO = CONFIG.TRANSCRIBIR_MODELO || 'whisper-large-v3-turbo';
var AUDIOS_COLS = ['Fecha', 'Teléfono', 'Nombre', 'Segundos', 'Msg_ID', 'Drive_ID', 'Estado', 'Resumen', 'Transcripción'];
// columnas (1 = A)
var AU_FECHA = 1, AU_TEL = 2, AU_NOMBRE = 3, AU_SEG = 4, AU_MSG = 5, AU_DRIVE = 6, AU_ESTADO = 7, AU_RESUMEN = 8, AU_TEXTO = 9;

function hojaAudios_() {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var sh = ss.getSheetByName(AUDIOS_SHEET);
  if (!sh) {
    sh = ss.insertSheet(AUDIOS_SHEET);
    sh.appendRow(AUDIOS_COLS);
    sh.getRange(1, 1, 1, AUDIOS_COLS.length).setFontWeight('bold');
    sh.setFrozenRows(1);
  }
  return sh;
}

/** El final del id de WhatsApp: "false_549…@c.us_3EB0ABC" y "3EB0ABC" son el mismo mensaje. */
function idCorto_(id) {
  var s = String(id || '');
  return s.split('_').pop();
}

function esAudio_(payload) {
  var mt = String((payload.media && payload.media.mimetype) || '').toLowerCase();
  return mt.indexOf('audio/') === 0;
}

function segundosAudio_(payload) {
  var d = payload._data || {};
  var m = d.message || d.Message || {};
  var a = m.audioMessage || m.AudioMessage || {};
  return Number(a.seconds || a.Seconds) || '';
}

/** doPost (2_Recepcion.gs): guarda el audio ya, antes de que WAHA lo borre. Nunca corta el doPost. */
function guardarAudio_(payload, phone, name) {
  try {
    if (!payload.media || !payload.media.url) return;
    var res = UrlFetchApp.fetch(payload.media.url, { headers: { 'X-Api-Key': WAHA_API_KEY }, muteHttpExceptions: true });
    if (res.getResponseCode() !== 200) { logError_('AUDIO_FETCH', res.getResponseCode() + ' | ' + payload.media.url); return; }
    var it = DriveApp.getFoldersByName(AUDIOS_CARPETA);
    var carpeta = it.hasNext() ? it.next() : DriveApp.createFolder(AUDIOS_CARPETA);
    var nombre = phone + '_' + Utilities.formatDate(new Date(), 'GMT-3', 'yyyyMMdd_HHmmss') + '.ogg';
    var id = carpeta.createFile(res.getBlob().setName(nombre)).getId();
    hojaAudios_().appendRow([new Date(), phone, name, segundosAudio_(payload), String(payload.id || ''), id, 'GUARDADO', '', '']);
  } catch (e) {
    logError_('AUDIO_GUARDAR', e.message || e);
  }
}

function esReaccion_(data) {
  var p = data.payload || {};
  return data.event === 'message.reaction' || !!p.reaction;
}

/** doPost: una reacción. Solo cuenta la tuya y con ✍️/📝; las de los demás se ignoran sin tocar nada. */
function pedirTranscripcion_(data) {
  var p = data.payload || {};
  var r = p.reaction || {};
  // sin el "variation selector" ni el color de piel: ✍️ ✍🏻 ✍🏽 ✍🏿 cuentan todos igual
  var emoji = String(r.text || '').replace(/\uFE0F|\uD83C[\uDFFB-\uDFFF]/g, '');
  var deMi = p.fromMe === true || ((p._data || {}).key || {}).fromMe === true;
  if (AUDIOS_EMOJIS.indexOf(emoji) === -1) return 'reaccion_ignorada';
  if (!deMi || !r.messageId) {   // ✍️ que no se pudo usar: queda anotado para ver qué mandó WAHA
    logError_('AUDIO_REACCION', (deMi ? 'sin messageId' : 'no figura como tuya') + ' | ' + JSON.stringify(p).slice(0, 1500));
    return 'reaccion_ignorada';
  }
  var buscado = idCorto_(r.messageId);
  var sh = hojaAudios_(), filas = sh.getDataRange().getValues();
  for (var i = filas.length - 1; i > 0; i--) {
    if (idCorto_(filas[i][AU_MSG - 1]) !== buscado) continue;
    var estado = filas[i][AU_ESTADO - 1];
    if (estado === 'LISTO' || estado === 'PEDIDO') return 'audio_ya_pedido';
    sh.getRange(i + 1, AU_ESTADO).setValue('PEDIDO');
    agendarAudios_();
    return 'audio_pedido';
  }
  avisarNtfy_('🎙️ No encontré ese audio', 'Reaccionaste a un mensaje que no está en la hoja Audios. ' +
              'Solo se pueden transcribir los audios que llegaron después de instalar esto.', { tags: ['warning'] });
  return 'audio_no_encontrado';
}

function agendarAudios_() {
  try {
    var mios = ScriptApp.getProjectTriggers().filter(function (t) { return t.getHandlerFunction() === 'procesarAudiosPedidos'; });
    var cache = CacheService.getScriptCache();   // en caché y no en Propiedades, para no sumar otra
    var agendado = Number(cache.get('AUDIOS_AGENDADO')) || 0;
    if (mios.length && Date.now() - agendado > 5 * 60e3) {   // colgado (ver agendarIntake_): se agenda de nuevo
      mios.forEach(function (t) { ScriptApp.deleteTrigger(t); });
      mios = [];
    }
    if (mios.length) return;
    ScriptApp.newTrigger('procesarAudiosPedidos').timeBased().after(AUDIOS_ESPERA_SEG * 1000).create();
    cache.put('AUDIOS_AGENDADO', String(Date.now()), 3600);
  } catch (e) {
    logError_('AUDIO_AGENDAR', e.message || e);
  }
}

/** Activador de una vez (y se puede correr a mano): transcribe todo lo que esté PEDIDO. */
function procesarAudiosPedidos() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'procesarAudiosPedidos') ScriptApp.deleteTrigger(t);
  });
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(5000)) return;
  try {
    var sh = hojaAudios_(), filas = sh.getDataRange().getValues();
    for (var i = 1; i < filas.length; i++) {
      if (filas[i][AU_ESTADO - 1] === 'PEDIDO') procesarFilaAudio_(sh, i + 1, filas[i]);
    }
    limpiarAudiosViejos_(sh);
  } finally {
    lock.releaseLock();
  }
}

function procesarFilaAudio_(sh, fila, v) {
  var nombre = v[AU_NOMBRE - 1] || v[AU_TEL - 1];
  var texto = transcribirAudio_(v[AU_DRIVE - 1]);
  if (!texto) {
    sh.getRange(fila, AU_ESTADO).setValue('ERROR');
    avisarNtfy_('🎙️ No pude transcribir el audio de ' + nombre,
                'Reaccioná de nuevo con ✍️ en un rato. Si sigue igual, en el editor corré revisarConfiguracion (0_Config.gs): ' +
                'tiene que estar GROQ_KEY.', { tags: ['warning'] });
    return;
  }
  var resumen = resumirAudio_(texto, nombre) || '';
  sh.getRange(fila, AU_ESTADO, 1, 3).setValues([['LISTO', resumen, texto]]);
  // Si es cliente, el texto pasa por el mismo armado de respuesta que un mensaje escrito (23_IntakeVivo.gs)
  var resp = null;
  try { resp = respuestaAudioIntake_(v[AU_TEL - 1], nombre, texto); } catch (e) { logError_('AUDIO_RESPUESTA', e.message || e); }
  var seg = Number(v[AU_SEG - 1]) || 0;
  var dur = seg ? ' · ' + Math.floor(seg / 60) + ':' + ('0' + (seg % 60)).slice(-2) : '';
  var cuerpo = (resumen ? resumen + '\n\n— Completo —\n' : '') + texto;
  var acciones = [{ action: 'view', label: '🎧 Escuchar', url: 'https://drive.google.com/file/d/' + v[AU_DRIVE - 1] + '/view' }];
  if (resp) {
    var r = resp.r, extra = (r.explica ? '\n🧮 ' + r.explica : '') + (r.manual && r.motivo ? '\n⚠️ ' + r.motivo : '') +
                            (r.mensajes.length ? '\n→ ' + r.mensajes.join('\n→ ') : '');
    if (extra) cuerpo = cuerpo.slice(0, 3000) + '\n\n— Respuesta —' + extra;
    if (resp.id) acciones.unshift({ action: 'http', label: '📤 Enviar', url: urlIntake_('enviar', resp.id), method: 'GET', clear: true });
  }
  avisarNtfy_('🎙️ ' + nombre + dur, cuerpo.slice(0, 3800), { tags: ['memo'], acciones: acciones });
}

/** Whisper en Groq. Devuelve el texto o null. */
function transcribirAudio_(driveId) {
  var clave = CONFIG.GROQ_KEY;
  if (!clave) { logError_('AUDIO_GROQ', 'Falta la propiedad GROQ_KEY'); return null; }
  try {
    var blob = DriveApp.getFileById(driveId).getBlob().setName('audio.ogg');
    var res = UrlFetchApp.fetch(GROQ_URL, {
      method: 'post',
      headers: { Authorization: 'Bearer ' + clave },
      payload: { file: blob, model: GROQ_MODELO, language: 'es', response_format: 'json', temperature: '0' },
      muteHttpExceptions: true
    });
    if (res.getResponseCode() !== 200) { logError_('AUDIO_GROQ', res.getResponseCode() + ' | ' + res.getContentText().slice(0, 500)); return null; }
    var t = String(JSON.parse(res.getContentText()).text || '').trim();
    return t || null;
  } catch (e) {
    logError_('AUDIO_GROQ', e.message || e);
    return null;
  }
}

/** DeepSeek: 1 a 3 líneas con lo importante y lo que hay que hacer. Si falla, llega solo la transcripción. */
function resumirAudio_(texto, nombre) {
  if (texto.length < 200) return '';   // un audio corto se lee entero, no hace falta resumen
  try {
    var prompt = 'Esta es la transcripción de un audio de WhatsApp que le mandó ' + nombre + ' a John. ' +
      'Resumilo en español rioplatense en 1 a 3 líneas cortas: qué dice y, si hay algo que John tenga que hacer, ' +
      'responder o pagar, empezá esa línea con "👉". Montos, fechas y nombres tal cual aparecen. Sin introducción.\n\n' + texto;
    var res = UrlFetchApp.fetch(VISION_URL, {
      method: 'post', contentType: 'application/json',
      headers: { Authorization: 'Bearer ' + VISION_KEY },
      payload: JSON.stringify({ model: VISION_MODEL, max_tokens: 300, thinking: { type: 'disabled' },
                                messages: [{ role: 'user', content: prompt }] }),
      muteHttpExceptions: true
    });
    if (res.getResponseCode() !== 200) { logError_('AUDIO_RESUMEN', res.getResponseCode() + ' | ' + res.getContentText().slice(0, 300)); return ''; }
    return String(JSON.parse(res.getContentText()).choices[0].message.content || '').trim();
  } catch (e) {
    logError_('AUDIO_RESUMEN', e.message || e);
    return '';
  }
}

/** Los audios que nunca pediste, después de AUDIOS_DIAS_GUARDADOS días, a la papelera de Drive. La fila queda. */
function limpiarAudiosViejos_(sh) {
  try {
    var limite = Date.now() - AUDIOS_DIAS_GUARDADOS * 864e5, filas = sh.getDataRange().getValues();
    for (var i = 1; i < filas.length; i++) {
      if (filas[i][AU_ESTADO - 1] !== 'GUARDADO' || new Date(filas[i][AU_FECHA - 1]).getTime() > limite) continue;
      try { DriveApp.getFileById(filas[i][AU_DRIVE - 1]).setTrashed(true); } catch (e) {}
      sh.getRange(i + 1, AU_ESTADO).setValue('BORRADO');
    }
  } catch (e) {
    logError_('AUDIO_LIMPIAR', e.message || e);
  }
}

/** Para probar desde el editor sin WhatsApp: transcribe el último audio guardado y lo manda a ntfy. */
function probarUltimoAudio() {
  var sh = hojaAudios_(), filas = sh.getDataRange().getValues();
  for (var i = filas.length - 1; i > 0; i--) {
    if (!filas[i][AU_DRIVE - 1] || filas[i][AU_ESTADO - 1] === 'BORRADO') continue;
    sh.getRange(i + 1, AU_ESTADO).setValue('PEDIDO');
    procesarAudiosPedidos();
    Logger.log('Fila ' + (i + 1) + ': ' + sh.getRange(i + 1, AU_ESTADO).getValue() + '\n' + sh.getRange(i + 1, AU_TEXTO).getValue());
    return;
  }
  Logger.log('No hay audios en la hoja Audios todavía: mandate un audio desde otro número y volvé a probar.');
}
