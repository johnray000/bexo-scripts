// ==========================================
// MÓDULO 2: TÚNEL DE ENTRADA Y BUFFER
// ==========================================
/*Cuando entra un mensaje, busca el número en tu Directorio. Si te encuentra, te pone la etiqueta Es_Cliente = TRUE. Si no te encuentra, entras como FALSE. Esta pequeña bandera booleana es la que usará el barrendero más adelante para decidir si dispara la auto-respuesta o si se queda callado*/

var BUFFER_SHEET = 'Buffer';
var WINDOW_SEC = 60;

function doPost(e) {
  try {
        //volcarCrudo_(e);   // ← SOLO ESTA LÍNEA

    const ss = SpreadsheetApp.getActiveSpreadsheet();
    let sh = ss.getSheetByName(BUFFER_SHEET);

    if (!sh) {
      sh = ss.insertSheet(BUFFER_SHEET);
      sh.appendRow(['Teléfono', 'Nombre', 'Mensajes Acumulados', 'Última Actividad', 'Intención', 'Prioridad', 'Tiene_Imagen', 'Es_Cliente', 'Drive_ID']);
      sh.getRange("A1:I1").setFontWeight("bold");
    }

    const data = JSON.parse(e.postData.contents);
    avisoPedidosClaude_(ss);   // 30_PedidosClaude.gs: si Claude dejó pedidos, agenda una revisión (solo lee H1)
    if (data.diagnostico) return diagnosticoPlanilla_(data);
    if (data.pagoMovil) return datosPagoMovil_(data);
    if (data.captureCliente) return captureClienteWeb_(data);     // capture_cliente.py: el capture al cliente (29_CaptureCliente.gs)
    if (data.datosCuenta) return datosCuentaWeb_(data);           // binance_orden.py los copia al portapapeles (21_Ntfy.gs)
    if (data.reenviarTarjeta) return reenviarTarjetaWeb_(data);   // telefono/reenviar_tarjeta.py (21_Ntfy.gs)            // mercantil_pago.py pide los datos (21_Ntfy.gs)
    if (data.movimientosUY) return recibirMovimientosUY_(data);
    if (data.movsMercantil) return recibirMovsMercantil_(data);     // mercantil_movimientos.py (27_CotejoMercantil.gs)
    if (data.facturaZureo) return recibirFacturaZureo_(data);       // facturacion/zureo.py (18_FacturasZureo.gs)
    if (data.ordenesP2P) return recibirOrdenesP2P_(data);
    if (data.ordenesOKX) return recibirOrdenesOKX_(data);
    if (data.ordenesBybit || data.soloAnunciosBybit) return recibirOrdenesBybit_(data);
    if (data.bitgetHitos) return recibirBitgetHitos_(data);        // bitget_hitos.py (20_DashboardP2P.gs)
    const payload = data.payload || {};
    const _data = payload._data || {};
    const key = _data.key || {};

    let rawFrom = payload.from || "";
    let altFrom = (key.remoteJid && key.remoteJid.includes('@s.whatsapp.net')) ? key.remoteJid : (key.remoteJidAlt || "");

   // --- FIREWALL ANTI-BASURA ---
    if (e.postData.contents.includes("status@broadcast") || rawFrom.includes('@g.us') || altFrom.includes('@g.us')) {
    return ContentService.createTextOutput(JSON.stringify({status: "ignorado"})).setMimeType(ContentService.MimeType.JSON);
    }
    // Reacción: ✍️ tuya a un audio = transcribirlo (25_NotasDeVoz.gs). Las demás reacciones no entran al Buffer.
    if (esReaccion_(data)) {
      return ContentService.createTextOutput(JSON.stringify({status: pedirTranscripcion_(data)})).setMimeType(ContentService.MimeType.JSON);
    }
    // Un mismo mensaje no se procesa dos veces (con "message" y "message.any" a la vez WAHA lo mandaría repetido)
    if (payload.id) {
      const vistos = CacheService.getScriptCache(), idMsg = 'msg_' + String(payload.id).slice(0, 200);
      if (vistos.get(idMsg)) return ContentService.createTextOutput(JSON.stringify({status: "repetido"})).setMimeType(ContentService.MimeType.JSON);
      vistos.put(idMsg, '1', 600);
    }
    if (payload.fromMe === true || key.fromMe === true) {
    try { registrarMensajeTuyo_(payload); } catch (err) { logError_('INTAKE_TUYO', err.message || err); }   // 23_IntakeVivo.gs
    return ContentService.createTextOutput(JSON.stringify({status: "ignorado_saliente"})).setMimeType(ContentService.MimeType.JSON);
    }

    // --- LIMPIEZA DE TELÉFONO ---
    let phone = telefonoRemitente_(payload);

    if (!phone) {
    return ContentService.createTextOutput(JSON.stringify({status: "ignorado_sin_telefono"})).setMimeType(ContentService.MimeType.JSON);
    }

    // Comando NEXT tuyo para la orden P2P (9_P2P.gs)
    if (phone === MI_TELEFONO && /^\s*next\b/i.test(payload.body || '')) {
      manejarNextP2P_(payload.body);
      return ContentService.createTextOutput(JSON.stringify({status: "next_p2p"})).setMimeType(ContentService.MimeType.JSON);
    }

    let name = _data.pushName || (_data.Info && _data.Info.PushName) || 'Sin Nombre';
    // ==========================================
    // --- BLACKLIST (BLOQUEO DE SPAM/INTAKE) ---
    // ==========================================
    // RECOMENDACIÓN: Pon su número real aquí. Es la única forma infalible.
    const BLACKLIST_PHONES = listaConfig_('BLACKLIST_TELEFONOS'); // propiedad del script, ver 0_Config.gs
    const BLACKLIST_NAMES = [];   // Gudy salió de la lista el 12/12 (volvió a mandar comprobantes)

    if (BLACKLIST_PHONES.includes(phone) || BLACKLIST_NAMES.some(bName => name.toLowerCase().includes(bName))) {
    return ContentService.createTextOutput(JSON.stringify({status: "ignorado_blacklist"})).setMimeType(ContentService.MimeType.JSON);
    }

  
    // Un audio no es un comprobante: no cuenta como foto en el Buffer ni en el intake (23/12: el audio de Dayana
    // salió como comprobante y el borrador decía "Ok fino te aviso apenas tenga el capturé").
    const esNotaVoz = payload.hasMedia === true && esAudio_(payload);   // 25_NotasDeVoz.gs
    const message  = payload.body || (esNotaVoz ? '[audio]' : '[Mensaje sin texto]');
    const hasMedia = payload.hasMedia === true && !esNotaVoz;
    let   isClient = false;

    // Bajamos la imagen YA, antes de que WAHA la borre
    let driveId = null;
    if (hasMedia && payload.media && payload.media.url) {
      driveId = guardarEnDrive_(payload.media.url, phone, payload.media.mimetype);
      
    }
  

    // --- BÚSQUEDA EN DIRECTORIO (El Portero Blindado) ---
    let dirSh = ss.getSheetByName(DIR_SHEET);
    if (dirSh) {
      const dirData = dirSh.getDataRange().getValues();
      for (let i = 1; i < dirData.length; i++) {
        let dirPhone = String(dirData[i][0]).replace(/\D/g, '');
        let wahaPhone = String(phone).replace(/\D/g, '');
        
        // Exigimos mínimo 8 dígitos para comparar de forma segura
        if (dirPhone.length >= 8 && wahaPhone.length >= 8) {
          // Extrae y compara solo los últimos 8 dígitos (Ignora el 54 vs 549)
          if (dirPhone.slice(-8) === wahaPhone.slice(-8)) {
            name = dirData[i][1]; // Sobrescribe con nombre CRM
            isClient = true;      // Autoriza auto-respuesta
            break;
          }
        }
      }
    }

    // Audios de cualquiera: se guardan callados, se transcriben solo si les reaccionás con ✍️ (25_NotasDeVoz.gs)
    if (esNotaVoz) guardarAudio_(payload, phone, name);

    // Solo clientes del Directorio. Si no lo es, la imagen se va a la papelera.
    if (driveId && isClient) { encolarMovimiento_(phone, name, driveId); agendarLecturaRapida_(); }
    
    else if (driveId) {
      try { DriveApp.getFileById(driveId).setTrashed(true); } catch (e) { logError_('NO_CLIENTE', e.message); }
      driveId = null;
    }

    if (isClient) registrarDatosPago_(name, message);
    if (isClient) agendarIntake_();   // 23_IntakeVivo.gs: evalúa la tanda cuando se cierre (activador de una vez)   // datos de pago a la Agenda (10_AgendaCuentas.gs)

    // --- LÓGICA DE BUFFER Y AGRUPACIÓN ---
    const dataRange = sh.getDataRange().getValues();
    const now = new Date();
    let rowIndex = -1;

    for (let r = dataRange.length - 1; r > 0; r--) {
      if (String(dataRange[r][0]) === String(phone)) {
        rowIndex = r + 1;
        break;
      }
    }

    if (rowIndex !== -1) {
      const lastUpdate = new Date(sh.getRange(rowIndex, 4).getValue());
      const diffSec = (now.getTime() - lastUpdate.getTime()) / 1000;

      if (diffSec <= WINDOW_SEC) {
        const currentText = sh.getRange(rowIndex, 3).getValue();
        const currentMediaStatus = sh.getRange(rowIndex, 7).getValue();
        
        const fullText = currentText + "\n" + message;
        const groupHasMedia = currentMediaStatus === true || hasMedia;
        
        const triage = classifyMessage_(fullText, groupHasMedia);

        sh.getRange(rowIndex, 3).setValue(fullText);
        sh.getRange(rowIndex, 4).setValue(now);
        sh.getRange(rowIndex, 5).setValue(triage.intent);
        sh.getRange(rowIndex, 6).setValue(triage.priority);
        sh.getRange(rowIndex, 7).setValue(groupHasMedia);

        if (driveId) {
          const prev = sh.getRange(rowIndex, 9).getValue();
          sh.getRange(rowIndex, 9).setValue(prev ? prev + ',' + driveId : driveId);
        }

        
        return ContentService.createTextOutput(JSON.stringify({status: "concatenado"})).setMimeType(ContentService.MimeType.JSON);
      }
    }

    const triage = classifyMessage_(message, hasMedia);
    sh.appendRow([phone, name, message, now, triage.intent, triage.priority, hasMedia, isClient, driveId]);

    return ContentService.createTextOutput(JSON.stringify({status: "nueva_fila"})).setMimeType(ContentService.MimeType.JSON);

  } catch (error) {
    // falló a mitad: que el reintento de WAHA (mismo id) sí se procese
    try { const p = JSON.parse(e.postData.contents).payload || {}; if (p.id) CacheService.getScriptCache().remove('msg_' + String(p.id).slice(0, 200)); } catch (x) {}
    return ContentService.createTextOutput(JSON.stringify({error: error.message})).setMimeType(ContentService.MimeType.JSON);
  }
  /*
  function volcarCrudo_(e) {
    try {
    if (e.postData.contents.includes('status@broadcast')) return; 
    const ss = SpreadsheetApp.getActiveSpreadsheet();
    let sh = ss.getSheetByName('Debug_Raw');
    if (!sh) {
      sh = ss.insertSheet('Debug_Raw');
      sh.appendRow(['Fecha', 'Payload']);
    }
    // Truncado a 45k: una celda aguanta 50k caracteres
    sh.appendRow([new Date(), e.postData.contents.substring(0, 45000)]);
  } catch (err) {}
  }*/
}

var CARPETA_COMPROBANTES = 'Comprobantes_WZP';

function logError_(etapa, detalle) {
  try {
    const ss = SpreadsheetApp.getActiveSpreadsheet();
    let sh = ss.getSheetByName('Debug_Errores');
    if (!sh) { sh = ss.insertSheet('Debug_Errores'); sh.appendRow(['Fecha','Etapa','Detalle']); }
    sh.appendRow([new Date(), etapa, String(detalle).substring(0, 5000)]);
  } catch (e) {}
}

function guardarEnDrive_(mediaUrl, phone, mimetype) {
  try {
    // Solo imagenes y PDF. Nada de audios, videos ni stickers.
    var PERMITIDOS = ['image/jpeg', 'image/png', 'image/webp', 'application/pdf'];
    if (!mimetype) return null;
    var mt = mimetype.split(';')[0].trim().toLowerCase();
    if (PERMITIDOS.indexOf(mt) === -1) return null;

    const res = UrlFetchApp.fetch(mediaUrl, {
      headers: { 'X-Api-Key': WAHA_API_KEY },
      muteHttpExceptions: true
    });

    if (res.getResponseCode() !== 200) {
      logError_('FETCH_FAIL', res.getResponseCode() + ' | ' + mediaUrl);
      return null;
    }

    const it = DriveApp.getFoldersByName(CARPETA_COMPROBANTES);
    const folder = it.hasNext() ? it.next() : DriveApp.createFolder(CARPETA_COMPROBANTES);

    const ext = (mt === 'application/pdf') ? 'pdf' : mt.split('/')[1];
    const nombre = phone + '_' + Utilities.formatDate(new Date(), 'GMT-3', 'yyyyMMdd_HHmmss') + '.' + ext;
    return folder.createFile(res.getBlob().setName(nombre)).getId();

  } catch (err) {
    logError_('EXCEPCION', err.message);
    return null;
  }
}

function test4_permisos() {
  const it = DriveApp.getFoldersByName(CARPETA_COMPROBANTES);
  const folder = it.hasNext() ? it.next() : DriveApp.createFolder(CARPETA_COMPROBANTES);
  Logger.log('Carpeta OK: ' + folder.getId());
}

function limpiarDebug() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  ['Debug_Errores', 'Debug_Raw'].forEach(function (n) {
    const sh = ss.getSheetByName(n);
    if (sh && sh.getLastRow() > 1) sh.deleteRows(2, sh.getLastRow() - 1);
  });
}